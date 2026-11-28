# Verify the installed WPF player in a real Windows desktop window.
param(
  [Parameter(Mandatory=$true)][string]$PlayerScript,
  [Parameter(Mandatory=$true)][string]$Intro,
  [Parameter(Mandatory=$true)][string]$Loop,
  [Parameter(Mandatory=$true)][string]$OutputDirectory,
  [Parameter(Mandatory=$true)][string]$Application,
  [ValidateSet('host','key')][string]$CloseMethod = 'host',
  [double]$IntroSeconds = 10.04,
  [double]$LoopSeconds = 4.27
)
$ErrorActionPreference = 'Stop'
$report = @{ desktop_interactive=[Environment]::UserInteractive; windows_version=[Environment]::OSVersion.VersionString; audio_muted=$true; application=$Application; status='running'; audio_verified=$false; terminal_ui_verified=$false; host='WinForms test window'; close_method=$CloseMethod; checks=@(); screenshots=@() }
$form = $null
$player = $null
$exitCode = 1
$reportFile = Join-Path $OutputDirectory ($Application + '-' + $CloseMethod + '-report.json')
try {
  if (-not [Environment]::UserInteractive) {
    $report.status = 'unavailable'
    throw 'The Windows runner has no interactive desktop.'
  }
  Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class SaodemPlaybackHost {
  [StructLayout(LayoutKind.Sequential)] public struct Rect { public int Left, Top, Right, Bottom; }
  [StructLayout(LayoutKind.Sequential)] public struct Point { public int X, Y; }
  public delegate bool WindowCallback(IntPtr h, IntPtr parameter);
  [DllImport("user32.dll")] public static extern bool SetProcessDpiAwarenessContext(IntPtr context);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [DllImport("user32.dll")] public static extern bool EnumWindows(WindowCallback callback, IntPtr parameter);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out Rect rect);
  [DllImport("user32.dll")] public static extern bool GetClientRect(IntPtr h, out Rect rect);
  [DllImport("user32.dll")] public static extern bool ClientToScreen(IntPtr h, ref Point point);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern uint GetDpiForWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern void keybd_event(byte key, byte scan, uint flags, UIntPtr extra);
  public static IntPtr FindPlayerWindow(int processId) {
    IntPtr found = IntPtr.Zero;
    EnumWindows(delegate(IntPtr h, IntPtr p) {
      uint pid; GetWindowThreadProcessId(h, out pid);
      if (pid == processId && IsWindowVisible(h)) { found = h; return false; }
      return true;
    }, IntPtr.Zero);
    return found;
  }
}
"@
  try {
    if (-not [SaodemPlaybackHost]::SetProcessDpiAwarenessContext([IntPtr](-4))) { [void][SaodemPlaybackHost]::SetProcessDPIAware() }
  } catch { [void][SaodemPlaybackHost]::SetProcessDPIAware() }
  Add-Type -AssemblyName System.Windows.Forms, System.Drawing
  $area = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea
  if ($area.Width -lt 600 -or $area.Height -lt 450) {
    $report.status = 'unavailable'
    throw 'The desktop is too small to capture the test player.'
  }
  $form = New-Object System.Windows.Forms.Form
  $form.Text = 'Saodem playback validation'
  $form.StartPosition = 'Manual'
  $form.Location = New-Object System.Drawing.Point ($area.Left+20), ($area.Top+20)
  $form.ClientSize = New-Object System.Drawing.Size ([Math]::Min(900, $area.Width-100)), ([Math]::Min(540, $area.Height-120))
  $form.TopMost = $true
  $form.Show()
  $form.Activate()
  [System.Windows.Forms.Application]::DoEvents()
  $start = New-Object System.Diagnostics.ProcessStartInfo
  $start.FileName = Join-Path $env:SystemRoot 'System32/WindowsPowerShell/v1.0/powershell.exe'
  $start.Arguments = '-NoProfile -NonInteractive -STA -ExecutionPolicy Bypass -File "' + $PlayerScript + '" -Path "' + $Intro + '" -HostHandle ' + $form.Handle.ToInt64() + ' -WatchPid ' + $PID
  $start.UseShellExecute = $false
  $start.CreateNoWindow = $true
  $start.RedirectStandardOutput = $true
  $start.RedirectStandardError = $true
  $start.EnvironmentVariables['PATH'] = ''
  $start.EnvironmentVariables['SAODEM_OVERLAY_LOOP'] = $Loop
  $start.EnvironmentVariables['SAODEM_OVERLAY_TITLEBAR'] = '0'
  $start.EnvironmentVariables['SAODEM_OVERLAY_SCROLLBAR_WIDTH'] = '15'
  $start.EnvironmentVariables['SAODEM_SOUND'] = 'off'
  $start.EnvironmentVariables['SAODEM_VIDEO_FIT'] = 'cover'
  $player = [System.Diagnostics.Process]::Start($start)
  function Wait-Until([scriptblock]$Condition, [double]$Seconds, [string]$Failure) {
    $limit = [DateTime]::UtcNow.AddSeconds($Seconds)
    while ([DateTime]::UtcNow -lt $limit) {
      [System.Windows.Forms.Application]::DoEvents()
      if (& $Condition) { return }
      if ($player.HasExited) { throw ('Player exited early: ' + $player.StandardError.ReadToEnd()) }
      Start-Sleep -Milliseconds 40
    }
    throw $Failure
  }
  function Wait-Playback([double]$Seconds) {
    $limit = [DateTime]::UtcNow.AddSeconds($Seconds)
    while ([DateTime]::UtcNow -lt $limit) {
      [System.Windows.Forms.Application]::DoEvents()
      if ($player.HasExited) { throw ('Player exited during playback: ' + $player.StandardError.ReadToEnd()) }
      Start-Sleep -Milliseconds 40
    }
  }
  function Get-Frame([string]$Name) {
    $rect = New-Object SaodemPlaybackHost+Rect
    if (-not [SaodemPlaybackHost]::GetWindowRect($script:playerWindow, [ref]$rect)) { throw 'Player bounds are unavailable.' }
    $bitmap = New-Object System.Drawing.Bitmap ($rect.Right-$rect.Left), ($rect.Bottom-$rect.Top)
    $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
    $small = New-Object System.Drawing.Bitmap 64, 36
    $sample = [System.Drawing.Graphics]::FromImage($small)
    try {
      $graphics.CopyFromScreen($rect.Left, $rect.Top, 0, 0, $bitmap.Size)
      $sample.DrawImage($bitmap, 0, 0, 64, 36)
      $bytes = New-Object byte[] (64*36*3)
      $energy = 0; $index = 0
      for ($y=0; $y -lt 36; $y++) {
        for ($x=0; $x -lt 64; $x++) {
          $color = $small.GetPixel($x, $y)
          foreach ($channel in @($color.R, $color.G, $color.B)) {
            $bytes[$index++] = $channel
            $energy += $channel
          }
        }
      }
      $hash = [System.Security.Cryptography.SHA256]::Create()
      try { $fingerprint = [BitConverter]::ToString($hash.ComputeHash($bytes)) }
      finally { $hash.Dispose() }
      if ($Name) {
        $path = Join-Path $OutputDirectory ($Application + '-' + $CloseMethod + '-' + $Name + '.png')
        $bitmap.Save($path, [System.Drawing.Imaging.ImageFormat]::Png)
        $report.screenshots += $path
      }
      return @{ hash=$fingerprint; brightness=$energy/$bytes.Length }
    } finally { $sample.Dispose(); $small.Dispose(); $graphics.Dispose(); $bitmap.Dispose() }
  }
  Wait-Until { $script:playerWindow = [SaodemPlaybackHost]::FindPlayerWindow($player.Id); $script:playerWindow -ne [IntPtr]::Zero } 15 'Player window did not appear.'
  Wait-Playback 0.3
  Wait-Until { (Get-Frame '').brightness -gt 8 } 15 'No decoded video appeared on the desktop.'
  $first = Get-Frame 'intro'
  $openingHashes = @($first.hash)
  for ($i=0; $i -lt 4; $i++) { Wait-Playback 0.7; $openingHashes += (Get-Frame '').hash }
  if (@($openingHashes | Select-Object -Unique).Count -lt 2) { throw 'Opening video did not update its displayed frames.' }
  $report.opening_frame_hashes = $openingHashes
  $report.checks += 'opening_video_rendered_and_animated'
  if ($CloseMethod -eq 'key') {
    [void][SaodemPlaybackHost]::SetForegroundWindow($script:playerWindow)
    Wait-Until { [SaodemPlaybackHost]::GetForegroundWindow() -eq $script:playerWindow } 3 'Player could not receive keyboard input.'
    [SaodemPlaybackHost]::keybd_event(13, 0, 0, [UIntPtr]::Zero)
    [SaodemPlaybackHost]::keybd_event(13, 0, 2, [UIntPtr]::Zero)
    $limit = [DateTime]::UtcNow.AddSeconds(4)
    while (-not $player.HasExited -and [DateTime]::UtcNow -lt $limit) {
      [System.Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 40
    }
    if (-not $player.HasExited) { throw 'Enter did not dismiss the player.' }
    $report.checks += 'enter_dismisses_player'
  } else {
    Wait-Playback ($IntroSeconds+$LoopSeconds+1)
    $loopHashes = @()
    for ($i=0; $i -lt 5; $i++) {
      $frame = Get-Frame ('loop-' + $i)
      if ($frame.brightness -le 8) { throw 'Loop displayed a black frame.' }
      $loopHashes += $frame.hash
      Wait-Playback 0.7
    }
    if (@($loopHashes | Select-Object -Unique).Count -lt 2) { throw 'Loop video froze instead of animating.' }
    $report.loop_frame_hashes = $loopHashes
    $report.checks += 'loop_rendered_and_repeated'
    foreach ($size in @(@(500,500), @(800,350))) {
      $form.ClientSize = New-Object System.Drawing.Size ([Math]::Min($size[0],$area.Width-100)), ([Math]::Min($size[1],$area.Height-120))
      Wait-Until {
        $hostRect = New-Object SaodemPlaybackHost+Rect
        $origin = New-Object SaodemPlaybackHost+Point
        $actual = New-Object SaodemPlaybackHost+Rect
        [void][SaodemPlaybackHost]::GetClientRect($form.Handle,[ref]$hostRect)
        [void][SaodemPlaybackHost]::ClientToScreen($form.Handle,[ref]$origin)
        [void][SaodemPlaybackHost]::GetWindowRect($script:playerWindow,[ref]$actual)
        $scrollbar = [Math]::Ceiling(15*[SaodemPlaybackHost]::GetDpiForWindow($form.Handle)/96)
        [Math]::Abs($actual.Left-$origin.X) -le 2 -and [Math]::Abs($actual.Top-$origin.Y) -le 2 -and
          [Math]::Abs(($actual.Right-$actual.Left)-($hostRect.Right-$scrollbar)) -le 2 -and
          [Math]::Abs(($actual.Bottom-$actual.Top)-$hostRect.Bottom) -le 2
      } 3 'Video window did not follow client-area resizing.'
    Wait-Playback 0.3
    if ((Get-Frame ('resize-' + $size[0])).brightness -le 8) { throw 'Resize replaced the video with a black surface.' }
    }
    $report.checks += 'client_area_resize_and_scrollbar'
    $form.WindowState = 'Minimized'
    Wait-Until { -not [SaodemPlaybackHost]::IsWindowVisible($script:playerWindow) } 3 'Minimized host retained the player window.'
    $form.WindowState = 'Normal'
    $form.Activate()
    Wait-Until { [SaodemPlaybackHost]::IsWindowVisible($script:playerWindow) } 3 'Restoring host did not restore the player.'
    $report.checks += 'minimize_restore'
    $form.Close()
    $limit = [DateTime]::UtcNow.AddSeconds(4)
    while (-not $player.HasExited -and [DateTime]::UtcNow -lt $limit) {
      [System.Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 40
    }
    if (-not $player.HasExited) { throw 'Closing host did not stop the player.' }
  }
  if ($player.ExitCode -ne 0) { throw ('Player failed: ' + $player.StandardError.ReadToEnd()) }
  if ($CloseMethod -eq 'host') { $report.checks += 'host_close_stops_player' }
  $report.status = 'passed'
  $exitCode = 0
} catch {
  if ($report.status -eq 'unavailable') { $exitCode = 78 } else { $report.status = 'failed' }
  $report.error = $_.Exception.Message
  [Console]::Error.WriteLine($report.error)
} finally {
  if ($player -and -not $player.HasExited) { $player.Kill(); [void]$player.WaitForExit(3000) }
  if ($player) { $player.Dispose() }
  if ($form) { $form.Close(); $form.Dispose() }
  $report | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $reportFile -Encoding UTF8
}
exit $exitCode
