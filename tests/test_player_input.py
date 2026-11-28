"""Run a real CLI fixture through a terminal PTY."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.name == 'posix', 'Requires POSIX PTYs')
class PlayerInputTest(unittest.TestCase):
    def test_raw_carriage_return_skips_player_without_waiting_for_newline(self):
        import pty
        import termios
        import time

        master, slave = pty.openpty()
        attributes = termios.tcgetattr(slave)
        attributes[0] &= ~termios.ICRNL
        termios.tcsetattr(slave, termios.TCSANOW, attributes)
        code = 'from saodem.media_splash import _run_interruptible; import sys; raise SystemExit(0 if _run_interruptible([sys.executable, "-c", "import time; time.sleep(30)"], 10) else 1)'
        process = subprocess.Popen([sys.executable, '-c', code], cwd=ROOT,
                                   stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
        os.close(slave)
        try:
            time.sleep(0.3)
            os.write(master, b'\r')
            self.assertEqual(process.wait(timeout=3), 0)
        finally:
            if process.poll() is None:
                os.write(master, b'\n')
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            os.close(master)

    def test_application_output_exit_status_and_terminal_restore(self):
        import errno
        import pty
        import select
        import time

        with tempfile.TemporaryDirectory() as folder:
            temporary = Path(folder)
            program = temporary / 'claude'
            program.write_text('#!' + sys.executable + '\nimport os, time\n'
                               'os.write(1, b"\\x1b[?1049h\\x1b[2J\\x1b[1;1HPTY-READY\\x1b[23;1HPrompt")\n'
                               'time.sleep(0.1)\nos.write(1, b"\\x1b[?1049l")\nos._exit(7)\n')
            program.chmod(0o755)
            master, slave = pty.openpty()
            env = dict(os.environ, PATH=str(temporary) + os.pathsep + os.environ.get('PATH', ''),
                       TERM='xterm-256color', SAODEM_INLINE='off', SAODEM_SOUND='off',
                       SAODEM_MOTION='reduce', SAODEM_HOME=str(temporary / 'home'))
            env.pop('SAODEM', None)
            env.pop('SAODEM_MODE', None)
            process = subprocess.Popen([sys.executable, str(ROOT / 'run.py'), 'claude'],
                                       stdin=slave, stdout=slave, stderr=slave, env=env, start_new_session=True)
            os.close(slave)
            output = bytearray()
            try:
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    if not select.select([master], [], [], 0.1)[0]:
                        if process.poll() is not None:
                            break
                        continue
                    try:
                        data = os.read(master, 65536)
                    except OSError as error:
                        if error.errno == errno.EIO:
                            break
                        raise
                    if not data:
                        break
                    output.extend(data)
                self.assertEqual(process.wait(timeout=2), 7, output.decode('utf-8', 'replace'))
                self.assertIn(b'PTY-READY', output)
                self.assertIn(b'\x1b[?1049l', output)
                self.assertNotIn(b'Traceback', output)
            finally:
                os.close(master)
                if process.poll() is None:
                    process.kill()
                    process.wait()
