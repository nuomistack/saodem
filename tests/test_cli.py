"""CLI help and direct command forwarding checks."""
import io
import unittest
from unittest.mock import patch

from saodem import cli
from saodem.apps import Claude


class CliTest(unittest.TestCase):
    def test_help_uses_project_name_and_succeeds(self):
        output = io.StringIO()
        with patch.object(cli.sys, 'stderr', output):
            self.assertEqual(cli.main(['--help']), 0)
        self.assertIn('Saodem', output.getvalue())
        self.assertIn('saodem claude', output.getvalue())
        self.assertNotRegex(output.getvalue(), r'[\u3400-\u9fff]')

    def test_noninteractive_call_preserves_arguments(self):
        with patch.object(cli, 'app_config', return_value={'command': ['/real/claude'], 'args': ['--model', 'test']}):
            with patch.object(cli, 'interactive', return_value=False):
                with patch.object(cli, 'exec_direct', return_value=7) as launch:
                    self.assertEqual(cli.main(['claude', '-c', 'hello world']), 7)
        launch.assert_called_once_with(['/real/claude', '--model', 'test', '-c', 'hello world'])

    def test_configured_executable_string_is_not_split_into_characters(self):
        executable = '/Applications/CLI Tools/claude'
        self.assertEqual(Claude().find(executable), [executable])

    def test_interactive_startup_plays_before_launching_official_cli(self):
        actions = []
        with patch.object(cli, 'app_config', return_value={'command': ['/real/codex']}), patch.object(cli, 'interactive', return_value=True):
            with patch.object(cli.intro, 'play_on_terminal', side_effect=lambda *a, **k: actions.append('video') or True):
                with patch.object(cli, 'exec_direct', side_effect=lambda command: actions.append(command) or 0):
                    self.assertEqual(cli.main(['codex']), 0)
        self.assertEqual(actions, ['video', ['/real/codex', '-c', 'tui.effects.welcome=false']])

    def test_resume_does_not_replay_video(self):
        with patch.object(cli, 'app_config', return_value={'command': ['/real/claude']}), patch.object(cli, 'interactive', return_value=True):
            with patch.object(cli.intro, 'play_on_terminal') as play, patch.object(cli, 'exec_direct', return_value=0) as launch:
                self.assertEqual(cli.main(['claude', '-c']), 0)
                play.assert_not_called()
                launch.assert_called_once_with(['/real/claude', '-c'])

    def test_interrupted_startup_does_not_launch_cli(self):
        with patch.object(cli, 'app_config', return_value={'command': ['/real/claude']}), patch.object(cli, 'interactive', return_value=True):
            with patch.object(cli.intro, 'play_on_terminal', return_value=False), patch.object(cli, 'exec_direct') as launch:
                self.assertEqual(cli.main(['claude']), 130)
                launch.assert_not_called()

    def test_unknown_preview_application_is_rejected(self):
        with patch.object(cli.sys, 'stderr', io.StringIO()):
            self.assertEqual(cli.main(['preview', 'unknown']), 2)
