"""Background refresh of the live WeChat snapshot without driving the UI."""
import hashlib
import os
import threading
import time
from pathlib import Path


REFRESH_INTERVAL = 60
FORCE_REFRESH_INTERVAL = 10 * 60
FAILURE_RETRY_INTERVAL = 5 * 60
BUSY = ('queued', 'running')


def source_stamp(account_dir):
    """Cheap fingerprint of the encrypted databases used to detect new records."""
    root = Path(account_dir) / 'db_storage'
    rows = []
    try:
        for folder, dirs, files in os.walk(root):
            dirs.sort()
            for name in sorted(files):
                if not name.endswith(('.db', '.db-wal', '.db-journal')):
                    continue
                path = Path(folder) / name
                try:
                    info = path.stat()
                except OSError:
                    continue
                rows.append((str(path.relative_to(root)), info.st_size, info.st_mtime_ns))
    except OSError:
        return None
    return hashlib.sha256(repr(rows).encode()).hexdigest() if rows else None


class AutoRefresh:
    """Run the same backend refresh as the sessions button on a timer.

    A refresh only starts when WeChat is running, a live account is saved and
    the desktop is idle. The encrypted source databases are fingerprinted so an
    unchanged archive is not decrypted again every minute.
    """

    def __init__(self, service, *, interval=REFRESH_INTERVAL,
                 force_interval=FORCE_REFRESH_INTERVAL, stamp=source_stamp):
        self.service = service
        self.interval = interval
        self.force_interval = force_interval
        self._stamp = stamp
        self._enabled = False
        self._pending = None
        self._last_stamp = None
        self._last_success = 0.0
        self._last_attempt = 0.0
        self._last_error = ''
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._thread = None

    @property
    def enabled(self):
        return self._enabled

    @property
    def last_error(self):
        return self._last_error

    def start(self):
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name='moect-auto-refresh', daemon=True)
            self._thread.start()

    def set_enabled(self, enabled):
        self._enabled = bool(enabled)
        if self._enabled:
            self.start()

    def stop(self):
        self._stop.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2)
        self._thread = None

    def _run(self):
        # Let the desktop startup reconnect finish before the first automatic pass.
        if self._stop.wait(self.interval):
            return
        while not self._stop.is_set():
            if self._enabled:
                try:
                    if self.tick() == 'completed':
                        self._prune()
                except Exception as exc:  # Never let the scheduler thread die.
                    self._last_error = str(exc)
            if self._stop.wait(self.interval):
                return

    def tick(self, now=None):
        """Make one scheduling decision. Returns a short status for tests and logs."""
        now = time.monotonic() if now is None else now
        service = self.service
        with service.lock:
            if not self._enabled or service._closed or service._updating or service._maintenance:
                return 'idle'
            if not getattr(service, '_startup_reconnect_allowed', True):
                return 'idle'
            tasks = service.config['tasks']
            if self._pending:
                job_id, stamp = self._pending
                job = next((t for t in tasks if t['id'] == job_id), None)
                if job is None or job['status'] not in BUSY:
                    self._pending = None
                    self._last_attempt = now
                    if job is not None and job['status'] == 'completed':
                        self._last_success = now
                        self._last_stamp = stamp
                        self._last_error = ''
                        return 'completed'
                    self._last_error = (job or {}).get('detail') or '自动刷新未完成'
                    return 'failed'
                return 'running'
            if any(t['status'] in BUSY for t in tasks) or service._cache_readers:
                return 'busy'
            library = service.library
            if not library or library.get('demo') or not library.get('account_dir'):
                return 'idle'
            if self._last_error and now - self._last_attempt < FAILURE_RETRY_INTERVAL:
                return 'waiting'
            try:
                if not service.detect()['running']:
                    return 'offline'
            except Exception as exc:
                self._last_error = str(exc)
                self._last_attempt = now
                return 'error'
            stamp = self._stamp(library['account_dir'])
            if not stamp:
                return 'idle'
            unchanged = stamp == self._last_stamp
            if unchanged and self._last_success and now - self._last_success < self.force_interval:
                return 'unchanged'
            try:
                result = service.reconnect(auto=True)
            except Exception as exc:
                self._last_error = str(exc)
                self._last_attempt = now
                return 'error'
            self._last_attempt = now
            if result.get('job'):
                self._pending = (result['job'], stamp)
                return 'started'
            return 'reloaded'

    def _prune(self):
        try:
            from . import storage
            storage.prune_snapshots(self.service)
        except Exception:
            pass
