#!/usr/bin/env python3
"""Install, upgrade, or uninstall Saodem and its shell hooks."""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import time
import tempfile
from pathlib import Path
from saodem import __version__ as VERSION


FROZEN = bool(getattr(sys, 'frozen', False))
ROOT = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent
HOME = Path(os.environ.get('SAODEM_HOME', Path.home() / '.saodem')).expanduser()
MARKER_BEGIN = '# >>> saodem >>>'
MARKER_END = '# <<< saodem <<<'
META_NAME = 'install-meta.json'
HOOK_SH = 'shell-hook.sh'
HOOK_FISH = 'shell-hook.fish'
HOOK_PS1 = 'shell-hook.ps1'
LEGACY_NAME = 'pixel-cli-theme'
LEGACY_HOME = Path.home() / ('.' + LEGACY_NAME)
LEGACY_BEGIN = '# >>> ' + LEGACY_NAME + ' >>>'
LEGACY_END = '# <<< ' + LEGACY_NAME + ' <<<'

RC_OVERRIDE = os.environ.get('SAODEM_RC_FILES', '').strip()


def which(name):
    return shutil.which(name)


def find_python():
    """Return argv prefix to run Python 3, or None."""
    if sys.version_info >= (3, 8):
        return [sys.executable]
    for candidate in ('python3', 'python', 'py'):
        path = which(candidate)
        if not path:
            continue
        if candidate == 'py':
            return [path, '-3']
        return [path]
    return None


def python_install_hint():
    if sys.platform == 'darwin':
        return 'macOS: brew install python, or install from https://www.python.org/downloads/'
    if sys.platform.startswith('linux'):
        return 'Linux: sudo apt install python3, or sudo dnf install python3'
    if os.name == 'nt':
        return 'Windows: winget install Python.Python.3.12, or install from https://www.python.org/downloads/'
    return 'Install Python 3.8 or later: https://www.python.org/downloads/'


def detect_apps(requested=None):
    """Return list of app keys to wrap. requested=None → auto by PATH."""
    known = ('claude', 'codex')
    if requested:
        return [a for a in requested if a in known]
    found = [a for a in known if which(a)]
    return found or list(known)


def _shell_quote(s):
    return "'" + s.replace("'", "'\"'\"'") + "'"


def launcher_command(python_cmd):
    """Return the installed launcher command for source or standalone builds."""
    if FROZEN:
        return [str(HOME / Path(sys.executable).name)]
    return list(python_cmd) + [str(HOME / 'run.py')]


def write_hooks(apps, python_cmd):
    """Write shell functions that invoke the installed launcher."""
    command = launcher_command(python_cmd)
    quoted = ' '.join(_shell_quote(part) for part in command)
    sh_lines = [
        '# saodem shell hook — managed by install.py',
        'if [ -n "' + chr(36) + '{SAODEM_LOADED:-}" ]; then',
        '  return 0 2>/dev/null || true',
        'fi',
        'SAODEM_LOADED=1', '',
        'saodem() {', '  %s "$@"' % quoted, '}',
    ]
    for app in apps:
        sh_lines.append('%s() { saodem %s "$@"; }' % (app, app))
    (HOME / HOOK_SH).write_text(chr(10).join(sh_lines) + chr(10), encoding='utf-8')
    fish_lines = [
        '# saodem fish hook — managed by install.py',
        'if set -q SAODEM_LOADED', '  return', 'end',
        'set -g SAODEM_LOADED 1', '',
        'function saodem', '  %s $argv' % quoted, 'end',
    ]
    for app in apps:
        fish_lines.append('function %s; saodem %s $argv; end' % (app, app))
    (HOME / HOOK_FISH).write_text(chr(10).join(fish_lines) + chr(10), encoding='utf-8')
    ps_command = ' '.join("'" + part.replace("'", "''") + "'" for part in command)
    ps_lines = [
        '# saodem PowerShell hook — managed by install.py',
        'if ($global:SaodemLoaded) { return }',
        '$global:SaodemLoaded = $true', '',
        'function global:saodem {', '  & %s @args' % ps_command, '}',
    ]
    for app in apps:
        ps_lines.append('function global:%s { saodem %s @args }' % (app, app))
    (HOME / HOOK_PS1).write_text(chr(10).join(ps_lines) + chr(10), encoding='utf-8')


def posix_rc_block():
    """Thin marker block: only source the hook."""
    hook = _shell_quote(str(HOME / HOOK_SH))
    return '\n'.join([
        MARKER_BEGIN,
        '[ -f %s ] && . %s' % (hook, hook),
        MARKER_END,
        '',
    ])


def fish_conf_block():
    """Fish conf.d file loads the fish hook (full functions live in HOOK_FISH)."""
    hook = _shell_quote(str(HOME / HOOK_FISH))
    return '\n'.join([
        MARKER_BEGIN,
        'test -f %s; and source %s' % (hook, hook),
        MARKER_END,
        '',
    ])


def powershell_rc_block():
    hook = str(HOME / HOOK_PS1).replace("'", "''")
    return '\n'.join([
        MARKER_BEGIN,
        "if (Test-Path '%s') { . '%s' }" % (hook, hook),
        MARKER_END,
        '',
    ])


def rc_block_for(path):
    name = path.name.lower()
    if name.endswith('.fish'):
        return fish_conf_block()
    if name.endswith('.ps1'):
        return powershell_rc_block()
    return posix_rc_block()


def candidate_rc_files():
    if RC_OVERRIDE:
        return [Path(p).expanduser() for p in RC_OVERRIDE.split(os.pathsep) if p]

    home = Path.home()
    files = []
    files.append(home / '.zshrc')
    files.append(home / '.bashrc')
    bash_profile = home / '.bash_profile'
    if bash_profile.is_file() or sys.platform == 'darwin':
        files.append(bash_profile)
    files.append(home / '.config' / 'fish' / 'conf.d' / 'saodem.fish')
    if os.name == 'nt':
        docs = home / 'Documents'
        files.append(docs / 'PowerShell' / 'Microsoft.PowerShell_profile.ps1')
        files.append(docs / 'WindowsPowerShell' / 'Microsoft.PowerShell_profile.ps1')
    return files


def _source_mentions(text, target):
    """True if shell text likely sources `target`."""
    target = Path(target)
    needles = {
        target.name,
        str(target),
        str(target.expanduser()),
        '~/' + target.name if target.name.startswith('.') else None,
        '$HOME/' + target.name,
        '${HOME}/' + target.name,
    }
    needles.discard(None)
    patterns = []
    for n in needles:
        escaped = re.escape(n)
        patterns.append(r'(?:^|\s)(?:\.|source)\s+[\'"]?%s[\'"]?' % escaped)
    blob = text
    for pat in patterns:
        if re.search(pat, blob, re.MULTILINE):
            return True
    return False


def select_rc_targets(candidates):
    """Drop an rc if it sources another candidate we will also patch."""
    usable = []
    for path in candidates:
        if path.exists() or should_create(path):
            usable.append(path)

    skip = set()
    for path in usable:
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding='utf-8', errors='ignore')
        except OSError:
            continue
        for other in usable:
            if other == path:
                continue
            if _source_mentions(text, other):
                skip.add(path)
                break
    return [p for p in usable if p not in skip]


def strip_marked_block(text, begin=MARKER_BEGIN, end=MARKER_END):
    """Remove all marker-bounded blocks. Returns (new_text, removed_count)."""
    lines = text.splitlines(keepends=True)
    out = []
    removing = False
    removed = 0
    for line in lines:
        if not removing and line.startswith(begin):
            removing = True
            removed += 1
            continue
        if removing:
            if line.startswith(end):
                removing = False
            continue
        out.append(line)
    return ''.join(out), removed


def upsert_marked_block(path, block, create=False):
    """Insert or replace marker block in path."""
    path = Path(path)
    if path.exists():
        original = path.read_text(encoding='utf-8')
    else:
        if not create:
            return 'skipped'
        path.parent.mkdir(parents=True, exist_ok=True)
        original = ''

    inner = [
        ln for ln in block.splitlines()
        if ln.strip() and not ln.startswith(MARKER_BEGIN) and not ln.startswith(MARKER_END)
    ]
    if not inner:
        return 'skipped'

    stripped, _ = strip_marked_block(original)
    stripped, _ = strip_marked_block(stripped, LEGACY_BEGIN, LEGACY_END)
    body = stripped.rstrip() + ('\n\n' if stripped.strip() else '')
    new_text = body + block
    if new_text == original:
        return 'unchanged'
    backup = path.with_suffix(path.suffix + '.saodem-bak')
    if path.exists() and not backup.exists():
        shutil.copy2(path, backup)
    path.write_text(new_text, encoding='utf-8')
    return 'created' if not original else 'written'


def remove_marked_block(path, begin=MARKER_BEGIN, end=MARKER_END):
    path = Path(path)
    if not path.is_file():
        return False
    original = path.read_text(encoding='utf-8')
    stripped, count = strip_marked_block(original, begin, end)
    if count == 0:
        return False
    path.write_text(stripped, encoding='utf-8')
    return True


def should_create(path):
    name = path.name
    if name == 'saodem.fish':
        return which('fish') is not None
    if name.endswith('.ps1'):
        return os.name == 'nt'
    shell = os.environ.get('SHELL', '')
    if name == '.zshrc' and shell.endswith('zsh'):
        return True
    if name == '.bashrc' and shell.endswith('bash'):
        return True
    if name == '.bash_profile' and shell.endswith('bash') and sys.platform == 'darwin':
        return True
    return path.exists()


def legacy_installation():
    """Find the previous default installation when no custom destination is selected."""
    if not os.environ.get('SAODEM_HOME') and HOME != LEGACY_HOME and (LEGACY_HOME / META_NAME).is_file():
        return LEGACY_HOME
    return None


def copy_tree():
    """Install atomically and retain an existing installation for rollback."""
    if HOME.resolve() == ROOT.resolve():
        return
    if ROOT.resolve() in HOME.resolve().parents:
        raise ValueError('Installation directory must be outside the source directory.')
    HOME.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.saodem-stage-', dir=str(HOME.parent)))
    previous = None
    try:
        ignore = shutil.ignore_patterns('.git', '__pycache__', '*.pyc', '.DS_Store', 'build',
                                        'dist', '.github', '.venv', '*.spec', '*.egg-info', 'refs', 'tests', 'tools')
        shutil.copytree(ROOT, stage, ignore=ignore, dirs_exist_ok=True)
        existing = HOME if HOME.exists() else legacy_installation()
        if existing is not None:
            config = existing / 'config.json'
            if config.is_file():
                shutil.copy2(config, stage / 'config.json')
        if HOME.exists():
            previous = HOME.with_name(HOME.name + '.previous-' + str(time.time_ns()))
            HOME.rename(previous)
        stage.rename(HOME)
        if previous is not None:
            print('Previous installation backup:', previous)
    except BaseException:
        if previous is not None and previous.exists() and not HOME.exists():
            previous.rename(HOME)
        raise
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def warm_native_player(binary):
    """Load the native helper without opening a playback window."""
    if not binary.is_file():
        return
    try:
        subprocess.run([str(binary), '--bounds'], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        print('Note: Player warm-up did not finish; initialization will continue on first playback.')


def prepare_native_player():
    """Prepare the macOS helper during installation."""
    if sys.platform != 'darwin':
        return
    if FROZEN:
        warm_native_player(HOME / '_internal/saodem/assets/native/PlayOverlay')
        return
    src = HOME / 'saodem' / 'assets' / 'PlayOverlay.swift'
    if not src.is_file():
        return
    swiftc = shutil.which('swiftc')
    if not swiftc:
        print('Note: swiftc was not found. Source playback requires the Swift compiler.')
        return
    out_dir = HOME / 'cache' / 'overlay'
    out_dir.mkdir(parents=True, exist_ok=True)
    binary = out_dir / 'PlayOverlay'
    stamp = out_dir / '.stamp'
    print('Compiling the native player...')
    proc = subprocess.run(
        [swiftc, '-O', '-o', str(binary), str(src),
         '-framework', 'AppKit', '-framework', 'AVFoundation', '-framework', 'QuartzCore'],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        print('Warning: Native player compilation failed; playback will retry.')
        return
    key = '%s|%s' % (src.stat().st_mtime_ns, src.stat().st_size)
    stamp.write_text(key)
    print('Native player compiled:', binary)
    warm_native_player(binary)


def write_meta(apps, rc_files, python_cmd):
    meta = {
        'version': VERSION,
        'installed_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'home': str(HOME),
        'apps': apps,
        'python': python_cmd,
        'launcher': launcher_command(python_cmd),
        'standalone': FROZEN,
        'rc_files': [str(p) for p in rc_files],
        'hooks': [HOOK_SH, HOOK_FISH, HOOK_PS1],
    }
    (HOME / META_NAME).write_text(json.dumps(meta, indent=2) + '\n', encoding='utf-8')


def read_meta(directory=None):
    path = (directory or HOME) / META_NAME
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError):
        return {}


def source_hint(rc_files):
    shell = os.environ.get('SHELL', '')
    preferred = None
    for p in rc_files:
        p = Path(p)
        if shell.endswith('zsh') and p.name == '.zshrc':
            preferred = p
            break
        if shell.endswith('bash') and p.name in ('.bashrc', '.bash_profile'):
            preferred = p
            break
        if p.name.endswith('.fish'):
            preferred = p
    if preferred is None and rc_files:
        preferred = Path(rc_files[0])
    if preferred is None:
        return 'Open a new terminal window to load the updated shell configuration.'
    if preferred.name.endswith('.fish'):
        return 'Run: source %s\nOr open a new terminal window.' % preferred
    if preferred.name.endswith('.ps1'):
        return 'Open a new PowerShell window, or run: . %s' % preferred
    return 'Run: source %s\nOr open a new terminal window (recommended).' % preferred


def do_status():
    print('SAODEM_HOME:', HOME, '→', 'exists' if HOME.exists() else 'missing')
    meta = read_meta()
    if meta:
        print('version:', meta.get('version'))
        print('apps:', ', '.join(meta.get('apps') or []))
        hook = HOME / HOOK_SH
        print('hook:', hook, '→', 'exists' if hook.is_file() else 'missing')
        print('rc_files:')
        for f in meta.get('rc_files') or []:
            p = Path(f)
            marked = p.is_file() and MARKER_BEGIN in p.read_text(encoding='utf-8', errors='ignore')
            print('  -', f, '(registered)' if marked else '(not registered)')
    py = find_python()
    print('Bundled runtime:' if FROZEN else 'python3:', ' '.join(py) if py else 'not found')
    for app in ('claude', 'codex'):
        path = which(app)
        print('%s:' % app, path or 'not in PATH')
    return 0


def do_uninstall(dry_run=False):
    meta = read_meta()
    rc_list = [Path(p) for p in meta.get('rc_files') or []]
    seen = {str(p) for p in rc_list}
    for p in candidate_rc_files():
        if str(p) not in seen:
            rc_list.append(p)
            seen.add(str(p))

    cleaned = []
    for p in rc_list:
        if dry_run:
            if p.is_file() and MARKER_BEGIN in p.read_text(encoding='utf-8', errors='ignore'):
                cleaned.append(str(p))
            continue
        if remove_marked_block(p):
            cleaned.append(str(p))

    if dry_run:
        print('[dry-run] Shell files to clean:', cleaned or '(none)')
        print('[dry-run] Installation directory to remove:', HOME if HOME.exists() else '(none)')
        return 0

    if HOME.exists():
        if FROZEN and os.name == 'nt' and HOME.resolve() in Path(sys.executable).resolve().parents:
            powershell = Path(os.environ.get('SystemRoot', 'C:/Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
            literal = str(HOME).replace("'", "''")
            script = "$limit=(Get-Date).AddSeconds(30); while ((Get-Process -Id %d -ErrorAction SilentlyContinue) -and (Get-Date) -lt $limit) { Start-Sleep -Milliseconds 100 }; Remove-Item -LiteralPath '%s' -Recurse -Force" % (os.getpid(), literal)
            encoded = base64.b64encode(script.encode('utf-16-le')).decode('ascii')
            subprocess.Popen([str(powershell), '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=subprocess.CREATE_NO_WINDOW)
            print('Installation directory will be removed after this process exits:', HOME)
        else:
            shutil.rmtree(HOME)
            print('Removed installation:', HOME)
    else:
        print('Installation directory does not exist:', HOME)

    if cleaned:
        print('Removed shell registration from:')
        for c in cleaned:
            print('  -', c)
    else:
        print('No Saodem registration was found in the shell configuration.')

    print()
    print(source_hint(cleaned or [str(p) for p in candidate_rc_files()[:2]]))
    print('Existing terminal windows may still contain loaded functions. Open a new window to clear them.')
    return 0


def do_install(apps, dry_run=False):
    python_cmd = find_python()
    if not python_cmd:
        print('Python 3.8 or later was not found; source installation cannot continue.', file=sys.stderr)
        print(python_install_hint(), file=sys.stderr)
        return 1

    missing = [a for a in ('claude', 'codex') if a in apps and not which(a)]
    present = [a for a in apps if which(a)]
    if missing:
        print('Warning: These CLIs were not found in PATH. Their shell functions will be registered for use after the CLIs are installed:')
        for a in missing:
            print('  -', a)
    if present:
        print('Detected:', ', '.join(present))

    targets = select_rc_targets(candidate_rc_files())
    if dry_run:
        print('[dry-run] python:', python_cmd)
        print('[dry-run] home:', HOME)
        print('[dry-run] apps:', apps)
        print('[dry-run] hook:', HOME / HOOK_SH)
        print('[dry-run] rc targets (after dedupe):')
        for path in targets:
            print('  -', path)
            print(rc_block_for(path))
        skipped = [p for p in candidate_rc_files() if p not in targets and (p.exists() or should_create(p))]
        if skipped:
            print('[dry-run] skipped (sources another target):')
            for p in skipped:
                print('  -', p)
        return 0

    legacy = legacy_installation()
    copy_tree()
    prepare_native_player()
    write_hooks(apps, python_cmd)
    print('hook:', HOME / HOOK_SH)

    for path in candidate_rc_files():
        if path.is_file() and path not in targets:
            if remove_marked_block(path):
                print('Removed old shell registration:', path)

    written = []
    for path in targets:
        block = rc_block_for(path)
        action = upsert_marked_block(path, block, create=should_create(path))
        if action in ('written', 'created', 'unchanged'):
            written.append(path)
            print('Shell registration (%s): %s' % (action, path))

    write_meta(apps, written, python_cmd)
    if legacy is not None:
        paths = [Path(path) for path in read_meta(legacy).get('rc_files', [])]
        paths += candidate_rc_files()
        paths.append(Path.home() / '.config/fish/conf.d' / (LEGACY_NAME + '.fish'))
        for path in set(paths):
            if remove_marked_block(path, LEGACY_BEGIN, LEGACY_END):
                print('Migrated legacy shell registration:', path)
        print('Previous installation retained for rollback:', legacy)
    print()
    print('Installed to:', HOME)
    print('Version:', VERSION)
    print()
    print(source_hint([str(p) for p in written]))
    print()
    print('Usage:')
    print('  claude          # Saodem entry (after opening a new terminal)')
    print('  SAODEM=off claude')
    print('  %s preview' % ' '.join(_shell_quote(part) for part in launcher_command(python_cmd)))
    print('Uninstall:')
    print('  %s --uninstall' % _shell_quote(str(HOME / Path(sys.executable).name)) if FROZEN
          else '  python3 "%s/install.py" --uninstall' % HOME)
    return 0


def parse_apps(value):
    if not value:
        return None
    parts = [p.strip().lower() for p in value.split(',') if p.strip()]
    bad = [p for p in parts if p not in ('claude', 'codex')]
    if bad:
        raise argparse.ArgumentTypeError('Unknown application: %s' % ', '.join(bad))
    return parts


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Install or uninstall saodem',
    )
    parser.add_argument('--dry-run', action='store_true', help='Show the planned changes without modifying files')
    parser.add_argument('--uninstall', action='store_true', help='Remove Saodem and its shell registration')
    parser.add_argument('--status', action='store_true', help='Show installation status')
    parser.add_argument(
        '--apps',
        type=parse_apps,
        default=None,
        help='CLIs to register, separated by commas: claude,codex (default: those found in PATH, or both if neither is found)',
    )
    args = parser.parse_args(argv)

    if args.status:
        return do_status()
    if args.uninstall:
        return do_uninstall(dry_run=args.dry_run)

    apps = detect_apps(args.apps)
    return do_install(apps, dry_run=args.dry_run)


if __name__ == '__main__':
    raise SystemExit(main())
