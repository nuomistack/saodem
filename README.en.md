# Saodem

[简体中文](README.md) | [English](README.en.md)

Animated intros and looping visuals for Claude Code and Codex CLI.

Saodem wraps the official CLIs without modifying them. Videos play through the operating system's media APIs. Skip the animation to hand the terminal over to the official CLI.

## Install

macOS (Intel / Apple Silicon):

~~~sh
curl -fsSL https://raw.githubusercontent.com/nuomistack/saodem/main/bootstrap.sh | sh
~~~

Windows x64, in PowerShell:

~~~powershell
irm https://raw.githubusercontent.com/nuomistack/saodem/main/bootstrap.ps1 | iex
~~~

The script downloads the latest published release, verifies its SHA256 checksum, and installs it in your user directory. Administrator privileges are not required. It does not install system Python, Swift, or an external media player. Install Claude Code or Codex CLI separately.

Open a new terminal after installation, then run claude or codex.

Run the same installation command to update. Your configuration is preserved. To check installation status or uninstall:

~~~sh
saodem --status
saodem --uninstall
~~~

To install a specific version on macOS:

~~~sh
curl -fsSL https://raw.githubusercontent.com/nuomistack/saodem/main/bootstrap.sh | SAODEM_VERSION=v0.4.0 sh
~~~

On Windows:

~~~powershell
$env:SAODEM_VERSION = 'v0.4.0'
irm https://raw.githubusercontent.com/nuomistack/saodem/main/bootstrap.ps1 | iex
Remove-Item Env:SAODEM_VERSION
~~~

## Source and release packages

The repository contains source code. [GitHub Releases](https://github.com/nuomistack/saodem/releases) contains standalone packages for everyday use.

| Download | Purpose | Requirements |
|---|---|---|
| Repository source / Code → Download ZIP | Read, modify, or develop the project | Python; Swift compiler for macOS video playback |
| Release package | Install and use Saodem | No compilation or additional runtime installation |
| Installation bootstrap script | Select, download, verify, and install a release | Uses the operating system's existing tools |

Packages include the Python runtime, player, and four videos:

- macOS Intel: saodem-macos-x86_64.tar.gz
- macOS Apple Silicon: saodem-macos-arm64.tar.gz
- Windows x64: saodem-windows-x86_64.zip

Installation downloads an existing package. It does not trigger a GitHub Actions build. Actions builds the packages when the maintainer runs the workflow or pushes a version tag.

bootstrap.sh/bootstrap.ps1 download release packages. install.sh/install.ps1 install a local source checkout or an extracted package. build/ contains temporary build files; dist/ contains archives and checksums. Both directories are excluded from Git.

## Manual installation and usage

Download the package for your platform from GitHub Releases:

- macOS: extract it, then run ./saodem --install or ./install.sh.
- Windows: extract it, then double-click install.cmd or run saodem.exe --install.

The macOS package includes a compiled AVPlayer helper. Windows uses the built-in Windows PowerShell and WPF MediaElement. Python, Swift, FFmpeg, mpv, ffplay, and PowerShell 7 do not need to be installed separately.

After opening a new terminal, run claude or codex. You can also use:

~~~sh
saodem claude
saodem codex
saodem splash
saodem preview claude
saodem preview codex
saodem --status
saodem --uninstall
~~~

A source checkout requires Python 3.8 or later and, for macOS video playback, the Swift compiler:

~~~sh
cd saodem
./install.sh
python3 run.py claude
python3 -m saodem preview claude
python3 -m saodem preview codex
~~~

## Animation and terminal behavior

Each CLI has its own intro and loop video. The intro plays once, then the loop repeats until you press Enter, Esc, Space, or q, or double-click the video. The official CLI starts after you skip. There is no playback timeout. Intros include audio; the current loop videos do not.

The video window follows its terminal, leaving the title bar and right scrollbar visible. It preserves the video aspect ratio and fills the content area by default, cropping when the proportions differ. It resizes with the terminal and passes edge interactions through for native window resizing.

macOS playback uses no AppleScript and requests no screen-recording permission. Playback continues when another app covers the terminal, pauses when the terminal is minimized or hidden, and resumes when restored. Closing the host stops playback. Rapid dragging can briefly leave the two windows out of sync.

Help requests, noninteractive calls, and SAODEM=off go directly to the official CLI.

macOS provides host detection for Terminal, iTerm, Ghostty, kitty, WezTerm, Alacritty, and Warp. Set SAODEM_OVERLAY_HOST to identify another standalone terminal. Embedded editor terminal panels are not positioned automatically. Windows supports classic console windows and Windows Terminal; SAODEM_OVERLAY_TITLEBAR adjusts the custom header inset.

## Platform verification

- macOS Intel package: playback, loops, crossfades, CLI handoff, and Terminal/iTerm window operations have been tested through Rosetta on Apple Silicon. Builds and installation checks pass on an Intel runner. Playback on a physical Intel Mac has not been tested.
- Apple Silicon: the published ARM64 package has been run natively on this machine, with the player process CPU type confirmed as ARM64. Claude/Codex in Terminal and Codex in iTerm passed screenshot frame-change, intro-to-loop, bottom/right resize, same-desktop occlusion, and exit checks. Native ARM64 window tests also cover fullscreen, hide/restore, and close handling. This playback verification used muted audio.
- Windows: the real package has passed video rendering, looping, resizing, minimize/restore, Enter dismissal, and host-close checks on a GitHub Windows runner. Tests use an isolated window and muted audio. Actual Windows Terminal behavior and speaker output have not been verified. Windows currently has no crossfade.
- Other macOS terminals: host rules and overrides are available; terminals not installed on the test machine have not been tested.
- Linux: optional mpv/ffplay playback is available; no standalone native package is provided.

macOS installation warms up the player without opening a window. Most of the intro decodes directly from the original file; only the intro ending and loop boundaries use a 150 ms crossfade. First-load performance still depends on system and file caches.

## Configuration

| Variable | Behavior |
|---|---|
| SAODEM=off | Skip Saodem and run the official CLI |
| SAODEM_SOUND=off | Mute video audio |
| SAODEM_MOTION=reduce | Skip video |
| SAODEM_INLINE=off | Skip video |
| SAODEM_VIDEO_FIT=contain/cover/stretch | Show the full video / fill and crop / stretch; default: cover |
| SAODEM_OVERLAY=swift/wpf/mpv/ffplay | Select the player; native by default on macOS/Windows; external backends require separate installation |
| SAODEM_OVERLAY_SCROLLBAR_WIDTH | Reserve space on the right; native players use the system width, external backends default to 17 pixels; set to 0 for a hidden scrollbar |
| SAODEM_OVERLAY_TITLEBAR | Top inset; use 52 for an iTerm top tab bar if needed; Windows scales it with DPI |
| SAODEM_HOME | Installation and configuration directory; default: ~/.saodem |

Store CLI paths and arguments in ~/.saodem/config.json. Video selection follows the CLI automatically:

~~~json
{"apps": {"claude": {"command": ["/path/to/claude"], "args": []}}}
~~~

The default installer detects an older ~/.pixel-cli-theme installation, preserves its configuration, and replaces the old shell registration. It does not import retired media. The old directory remains available for rollback. Setting SAODEM_HOME explicitly disables automatic migration. Replace old environment variables with the SAODEM names above.

Windows playback tests save screenshots and JSON reports. A missing desktop is reported as unavailable, not passed. Muted video tests do not verify audio output or the full Windows Terminal experience.

## Development

~~~sh
python3 -m unittest discover -s tests
SAODEM_GUI_TESTS=off python3 -m unittest discover -s tests
~~~

macOS window tests require a desktop session and Swift. Windows-specific tests require Windows PowerShell/WPF.

Additional documentation is currently in Simplified Chinese:

- [Code guide](docs/CODE_GUIDE.md): entry points, players, looping, and shutdown.
- [Design](DESIGN.md): execution flow and platform boundaries.
- [Release guide](docs/RELEASES.md): builds, verification, limitations, and licensing.

## License and media

Copyright © 2026 Saodem contributors. Code is licensed under GNU GPL v3.0 (GPL-3.0-only); see [LICENSE](LICENSE).

The project author supplied the four Claude/Codex intro and loop videos. Release packages include the original files without transcoding.
