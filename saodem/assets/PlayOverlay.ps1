# Native WPF video playback with terminal-window tracking.
param(
  [Parameter(Mandatory = $true)][string]$Path,
  [long]$HostHandle = 0,
  [int]$WatchPid = 0
)
$ErrorActionPreference = 'Stop'
Add-Type -TypeDefinition @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public static class SaodemWindowHost {
    [StructLayout(LayoutKind.Sequential)] public struct Rect { public int Left, Top, Right, Bottom; }
    [StructLayout(LayoutKind.Sequential)] public struct Point { public int X, Y; }
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] public static extern bool SetProcessDpiAwarenessContext(IntPtr context);
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern bool GetClientRect(IntPtr h, out Rect r);
    [DllImport("user32.dll")] public static extern bool ClientToScreen(IntPtr h, ref Point p);
    [DllImport("user32.dll")] public static extern bool IsWindow(IntPtr h);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll")] public static extern int GetWindowLong(IntPtr h, int index);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetClassName(IntPtr h, StringBuilder name, int size);
    [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int w, int height, uint flags);
    [DllImport("user32.dll")] public static extern uint GetDpiForWindow(IntPtr h);
}
"@
try {
  if (-not [SaodemWindowHost]::SetProcessDpiAwarenessContext([IntPtr](-4))) {
    [void][SaodemWindowHost]::SetProcessDPIAware()
  }
} catch { [void][SaodemWindowHost]::SetProcessDPIAware() }
$hostWindow = if ($HostHandle) { [IntPtr]$HostHandle } else { [SaodemWindowHost]::GetForegroundWindow() }
if (-not [SaodemWindowHost]::IsWindow($hostWindow)) { exit 1 }
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase

function Get-SaodemScrollbarWidth([double]$Dpi = 96) {
  $logicalWidth = [System.Windows.SystemParameters]::VerticalScrollBarWidth
  $configured = 0.0
  if ([double]::TryParse($env:SAODEM_OVERLAY_SCROLLBAR_WIDTH,
      [System.Globalization.NumberStyles]::Float, [System.Globalization.CultureInfo]::InvariantCulture,
      [ref]$configured) -and -not [double]::IsNaN($configured) -and -not [double]::IsInfinity($configured)) {
    $logicalWidth = [Math]::Max(0, [Math]::Min(80, $configured))
  }
  return [int][Math]::Ceiling($logicalWidth * $Dpi / 96)
}

function Get-SaodemHostGeometry {
  $rect = New-Object SaodemWindowHost+Rect
  $origin = New-Object SaodemWindowHost+Point
  if (-not [SaodemWindowHost]::GetClientRect($hostWindow, [ref]$rect) -or
      -not [SaodemWindowHost]::ClientToScreen($hostWindow, [ref]$origin)) { return $null }
  $dpi = [Math]::Max(96, [SaodemWindowHost]::GetDpiForWindow($hostWindow))
  $name = New-Object System.Text.StringBuilder 128
  [void][SaodemWindowHost]::GetClassName($hostWindow, $name, $name.Capacity)
  $caption = if ($name.ToString() -eq 'ConsoleWindowClass') { 0 } elseif ($name.ToString() -like '*CASCADIA*') { 40 } else { 32 }
  $configured = 0.0
  if ([double]::TryParse($env:SAODEM_OVERLAY_TITLEBAR,
      [System.Globalization.NumberStyles]::Float, [System.Globalization.CultureInfo]::InvariantCulture,
      [ref]$configured) -and -not [double]::IsNaN($configured) -and -not [double]::IsInfinity($configured)) {
    $caption = [Math]::Max(0, [Math]::Min(120, $configured))
  }
  $caption = [int][Math]::Min($caption * $dpi / 96, [Math]::Max(0, $rect.Bottom - 1))
  $scrollbar = if (([SaodemWindowHost]::GetWindowLong($hostWindow, -16) -band 0x200000) -ne 0) { 0 } else { Get-SaodemScrollbarWidth $dpi }
  return @{ Left=$origin.X; Top=$origin.Y+$caption; Width=[Math]::Max(1, $rect.Right-$scrollbar); Height=[Math]::Max(1, $rect.Bottom-$caption) }
}

$geometry = Get-SaodemHostGeometry
if (-not $geometry) { exit 1 }
$watcher = if ($WatchPid -gt 0) { [System.Diagnostics.Process]::GetProcessById($WatchPid) } else { $null }
$window = New-Object System.Windows.Window
$window.WindowStyle = 'None'
$window.ResizeMode = 'NoResize'
$window.ShowActivated = $false
$window.ShowInTaskbar = $false
$window.Background = 'Black'
$window.Left = $geometry.Left
$window.Top = $geometry.Top
$window.Width = $geometry.Width
$window.Height = $geometry.Height
$interop = New-Object System.Windows.Interop.WindowInteropHelper -ArgumentList $window
$interop.Owner = $hostWindow

$media = New-Object System.Windows.Controls.MediaElement
$media.LoadedBehavior = 'Manual'
$media.UnloadedBehavior = 'Close'
$media.Stretch = if ($env:SAODEM_VIDEO_FIT -eq 'stretch') { 'Fill' } elseif ($env:SAODEM_VIDEO_FIT -eq 'contain') { 'Uniform' } else { 'UniformToFill' }
$media.Source = [Uri]$Path
$volume = if ($env:SAODEM_SOUND -match '^(0|off|no|false)$') { 0 } else { 1 }
$media.Volume = $volume
$media.VerticalAlignment = if ($media.Stretch -eq 'Uniform') { 'Bottom' } else { 'Stretch' }
$canvas = New-Object System.Windows.Controls.Grid
$canvas.ClipToBounds = $true
[void]$canvas.Children.Add($media)
$window.Content = $canvas
function Update-SaodemVideoSize {
  if ($media.Stretch -eq 'Uniform' -and $media.NaturalVideoWidth -gt 0 -and $media.NaturalVideoHeight -gt 0) {
    $media.Height = [Math]::Min($canvas.ActualHeight, $canvas.ActualWidth * $media.NaturalVideoHeight / $media.NaturalVideoWidth)
  } else { $media.Height = [double]::NaN }
}
$media.Add_MediaOpened({ Update-SaodemVideoSize })
$canvas.Add_SizeChanged({ Update-SaodemVideoSize })
$window.Add_MouseDown({ param($sender, $event) if ($event.ClickCount -ge 2) { $window.Close() } })
$window.Add_KeyDown({
    param($sender, $event)
    if ($event.Key -in @('Escape', 'Space', 'Return', 'Q')) { $window.Close() }
  })
$script:loopStarted = $false
$loopPath = $env:SAODEM_OVERLAY_LOOP
$media.Add_MediaEnded({
    if (-not $loopPath -or -not (Test-Path -LiteralPath $loopPath)) { $window.Close(); return }
    if (-not $script:loopStarted) {
      $script:loopStarted = $true
      $media.Source = [Uri]$loopPath
    } else { $media.Position = [TimeSpan]::Zero }
    $media.Play()
  })
$media.Add_MediaFailed({
    param($sender, $event)
    [Console]::Error.WriteLine("saodem-player: media failed: $($event.ErrorException.Message)")
    $window.Close()
  })
$window.Add_Loaded({ $media.Play() })
$timer = New-Object System.Windows.Threading.DispatcherTimer
$timer.Interval = [TimeSpan]::FromMilliseconds(8)
$timer.Add_Tick({
    if (-not [SaodemWindowHost]::IsWindow($hostWindow) -or ($watcher -and $watcher.HasExited)) {
      $media.Volume = 0
      $media.Pause()
      $window.Close()
      return
    }
    if ([SaodemWindowHost]::IsIconic($hostWindow) -or -not [SaodemWindowHost]::IsWindowVisible($hostWindow)) {
      $media.Volume = 0
      $media.Pause()
      $window.Hide()
      return
    }
    if (-not $window.IsVisible) { $window.Show(); $media.Volume = $volume; $media.Play() }
    $geometry = Get-SaodemHostGeometry
    if ($geometry -and $interop.Handle -ne [IntPtr]::Zero) {
      [void][SaodemWindowHost]::SetWindowPos($interop.Handle, [IntPtr]::Zero,
          $geometry.Left, $geometry.Top, $geometry.Width, $geometry.Height, 0x14)
    }
  })
$window.Add_Closed({
    $timer.Stop()
    $media.Volume = 0
    $media.Close()
    if ($watcher) { $watcher.Dispose() }
  })
$timer.Start()
$application = New-Object System.Windows.Application
[void]$application.Run($window)
