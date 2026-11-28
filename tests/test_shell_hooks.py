"""Real shell hooks preserve argument boundaries and installation paths."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import install as installer


class ShellHookTest(unittest.TestCase):
    @unittest.skipUnless(os.name == 'posix', 'Requires POSIX shells')
    def test_bash_and_zsh_hooks_preserve_arguments(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder) / "CLI Tools' folder"
            home.mkdir()
            (home / 'run.py').write_text('import json,sys; print(json.dumps(sys.argv[1:]))')
            with patch.object(installer, 'HOME', home), patch.object(installer, 'FROZEN', False):
                installer.write_hooks(['claude', 'codex'], [sys.executable])
            for shell in ('bash', 'zsh'):
                binary = shutil.which(shell)
                if not binary:
                    continue
                with self.subTest(shell=shell):
                    arguments = ['hello world', "quote's", 'literal $() & ;', '--model', 'test']
                    command = '. "$1"; shift; codex "$@"'
                    result = subprocess.run([binary, '-c', command, 'check', str(home / installer.HOOK_SH), *arguments],
                                            capture_output=True, text=True, env=dict(os.environ, SAODEM_LOADED=''))
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(json.loads(result.stdout), ['codex', *arguments])
