# Saodem

[简体中文](README.md) | [English](README.en.md)

给 Claude Code 和 Codex CLI 增加各自的开场与循环动画。

Saodem 是独立的终端包装层，不修改官方 CLI。视频使用系统播放器。动画结束或跳过后，官方 CLI 直接接管终端。

## 一键安装

macOS（Intel / Apple Silicon）：

~~~sh
curl -fsSL https://raw.githubusercontent.com/nuomistack/saodem/main/bootstrap.sh | sh
~~~

Windows x64，在 PowerShell 中运行：

~~~powershell
irm https://raw.githubusercontent.com/nuomistack/saodem/main/bootstrap.ps1 | iex
~~~

脚本下载最新正式 Release，验证 SHA256 后安装到用户目录，不需要管理员权限，也不安装系统 Python、Swift 或第三方播放器。Claude Code / Codex CLI 本身需要已安装。安装完成后新开终端，运行 claude 或 codex。

更新时再次运行同一条安装命令，已有配置会保留。查看状态和卸载：

~~~sh
saodem --status
saodem --uninstall
~~~

指定版本时设置 SAODEM_VERSION，例如 macOS：

~~~sh
curl -fsSL https://raw.githubusercontent.com/nuomistack/saodem/main/bootstrap.sh | SAODEM_VERSION=v0.4.0 sh
~~~

Windows：

~~~powershell
$env:SAODEM_VERSION = 'v0.4.0'
irm https://raw.githubusercontent.com/nuomistack/saodem/main/bootstrap.ps1 | iex
Remove-Item Env:SAODEM_VERSION
~~~

## 源码与发行包

GitHub 仓库保存源码，GitHub Releases 分发可以直接运行的发行包。两者都属于本项目，但用户安装时通常只需要发行包。

| 内容 | 用途 | 用户是否需要编译 |
|---|---|---|
| 仓库源码 / Code → Download ZIP | 阅读、修改和开发 | 源码模式需要 Python；macOS 播放器需要 Swift 编译器 |
| Release 安装包 | 日常安装和使用，包含 Python 运行时、播放器及四个视频 | 不需要 |
| curl 下载引导脚本 | 识别系统与架构，下载并安装对应 Release 包 | 不需要；脚本使用预先构建的发行包 |

构建产物是生成的可执行程序、运行时和安装包。例如 macOS Intel 包为 saodem-macos-x86_64.tar.gz，Apple Silicon 包为 saodem-macos-arm64.tar.gz，Windows x64 包为 saodem-windows-x86_64.zip。

一键安装流程为：下载引导脚本 → 选择正式 Release 与架构 → 下载并校验 → 解压安装。构建在 GitHub Actions 中完成，用户不需要自行构建。bootstrap.sh/bootstrap.ps1 下载发行包；install.sh/install.ps1 用于本地源码或已解压的发行包。

build/ 是构建过程中的临时目录，dist/ 保存最终发行包及校验文件。这两个目录已被 Git 忽略，通常不提交到源码仓库；最终安装包通过 GitHub Releases 分发。

## 下载使用

也可以从 [GitHub Releases](https://github.com/nuomistack/saodem/releases) 手动下载对应系统和架构的发行包：

- macOS：解压后运行 `./saodem --install` 或 `./install.sh`。
- Windows：双击 `install.cmd`，或运行 `saodem.exe --install`。

发行包包含 Python 运行时。macOS 包含预编译的 AVPlayer 播放器；Windows 使用系统 Windows PowerShell/WPF。无需另装 Python、Swift、FFmpeg、mpv 或 ffplay。Claude/Codex CLI 本身需要已安装。

安装后新开终端，运行 `claude` 或 `codex`。也可以直接使用：

```sh
saodem claude
saodem codex
saodem splash
saodem preview claude
saodem preview codex
saodem --status
saodem --uninstall
```

源码 ZIP 不包含独立运行时。源码需要 Python 3.8+，macOS 视频播放还需要 Swift 编译器：

```sh
cd saodem
./install.sh
python3 run.py claude
python3 -m saodem preview claude
python3 -m saodem preview codex
```

## 动画与终端

视频窗口跟随启动它的终端，保留标题栏和右侧滚动条。默认保持视频比例并铺满内容区，随窗口大小自动缩放；窗口比例不一致时裁切部分画面。鼠标进入边缘时透传给终端，保留原生缩放操作。双击视频或按 Enter、Esc、空格、q 跳过。

macOS 原生播放不使用 AppleScript，也不请求屏幕录制授权。其他应用遮挡终端时视频继续播放；最小化或隐藏终端时暂停，恢复后继续。宿主进程退出时关闭播放器。快速拖动时，两个独立窗口仍可能短暂不同步。

Claude 和 Codex 自动选择各自的主视频与 loop 视频。主视频完整播放一次，随后循环播放 loop；按 Enter、Esc、空格、q 或双击跳过后进入 CLI。循环期间不会自动超时。主视频带声音，当前 loop 素材无音轨。

帮助、非交互调用和 `SAODEM=off` 直接转发给 CLI。

macOS 对 Terminal、iTerm、Ghostty、kitty、WezTerm、Alacritty 和 Warp 提供宿主识别；其他终端可用 SAODEM_OVERLAY_HOST 指定应用名称。内嵌编辑器的终端面板不提供自动定位。Windows 支持经典控制台和 Windows Terminal；自定义顶部区域可用 SAODEM_OVERLAY_TITLEBAR 调整。

## 平台验证状态

- macOS Intel 包：已在 Apple Silicon 上通过 Rosetta 验证播放、循环、叠化、CLI 接管和 Terminal/iTerm 窗口操作；Intel runner 的构建及安装检查通过。Intel 实体机上的播放尚未实测。
- Apple Silicon：正式 ARM64 包已在本机原生运行，进程 CPU 类型确认为 ARM64；Terminal 中的 Claude/Codex、iTerm 中的 Codex 已通过实际截图帧变化、主视频转循环、底部/右侧缩放、同桌面遮挡后继续播放及退出检查。ARM64 原生窗口测试还覆盖全屏、隐藏恢复与关闭操作。本轮视频检查采用静音播放。
- Windows：GitHub Windows runner 上已通过真实安装包的画面、循环、缩放、最小化恢复、回车跳过和关闭宿主检查。使用隔离测试窗口、静音运行，未验证真实 Windows Terminal 和扬声器声音；当前没有叠化。
- 其他 macOS 独立终端：已提供识别规则及宿主覆盖设置，未安装的终端尚未实测。
- Linux：可选外部 mpv/ffplay，不提供免依赖原生发行包。

macOS 安装时会无窗口预热原生程序，主视频主体直接解码原文件，仅在末尾和 loop 首尾进行 150 毫秒叠化。首次加载仍受系统及文件缓存影响；重复运行更快不能单独证明真正的冷启动性能。

## 设置

| 变量 | 作用 |
|---|---|
| `SAODEM=off` | 跳过主题，直接运行 CLI |
| `SAODEM_SOUND=off` | 关闭视频声音 |
| `SAODEM_MOTION=reduce` | 跳过视频 |
| `SAODEM_INLINE=off` | 跳过视频 |
| `SAODEM_VIDEO_FIT=contain/cover/stretch` | 完整显示 / 铺满裁切 / 拉伸；默认 cover |
| `SAODEM_OVERLAY=swift/wpf/mpv/ffplay` | 指定播放后端，macOS/Windows 默认系统原生；兼容后端需自行安装 |
| `SAODEM_OVERLAY_SCROLLBAR_WIDTH` | 右侧预留宽度；原生默认系统宽度，兼容后端默认 17 像素；隐藏滚动条时设为 0 |
| `SAODEM_OVERLAY_TITLEBAR` | 顶部预留高度；iTerm 有顶部标签栏时可设为 52，Windows 按 DPI 缩放 |
| `SAODEM_HOME` | 安装和配置目录，默认 `~/.saodem` |

在 `~/.saodem/config.json` 中保存 CLI 路径和参数。视频按启动的应用自动选择，无需设置角色：

```json
{"apps": {"claude": {"command": ["/path/to/claude"], "args": []}}}
```

默认安装检测旧的 `~/.pixel-cli-theme`，保留配置并替换旧 shell 注册，不重新导入旧角色素材。旧目录保留用于回退；显式设置 `SAODEM_HOME` 时不自动迁移。旧环境变量请改为上述 `SAODEM` 名称。

Windows 播放验证会保存截图和 JSON 报告。运行环境没有可用桌面时会明确标记 unavailable；静音视频验证不代表扬声器声音或 Windows Terminal 的全部体验已经验证。详见发行说明。

## 开发与阅读代码

```sh
python3 -m unittest discover -s tests
SAODEM_GUI_TESTS=off python3 -m unittest discover -s tests
```

macOS 窗口测试需要桌面会话与 Swift；Windows 专属测试需要 Windows PowerShell/WPF。

- [代码阅读指南](docs/CODE_GUIDE.md)：从入口到播放器、循环与退出。
- [设计说明](DESIGN.md)：运行流程与平台边界。
- [发行说明](docs/RELEASES.md)：构建、平台限制和素材许可。

## 许可与来源

Saodem 代码版权所有 © 2026 Saodem contributors，采用 GNU GPL v3.0（GPL-3.0-only），详见 [LICENSE](LICENSE)。

当前四个视频由项目作者提供，发行包原样包含 Claude/Codex 主视频和循环视频。
