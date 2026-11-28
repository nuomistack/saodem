"""Play the selected application's opening and looping video."""
from . import media_splash
from .common import log_error


def play_on_terminal(app, reduced=False):
    try:
        media_splash.play_intro(app.key, reduced=reduced)
        return True
    except KeyboardInterrupt:
        return False
    except Exception:
        log_error('video playback')
        return True
