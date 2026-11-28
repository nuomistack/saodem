"""Native macOS media launch and bounds protocol regression checks."""
import io
import subprocess
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from saodem import media_splash


class NativeMediaTest(unittest.TestCase):
    def test_compatible_players_preserve_scrollbar(self):
        with patch.dict(media_splash.os.environ, {'SAODEM_OVERLAY_SCROLLBAR_WIDTH': '20'}):
            with patch.object(media_splash, '_find_mpv', return_value='/mpv'):
                with patch.object(media_splash, '_run_interruptible', return_value=True) as launch:
                    media_splash.play_mpv(Path('/movie.mp4'), (10, 20, 810, 620), 5)
                    self.assertIn('--geometry=780x600+10+20', launch.call_args.args[0])
            with patch.object(media_splash, '_find_ffplay', return_value='/ffplay'):
                with patch.object(media_splash, '_run_interruptible', return_value=True) as launch:
                    media_splash.play_ffplay(Path('/movie.mp4'), (10, 20, 810, 620), 5)
                    command = launch.call_args.args[0]
                    self.assertEqual(command[command.index('-x') + 1], '780')

    def test_compatible_player_inset_configuration(self):
        for setting, width in [('0', 800), ('NaN', 783), ('bad', 783), ('-5', 800), ('100', 720)]:
            with self.subTest(setting=setting), patch.dict(media_splash.os.environ, {'SAODEM_OVERLAY_SCROLLBAR_WIDTH': setting}):
                self.assertEqual(media_splash._rect_whxy((0, 0, 800, 600))[0], width)

    def test_native_bounds_support_secondary_display_coordinates(self):
        result = subprocess.CompletedProcess([], 0, '-1200,-50,-400,600', '')
        with patch.object(media_splash, '_compiled_overlay_bin', return_value=Path('/native/PlayOverlay')):
            with patch.object(media_splash.subprocess, 'run', return_value=result) as run:
                self.assertEqual(media_splash._bounds_macos(), (-1200, -50, -400, 600))
                self.assertEqual(run.call_args.args[0], [str(Path('/native/PlayOverlay')), '--bounds'])

    def test_invalid_native_bounds_are_rejected(self):
        for text in ('', '1,2,3', 'nan,2,3,4', '0,0,inf,10', '10,10,5,20'):
            with self.subTest(text=text):
                result = subprocess.CompletedProcess([], 0, text, '')
                with patch.object(media_splash, '_compiled_overlay_bin', return_value=Path('/native/PlayOverlay')):
                    with patch.object(media_splash.subprocess, 'run', return_value=result):
                        self.assertIsNone(media_splash._bounds_macos())

    def test_swift_launch_locates_its_own_host(self):
        with patch.object(media_splash, 'DARWIN', True):
            with patch.object(media_splash, '_compiled_overlay_bin', return_value=Path('/native/PlayOverlay')):
                with patch.object(media_splash, '_run_interruptible', return_value=True) as launch:
                    self.assertTrue(media_splash.play_swift(Path('/movie.mp4'), None, 5))
                    self.assertEqual(launch.call_args.args[0], [str(Path('/native/PlayOverlay')), str(Path('/movie.mp4'))])

    def test_overlay_path_never_calls_osascript(self):
        def run(command, **kwargs):
            self.assertEqual(command, [str(Path('/native/PlayOverlay')), '--bounds'])
            return subprocess.CompletedProcess(command, 0, '0,0,800,600', '')

        with patch.dict(media_splash.os.environ, {'SAODEM_OVERLAY': 'swift'}):
            with patch.object(media_splash, 'DARWIN', True):
                with patch.object(media_splash, '_compiled_overlay_bin', return_value=Path('/native/PlayOverlay')):
                    with patch.object(media_splash.subprocess, 'run', side_effect=run) as bounds_query:
                        with patch.object(media_splash, '_run_interruptible', return_value=True) as launch:
                            with patch.object(media_splash.sys, 'stdout', SimpleNamespace(buffer=io.BytesIO())):
                                with patch.object(media_splash.sys, 'stderr', io.StringIO()):
                                    self.assertTrue(media_splash.play_overlay(Path('/movie.mp4'), 5))
                            self.assertEqual(launch.call_args.args[0], [str(Path('/native/PlayOverlay')), str(Path('/movie.mp4'))])
                            bounds_query.assert_not_called()
