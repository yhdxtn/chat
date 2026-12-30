"""Local, opt-in MySQL index and loopback search API for Moect snapshots."""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import threading
import time
from contextlib import closing
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


def settings():
    """Keep credentials outside source code and reject remote database targets."""
    host = os.environ.get('MOECT_AI_DB_HOST', '127.0.0.1')
    if host not in ('127.0.0.1', 'localhost', '::1'):
        raise ValueError('MySQL 只能连接本机开发实例')
    database = os.environ.get('MOECT_AI_DB_NAME', '')
    user = os.environ.get('MOECT_AI_DB_USER', '')
    password = os.environ.get('MOECT_AI_DB_PASSWORD', '')
    if not database or not user or not password:
        raise ValueError('请设置 MOECT_AI_DB_NAME、MOECT_AI_DB_USER、MOECT_AI_DB_PASSWORD')
    return dict(host=host, port=int(os.environ.get('MOECT_AI_DB_PORT', '3306')),
                database=database, user=user, password=password, charset='utf8mb4',
                ssl_verify_cert=True, ssl_verify_identity=False,
                autocommit=False, connect_timeout=5, read_timeout=15, write_timeout=15)


def connect():
    import pymysql
    return pymysql.connect(**settings(), cursorclass=pymysql.cursors.DictCursor)


def moect_config():
    local = Path(os.environ.get('LOCALAPPDATA', Path.home() / 'AppData/Local'))
    for root in (local / 'Moect', local / 'WeChatExporter'):
        path = root / 'config.json'
        if path.is_file():
            return path
    raise ValueError('没有找到 Moect 配置，请先在桌面程序中连接微信')


def selected_archive(data=None):
    """Only read a live account already connected by Moect; never switch accounts."""
    if data is None:
        data = json.loads(moect_config().read_text(encoding='utf-8'))
    lib = data.get('library') or {}
    if lib.get('demo') or not lib.get('account_dir') or not lib.get('root'):
        raise ValueError('请先在 Moect 连接真实微信账号并生成本机快照')
    root = Path(lib['root']).resolve()
    if not root.is_dir():
        raise ValueError('Moect 快照目录不可用，请重新连接微信')
    return lib


def selection_scope(lib):
    """Match the per-account key used by Moect's export_selection_key."""
    normalized = os.path.normcase(os.path.abspath(lib['account_dir']))
    return hashlib.sha256(('account\0' + normalized).encode('utf-8')).hexdigest()


def enabled_sessions(data, lib):
    groups = (data.get('ai_groups') or {}).get(selection_scope(lib), [])
    return list(dict.fromkeys(session for group in groups if group.get('enabled') is True
                              for session in group.get('sessions', []) if isinstance(session, str)))


def selected_sessions():
    """Use only contacts in enabled groups for the current Moect account."""
    data = json.loads(moect_config().read_text(encoding='utf-8'))
    try:
        lib = selected_archive(data)
    except ValueError:
        return []
    return enabled_sessions(data, lib)


def available_sessions():
    from core.data import Archive
    with closing(Archive(selected_archive())) as archive:
        return [{'id': row['username'], 'name': row.get('display') or row.get('name') or row['username']}
                for row in archive.sessions()]


def account_key(lib):
    return hashlib.sha256(str(Path(lib['account_dir']).resolve()).lower().encode()).hexdigest()


def row_for_message(account, session, msg):
    """Store searchable text only; do not copy attachments, credentials or raw payloads."""
    text = msg.get('text') or ''
    if not isinstance(text, str) or not text.strip():
        return None
    source = '|'.join(str(msg.get(k, '')) for k in ('shard', 'local_id', 'server_id'))
    if not source.replace('|', ''):
        source = '|'.join(map(str, msg.get('_cursor') or []))
    if not source.replace('|', ''):
        raise ValueError('消息缺少稳定 ID，已停止导入以免覆盖其他消息')
    key = hashlib.sha256((account + '\0' + session + '\0' + source).encode()).hexdigest()
    return (key, account, session, str(msg.get('sender') or '')[:255],
            str(msg.get('type_name') or '')[:80], int(msg.get('create_time') or 0), text[:65535])


def sync(sessions):
    """Idempotently index an explicit allowlist from Moect's latest snapshot."""
    from core.data import Archive
    lib = selected_archive()
    account = account_key(lib)
    counts = {}
    with closing(Archive(lib)) as archive, closing(connect()) as db:
        names = {row['username']: row.get('display') or row.get('name') or row['username']
                 for row in archive.sessions()}
        valid = set(names)
        allowed = set(selected_sessions())
        if not set(sessions) <= valid or not set(sessions) <= allowed:
            raise ValueError('仅能同步在 Moect AI 分组中启用的当前账号会话')
        with db.cursor() as cursor:
            cursor.execute('UPDATE moect_ai_session SET enabled=0 WHERE account_key<>%s AND enabled=1',
                           (account,))
            cursor.execute('UPDATE moect_ai_session SET enabled=0 WHERE account_key=%s', (account,))
            # Keep the cloud copy limited to the current explicit selection.
            if sessions:
                placeholders = ','.join(['%s'] * len(sessions))
                cursor.execute(f'''DELETE FROM moect_ai_message
                    WHERE account_key=%s AND session_id NOT IN ({placeholders})''',
                               (account, *sessions))
            else:
                cursor.execute('DELETE FROM moect_ai_message WHERE account_key=%s', (account,))
            if sessions:
                cursor.executemany('''INSERT INTO moect_ai_session
                    (account_key,session_id,display_name,enabled) VALUES (%s,%s,%s,1)
                    ON DUPLICATE KEY UPDATE display_name=VALUES(display_name),enabled=1''',
                    [(account, session, str(names[session])[:255]) for session in sessions])
            db.commit()
            for session in sessions:
                count = 0
                batch = []
                for msg in archive.messages(session):
                    row = row_for_message(account, session, msg)
                    if row is None:
                        continue
                    batch.append(row)
                    if len(batch) == 200:
                        cursor.executemany(INSERT_SQL, batch)
                        db.commit()
                        count += len(batch)
                        batch.clear()
                if batch:
                    cursor.executemany(INSERT_SQL, batch)
                    db.commit()
                    count += len(batch)
                counts[session] = count
    return counts


def disable_all():
    """Logging out of Moect revokes all remote chat access without deleting records."""
    with closing(connect()) as db, db.cursor() as cursor:
        cursor.execute('UPDATE moect_ai_session SET enabled=0 WHERE enabled=1')
        db.commit()


def heartbeat(account):
    """Expire public access automatically if the local bridge stops running."""
    with closing(connect()) as db, db.cursor() as cursor:
        cursor.execute('''UPDATE moect_ai_session SET updated_at=CURRENT_TIMESTAMP
            WHERE account_key=%s AND enabled=1''', (account,))
        db.commit()


INSERT_SQL = '''INSERT INTO moect_ai_message
    (source_key, account_key, session_id, sender, kind, sent_at, body)
    VALUES (%s,%s,%s,%s,%s,%s,%s)
    ON DUPLICATE KEY UPDATE sender=VALUES(sender), kind=VALUES(kind),
        sent_at=VALUES(sent_at), body=VALUES(body)'''


def search(query, session, limit, before):
    if not query or len(query) > 200 or not session or len(session) > 255:
        raise ValueError('必须指定会话 ID 和 1～200 字的关键词')
    if session not in selected_sessions():
        raise ValueError('此会话未在 Moect AI 分组中启用')
    limit = min(max(int(limit), 1), 30)
    before = int(before) if before else 4102444800
    if before < 0:
        raise ValueError('时间参数无效')
    # Escape LIKE wildcards so the query means literal text.
    pattern = '%' + query.replace('!', '!!').replace('%', '!%').replace('_', '!_') + '%'
    account = account_key(selected_archive())
    with closing(connect()) as db, db.cursor() as cursor:
        cursor.execute('''SELECT session_id, sender, kind, sent_at, body
            FROM moect_ai_message WHERE account_key=%s AND session_id=%s AND sent_at<%s
            AND body LIKE %s ESCAPE '!'
            ORDER BY sent_at DESC LIMIT %s''', (account, session, before, pattern, limit))
        rows = cursor.fetchall()
    for row in rows:
        row['time'] = datetime.fromtimestamp(row.pop('sent_at')).isoformat(timespec='seconds')
        row['body'] = row['body'][:4000]
    return rows


def handler(token):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            supplied = self.headers.get('Authorization', '').removeprefix('Bearer ')
            if not hmac.compare_digest(supplied, token):
                return self.reply(401, {'error': 'unauthorized'})
            parsed = urlsplit(self.path)
            if parsed.path == '/v1/health':
                return self.reply(200, {'status': 'ok', 'selected_sessions': len(selected_sessions())})
            if parsed.path == '/v1/sessions':
                allowed = set(selected_sessions())
                return self.reply(200, {'sessions': [row for row in available_sessions()
                                                    if row['id'] in allowed] if allowed else []})
            if parsed.path != '/v1/messages/search':
                return self.reply(404, {'error': 'not found'})
            args = parse_qs(parsed.query)
            try:
                rows = search(args.get('q', [''])[0], args.get('session', [''])[0],
                              args.get('limit', ['10'])[0], args.get('before', [''])[0])
            except ValueError as exc:
                return self.reply(400, {'error': str(exc)})
            except Exception:
                return self.reply(503, {'error': 'database unavailable'})
            return self.reply(200, {'messages': rows})

        def reply(self, status, payload):
            body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, _format, *_args):
            pass  # URLs can contain private query text.
    return Handler


def main():
    parser = argparse.ArgumentParser(description='Moect 本机 AI 检索桥接')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('sessions')
    sub.add_parser('sync')
    serve_cmd = sub.add_parser('serve')
    serve_cmd.add_argument('--interval', type=int, default=60)
    serve_cmd.add_argument('--port', type=int, default=18764)
    args = parser.parse_args()
    if args.command == 'sessions':
        print(json.dumps(available_sessions(), ensure_ascii=False, indent=2))
    elif args.command == 'sync':
        print(json.dumps(sync(selected_sessions()), ensure_ascii=False))
    else:
        token = os.environ.get('MOECT_AI_API_TOKEN', '')
        if len(token) < 32:
            raise ValueError('MOECT_AI_API_TOKEN 至少 32 个字符')
        if not 15 <= args.interval <= 3600:
            raise ValueError('同步间隔须为 15～3600 秒')
        with closing(connect()) as db, db.cursor() as cursor:
            cursor.execute('SELECT 1 FROM moect_ai_session LIMIT 1')
        try:
            archive = selected_archive()
        except ValueError:
            archive = None
            disable_all()
        if archive is not None:
            sync(selected_sessions())
        last_root = archive['root'] if archive else None
        last_account = archive['account_dir'] if archive else None
        last_imported_at = archive.get('imported_at') if archive else None
        last_sessions = tuple(selected_sessions())
        def poll():
            nonlocal last_root, last_account, last_imported_at, last_sessions
            while True:
                time.sleep(args.interval)
                try:
                    try:
                        archive = selected_archive()
                    except ValueError:
                        if last_root is not None:
                            disable_all()
                            last_root = last_account = None
                            last_imported_at = None
                            last_sessions = ()
                        continue
                    root, account_dir = archive['root'], archive['account_dir']
                    imported_at = archive.get('imported_at')
                    sessions = tuple(selected_sessions())
                    if root != last_root or account_dir != last_account or imported_at != last_imported_at or sessions != last_sessions:
                        sync(sessions)
                        last_root = root
                        last_account = account_dir
                        last_imported_at = imported_at
                        last_sessions = sessions
                    elif sessions:
                        heartbeat(account_key(archive))
                except Exception:
                    pass  # Keep serving the last successful snapshot.
        threading.Thread(target=poll, daemon=True).start()
        server = ThreadingHTTPServer(('127.0.0.1', args.port), handler(token))
        server.serve_forever()


if __name__ == '__main__':
    main()
