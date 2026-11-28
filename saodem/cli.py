"""python3 run.py claude|codex [args...] — or python3 -m saodem preview [claude|codex]."""
import os
import subprocess
import sys

from . import apps, intro
from .common import app_config, themed_off

WINDOWS = os.name == 'nt'


def usage(code=2):
    sys.stderr.write(
        'Saodem - terminal intro and loop videos\n'
        'Usage:\n'
        '  saodem claude|codex [args...]\n'
        '  saodem splash [claude|codex]\n'
        '  saodem preview [claude|codex]\n'
        '  saodem reset\n'
    )
    return code


def exec_direct(command):
    if WINDOWS:
        import signal
        previous = signal.signal(signal.SIGINT, signal.SIG_IGN)
        try:
            return subprocess.call(command)
        except OSError as e:
            sys.stderr.write('Could not start %s: %s\n' % (command[0], e))
            return 127
        finally:
            signal.signal(signal.SIGINT, previous)
    try:
        os.execvp(command[0], command)
    except OSError as e:
        sys.stderr.write('Could not start %s: %s\n' % (command[0], e))
        return 127
    return 127


def interactive():
    try:
        return os.isatty(0) and os.isatty(1) and os.environ.get('TERM') != 'dumb'
    except Exception:
        return False


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == 'reset':
        from . import media_splash
        media_splash._restore_tty()
        sys.stdout.write('\n')
        return 0
    if argv and argv[0] in ('splash', 'preview'):
        reduced = os.environ.get('SAODEM_MOTION', '').lower() == 'reduce'
        app = apps.get(argv[1]) if len(argv) > 1 else apps.get('claude')
        if app is None:
            return usage()
        return 0 if intro.play_on_terminal(app, reduced=reduced) else 130
    if argv and argv[0] in ('-h', '--help'):
        return usage(0)
    if not argv:
        return usage()

    app = apps.get(argv[0])
    if app is None:
        return usage()

    cfg = app_config(app.key)
    base = app.find(cfg.get('command'))
    if not base:
        sys.stderr.write('Could not find %s. Install it first, or set its command in config.json.\n' % app.binary)
        return 127

    args = [str(a) for a in cfg.get('args', [])] + argv[1:]
    mode = app.classify(args)
    if themed_off() or not interactive():
        mode = 'direct'
    if mode == 'direct':
        return exec_direct(base + args)

    reduced = os.environ.get('SAODEM_MOTION', '').lower() == 'reduce'
    if mode == 'intro' and not intro.play_on_terminal(app, reduced=reduced):
        return 130
    return exec_direct(base + list(app.extra_args) + args)
