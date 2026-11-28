"""Exercise release downloads, checksums, installation, and failure cleanup."""
import hashlib
import http.server
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POWERSHELL = os.environ.get('SAODEM_TEST_POWERSHELL') or shutil.which('powershell.exe') or shutil.which('pwsh')


class BootstrapTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix='saodem bootstrap ')
        self.addCleanup(self.directory.cleanup)
        self.folder = Path(self.directory.name)
        self.downloads = self.folder / 'downloads'
        self.downloads.mkdir()
        self.marker = self.folder / 'installed.txt'
        self.requests = []
        self.corrupt_checksum = False
        self.download_failure = False
        self.payload = {}
        executable = b'#!/bin/sh\nprintf \'%s\\n\' "$*" > "$SAODEM_BOOTSTRAP_MARKER"\nexit "$SAODEM_TEST_INSTALL_EXIT"\n'
        for architecture in ('x86_64', 'arm64'):
            stream = io.BytesIO()
            with tarfile.open(fileobj=stream, mode='w:gz') as archive:
                entry = tarfile.TarInfo('saodem/saodem')
                entry.size, entry.mode = len(executable), 0o755
                archive.addfile(entry, io.BytesIO(executable))
            self.payload['saodem-macos-' + architecture + '.tar.gz'] = stream.getvalue()
        if os.name == 'nt' and POWERSHELL:
            binary = self.folder / 'stub.exe'
            script = self.folder / 'compile.ps1'
            script.write_text('''Add-Type -TypeDefinition @'
using System; using System.IO;
public class Installer { public static int Main(string[] args) {
 File.WriteAllText(Environment.GetEnvironmentVariable("SAODEM_BOOTSTRAP_MARKER"), string.Join(" ", args));
 return int.Parse(Environment.GetEnvironmentVariable("SAODEM_TEST_INSTALL_EXIT") ?? "0");
} }
'@ -OutputAssembly $env:SAODEM_TEST_BINARY -OutputType ConsoleApplication
''')
            result = subprocess.run([POWERSHELL, '-NoProfile', '-File', str(script)],
                                    env=dict(os.environ, SAODEM_TEST_BINARY=str(binary)), capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            executable = binary.read_bytes()
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, 'w') as archive:
            entry = zipfile.ZipInfo('saodem/saodem.exe')
            entry.external_attr = 0o100755 << 16
            archive.writestr(entry, executable)
        self.payload['saodem-windows-x86_64.zip'] = stream.getvalue()
        fixture = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                fixture.requests.append(self.path)
                if self.path == '/releases/latest':
                    self.send_response(302)
                    self.send_header('Location', '/releases/tag/v0.4.0')
                    self.end_headers()
                    return
                if self.path == '/releases/tag/v0.4.0':
                    data = b'Latest release'
                elif self.path == '/api/latest':
                    data = json.dumps({'tag_name': 'v0.4.0'}).encode()
                elif self.path.startswith('/releases/download/v0.4.0/'):
                    name = self.path.rsplit('/', 1)[-1]
                    archive_name = name.partition('.sha256')[0]
                    if fixture.download_failure or archive_name not in fixture.payload:
                        self.send_error(404)
                        return
                    data = fixture.payload[archive_name]
                    if name.endswith('.sha256'):
                        digest = '0' * 64 if fixture.corrupt_checksum else hashlib.sha256(data).hexdigest()
                        data = (digest + '  ' + archive_name + '\n').encode()
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header('Content-Type', 'application/json' if self.path == '/api/latest' else 'application/octet-stream')
                self.end_headers()
                self.wfile.write(data)

        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = 'http://127.0.0.1:' + str(server.server_port)
        self.env = dict(os.environ, SAODEM_VERSION='', SAODEM_BOOTSTRAP_MARKER=str(self.marker),
                        SAODEM_TEST_INSTALL_EXIT='0', SAODEM_TEST_RELEASE_URL=self.url,
                        SAODEM_TEST_ARCH='x86_64', SAODEM_TEST_ARM='0',
                        TMPDIR=str(self.downloads), TMP=str(self.downloads), TEMP=str(self.downloads))

    def invoke_shell(self, **environment):
        tools = self.folder / 'tools'
        tools.mkdir(exist_ok=True)
        curl = shutil.which('curl')
        shim = tools / 'curl'
        shim.write_text('#!' + sys.executable + '\n' +
                        'import os,subprocess,sys\n' +
                        'args=[a.replace("https://github.com/nuomistack/saodem",os.environ["SAODEM_TEST_RELEASE_URL"]) for a in sys.argv[1:]]\n' +
                        'result=subprocess.run([' + repr(curl) + ']+args,capture_output=True)\n' +
                        'sys.stdout.buffer.write(result.stdout.replace(os.environ["SAODEM_TEST_RELEASE_URL"].encode(),b"https://github.com/nuomistack/saodem"))\n' +
                        'sys.stderr.buffer.write(result.stderr)\nsys.exit(result.returncode)\n')
        shim.chmod(0o755)
        for name, body in [('uname', 'if [ "$1" = -s ]; then echo Darwin; else echo "$SAODEM_TEST_ARCH"; fi'),
                           ('sysctl', 'echo "$SAODEM_TEST_ARM"')]:
            path = tools / name
            path.write_text('#!/bin/sh\n' + body + '\n')
            path.chmod(0o755)
        return subprocess.run(['sh', str(ROOT / 'bootstrap.sh'), '--apps', 'claude,codex'],
                              env={**self.env, 'PATH': str(tools) + os.pathsep + os.environ['PATH'], **environment},
                              capture_output=True, text=True, timeout=30, check=False)

    def invoke_powershell(self, **environment):
        script = self.folder / 'check.ps1'
        script.write_text('''$ErrorActionPreference = 'Stop'
$env:PROCESSOR_ARCHITECTURE = $env:SAODEM_TEST_WINDOWS_ARCH
$env:PROCESSOR_ARCHITEW6432 = $env:SAODEM_TEST_WINDOWS_NATIVE_ARCH
function Invoke-WebRequest {
 param([switch]$UseBasicParsing, [string]$Uri, [string]$OutFile)
 $url = $Uri.Replace('https://github.com/nuomistack/saodem', $env:SAODEM_TEST_RELEASE_URL)
 Microsoft.PowerShell.Utility\\Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $OutFile
}
function Invoke-RestMethod {
 param([string]$Uri)
 Microsoft.PowerShell.Utility\\Invoke-RestMethod -Uri ($env:SAODEM_TEST_RELEASE_URL + '/api/latest')
}
Invoke-Expression ([IO.File]::ReadAllText($env:SAODEM_TEST_BOOTSTRAP))
''')
        env = {key: value for key, value in self.env.items() if key.upper() != 'PSMODULEPATH'}
        env.update(SAODEM_TEST_WINDOWS_ARCH='AMD64', SAODEM_TEST_WINDOWS_NATIVE_ARCH='',
                   SAODEM_TEST_BOOTSTRAP=str(ROOT / 'bootstrap.ps1'), DOTNET_SYSTEM_GLOBALIZATION_INVARIANT='1')
        env.update(environment)
        return subprocess.run([POWERSHELL, '-NoProfile', '-NonInteractive', '-File', str(script)], env=env,
                              capture_output=True, text=True, timeout=45, check=False)

    def check_success(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(self.marker.read_text().startswith('--install'))
        self.assertEqual(list(self.downloads.glob('saodem-download*')), [])

    def check_rejected(self, result):
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(self.marker.exists())
        self.assertEqual(list(self.downloads.glob('saodem-download*')), [])

    @unittest.skipUnless(os.name == 'posix' and shutil.which('curl'), 'Requires POSIX shell and curl')
    def test_macos_latest_and_rosetta_select_native_architecture(self):
        self.check_success(self.invoke_shell())
        self.assertIn('/releases/latest', self.requests)
        self.assertTrue(any('macos-x86_64.tar.gz' in r for r in self.requests))
        self.check_success(self.invoke_shell(SAODEM_TEST_ARM='1'))
        self.assertTrue(any('macos-arm64.tar.gz' in r for r in self.requests))
        self.assertEqual(self.marker.read_text().strip(), '--install --apps claude,codex')

    @unittest.skipUnless(os.name == 'posix' and shutil.which('curl'), 'Requires POSIX shell and curl')
    def test_macos_pinned_release_and_failure_cleanup(self):
        self.check_success(self.invoke_shell(SAODEM_VERSION='v0.4.0'))
        self.assertNotIn('/releases/latest', self.requests)
        self.marker.unlink()
        self.corrupt_checksum = True
        result = self.invoke_shell(SAODEM_VERSION='v0.4.0')
        self.check_rejected(result)
        self.assertIn('SHA256 mismatch', result.stderr)
        self.corrupt_checksum, self.download_failure = False, True
        self.check_rejected(self.invoke_shell(SAODEM_VERSION='v0.4.0'))
        self.check_rejected(self.invoke_shell(SAODEM_VERSION='v0.4.0/../../bad'))
        self.download_failure = False
        result = self.invoke_shell(SAODEM_VERSION='v0.4.0', SAODEM_TEST_INSTALL_EXIT='7')
        self.assertEqual(result.returncode, 7, result.stdout + result.stderr)
        self.assertEqual(list(self.downloads.glob('saodem-download*')), [])

    @unittest.skipUnless(os.name == 'nt' and POWERSHELL, 'Requires Windows PowerShell')
    def test_windows_latest_and_32bit_shell_on_x64(self):
        self.check_success(self.invoke_powershell())
        self.assertIn('/api/latest', self.requests)
        self.check_success(self.invoke_powershell(SAODEM_TEST_WINDOWS_ARCH='x86', SAODEM_TEST_WINDOWS_NATIVE_ARCH='AMD64'))

    @unittest.skipUnless(os.name == 'nt' and POWERSHELL, 'Requires Windows PowerShell')
    def test_windows_pinned_release_and_failure_cleanup(self):
        self.check_success(self.invoke_powershell(SAODEM_VERSION='v0.4.0'))
        self.assertNotIn('/api/latest', self.requests)
        self.marker.unlink()
        self.corrupt_checksum = True
        result = self.invoke_powershell(SAODEM_VERSION='v0.4.0')
        self.check_rejected(result)
        self.assertIn('SHA256 mismatch', result.stderr)
        self.corrupt_checksum, self.download_failure = False, True
        self.check_rejected(self.invoke_powershell(SAODEM_VERSION='v0.4.0'))
        self.check_rejected(self.invoke_powershell(SAODEM_TEST_WINDOWS_ARCH='ARM64'))
        self.check_rejected(self.invoke_powershell(SAODEM_VERSION='v0.4.0/../../bad'))
        self.download_failure = False
        result = self.invoke_powershell(SAODEM_VERSION='v0.4.0', SAODEM_TEST_INSTALL_EXIT='7')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('exit code 7', result.stderr)
        self.assertEqual(list(self.downloads.glob('saodem-download*')), [])
