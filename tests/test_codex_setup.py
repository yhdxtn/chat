"""One-click Codex MCP configuration stays valid and preserves other settings."""
import os
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from core import codex_setup


class CodexSetupTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        patcher = patch.dict(os.environ, {'CODEX_HOME': str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_replaces_only_moect_entry_and_keeps_other_sections(self):
        path = self.home/'config.toml'
        path.write_text(
            "[mcp_servers]\n"
            "[mcp_servers.chat-archive]\n"
            "command = 'archive.exe'\n"
            "args = []\n\n"
            "[mcp_servers.moect-ai]\n"
            "command = 'old.exe'\n"
            "args = ['old.py']\n\n"
            "[other]\n"
            "key = 1\n",
            encoding='utf-8')
        result = codex_setup.configure_codex(command=r'C:\Apps\Moect\MoectMCP.exe', args=[])
        self.assertTrue(result['changed'])
        self.assertTrue(Path(result['backup']).is_file())
        data = tomllib.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(data['mcp_servers']['moect-ai']['command'], r'C:\Apps\Moect\MoectMCP.exe')
        self.assertEqual(data['mcp_servers']['moect-ai']['args'], [])
        self.assertEqual(data['mcp_servers']['chat-archive']['command'], 'archive.exe')
        self.assertEqual(data['other']['key'], 1)
        again = codex_setup.configure_codex(command=r'C:\Apps\Moect\MoectMCP.exe', args=[])
        self.assertFalse(again['changed'])

    def test_creates_config_when_missing(self):
        result = codex_setup.configure_codex(command=r'C:\Apps\Moect\MoectMCP.exe', args=[])
        path = Path(result['config'])
        self.assertTrue(path.is_file())
        data = tomllib.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(data['mcp_servers']['moect-ai']['startup_timeout_sec'], 25)
        self.assertIsNone(result['backup'])

    def test_invalid_existing_toml_is_not_overwritten(self):
        path = self.home/'config.toml'
        original = 'this is not valid toml = ='
        path.write_text(original, encoding='utf-8')
        with self.assertRaisesRegex(ValueError, '格式异常'):
            codex_setup.configure_codex(command=r'C:\Apps\Moect\MoectMCP.exe', args=[])
        self.assertEqual(path.read_text(encoding='utf-8'), original)

    def test_frozen_command_points_to_bundled_mcp_exe(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name)
        (folder/'Moect.exe').write_bytes(b'')
        (folder/'MoectMCP.exe').write_bytes(b'')
        with patch.object(codex_setup.sys, 'frozen', True, create=True), \
             patch.object(codex_setup.sys, 'executable', str(folder/'Moect.exe')):
            command, args = codex_setup.mcp_command()
        self.assertEqual(Path(command), (folder/'MoectMCP.exe').resolve())
        self.assertEqual(args, [])


class OneClickSetupTests(unittest.TestCase):
    def test_one_click_enables_background_mode_and_writes_codex_mcp(self):
        from edge_app import Api
        from core.service import Service

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        patcher = patch.dict(os.environ, {'CODEX_HOME': str(root/'codex')})
        patcher.start()
        self.addCleanup(patcher.stop)
        service = Service(Path(__file__).resolve().parents[1]/'ui', root/'app')
        self.addCleanup(service.shutdown)
        service.settings({'auto_start_enabled': False, 'auto_refresh_enabled': False})
        api = Api(service)
        api._paint_frame = lambda: None
        api._sync_tray = lambda: None
        with patch.object(api, '_sync_autostart') as autostart, \
             patch('core.codex_setup.mcp_command', return_value=(r'C:\Apps\Moect\MoectMCP.exe', [])):
            response = api.invoke('one_click_setup', {})
        self.assertNotIn('error', response)
        autostart.assert_called_once_with(True)
        self.assertTrue(service.config['auto_start_enabled'])
        self.assertTrue(service.config['auto_refresh_enabled'])
        self.assertTrue(api._background_close)
        data = tomllib.loads((root/'codex'/'config.toml').read_text(encoding='utf-8'))
        self.assertEqual(data['mcp_servers']['moect-ai']['command'], r'C:\Apps\Moect\MoectMCP.exe')


if __name__ == '__main__':
    unittest.main()
