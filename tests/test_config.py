"""Persistent character selection and environment overrides."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from saodem import common


class ConfigTest(unittest.TestCase):
    def test_application_selects_its_own_media(self):
        self.assertEqual(common.application_id('claude'), 'claude')
        self.assertEqual(common.application_id('codex'), 'codex')

    def test_saved_character_overrides_standalone_default(self):
        with patch.object(common, 'read_config', return_value={'character': 'retired'}):
            with patch.dict(os.environ):
                os.environ.pop('SAODEM_CHAR', None)
                self.assertEqual(common.application_id(), 'claude')

    def test_retired_character_setting_cannot_change_animation(self):
        with patch.object(common, 'read_config', return_value={'character': 'retired'}):
            with patch.dict(os.environ, {'SAODEM_CHAR': 'retired'}):
                self.assertEqual(common.application_id(), 'claude')

    def test_character_and_application_config_share_file(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / 'config.json'
            config.write_text(json.dumps({'character': 'retired', 'apps': {'claude': {'args': ['-c']}}}))
            with patch.object(common, 'CONFIG', config), patch.dict(os.environ):
                os.environ.pop('SAODEM_CHAR', None)
                self.assertEqual(common.application_id(), 'claude')
                self.assertEqual(common.app_config('claude'), {'args': ['-c']})

    def test_invalid_application_mapping_is_ignored(self):
        for config in ({'apps': []}, {'apps': {'claude': 'invalid'}}):
            with self.subTest(config=config), patch.object(common, 'read_config', return_value=config):
                self.assertEqual(common.app_config('claude'), {})
