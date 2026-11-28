"""MP4 timing and unavailable-environment reporting for Windows playback checks."""
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

from tools import verify_windows_playback as playback


class WindowsPlaybackToolsTest(unittest.TestCase):
    def test_movie_header_versions(self):
        with tempfile.TemporaryDirectory() as folder:
            for version in (0, 1):
                with self.subTest(version=version):
                    header = bytes([version, 0, 0, 0])
                    timing = struct.pack('>IIII', 0, 0, 1000, 4270) if version == 0 else struct.pack('>QQIQ', 0, 0, 1000, 4270)
                    payload = header + timing
                    mvhd = struct.pack('>I4s', len(payload) + 8, b'mvhd') + payload
                    path = Path(folder) / 'loop.mp4'
                    path.write_bytes(struct.pack('>I4s', len(mvhd) + 8, b'moov') + mvhd)
                    self.assertAlmostEqual(playback.movie_duration(path), 4.27)

    def test_invalid_media_duration_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'invalid.mp4'
            path.write_bytes(struct.pack('>I4s', 8, b'ftyp'))
            with self.assertRaises(ValueError):
                playback.movie_duration(path)

    @unittest.skipIf(sys.platform == 'win32', 'Non-Windows environment check')
    def test_mac_cannot_report_windows_playback_passed(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(playback.main(['--output', folder]), 78)
            report = json.loads((Path(folder) / 'report.json').read_text())
            self.assertEqual(report['status'], 'unavailable')
            self.assertFalse(report['audio_verified'])
            self.assertFalse(report['terminal_ui_verified'])
