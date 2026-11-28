# 免安装依赖的发行包

v0.4.1 将安装、更新、状态、卸载、帮助和错误提示统一为英文，包内 START-HERE.txt 与 Windows 安装窗口提示也使用英文。更新后需要新开终端；已安装的 v0.4.0 不会因源码修改而自动更新。

用户应下载 GitHub Releases 中对应系统和架构的压缩包，而不是 Code → Download ZIP 的源码包。源码仍需 Python，macOS 原生播放器源码还需 Swift 编译器。

## 使用

- macOS：运行 README 中的 curl 命令；或解压后运行 ./saodem --install，也可运行 ./install.sh。
- Windows：解压后双击 install.cmd，或运行 saodem.exe --install。
- 安装后重新打开终端。卸载使用 saodem --uninstall。
- Claude/Codex CLI 本身需要已安装；发行包提供主题层，不包含这两个工具。

包内包含 Python 运行时和 Claude/Codex 的四个视频。macOS 包内包含预编译的 AVPlayerLayer 播放器，Windows 使用系统 Windows PowerShell/WPF。用户无需安装 Python、Swift/Xcode、FFmpeg、mpv、ffplay、Pillow 或 PowerShell 7。

## 支持范围与验证

首发面向 macOS 12+（Intel/Apple Silicon）和 Windows 10/11 普通桌面版本。Windows 自动注册 PowerShell 配置；在 cmd.exe 中可直接使用 saodem.exe claude。Linux 真视频免依赖播放尚未实现，不在首发包承诺内。

macOS Intel 包已在 Apple Silicon 上通过 Rosetta 验证播放，Intel 实体机上的播放尚未实测。正式 ARM64 包已在 Apple Silicon 本机原生运行，播放器进程 CPU 类型确认为 ARM64；Terminal 中的 Claude/Codex、iTerm 中的 Codex 已通过实际画面变化、主视频转循环、底部/右侧缩放、同桌面遮挡后继续播放及退出检查。ARM64 原生窗口测试还覆盖全屏、隐藏恢复与关闭操作，本轮采用静音播放。

GitHub Actions 已通过 Intel、Apple Silicon 和 Windows 的构建及安装检查；Windows 的两套视频、循环、缩放、最小化恢复、跳过和关闭宿主也已在真实桌面测试窗口中通过。Windows Terminal 的真实终端体验与扬声器声音尚未验证。

当前 macOS 包采用临时签名，未使用 Developer ID 签名或公证；Windows 可执行文件未签名。

升级会保留 config.json，替换内置素材，旧安装目录保留为 .previous-* 备份。卸载只清理当前安装与主题注册，不自动删除旧备份。

## curl 与发行包

curl 下载引导脚本负责识别系统和架构，并从 GitHub Releases 下载对应安装包。它不替代构建过程；免依赖安装依赖于包中已有的 Python 运行时和预编译播放器。

bootstrap.sh/bootstrap.ps1 从 nuomistack/saodem 的最新正式 Release 下载安装包与对应 SHA256 文件，校验通过后执行包内安装器。SAODEM_VERSION 可指定版本标签；下载失败或校验不符时停止安装，临时下载目录会清理。macOS 自动选择 Intel 或 Apple Silicon，包括 Rosetta 环境；Windows 当前提供 x64 包。Linux 和 Windows ARM64 不提供独立包。

install.sh/install.ps1 继续用于本地源码或已解压的发行包。更新时再次运行引导脚本，现有安装器保留用户配置。完整命令见 README。

源码提交和产物分发分开进行：build/、dist/ 已被 Git 忽略；最终压缩包和 SHA-256 校验文件作为 Release 附件分发。

## 开发者构建

Python 3.13：

    python -m pip install -r tools/release-requirements.txt
    python tools/build_release.py
    python tools/smoke_release.py

构建不再生成演示视频，不需要 FFmpeg；PyInstaller 仅用于封装运行时。构建输出 dist/*.tar.gz 或 dist/*.zip 及 SHA-256 文件。

普通源码提交不会自动发布安装包。GitHub workflow_dispatch 可手动构建并生成 Actions 产物；推送 v* 标签会生成包含安装包的 Release 草稿，审核后再公开。Actions 产物用于检查构建结果，公开 Release 附件供用户安装。

## 素材和许可

项目对应源码见 https://github.com/nuomistack/saodem 。发布安装包时，同一 Release 的版本标签和源码压缩包应对应实际构建所用代码，并包含构建脚本及配置。

发行包包含 Claude/Codex 各自的主视频和循环视频，原样复制，不在构建时转码。素材采用 H.264；主视频音轨为 AAC，loop 没有音轨。Windows 使用系统解码能力，实际播放仍需在目标系统验证。

项目代码采用 GNU GPL v3.0（GPL-3.0-only）；包内随附 Python、PyInstaller（含 bootloader exception）、OpenSSL、liblzma、libmpdec 的许可声明。

## Windows 安装包播放验证

Windows 构建步骤完成后，会调用 tools/verify_windows_playback.py：将真实 ZIP 包安装到临时目录，运行安装版诊断，再在真实桌面测试窗口中启动包内 WPF 播放器。测试子进程使用空 PATH，不借助外部 Python、mpv 或 ffplay。

测试检查两套主视频的画面变化、loop 重播、客户区缩放、滚动条预留、最小化恢复、回车跳过及关闭宿主后退出，随后卸载临时安装。截图、日志和 report.json 保存到 build/windows-playback-evidence/，作为独立 Actions 附件 windows-playback-evidence 上传，不混入公开 Release 安装包。

报告区分 passed、failed 和 unavailable。没有可用 Windows 桌面或无法完成渲染时不会标记通过；验证步骤失败会阻止此次构建进入 Release 草稿流程，但已生成的安装包仍可作为 Actions 附件下载检查。

Windows 桌面测试已在 GitHub Windows runner 上通过。此工具静音测试视频渲染，不验证真实扬声器声音；宿主是隔离的测试窗口，也不代替 Windows Terminal 标签栏、真实 CLI 首屏和不同显示设备的人工验证。

在有桌面的 Windows 测试机器上运行：

    python tools/build_release.py
    python tools/verify_windows_playback.py --archive dist/saodem-windows-x86_64.zip

GitHub Windows runner 的桌面及媒体能力需由测试结果确认。如果报告为 unavailable，需要在带桌面的 Windows 云电脑或虚拟机上执行同一工具。
