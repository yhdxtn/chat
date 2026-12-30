"""One synthetic row verifies public HTTPS search and revocation, then cleans up."""
import hashlib
import json
import os
import uuid
from contextlib import closing
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from local_ai import bridge


def main():
    account = hashlib.sha256(uuid.uuid4().bytes).hexdigest()
    session = '__moect_ai_public_smoke__'
    key = hashlib.sha256(uuid.uuid4().bytes).hexdigest()
    body = '合成验证：项目周会已同步'
    token = (Path(os.environ['LOCALAPPDATA']) / 'Moect' / 'public-api-token').read_text(encoding='utf-8').strip()
    params = urlencode({'account': account, 'session': session, 'q': '项目周会', 'limit': 5})
    url = os.environ['MOECT_AI_PUBLIC_URL'].rstrip('/') + '/v1/messages/search?' + params
    request = Request(url, headers={'Authorization': 'Bearer ' + token})
    try:
        with closing(bridge.connect()) as db, db.cursor() as cursor:
            cursor.execute('''INSERT INTO moect_ai_session
                (account_key,session_id,display_name,enabled) VALUES (%s,%s,%s,1)''',
                (account, session, '合成测试会话'))
            cursor.execute(bridge.INSERT_SQL,
                           (key, account, session, '合成同事', '文本', 1730000000, body))
            db.commit()
        with urlopen(request, timeout=10) as response:
            rows = json.load(response)['messages']
        assert len(rows) == 1 and rows[0]['body'] == body, rows
        with closing(bridge.connect()) as db, db.cursor() as cursor:
            cursor.execute('''UPDATE moect_ai_session SET updated_at=NOW()-INTERVAL 10 MINUTE
                WHERE account_key=%s AND session_id=%s''', (account, session))
            db.commit()
        with urlopen(request, timeout=10) as response:
            expired = json.load(response)['messages']
        assert expired == [], expired
        with closing(bridge.connect()) as db, db.cursor() as cursor:
            cursor.execute('UPDATE moect_ai_session SET enabled=0 WHERE account_key=%s AND session_id=%s',
                           (account, session))
            db.commit()
        with urlopen(request, timeout=10) as response:
            revoked = json.load(response)['messages']
        assert revoked == [], revoked
        print('公网 HTTPS 中文检索、授权过期与撤销通过')
    finally:
        with closing(bridge.connect()) as db, db.cursor() as cursor:
            cursor.execute('DELETE FROM moect_ai_message WHERE source_key=%s', (key,))
            cursor.execute('DELETE FROM moect_ai_session WHERE account_key=%s AND session_id=%s',
                           (account, session))
            db.commit()


if __name__ == '__main__':
    main()
