"""Standalone launcher with an embedded Python runtime."""
import json
import sys

import install as installer
from saodem import cli, common


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ('--install', '--uninstall', '--status'):
        action = args.pop(0)
        return installer.main(args if action == '--install' else [action] + args)
    if args == ['--diagnostics']:
        print(json.dumps({
            'name': 'Saodem',
            'version': installer.VERSION,
            'standalone': bool(getattr(sys, 'frozen', False)),
            'platform': sys.platform,
            'application': common.application_id(),
            'applications': ['claude', 'codex'],
            'assets': str(common.ASSETS),
            'native_player': (common.ASSETS / 'native/PlayOverlay').is_file(),
            'wpf_player': (common.ASSETS / 'PlayOverlay.ps1').is_file(),
            'python': sys.version.split()[0],
            'stdin_tty': sys.stdin.isatty(),
            'stdout_tty': sys.stdout.isatty(),
        }))
        return 0
    return cli.main(args)


if __name__ == '__main__':
    raise SystemExit(main())
