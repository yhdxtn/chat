"""Privacy boundaries for the optional AI bridge; no real chat data or DB."""
import hashlib
import json
import os
import tempfile
import threading
import unittest
from contextlib import nullcontext
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from local_ai import bridge


class SelectionTests(unittest.TestCase):
    def test_only_enabled_groups_for_current_account(self):
        with tempfile.TemporaryDirectory() as tmp:
            account = str(Path(tmp) / 'account')
            normalized = os.path.normcase(os.path.abspath(account))
            key = hashlib.sha256(('account\0' + normalized).encode()).hexdigest()
            config = Path(tmp) / 'config.json'
            config.write_text(json.dumps({'ai_groups': {key: [
                {'name': '工作', 'enabled': True, 'sessions': ['selected']},
                {'name': '个人', 'enabled': False, 'sessions': ['private']}],
                'another-account': [{'name': '其他', 'enabled': True, 'sessions': ['other']}]}}), encoding='utf-8')
            with patch.object(bridge, 'moect_config', return_value=config), patch.object(
                    bridge, 'selected_archive', return_value={'account_dir': account}):
                self.assertEqual(bridge.selected_sessions(), ['selected'])

    def test_message_key_is_stable_and_empty_text_is_excluded(self):
        message = {'shard': 0, 'local_id': 5, 'server_id': '42', 'create_time': 123,
                   'sender': '同事', 'text': '项目进度', 'type_name': '文本'}
        self.assertEqual(bridge.row_for_message('account', 'session', message),
                         bridge.row_for_message('account', 'session', message))
        message['text'] = ''
        self.assertIsNone(bridge.row_for_message('account', 'session', message))

    def test_service_rejects_unlisted_contact_and_persists_selected_group(self):
        from core.data import Archive
        from core.service import Service
        with tempfile.TemporaryDirectory() as tmp:
            service = Service(Path('ui-qce'), root=tmp)
            library = {'root': tmp, 'account_dir': str(Path(tmp) / 'account'), 'name': '测试账号'}
            service.library = library
            service.config['library'] = library
            archive = object.__new__(Archive)
            with patch.object(service, 'read_archive', return_value=nullcontext(archive)), patch.object(
                    Archive, 'sessions', return_value=[{'username': 'selected'}]):
                saved = service.settings({'ai_groups': [
                    {'name': '工作', 'enabled': True, 'sessions': ['selected']}]})
                self.assertEqual(saved['ai_groups'][0]['sessions'], ['selected'])
                with self.assertRaisesRegex(ValueError, '不存在'):
                    service.settings({'ai_groups': [
                        {'name': '工作', 'enabled': True, 'sessions': ['unlisted']}]})
            service.shutdown()


class ApiTests(unittest.TestCase):
    def test_bearer_token_is_required(self):
        token = 'x' * 32
        server = ThreadingHTTPServer(('127.0.0.1', 0), bridge.handler(token))
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        url = f'http://127.0.0.1:{server.server_port}/v1/messages/search?session=s&q=work'
        try:
            with self.assertRaises(HTTPError) as error:
                urlopen(url, timeout=2)
            self.assertEqual(error.exception.code, 401)
            with patch.object(bridge, 'search', return_value=[]):
                request = Request(url, headers={'Authorization': 'Bearer ' + token})
                self.assertEqual(json.load(urlopen(request, timeout=2)), {'messages': []})
        finally:
            server.shutdown()
            server.server_close()


if __name__ == '__main__':
    unittest.main()
