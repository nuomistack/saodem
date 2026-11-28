"""Shared config, paths, and logging."""
import json
import os
from pathlib import Path

PKG_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PKG_ROOT.parent
ASSETS = PKG_ROOT / 'assets'
MEDIA_ROOT = ASSETS / 'characters'

HOME_DIR = Path(os.environ.get('SAODEM_HOME', Path.home() / '.saodem'))
LOG = HOME_DIR / 'error.log'
CONFIG = HOME_DIR / 'config.json'


def themed_off():
    return os.environ.get('SAODEM', '').lower() in ('0', 'off', 'no', 'false')


def application_id(app_key='claude'):
    return app_key if app_key in ('claude', 'codex') else 'claude'


def read_config():
    """Read the installed configuration or the source configuration."""
    path = CONFIG if CONFIG.is_file() else REPO_ROOT / 'config.json'
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def app_config(app_key):
    """Optional per-app overrides from ~/.saodem/config.json."""
    apps = read_config().get('apps', {})
    config = apps.get(app_key, {}) if isinstance(apps, dict) else {}
    return config if isinstance(config, dict) else {}


def log_error(where):
    import traceback
    HOME_DIR.mkdir(parents=True, exist_ok=True)
    with LOG.open('a', encoding='utf-8') as f:
        f.write('\n--- %s ---\n' % where)
        traceback.print_exc(file=f)
