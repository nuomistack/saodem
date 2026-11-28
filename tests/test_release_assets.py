"""Release media must preserve the application video bytes."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import build_release


class ReleaseAssetsTest(unittest.TestCase):
    def fixture(self, root, app):
        source = root / 'saodem/assets/characters' / app
        (source / 'media').mkdir(parents=True)
        (source / 'meta.json').write_text(json.dumps({'id': app, 'home_overlay': False}))
        (source / 'frames.json').write_text('converted frames must not be released')
        for name in ('intro.mp4', 'loop.mp4'):
            (source / 'media' / name).write_bytes((app + name).encode())
        return source

    def test_both_applications_are_copied_without_converted_frames(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sources = {app: self.fixture(root, app) for app in ('claude', 'codex')}
            with patch.object(build_release, 'ROOT', root):
                build_release.include_media(root / 'staged-assets')
            for app, source in sources.items():
                destination = root / 'staged-assets/characters' / app
                for name in ('intro.mp4', 'loop.mp4'):
                    self.assertEqual((source / 'media' / name).read_bytes(), (destination / 'media' / name).read_bytes())
                self.assertFalse((destination / 'frames.json').exists())

    def test_missing_application_is_rejected_before_staging(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.fixture(root, 'claude')
            with patch.object(build_release, 'ROOT', root):
                with self.assertRaises(FileNotFoundError):
                    build_release.include_media(root / 'staged-assets')
            self.assertFalse((root / 'staged-assets/characters').exists())
