"""Play video through macOS AVPlayer, Windows WPF, or optional mpv/ffplay."""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .common import MEDIA_ROOT, HOME_DIR, PKG_ROOT, application_id, log_error

_OVERLAY_SWIFT = PKG_ROOT / 'assets' / 'PlayOverlay.swift'
_OVERLAY_PS1 = PKG_ROOT / 'assets' / 'PlayOverlay.ps1'
WINDOWS = sys.platform == 'win32'
DARWIN = sys.platform == 'darwin'
_WINDOWS_HOST_HWND = 0


def media_paths(char_id=None):
    cid = char_id or application_id()
    root = MEDIA_ROOT / cid
    meta_path = root / 'meta.json'
    media = {}
    if meta_path.is_file():
        try:
            data = json.loads(meta_path.read_text(encoding='utf-8'))
            media = data.get('media', {}) if isinstance(data, dict) else {}
            if not isinstance(media, dict):
                media = {}
        except (OSError, json.JSONDecodeError):
            media = {}
    intro = root / media.get('intro', 'media/intro.mp4')
    loop = root / media.get('loop', 'media/loop.mp4')
    if not intro.is_file():
        intro = root / 'media' / 'intro.mp4'
    if not loop.is_file():
        loop = root / 'media' / 'loop.mp4'
    return (
        intro if intro.is_file() else None,
        loop if loop.is_file() else None,
        media,
    )


def _restore_tty(out=None):
    out = out or getattr(sys.stdout, 'buffer', None)
    if out is None:
        return
    try:
        out.write(b'\x1b]0;\x07\x1b[0m\x1b[?25h\x1b[?1049l\x1b[?2026l')
        out.flush()
    except Exception:
        pass


def _dim_terminal():
    out = getattr(sys.stdout, 'buffer', None)
    if out is None:
        return
    try:
        out.write(b'\x1b[?25l\x1b[2J\x1b[H\x1b]0;\x07')
        out.flush()
    except Exception:
        pass


def _bounds_macos():
    """Read terminal bounds through the native CoreGraphics helper."""
    binary = _compiled_overlay_bin()
    if binary is None:
        return None
    try:
        result = subprocess.run(
            [str(binary), '--bounds'], capture_output=True, text=True, timeout=3,
        )
        if result.returncode != 0:
            return None
        values = tuple(float(part.strip()) for part in result.stdout.split(','))
        if len(values) != 4 or not all(math.isfinite(value) for value in values):
            return None
        left, top, right, bottom = values
        return values if right > left and bottom > top else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def _bounds_windows():
    """Console / Windows Terminal host window rect (left, top, right, bottom)."""
    try:
        import ctypes
        from ctypes import wintypes
    except ImportError:
        return None
    global _WINDOWS_HOST_HWND
    _WINDOWS_HOST_HWND = 0
    user = ctypes.windll.user32
    ctypes.windll.kernel32.GetConsoleWindow.restype = wintypes.HWND
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetAncestor.restype = wintypes.HWND
    user.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user.IsWindowVisible.argtypes = [wintypes.HWND]
    user.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user.SetProcessDPIAware()
    hwnd = ctypes.windll.kernel32.GetConsoleWindow()
    if not hwnd or not user.IsWindowVisible(hwnd):
        hwnd = user.GetForegroundWindow()
    if not hwnd:
        return None
    rect = wintypes.RECT()
    hwnd = user.GetAncestor(hwnd, 2) or hwnd
    if not user.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    _WINDOWS_HOST_HWND = int(hwnd)
    return float(rect.left), float(rect.top), float(rect.right), float(rect.bottom)


def _bounds_linux():
    """Read the active X11 window geometry through xdotool."""
    if shutil.which('xdotool'):
        try:
            wid = subprocess.check_output(
                ['xdotool', 'getactivewindow'], text=True, timeout=2).strip()
            geo = subprocess.check_output(
                ['xdotool', 'getwindowgeometry', '--shell', wid],
                text=True, timeout=2)
        except Exception:
            return None
        vals = {}
        for line in geo.splitlines():
            if '=' in line:
                k, v = line.split('=', 1)
                vals[k] = v
        try:
            x, y = int(vals['X']), int(vals['Y'])
            w, h = int(vals['WIDTH']), int(vals['HEIGHT'])
            return float(x), float(y), float(x + w), float(y + h)
        except (KeyError, ValueError):
            return None
    return None


def front_terminal_bounds():
    """(left, top, right, bottom) in screen pixels, or None."""
    if DARWIN:
        return _bounds_macos()
    if WINDOWS:
        return _bounds_windows()
    return _bounds_linux()


def _rect_whxy(bounds):
    left, top, right, bottom = bounds
    try:
        scrollbar = float(os.environ.get('SAODEM_OVERLAY_SCROLLBAR_WIDTH', '17'))
    except ValueError:
        scrollbar = 17.0
    if not math.isfinite(scrollbar):
        scrollbar = 17.0
    scrollbar = max(0, min(80, scrollbar))
    w = max(1, int(right - left - scrollbar))
    h = max(80, int(bottom - top))
    x, y = int(left), int(top)
    return w, h, x, y


def _find_mpv():
    return shutil.which('mpv') or shutil.which('mpv.exe')


def _find_ffplay():
    return shutil.which('ffplay') or shutil.which('ffplay.exe')


def _run_interruptible(cmd, timeout, loop_cmd=None, env=None):
    """Play until completion or a skip key; terminate on signals and terminal EOF."""
    import errno
    import signal

    try:
        proc = subprocess.Popen(cmd, start_new_session=True, env=env)
    except OSError:
        log_error('player launch')
        return False

    def stop():
        if proc.poll() is None:
            proc.kill()

    def terminate(signum, _frame):
        stop()
        if signum == signal.SIGINT:
            raise KeyboardInterrupt
        raise SystemExit(128 + signum)

    handlers = {}
    old = None
    cancelled = False
    deadline = time.monotonic() + timeout if timeout is not None else None
    try:
        for sig in (getattr(signal, 'SIGHUP', None), signal.SIGTERM, signal.SIGINT):
            if sig is not None:
                handlers[sig] = signal.signal(sig, terminate)
        use_tty = sys.stdin.isatty()
        if use_tty and not WINDOWS:
            import select
            import termios
            import tty
            old = termios.tcgetattr(0)
            tty.setcbreak(0, termios.TCSANOW)
        while True:
            if proc.poll() is not None:
                if loop_cmd is None or proc.returncode != 0:
                    break
                proc = subprocess.Popen(loop_cmd, start_new_session=True, env=env)
                loop_cmd = None
            if deadline is not None and time.monotonic() >= deadline:
                break
            key = None
            if use_tty and WINDOWS:
                import msvcrt
                if msvcrt.kbhit():
                    character = msvcrt.getwch()
                    if character in ('\x00', '\xe0'):
                        msvcrt.getwch()
                    else:
                        key = character.encode('utf-8')
            elif use_tty:
                if select.select([0], [], [], 0.05)[0]:
                    try:
                        key = os.read(0, 1)
                    except OSError as error:
                        if error.errno in (errno.EIO, errno.EBADF, errno.ENXIO):
                            raise SystemExit(129)
                        raise
                    if not key:
                        raise SystemExit(129)
            else:
                time.sleep(0.05)
            if WINDOWS:
                time.sleep(0.01)
            if key in (b'\r', b'\n', b' ', b'\x1b', b'q', b'Q'):
                cancelled = True
                break
        return cancelled or proc.returncode == 0
    finally:
        stop()
        proc.wait(timeout=2)
        for sig, handler in handlers.items():
            signal.signal(sig, handler)
        if old is not None:
            try:
                termios.tcsetattr(0, termios.TCSANOW, old)
            except termios.error:
                pass


def play_mpv(mp4: Path, bounds, max_seconds: float, loop=None):
    mpv = _find_mpv()
    if not mpv:
        return False
    w, h, x, y = _rect_whxy(bounds)
    cmd = [
        mpv,
        '--no-border',
        '--ontop',
        '--force-window=immediate',
        '--no-osc',
        '--keep-open=no',
        '--really-quiet',
        '--no-terminal',
        '--panscan=1.0',          # cover window; no letterbox bars
        '--geometry=%dx%d+%d+%d' % (w, h, x, y),
        str(mp4),
    ]
    if os.environ.get('SAODEM_SOUND', '').lower() in ('0', 'off', 'no', 'false'):
        cmd.insert(1, '--mute=yes')
    if loop is not None:
        loop_cmd = list(cmd)
        loop_cmd[loop_cmd.index(str(mp4))] = str(loop)
        loop_cmd[1:1] = ['--loop-file=inf']
        return _run_interruptible(cmd, None, loop_cmd=loop_cmd)
    return _run_interruptible(cmd, max(15.0, max_seconds + 10.0))


def play_ffplay(mp4: Path, bounds, max_seconds: float, loop=None):
    ffplay = _find_ffplay()
    if not ffplay:
        return False
    w, h, x, y = _rect_whxy(bounds)
    cmd = [
        ffplay,
        '-loglevel', 'quiet',
        '-noborder',
        '-alwaysontop',
        '-autoexit',
        '-left', str(x),
        '-top', str(y),
        '-x', str(w),
        '-y', str(h),
        str(mp4),
    ]
    if os.environ.get('SAODEM_SOUND', '').lower() in ('0', 'off', 'no', 'false'):
        cmd[1:1] = ['-an']
    if loop is not None:
        loop_cmd = list(cmd)
        loop_cmd[loop_cmd.index(str(mp4))] = str(loop)
        loop_cmd[1:1] = ['-loop', '0']
        return _run_interruptible(cmd, None, loop_cmd=loop_cmd)
    return _run_interruptible(cmd, max(15.0, max_seconds + 10.0))


def _compiled_overlay_bin():
    if not DARWIN:
        return None
    bundled = PKG_ROOT / 'assets' / 'native' / 'PlayOverlay'
    if bundled.is_file() and os.access(str(bundled), os.X_OK):
        return bundled
    src = _OVERLAY_SWIFT
    if not src.is_file():
        alt = HOME_DIR / 'saodem' / 'assets' / 'PlayOverlay.swift'
        src = alt if alt.is_file() else src
    if not src.is_file():
        return None
    out_dir = HOME_DIR / 'cache' / 'overlay'
    out_dir.mkdir(parents=True, exist_ok=True)
    binary = out_dir / 'PlayOverlay'
    stamp = out_dir / '.stamp'
    key = '%s|%s' % (src.stat().st_mtime_ns, src.stat().st_size)
    if binary.is_file() and stamp.is_file() and stamp.read_text() == key:
        return binary
    if not shutil.which('swiftc'):
        return None
    proc = subprocess.run(
        ['swiftc', '-O', '-o', str(binary), str(src),
         '-framework', 'AppKit', '-framework', 'AVFoundation', '-framework', 'QuartzCore'],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        sys.stderr.write('saodem: swift overlay compile failed\n')
        return None
    stamp.write_text(key)
    return binary


def play_swift(mp4: Path, bounds, max_seconds: float, loop=None):
    """Play through the native macOS AVPlayer helper."""
    if not DARWIN:
        return False
    binary = _compiled_overlay_bin()
    if binary is None:
        return False
    cmd = [str(binary), str(mp4)]
    env = dict(os.environ, SAODEM_OVERLAY_LOOP=str(loop)) if loop is not None else None
    return _run_interruptible(cmd, None if loop is not None else max(15.0, max_seconds + 10.0), env=env)


def _overlay_ps1_path():
    if _OVERLAY_PS1.is_file():
        return _OVERLAY_PS1
    alt = HOME_DIR / 'saodem' / 'assets' / 'PlayOverlay.ps1'
    return alt if alt.is_file() else None


def play_wpf(mp4: Path, bounds, max_seconds: float, loop=None):
    """Windows built-in fallback: PowerShell + WPF MediaElement (no mpv needed)."""
    if not WINDOWS:
        return False
    script = _overlay_ps1_path()
    if script is None:
        return False
    system_ps = Path(os.environ.get('SystemRoot', 'C:/Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    ps = str(system_ps) if system_ps.is_file() else (shutil.which('powershell') or shutil.which('powershell.exe'))
    if not ps:
        ps = shutil.which('pwsh') or shutil.which('pwsh.exe')
    if not ps:
        return False
    cmd = [
        ps,
        '-NoProfile',
        '-STA',
        '-ExecutionPolicy', 'Bypass',
        '-File', str(script),
        '-Path', str(mp4),
        '-HostHandle', str(_WINDOWS_HOST_HWND),
        '-WatchPid', str(os.getpid()),
    ]
    env = dict(os.environ, SAODEM_OVERLAY_LOOP=str(loop)) if loop is not None else None
    return _run_interruptible(cmd, None if loop is not None else max(15.0, max_seconds + 10.0), env=env)


def _backend_chain():
    """Ordered list of (name, callable) for this machine."""
    forced = os.environ.get('SAODEM_OVERLAY', '').lower().strip()
    native = [('swift', play_swift)] if DARWIN else [('wpf', play_wpf)] if WINDOWS else []
    compatible = [('mpv', play_mpv), ('ffplay', play_ffplay)]
    all_backends = native + compatible
    if forced:
        return [(n, f) for n, f in all_backends if n == forced]
    return native or compatible


def play_overlay(mp4: Path, max_seconds: float, loop=None):
    """Try playback backends in order and restore the terminal afterwards."""
    bounds = None
    _dim_terminal()
    try:
        for name, player in _backend_chain():
            if name != 'swift' and bounds is None:
                bounds = front_terminal_bounds() or (100.0, 100.0, 900.0, 700.0)
            played = player(mp4, bounds, max_seconds, loop) if loop is not None else player(mp4, bounds, max_seconds)
            if played:
                return True
        return False
    finally:
        _restore_tty()
        out = getattr(sys.stdout, 'buffer', None)
        if out is not None:
            try:
                out.write(b'\x1b[2J\x1b[H')
                out.flush()
            except OSError:
                pass


def play_intro(char_id=None, reduced=False):
    """Play media intro. Return True after playback or a skip key, False when disabled or unavailable."""
    _restore_tty()
    intro, loop, media = media_paths(char_id)
    if intro is None:
        return False
    if reduced:
        return False
    if os.environ.get('TERM_PROGRAM', '').lower() in ('vscode', 'jetbrains-jediterm', 'zed') and not os.environ.get('SAODEM_OVERLAY_HOST'):
        return False
    if not sys.stdout.isatty() or os.environ.get('TERM') == 'dumb':
        return False
    if os.environ.get('SAODEM_INLINE', '').lower() in ('0', 'off', 'no', 'false'):
        return False

    max_seconds = float(media.get('max_seconds', 11.0))
    return play_overlay(intro, max_seconds, loop)
