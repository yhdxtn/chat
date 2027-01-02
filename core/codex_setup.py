"""One-click Codex MCP registration for the installed desktop app."""
import importlib.util
import os
import re
import shutil
import sys
import tempfile
import tomllib
from pathlib import Path


SECTION_RE = re.compile(
    r'^\s*\[\s*mcp_servers\s*\.\s*(?:moect-ai|"moect-ai"|\'moect-ai\')\s*\]\s*(?:#.*)?$')
HEADER_RE = re.compile(r'^\s*\[')


def codex_config_path():
    base = os.environ.get('CODEX_HOME')
    directory = Path(base).expanduser() if base else Path.home()/'.codex'
    return directory/'config.toml'


def mcp_command():
    """Command Codex should launch: bundled exe when frozen, source script otherwise."""
    if getattr(sys, 'frozen', False):
        executable = Path(sys.executable).resolve().with_name('MoectMCP.exe')
        if not executable.is_file():
            raise ValueError('安装目录缺少 MoectMCP.exe，请使用完整发布包或重新安装。')
        return str(executable), []
    root = Path(__file__).resolve().parents[1]
    script = root/'local_ai'/'mcp_server.py'
    if not script.is_file():
        raise ValueError('源码目录缺少 local_ai/mcp_server.py。')
    if importlib.util.find_spec('mcp') is None:
        raise ValueError('当前 Python 环境缺少 mcp，请先执行 pip install -r requirements-ai.txt。')
    return str(Path(sys.executable).resolve()), [str(script.resolve())]


def _literal(value):
    if "'" not in value and '\n' not in value:
        return f"'{value}'"
    return '"' + value.replace('\\', '\\\\').replace('"', '\\"') + '"'


def _block(command, args):
    return '\n'.join((
        '[mcp_servers.moect-ai]',
        f'command = {_literal(str(command))}',
        'args = [' + ', '.join(_literal(str(arg)) for arg in args) + ']',
        'startup_timeout_sec = 25',
        'tool_timeout_sec = 90',
    ))


def _replace_section(text, block):
    lines = text.splitlines()
    block_lines = block.splitlines()
    start = next((index for index, line in enumerate(lines) if SECTION_RE.match(line)), None)
    if start is None:
        base = '\n'.join(lines).rstrip()
        return (base + '\n\n' if base else '') + block + '\n'
    end = start + 1
    while end < len(lines) and not HEADER_RE.match(lines[end]):
        end += 1
    body = lines[:start] + block_lines + ([''] if end < len(lines) else []) + lines[end:]
    return '\n'.join(body).rstrip() + '\n'


def configure_codex(command=None, args=None):
    """Create or update the moect-ai MCP entry without touching other settings."""
    config = codex_config_path()
    if command is None:
        command, args = mcp_command()
    original = ''
    if config.exists():
        try:
            original = config.read_text(encoding='utf-8-sig')
        except OSError as exc:
            raise ValueError(f'无法读取 Codex 配置，请检查文件权限：{config}') from exc
        try:
            tomllib.loads(original)
        except tomllib.TOMLDecodeError as exc:
            raise ValueError(f'Codex 配置文件格式异常，请先修复后再试：{config}') from None
    updated = _replace_section(original, _block(command, args))
    try:
        tomllib.loads(updated)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError('生成的 Codex 配置格式异常，未写入。') from None
    changed = updated != original
    backup = None
    if changed:
        try:
            config.parent.mkdir(parents=True, exist_ok=True)
            if config.exists():
                backup_path = config.with_name(config.name + '.moect-backup')
                shutil.copy2(config, backup_path)
                backup = str(backup_path)
            descriptor, temporary = tempfile.mkstemp(
                prefix='config-', suffix='.tmp', dir=str(config.parent))
            try:
                with os.fdopen(descriptor, 'w', encoding='utf-8', newline='\n') as stream:
                    stream.write(updated)
                os.replace(temporary, config)
            except BaseException:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass
                raise
        except OSError as exc:
            raise ValueError(f'无法写入 Codex 配置，请检查文件权限：{config}') from exc
    return {'config': str(config), 'command': str(command),
            'args': [str(arg) for arg in args], 'changed': changed, 'backup': backup}
