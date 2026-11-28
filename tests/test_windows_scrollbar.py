"""Windows native scrollbar geometry and PowerShell syntax checks."""
import base64
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'saodem/assets/PlayOverlay.ps1'


@unittest.skipUnless(sys.platform == 'win32' and shutil.which('powershell.exe'),
                     'Requires Windows PowerShell and WPF')
class WindowsScrollbarTest(unittest.TestCase):
    def test_syntax_and_dpi_scaled_scrollbar_width(self):
        source = SCRIPT.read_text()
        function = source.split('function Get-SaodemScrollbarWidth', 1)[1].split('function Get-SaodemHostGeometry', 1)[0]
        script = """
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationFramework
$tokens = $null
$errors = $null
[void][System.Management.Automation.Language.Parser]::ParseFile($env:SAODEM_TEST_SCRIPT, [ref]$tokens, [ref]$errors)
if ($errors.Count) { throw ($errors | Out-String) }
""" + 'function Get-SaodemScrollbarWidth' + function + """
$env:SAODEM_OVERLAY_SCROLLBAR_WIDTH = '15'
if ((Get-SaodemScrollbarWidth 96) -ne 15 -or (Get-SaodemScrollbarWidth 192) -ne 30) { throw 'DPI scaling failed' }
$env:SAODEM_OVERLAY_SCROLLBAR_WIDTH = '0'
if ((Get-SaodemScrollbarWidth 192) -ne 0) { throw 'Hidden scrollbar retains a gap' }
$env:SAODEM_OVERLAY_SCROLLBAR_WIDTH = '-5'
if ((Get-SaodemScrollbarWidth 96) -ne 0) { throw 'Negative inset was accepted' }
$env:SAODEM_OVERLAY_SCROLLBAR_WIDTH = 'NaN'
if ((Get-SaodemScrollbarWidth 96) -le 0) { throw 'Invalid width has no native fallback' }
"""
        encoded = base64.b64encode(script.encode('utf-16le')).decode('ascii')
        result = subprocess.run(
            [shutil.which('powershell.exe'), '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
            env=dict(os.environ, SAODEM_TEST_SCRIPT=str(SCRIPT)), capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
