import os
import io
import json
import sys
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import install as installer  # noqa: E402


class InstallTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / 'saodem-home'
        self.rc = Path(self.tmp.name) / 'rc' / '.zshrc'
        self.rc.parent.mkdir(parents=True)
        self.rc.write_text('# existing config\nexport FOO=1\n', encoding='utf-8')
        os.environ['SAODEM_HOME'] = str(self.home)
        os.environ['SAODEM_RC_FILES'] = str(self.rc)
        installer.HOME = self.home
        installer.RC_OVERRIDE = str(self.rc)

    def tearDown(self):
        self.tmp.cleanup()
        os.environ.pop('SAODEM_HOME', None)
        os.environ.pop('SAODEM_RC_FILES', None)

    def test_thin_rc_block_and_hook(self):
        installer.HOME = self.home
        self.home.mkdir(parents=True)
        installer.write_hooks(['claude'], [sys.executable])
        hook = self.home / installer.HOOK_SH
        self.assertTrue(hook.is_file())
        self.assertIn('claude()', hook.read_text(encoding='utf-8'))

        block = installer.posix_rc_block()
        self.assertIn('shell-hook.sh', block)
        self.assertNotIn('claude()', block)  # functions live in the hook

        action = installer.upsert_marked_block(self.rc, block, create=True)
        self.assertIn(action, ('written', 'created'))
        text = self.rc.read_text(encoding='utf-8')
        self.assertIn('export FOO=1', text)
        self.assertIn(installer.MARKER_BEGIN, text)
        self.assertIn('shell-hook.sh', text)
        self.assertEqual(text.count(installer.MARKER_BEGIN), 1)

        empty = installer.MARKER_BEGIN + '\n' + installer.MARKER_END + '\n'
        self.assertEqual(installer.upsert_marked_block(self.rc, empty, create=True), 'skipped')

        removed = installer.remove_marked_block(self.rc)
        self.assertTrue(removed)
        text2 = self.rc.read_text(encoding='utf-8')
        self.assertIn('export FOO=1', text2)
        self.assertNotIn(installer.MARKER_BEGIN, text2)

    def test_install_uninstall_roundtrip(self):
        output = io.StringIO()
        with redirect_stdout(output):
            code = installer.do_install(['claude'], dry_run=False)
        self.assertEqual(code, 0)
        self.assertTrue((self.home / 'run.py').is_file())
        self.assertTrue((self.home / installer.HOOK_SH).is_file())
        self.assertTrue((self.home / 'install-meta.json').is_file())
        rc_text = self.rc.read_text(encoding='utf-8')
        self.assertIn(installer.MARKER_BEGIN, rc_text)
        self.assertIn('shell-hook.sh', rc_text)
        self.assertNotIn('saodem() {', rc_text)

        with redirect_stdout(output):
            self.assertEqual(installer.do_status(), 0)
            code = installer.do_uninstall(dry_run=False)
        self.assertEqual(code, 0)
        self.assertFalse(self.home.exists())
        self.assertNotIn(installer.MARKER_BEGIN, self.rc.read_text(encoding='utf-8'))
        self.assertIn('export FOO=1', self.rc.read_text(encoding='utf-8'))
        self.assertNotRegex(output.getvalue(), r'[\u3400-\u9fff]')

    def test_skip_rc_that_sources_another(self):
        base = Path(self.tmp.name) / 'rc'
        profile = base / '.bash_profile'
        bashrc = base / '.bashrc'
        profile.write_text('export PROFILE=1\n', encoding='utf-8')
        bashrc.write_text('source %s\n' % profile, encoding='utf-8')
        installer.RC_OVERRIDE = os.pathsep.join([str(bashrc), str(profile)])
        targets = installer.select_rc_targets([bashrc, profile])
        self.assertEqual(targets, [profile])

    def test_standalone_hook_uses_installed_binary(self):
        self.home.mkdir()
        with patch.object(installer, 'FROZEN', True), patch.object(installer.sys, 'executable', '/download/saodem.exe'):
            installer.write_hooks(['claude'], ['/external/python'])
        text = (self.home / installer.HOOK_SH).read_text()
        self.assertIn(str(self.home / 'saodem.exe'), text)
        self.assertNotIn('run.py', text)
        self.assertNotIn('/external/python', text)

    def test_standalone_install_prepares_helper_without_video_window(self):
        binary = self.home / '_internal/saodem/assets/native/PlayOverlay'
        binary.parent.mkdir(parents=True)
        binary.write_text('fixture')
        with patch.object(installer, 'FROZEN', True), patch.object(installer.sys, 'platform', 'darwin'):
            with patch.object(installer.subprocess, 'run') as launch:
                installer.prepare_native_player()
        self.assertEqual(launch.call_args.args[0], [str(binary), '--bounds'])
        self.assertEqual(launch.call_args.kwargs['stdout'], subprocess.DEVNULL)

    def test_failed_upgrade_restores_previous_install(self):
        self.home.mkdir()
        config = self.home / 'config.json'
        config.write_text('{"custom": true}')
        original_rename = Path.rename
        def fail_stage(path, target):
            if path.name.startswith('.saodem-stage-'):
                raise OSError('injected installation failure')
            return original_rename(path, target)
        with patch.object(Path, 'rename', fail_stage):
            with self.assertRaises(OSError):
                installer.copy_tree()
        self.assertTrue(self.home.is_dir())
        self.assertEqual(config.read_text(), '{"custom": true}')

    def test_rename_migrates_config_and_shell_hook(self):
        legacy = Path(self.tmp.name) / 'legacy-install'
        character = legacy / 'old-assets/custom'
        character.mkdir(parents=True)
        (character / 'meta.json').write_text('{"name": "Custom"}')
        (legacy / 'config.json').write_text('{"apps": {"claude": {"args": ["--model", "test"]}}}')
        (legacy / installer.META_NAME).write_text(json.dumps({'rc_files': [str(self.rc)]}))
        self.rc.write_text('# personal settings\n' + installer.LEGACY_BEGIN + '\nsource old-hook\n' + installer.LEGACY_END + '\n')
        with patch.object(installer, 'LEGACY_HOME', legacy), patch.dict(os.environ):
            os.environ.pop('SAODEM_HOME', None)
            with patch.object(installer, 'prepare_native_player'):
                self.assertEqual(installer.do_install(['claude']), 0)
        migrated = json.loads((self.home / 'config.json').read_text())
        self.assertEqual(migrated['apps'], json.loads((legacy / 'config.json').read_text())['apps'])
        self.assertFalse((self.home / 'saodem/assets/characters/custom').exists())
        self.assertTrue((character / 'meta.json').is_file())
        text = self.rc.read_text()
        self.assertIn('personal settings', text)
        self.assertNotIn(installer.LEGACY_BEGIN, text)
        self.assertEqual(text.count(installer.MARKER_BEGIN), 1)
        self.assertTrue(legacy.is_dir())

    def test_failed_rename_keeps_legacy_install_and_hook(self):
        legacy = Path(self.tmp.name) / 'legacy-install'
        legacy.mkdir()
        (legacy / installer.META_NAME).write_text('{}')
        (legacy / 'config.json').write_text('{"custom": true}')
        original = installer.LEGACY_BEGIN + '\nsource old-hook\n' + installer.LEGACY_END + '\n'
        self.rc.write_text(original)
        with patch.object(installer, 'LEGACY_HOME', legacy), patch.dict(os.environ):
            os.environ.pop('SAODEM_HOME', None)
            with patch.object(Path, 'rename', side_effect=OSError('installation failure')):
                with self.assertRaises(OSError):
                    installer.do_install(['claude'])
        self.assertTrue((legacy / 'config.json').is_file())
        self.assertFalse(self.home.exists())
        self.assertEqual(self.rc.read_text(), original)


if __name__ == '__main__':
    unittest.main()
