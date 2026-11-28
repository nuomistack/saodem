# Saodem 代码阅读指南

## 建议阅读顺序

cli.py → apps.py → intro.py → media_splash.py → 原生播放器 → install.py。

## 入口与命令分流

源码通过 run.py 或 python -m saodem 进入 cli.main()。发行包通过 release_entry.py 进入，先处理安装、卸载和诊断命令，再交给 cli.main()。

apps.py 保存 Claude/Codex 的程序名、参数规则和续聊方式。classify() 返回 direct、intro 或 resume。配置中的 command 支持一个完整路径或参数列表，不按字符拆分路径。

cli.main() 找到官方 CLI，决定是否播放动画。intro.play_on_terminal() 按应用 key 选择视频。播放或跳过后，exec_direct() 把终端交给官方 CLI；视频失败时记录错误并继续启动 CLI。

## Python 播放控制

media_splash.py 根据应用的 meta.json 查找主视频和 loop。默认使用平台原生后端，可显式选择 mpv/ffplay。

_run_interruptible() 管理播放器进程、跳过键、信号和终端模式。POSIX 使用 cbreak 读取单个按键；Windows 读取控制台按键。终端 EOF 或终止信号会结束启动流程并回收播放器。无论正常结束还是异常退出，都会恢复终端模式。

## macOS 原生播放器

- VideoView：视频图层及 contain、cover、stretch 布局；默认 cover。
- applicationDidFinishLaunching()：绑定宿主、创建窗口、准备播放与事件监控。
- blendedSequence()/blendedItem()：主视频主体直接解码原文件，仅在末尾和 loop 首尾合成 150 毫秒叠化；末尾音频同步淡出。
- enqueueLoop()/replenishLoop()：提前准备并持续补充循环队列。
- tick()/syncToTerminal()/applyGeometry()：检查宿主状态并同步位置、尺寸。
- setPresented()/finish()：暂停、静音、恢复与关闭。

preferredOwners() 识别独立终端；SAODEM_OVERLAY_HOST 可指定其他宿主应用。找不到宿主时退出，不创建无归属播放窗口。

## Windows 原生播放器

PlayOverlay.ps1 使用系统 WPF MediaElement。Get-SaodemHostGeometry() 从 Win32 客户区计算位置，按窗口类型预留顶部区域并按 DPI 缩放。计时器跟踪可见性和启动进程；MediaEnded 切换到 loop 并持续重播。当前 Windows 没有叠化。

## 安装与测试

bootstrap.sh/bootstrap.ps1 识别平台与架构，下载正式 Release，校验 SHA256 后调用包内安装器并清理下载目录。install.sh/install.ps1 用于本地源码或完整发行包。

install.py 在 macOS 安装时无窗口预热原生程序，生成 Bash/Zsh、Fish 和 PowerShell hook，保留配置，原子替换安装目录并提供回退备份。

tools/build_release.py 打包四个视频、播放器、Python 运行时和许可。tools/smoke_release.py 在空 PATH 下验证安装、卸载及 CLI 转发。

测试重点：命令分流、信号/终端 EOF、跳过后恢复、shell 参数边界、两套素材的实际叠化与循环、窗口缩放/隐藏、Windows 脚本和 DPI。桌面测试和构建检查分别验证，不能用编译通过替代 Windows GUI 验证。
