"""PowerShell parsing, native declarations, geometry, and real hook forwarding."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import install as installer

ROOT = Path(__file__).resolve().parents[1]
POWERSHELL = os.environ.get('SAODEM_TEST_POWERSHELL') or shutil.which('powershell.exe') or shutil.which('pwsh')


@unittest.skipUnless(POWERSHELL, 'Requires PowerShell for script verification')
class PowerShellTest(unittest.TestCase):
    def invoke(self, script, env):
        return subprocess.run([POWERSHELL, '-NoProfile', '-NonInteractive', '-File', str(script)],
                              env=dict(os.environ, DOTNET_SYSTEM_GLOBALIZATION_INVARIANT='1', **env),
                              capture_output=True, text=True, timeout=45)

    def test_native_declarations_and_geometry(self):
        source = (ROOT / 'saodem/assets/PlayOverlay.ps1').read_text()
        functions = 'function Get-SaodemScrollbarWidth' + source.split('function Get-SaodemScrollbarWidth', 1)[1].split('$geometry = Get-SaodemHostGeometry', 1)[0]
        functions = functions.replace('SaodemWindowHost', 'SaodemGeometryFixture')
        fixture = '''using System; using System.Text;
public static class SaodemGeometryFixture {
    public struct Rect { public int Left, Top, Right, Bottom; }
    public struct Point { public int X, Y; }
    public static string ClassName = "ConsoleWindowClass";
    public static int Style = 0;
    public static bool GetClientRect(IntPtr h, out Rect r) { r = new Rect { Right=800, Bottom=600 }; return true; }
    public static bool ClientToScreen(IntPtr h, ref Point p) { p.X=100; p.Y=200; return true; }
    public static uint GetDpiForWindow(IntPtr h) { return 192; }
    public static int GetClassName(IntPtr h, StringBuilder b, int size) { b.Append(ClassName); return b.Length; }
    public static int GetWindowLong(IntPtr h, int index) { return Style; }
}'''
        if sys.platform != 'win32':
            fixture += 'namespace System.Windows { public static class SystemParameters { public static double VerticalScrollBarWidth = 17; } }'
        with tempfile.TemporaryDirectory() as folder:
            native, mock, script = (Path(folder) / name for name in ('native.cs', 'fixture.cs', 'check.ps1'))
            playback_native = Path(folder) / 'playback-native.cs'
            playback_source = (ROOT / 'tools/windows_playback_check.ps1').read_text()
            playback_native.write_text(playback_source.split('Add-Type -TypeDefinition @"', 1)[1].split('"@', 1)[0])
            native.write_text(source.split('Add-Type -TypeDefinition @"', 1)[1].split('"@', 1)[0])
            mock.write_text(fixture)
            script.write_text('''$ErrorActionPreference = 'Stop'
$tokens = $null; $errors = $null
foreach ($path in @($env:SAODEM_SCRIPT, $env:SAODEM_INSTALL_SCRIPT, $env:SAODEM_PLAYBACK_SCRIPT, $env:SAODEM_BOOTSTRAP_SCRIPT)) {
  [void][System.Management.Automation.Language.Parser]::ParseFile($path, [ref]$tokens, [ref]$errors)
  if ($errors.Count) { throw ($errors | Out-String) }
}
Add-Type -Path $env:SAODEM_NATIVE
Add-Type -Path $env:SAODEM_PLAYBACK_NATIVE
Add-Type -Path $env:SAODEM_FIXTURE
if ($env:OS -eq 'Windows_NT') { Add-Type -AssemblyName PresentationFramework }
$hostWindow = [IntPtr]1
$env:SAODEM_OVERLAY_SCROLLBAR_WIDTH = '15'
$env:SAODEM_OVERLAY_TITLEBAR = ''
''' + functions + '''
$geometry = Get-SaodemHostGeometry
if ($geometry.Top -ne 200 -or $geometry.Width -ne 770 -or $geometry.Height -ne 600) { throw 'Classic console client geometry failed' }
[SaodemGeometryFixture]::ClassName = 'CASCADIA_HOSTING_WINDOW_CLASS'
$geometry = Get-SaodemHostGeometry
if ($geometry.Top -ne 280 -or $geometry.Height -ne 520) { throw 'Windows Terminal DPI header failed' }
$env:SAODEM_OVERLAY_TITLEBAR = '0'
$env:SAODEM_OVERLAY_SCROLLBAR_WIDTH = '0'
$geometry = Get-SaodemHostGeometry
if ($geometry.Top -ne 200 -or $geometry.Width -ne 800) { throw 'Geometry overrides failed' }
$env:SAODEM_OVERLAY_SCROLLBAR_WIDTH = '15'
[SaodemGeometryFixture]::Style = 0x200000
if ((Get-SaodemHostGeometry).Width -ne 800) { throw 'Native scrollbar was subtracted twice' }
Write-Output 'PASS'
''')
            result = self.invoke(script, {'SAODEM_SCRIPT': str(ROOT / 'saodem/assets/PlayOverlay.ps1'),
                                         'SAODEM_INSTALL_SCRIPT': str(ROOT / 'install.ps1'),
                                         'SAODEM_BOOTSTRAP_SCRIPT': str(ROOT / 'bootstrap.ps1'),
                                         'SAODEM_NATIVE': str(native), 'SAODEM_FIXTURE': str(mock),
                                         'SAODEM_PLAYBACK_SCRIPT': str(ROOT / 'tools/windows_playback_check.ps1'),
                                         'SAODEM_PLAYBACK_NATIVE': str(playback_native)})
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('PASS', result.stdout)

    def test_hook_ignores_inherited_environment_guard_and_preserves_arguments(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder) / "CLI Tools' folder"
            home.mkdir()
            (home / 'run.py').write_text('import sys,json; print(json.dumps(sys.argv[1:]))')
            with patch.object(installer, 'HOME', home), patch.object(installer, 'FROZEN', False):
                installer.write_hooks(['claude', 'codex'], [sys.executable])
            script = home / 'check.ps1'
            script.write_text(". $env:SAODEM_HOOK\ncodex 'hello world' 'literal $() & ;' '--model' 'test'\n")
            result = self.invoke(script, {'SAODEM_HOOK': str(home / installer.HOOK_PS1), 'SAODEM_LOADED': '1'})
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), ['codex', 'hello world', 'literal $() & ;', '--model', 'test'])
