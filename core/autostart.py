"""Per-user Windows startup entry for Moect's hidden background mode."""
import sys
from pathlib import Path


RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
VALUE_NAME = 'Moect'


def _registry():
    import winreg
    return winreg


def background_command(entry, *, executable=None, data_dir=None):
    """Command line stored in the current user's Run key."""
    executable = Path(executable or sys.executable)
    if getattr(sys, 'frozen', False):
        command = f'"{executable}" --hidden'
    else:
        runner = executable.with_name('pythonw.exe')
        if executable.name.lower() == 'python.exe' and runner.is_file():
            executable = runner
        command = f'"{executable}" "{Path(entry).resolve()}" --hidden'
    if data_dir:
        command += f' --data-dir "{Path(data_dir).resolve()}"'
    return command


def set_enabled(enabled, command='', *, name=VALUE_NAME):
    """Create or remove this app's value without touching other startup entries."""
    winreg = _registry()
    if enabled:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, command)
        return
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, name)
    except FileNotFoundError:
        pass


def registered_command(name=VALUE_NAME):
    winreg = _registry()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, name)
            return value if isinstance(value, str) else None
    except FileNotFoundError:
        return None
