"""Player cleanup on signals, terminal EOF, and Windows console skip keys."""
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from saodem import media_splash


class PlayerLifecycleTest(unittest.TestCase):
    @unittest.skipUnless(os.name == 'posix', 'Requires POSIX signals and PTYs')
    def test_signal_and_terminal_eof_stop_player_without_continuing_startup(self):
        import pty
        for action, expected in [('signal', 143), ('eof', 129)]:
            with self.subTest(action=action), tempfile.TemporaryDirectory() as folder:
                marker = Path(folder) / 'continued'
                child = 'import os,time; print(os.getpid(),flush=True); time.sleep(30)'
                code = 'from saodem.media_splash import _run_interruptible; from pathlib import Path; import sys; _run_interruptible([sys.executable,"-c",'+repr(child)+'],None); Path('+repr(str(marker))+').touch()'
                master, slave = pty.openpty()
                process = subprocess.Popen([sys.executable, '-c', code], stdin=slave, stdout=subprocess.PIPE,
                                           stderr=subprocess.PIPE, text=True, start_new_session=True)
                os.close(slave)
                try:
                    player_pid = int(process.stdout.readline())
                    if action == 'signal':
                        process.send_signal(signal.SIGTERM)
                    else:
                        os.close(master)
                        master = None
                    output, errors = process.communicate(timeout=4)
                    self.assertEqual(process.returncode, expected, output + errors)
                    self.assertFalse(marker.exists())
                    with self.assertRaises(ProcessLookupError):
                        os.kill(player_pid, 0)
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait()
                    if master is not None:
                        os.close(master)

    def test_windows_console_skip_and_extended_keys(self):
        for keys in (['q'], ['\xe0', 'Q', '\r']):
            with self.subTest(keys=keys):
                console = SimpleNamespace(kbhit=lambda: True, getwch=Mock(side_effect=keys))
                process = Mock()
                process.poll.return_value = None
                with patch.dict(sys.modules, {'msvcrt': console}), patch.object(media_splash, 'WINDOWS', True):
                    with patch.object(media_splash.sys, 'stdin', SimpleNamespace(isatty=lambda: True)):
                        with patch.object(media_splash.subprocess, 'Popen', return_value=process):
                            self.assertTrue(media_splash._run_interruptible(['player'], None))
                self.assertEqual(console.getwch.call_count, len(keys))
                process.kill.assert_called_once()
