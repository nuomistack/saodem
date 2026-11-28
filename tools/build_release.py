"""Build a standalone distribution with an embedded Python runtime."""
import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APPLICATIONS = ('claude', 'codex')


def include_media(assets):
    """Include each application's opening and loop videos."""
    for app in APPLICATIONS:
        source = ROOT / 'saodem/assets/characters' / app
        for name in ('intro.mp4', 'loop.mp4'):
            if not (source / 'media' / name).is_file():
                raise FileNotFoundError(source / 'media' / name)
    for app in APPLICATIONS:
        source = ROOT / 'saodem/assets/characters' / app
        destination = assets / 'characters' / app
        (destination / 'media').mkdir(parents=True)
        shutil.copy2(source / 'meta.json', destination / 'meta.json')
        for name in ('intro.mp4', 'loop.mp4'):
            shutil.copy2(source / 'media' / name, destination / 'media' / name)


def stage_assets(work):
    assets = work / 'assets'
    (assets / 'characters').mkdir(parents=True)
    include_media(assets)
    if sys.platform == 'darwin':
        native = assets / 'native/PlayOverlay'
        native.parent.mkdir()
        subprocess.run(['swiftc', '-O', '-target', platform.machine() + '-apple-macos12.0',
                        '-o', str(native), str(ROOT / 'saodem/assets/PlayOverlay.swift'),
                        '-framework', 'AppKit', '-framework', 'AVFoundation', '-framework', 'QuartzCore'], check=True)
        subprocess.run(['codesign', '--force', '--sign', '-', str(native)], check=True)
    elif sys.platform == 'win32':
        shutil.copy2(ROOT / 'saodem/assets/PlayOverlay.ps1', assets / 'PlayOverlay.ps1')
    return assets


def audit_macos(bundle):
    magic = {bytes.fromhex(value) for value in ('cffaedfe', 'cefaedfe', 'cafebabe', 'bebafeca')}
    for path in bundle.rglob('*'):
        if not path.is_file():
            continue
        with path.open('rb') as file:
            is_binary = file.read(4) in magic
        if is_binary:
            dependencies = subprocess.check_output(['otool', '-L', str(path)], text=True).splitlines()[1:]
            if any('/usr/local/' in line or '/opt/homebrew/' in line for line in dependencies):
                raise RuntimeError('Unbundled Homebrew dependency: ' + str(path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'dist')
    args = parser.parse_args()
    if sys.platform not in ('darwin', 'win32'):
        parser.error('Standalone native video releases currently support macOS and Windows.')
    name = 'macos' if sys.platform == 'darwin' else 'windows'
    machine = platform.machine().lower().replace('amd64', 'x86_64').replace('aarch64', 'arm64')
    work = ROOT / 'build' / ('release-' + name + '-' + machine)
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    assets = stage_assets(work)
    subprocess.run([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--onedir',
                    '--name', 'saodem', '--distpath', str(work / 'payload'),
                    '--workpath', str(work / 'pyinstaller'), '--specpath', str(work),
                    '--paths', str(ROOT), '--add-data', str(assets) + os.pathsep + 'saodem/assets',
                    str(ROOT / 'release_entry.py')], cwd=ROOT, check=True)
    bundle = work / 'payload/saodem'
    notices = bundle / 'licenses'
    notices.mkdir()
    shutil.copytree(ROOT / 'licenses', notices, dirs_exist_ok=True)
    candidates = [Path(sysconfig.get_path('stdlib')) / 'LICENSE.txt', Path(sys.base_prefix) / 'LICENSE.txt']
    python_license = next((path for path in candidates if path.is_file()), None)
    if python_license is None:
        raise RuntimeError('Python runtime license was not found.')
    shutil.copy2(python_license, notices / 'PYTHON.txt')
    dist = importlib.metadata.distribution('pyinstaller')
    license_file = next(path for path in dist.files if str(path).endswith('licenses/COPYING.txt'))
    shutil.copy2(dist.locate_file(license_file), notices / 'PYINSTALLER.txt')
    shutil.copy2(ROOT / 'README.md', bundle / 'README.md')
    shutil.copy2(ROOT / 'README.en.md', bundle / 'README.en.md')
    shutil.copy2(ROOT / 'DESIGN.md', bundle / 'DESIGN.md')
    shutil.copytree(ROOT / 'docs', bundle / 'docs')
    if (ROOT / 'LICENSE').is_file():
        shutil.copy2(ROOT / 'LICENSE', bundle / 'LICENSE')
    if sys.platform == 'win32':
        (bundle / 'install.cmd').write_bytes(
            b'@echo off\r\n"%~dp0saodem.exe" --install %*\r\n'
            b'set "saodem_install_status=%errorlevel%"\r\n'
            b'echo Press any key to close this window.\r\npause >nul\r\n'
            b'exit /b %saodem_install_status%\r\n')
    else:
        shutil.copy2(ROOT / 'install.sh', bundle / 'install.sh')
        (bundle / 'install.sh').chmod(0o755)
    (bundle / 'START-HERE.txt').write_text(
        'This release includes the Python runtime and native player. No separate Python, Swift, mpv, or ffplay installation is needed.\n'
        'macOS: ./saodem --install\n'
        'Windows: Double-click install.cmd, or run saodem.exe --install.\n'
        'Open a new terminal after installation. Install Claude Code or Codex CLI separately.\n'
        'Each CLI has an intro and loop video. Press Enter/Esc to skip and start the CLI.\n', encoding='utf-8')
    manifest = {'name': 'Saodem', 'platform': name, 'architecture': machine, 'embedded_python': sys.version.split()[0],
                'native_player': sys.platform in ('darwin', 'win32'), 'application': 'claude',
                'applications': list(APPLICATIONS),
                'development_tools': {'pyinstaller': importlib.metadata.version('pyinstaller')}}
    (bundle / 'release.json').write_text(json.dumps(manifest, indent=2) + chr(10))
    if sys.platform == 'darwin':
        audit_macos(bundle)
    args.output.mkdir(parents=True, exist_ok=True)
    archive = Path(shutil.make_archive(str(args.output / ('saodem-' + name + '-' + machine)),
                                      'zip' if sys.platform == 'win32' else 'gztar', root_dir=bundle.parent, base_dir=bundle.name))
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (archive.parent / (archive.name + '.sha256')).write_text(digest + '  ' + archive.name + chr(10))
    print('Standalone archive:', archive)


if __name__ == '__main__':
    main()
