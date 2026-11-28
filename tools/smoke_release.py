"""Verify a standalone archive with no external Python or player on PATH."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def invoke(command, env, expected=0):
    result = subprocess.run([str(part) for part in command], env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                            encoding='utf-8', timeout=60)
    if result.returncode != expected:
        raise RuntimeError(result.stdout + result.stderr)
    if re.search(r'[\u3400-\u9fff]', result.stdout + result.stderr):
        raise RuntimeError('Unexpected Chinese text in release output: ' + result.stdout + result.stderr)
    return result.stdout


def main():
    archives = list((ROOT / 'dist').glob('saodem-*.zip' if sys.platform == 'win32' else 'saodem-*.tar.gz'))
    if len(archives) != 1:
        raise RuntimeError('Expected one archive for the current platform.')
    with tempfile.TemporaryDirectory(prefix='saodem-standalone-') as folder:
        temporary = Path(folder)
        source = temporary / 'download'
        shutil.unpack_archive(str(archives[0]), str(source))
        bundle = source / 'saodem'
        executable = bundle / ('saodem.exe' if sys.platform == 'win32' else 'saodem')
        tools = temporary / 'empty-path'
        tools.mkdir()
        env = dict(os.environ, PATH=str(tools), SAODEM_HOME=str(temporary / 'installed'))
        env.pop('SAODEM_CHAR', None)
        profile = temporary / ('profile.ps1' if sys.platform == 'win32' else 'profile.bashrc')
        profile.write_text('# user settings preserved' + chr(10))
        env['SAODEM_RC_FILES'] = str(profile)
        metadata = json.loads(invoke([executable, '--diagnostics'], env))
        assert metadata['name'] == 'Saodem' and metadata['version']
        invoke([executable, '--help'], env)
        invoke([executable, 'claude', '--help'], env, expected=127)
        invoke([executable, '--install', '--dry-run'], env)
        assert not Path(env['SAODEM_HOME']).exists()
        assert metadata['standalone'] and metadata['application'] == 'claude'
        assert metadata['native_player'] if sys.platform == 'darwin' else metadata['wpf_player']
        characters = Path(metadata['assets']) / 'characters'
        assert {path.name for path in characters.iterdir()} == {'claude', 'codex'}
        for app in ('claude', 'codex'):
            assert (characters / app / 'media/intro.mp4').is_file()
            assert (characters / app / 'media/loop.mp4').is_file()
            assert not (characters / app / 'frames.json').exists()
        assert (bundle / 'licenses/PYTHON.txt').is_file()
        assert (bundle / 'licenses/PYINSTALLER.txt').is_file()
        assert (bundle / 'docs/CODE_GUIDE.md').is_file()
        assert (bundle / 'README.en.md').is_file()
        assert not re.search(r'[\u3400-\u9fff]', (bundle / 'START-HERE.txt').read_text())
        if sys.platform == 'win32':
            program = tools / 'stub.cs'
            program.write_text('using System; public class Stub { public static void Main() { Console.WriteLine("CLAUDE-STUB"); } }')
            powershell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
            script = "Add-Type -Path '" + str(program).replace("'", "''") + "' -OutputAssembly '" + str(tools / 'claude.exe').replace("'", "''") + "' -OutputType ConsoleApplication"
            invoke([powershell, '-NoProfile', '-Command', script], os.environ)
        else:
            stub = tools / 'claude'
            stub.write_text('#!/bin/sh' + chr(10) + 'printf CLAUDE-STUB' + chr(10))
            stub.chmod(0o755)
        assert 'CLAUDE-STUB' in invoke([executable, 'claude', '--help'], env)
        if sys.platform == 'win32':
            launcher = bundle / 'install.cmd'
            assert b'\r\r\n' not in launcher.read_bytes()
            cmd = Path(os.environ['SystemRoot']) / 'System32/cmd.exe'
            invoke([cmd, '/d', '/c', launcher, '--apps', 'claude'], env)
        else:
            invoke([executable, '--install', '--apps', 'claude'], env)
        installed = Path(env['SAODEM_HOME']) / executable.name
        assert installed.is_file()
        assert json.loads(invoke([installed, '--diagnostics'], env))['standalone']
        hook = (Path(env['SAODEM_HOME']) / 'shell-hook.sh').read_text()
        assert str(installed) in hook and 'run.py' not in hook
        assert profile.read_text().count('# >>> saodem >>>') == 1
        invoke([installed, '--status'], env)
        assert 'user settings preserved' in profile.read_text()
        assert 'CLAUDE-STUB' in invoke([installed, 'claude', '--help'], env)
        (Path(env['SAODEM_HOME']) / 'config.json').write_text(json.dumps({'character': 'retired'}))
        retired = Path(env['SAODEM_HOME']) / '_internal/saodem/assets/characters/retired'
        retired.mkdir()
        invoke([executable, '--install', '--apps', 'claude'], env)
        assert not retired.exists()
        assert json.loads(invoke([installed, '--diagnostics'], env))['application'] == 'claude'
        invoke([installed, '--uninstall'], env)
        deadline = time.monotonic() + 8
        while Path(env['SAODEM_HOME']).exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        assert not Path(env['SAODEM_HOME']).exists()
        assert 'user settings preserved' in profile.read_text()
        assert '# >>> saodem >>>' not in profile.read_text()
        invoke([executable, '--uninstall'], env)
    print('PASS: embedded runtime, bundled player/video, CLI forwarding, installation and uninstall with an empty tool PATH')


if __name__ == '__main__':
    main()
