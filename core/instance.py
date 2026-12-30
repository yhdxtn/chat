"""Session-local single instance guard with a wake event for the hidden host."""
import ctypes
import hashlib
import os


ERROR_ALREADY_EXISTS = 183
WAIT_OBJECT_0 = 0


class SingleInstance:
    def __init__(self, key):
        self.already_running = False
        self._mutex = self._event = None
        self._kernel32 = None
        if os.name != 'nt':
            return
        digest = hashlib.sha256(
            os.path.normcase(os.path.abspath(str(key))).encode('utf-8')).hexdigest()[:16]
        kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
        kernel32.CreateEventW.restype = ctypes.c_void_p
        kernel32.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_wchar_p]
        kernel32.SetEvent.restype = ctypes.c_int
        kernel32.SetEvent.argtypes = [ctypes.c_void_p]
        kernel32.WaitForSingleObject.restype = ctypes.c_uint32
        kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        kernel32.CloseHandle.restype = ctypes.c_int
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        self._kernel32 = kernel32
        self._mutex = kernel32.CreateMutexW(None, False, f'Local\\Moect.Desktop.{digest}')
        self.already_running = ctypes.get_last_error() == ERROR_ALREADY_EXISTS
        self._event = kernel32.CreateEventW(None, False, False, f'Local\\Moect.Show.{digest}')

    def signal_show(self):
        if self._kernel32 is not None and self._event:
            self._kernel32.SetEvent(self._event)

    def wait_show(self, timeout=0.5):
        if self._kernel32 is None or not self._event:
            return False
        return self._kernel32.WaitForSingleObject(self._event, max(0, int(timeout * 1000))) == WAIT_OBJECT_0

    def close(self):
        if self._kernel32 is None:
            return
        for attr in ('_mutex', '_event'):
            handle = getattr(self, attr)
            if handle:
                self._kernel32.CloseHandle(handle)
                setattr(self, attr, None)
