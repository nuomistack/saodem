# Saodem 设计说明

Saodem 为 Claude Code 和 Codex CLI 提供启动动画，不修改官方 CLI。Python 运行时代码只使用标准库。

## 启动流程

shell hook → cli.main → 查找真实 CLI → 判断启动方式。

- 帮助、非交互调用及 SAODEM=off：直接运行官方 CLI。
- 新会话：主视频播放一次，然后持续循环 loop；用户跳过后运行官方 CLI。
- 续聊：跳过开场，直接运行官方 CLI。

macOS/Linux 使用 exec 替换包装进程，官方 CLI 接管输入、输出、信号和缩放。Windows 使用同一控制台启动子进程并返回退出码。没有额外 PTY 或字符动画层。

## 视频与宿主窗口

macOS 使用 CoreGraphics 定位窗口、AppKit 管理无边框窗口、AVPlayerLayer 显示画面。AVQueuePlayer 提前准备后续片段；系统视频合成接口在主视频与 loop、loop 首尾处加入 150 毫秒叠化。素材文件保持不变。

Windows 使用系统 Windows PowerShell/WPF MediaElement，Win32 读取客户区、DPI 和窗口状态。经典控制台的原生标题栏由客户区坐标排除；Windows Terminal 的自定义顶部区域单独预留。Windows 当前没有叠化。

默认按比例铺满内容区，保留标题栏和右侧滚动条；比例不一致时裁切画面。最小化或隐藏宿主时暂停并静音，恢复后继续。遮挡宿主时继续播放，关闭宿主或启动进程时关闭播放器。

macOS 跟随频率为拖动时 240Hz、静止时 60Hz；Windows 为 8 毫秒一次。跨进程窗口更新无法保证同一帧完成。

Linux 可选 mpv/ffplay，只采用初始位置；免依赖 Linux 原生播放不在发行包支持范围内。内嵌编辑器终端面板无法仅凭顶层窗口信息可靠定位。

## 安装与发行

安装目录默认 ~/.saodem。安装器保留配置，采用临时目录替换，旧安装保留为备份；shell 配置仅加载 hook。

PyInstaller 封装 Python 运行时，macOS 构建时编译原生播放器，Windows 使用系统播放能力。源码安装需要 Python，独立发行包无需额外安装 Python、Swift、FFmpeg 或第三方播放器。
