"""Read-only public HTTPS backend; Nginx terminates TLS and this binds loopback."""
from __future__ import annotations

import hmac
import json
import os
import sys
from contextlib import closing
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'vendor'))
import pymysql


def connection():
    password = Path(os.environ['MOECT_AI_DB_PASSWORD_FILE']).read_text(encoding='utf-8').strip()
    return pymysql.connect(host='127.0.0.1', port=3306, database='moect_ai',
                           user='moect_ai_reader', password=password, charset='utf8mb4',
                           ssl_verify_cert=True, ssl_verify_identity=False,
                           cursorclass=pymysql.cursors.DictCursor, connect_timeout=5,
                           read_timeout=10, autocommit=True)


def sessions():
    with closing(connection()) as db, db.cursor() as cursor:
        cursor.execute('''SELECT account_key,session_id,display_name FROM moect_ai_session
            WHERE enabled=1 AND updated_at>=NOW()-INTERVAL 5 MINUTE
            ORDER BY display_name LIMIT 1000''')
        return cursor.fetchall()


def status():
    with closing(connection()) as db, db.cursor() as cursor:
        cursor.execute('''SELECT COUNT(DISTINCT s.account_key,s.session_id) AS enabled_sessions,
            COUNT(m.source_key) AS messages
            FROM moect_ai_session AS s LEFT JOIN moect_ai_message AS m
              ON m.account_key=s.account_key AND m.session_id=s.session_id
            WHERE s.enabled=1 AND s.updated_at>=NOW()-INTERVAL 5 MINUTE''')
        return cursor.fetchone()


def search(account, session, query, limit, before):
    if len(account) != 64 or not all(c in '0123456789abcdef' for c in account):
        raise ValueError('账号参数无效')
    if not session or len(session) > 255 or not query or len(query) > 200:
        raise ValueError('必须指定有效的会话 ID 和 1～200 字关键词')
    limit = min(max(int(limit), 1), 30)
    before = int(before) if before else 4102444800
    if before < 0:
        raise ValueError('时间参数无效')
    pattern = '%' + query.replace('!', '!!').replace('%', '!%').replace('_', '!_') + '%'
    with closing(connection()) as db, db.cursor() as cursor:
        cursor.execute('''SELECT m.session_id,m.sender,m.kind,m.sent_at,m.body
            FROM moect_ai_message AS m INNER JOIN moect_ai_session AS s
              ON s.account_key=m.account_key AND s.session_id=m.session_id
            WHERE s.enabled=1 AND s.updated_at>=NOW()-INTERVAL 5 MINUTE
              AND m.account_key=%s AND m.session_id=%s
              AND m.sent_at<%s AND m.body LIKE %s ESCAPE '!'
            ORDER BY m.sent_at DESC LIMIT %s''', (account, session, before, pattern, limit))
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
            args = parse_qs(parsed.query)
            try:
                if parsed.path == '/v1/health':
                    return self.reply(200, {'status': 'ok'})
                if parsed.path == '/v1/sessions':
                    return self.reply(200, {'sessions': sessions()})
                if parsed.path == '/v1/status':
                    return self.reply(200, status())
                if parsed.path == '/v1/messages/search':
                    rows = search(args.get('account', [''])[0], args.get('session', [''])[0],
                                  args.get('q', [''])[0], args.get('limit', ['10'])[0],
                                  args.get('before', [''])[0])
                    return self.reply(200, {'messages': rows})
                return self.reply(404, {'error': 'not found'})
            except ValueError as exc:
                return self.reply(400, {'error': str(exc)})
            except Exception:
                return self.reply(503, {'error': 'database unavailable'})

        def reply(self, status, payload):
            body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, _format, *_args):
            pass
    return Handler


def main():
    token = Path(os.environ['MOECT_AI_API_TOKEN_FILE']).read_text(encoding='utf-8').strip()
    if len(token) < 32:
        raise ValueError('API 令牌长度不足')
    ThreadingHTTPServer(('127.0.0.1', 18765), handler(token)).serve_forever()


if __name__ == '__main__':
    main()
