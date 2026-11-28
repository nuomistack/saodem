"""Install a Windows archive and verify displayed video with screenshots and reports."""
import argparse
import hashlib
import platform
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def movie_duration(path):
    data = path.read_bytes()

    def boxes(start, end):
        offset = start
        while offset + 8 <= end:
            size, kind = struct.unpack_from('>I4s', data, offset)
            header = 8
            if size == 1:
                size = struct.unpack_from('>Q', data, offset + 8)[0]
                header = 16
            if size == 0:
                size = end - offset
            if size < header or offset + size > end:
                raise ValueError('Invalid MP4 box: ' + str(path))
            yield kind, offset + header, offset + size
            offset += size

    for kind, start, end in boxes(0, len(data)):
        if kind != b'moov':
            continue
        for child, payload, _ in boxes(start, end):
            if child == b'mvhd':
                version = data[payload]
                if version == 0:
                    scale, duration = struct.unpack_from('>II', data, payload + 12)
                elif version == 1:
                    scale, duration = struct.unpack_from('>IQ', data, payload + 20)
                else:
                    raise ValueError('Unsupported MP4 duration version.')
                if scale and duration:
                    return duration / scale
    raise ValueError('MP4 duration was not found: ' + str(path))


def invoke(command, env, log, timeout=90):
    result = subprocess.run([str(part) for part in command], env=env, capture_output=True,
                            text=True, encoding='utf-8', errors='replace', timeout=timeout)
    log.write_text(result.stdout + result.stderr, encoding='utf-8')
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path)
    parser.add_argument('--output', type=Path, default=ROOT / 'build/windows-playback-evidence')
    args = parser.parse_args(argv)
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    report = {'status': 'running', 'platform': sys.platform, 'system': platform.platform(), 'audio_verified': False,
              'terminal_ui_verified': False, 'applications': {}}
    installed = None
    temporary = None
    env = None
    exit_code = 1
    try:
        if sys.platform != 'win32':
            report.update(status='unavailable', reason='Actual playback verification requires Windows with a desktop.')
            print(json.dumps(report, ensure_ascii=False))
            return 78
        archive = args.archive
        if archive is None:
            archives = list((ROOT / 'dist').glob('saodem-windows-*.zip'))
            if len(archives) != 1:
                raise ValueError('Expected one Windows release archive.')
            archive = archives[0]
        report['archive'] = archive.name
        report['archive_sha256'] = hashlib.sha256(archive.read_bytes()).hexdigest()
        temporary = Path(tempfile.mkdtemp(prefix='saodem-windows-playback-'))
        shutil.unpack_archive(str(archive.resolve()), str(temporary / 'download'))
        executable = temporary / 'download/saodem/saodem.exe'
        destination = temporary / 'installed'
        profile = temporary / 'test-profile.ps1'
        profile.write_text('# isolated test profile\n', encoding='utf-8')
        env = dict(os.environ, PATH='', SAODEM_HOME=str(destination), SAODEM_RC_FILES=str(profile))
        result = invoke([executable, '--install'], env, output / 'install.log')
        if result.returncode:
            raise RuntimeError('Installing the Windows archive failed; see install.log.')
        installed = destination / 'saodem.exe'
        diagnostics = invoke([installed, '--diagnostics'], env, output / 'diagnostics.log')
        metadata = json.loads(diagnostics.stdout)
        if diagnostics.returncode or not metadata.get('standalone') or not metadata.get('wpf_player'):
            raise RuntimeError('The installed Windows runtime or player is unavailable.')
        report['version'] = metadata.get('version')
        assets = destination / '_internal/saodem/assets'
        player = assets / 'PlayOverlay.ps1'
        if not player.is_file():
            raise FileNotFoundError('Installed WPF player was not found.')
        powershell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
        for app, close_method in ((app, method) for app in ('claude', 'codex') for method in ('host', 'key')):
            media = assets / 'characters' / app / 'media'
            result = invoke([powershell, '-NoProfile', '-NonInteractive', '-STA', '-ExecutionPolicy', 'Bypass',
                             '-File', ROOT / 'tools/windows_playback_check.ps1', '-PlayerScript', player,
                             '-Intro', media / 'intro.mp4', '-Loop', media / 'loop.mp4',
                             '-Application', app, '-CloseMethod', close_method, '-OutputDirectory', output,
                             '-IntroSeconds', movie_duration(media / 'intro.mp4'),
                             '-LoopSeconds', movie_duration(media / 'loop.mp4')],
                            env, output / (app + '-' + close_method + '-player.log'), timeout=150)
            evidence = output / (app + '-' + close_method + '-report.json')
            detail = json.loads(evidence.read_text(encoding='utf-8-sig')) if evidence.is_file() else {'status': 'failed'}
            report['applications'][app + '-' + close_method] = detail
            if result.returncode or detail.get('status') != 'passed':
                report['status'] = 'unavailable' if result.returncode == 78 else 'failed'
                report['reason'] = detail.get('error', 'Player verification failed; see its log.')
                break
        if report['status'] == 'running':
            report['status'] = 'passed'
            exit_code = 0
        else:
            exit_code = 78 if report['status'] == 'unavailable' else 1
        cleanup = invoke([installed, '--uninstall'], env, output / 'uninstall.log')
        if cleanup.returncode:
            raise RuntimeError('Uninstalling the test installation failed.')
        installed = None
        import time
        deadline = time.monotonic() + 10
        while destination.exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        if destination.exists():
            raise RuntimeError('The test installation was not removed.')
    except Exception as error:
        report.update(status='failed', reason=str(error))
        exit_code = 1
    finally:
        if installed is not None and installed.exists():
            try:
                cleanup = invoke([installed, '--uninstall'], env, output / 'cleanup.log')
                if cleanup.returncode:
                    report['cleanup_failed'] = True
            except (OSError, subprocess.TimeoutExpired):
                report['cleanup_failed'] = True
        if temporary is not None:
            try:
                shutil.rmtree(temporary)
            except OSError:
                report['cleanup_failed'] = True
        if report.get('cleanup_failed'):
            report['status'] = 'failed'
            exit_code = 1
        (output / 'report.json').write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False))
    return exit_code


if __name__ == '__main__':
    raise SystemExit(main())
