# 在 Mac 上使用 PiMux

[English](macos.md) · [在 macOS 上安装](install.zh-CN.md#macos)

在常用终端里运行 PiMux。终端标签页、字体、系统快捷键和外层 shell 仍由原来的终端应用管理。Mac 预览版面向 Apple 芯片和 macOS 15 及以上系统。Intel Mac 尚未验证。

## 从新标签页回到实验

1. 运行 `pimux`。首页分成**当前设备、常用服务器、添加与管理**。在**全部服务器**找已有的 SSH 别名，按 `p` 收藏。也可以按 `a` [直接添加地址](hosts.zh-CN.md#添加第一台服务器)。按 `L` 切换语言。
2. 选中机器按 `Enter`，顶部会显示 **SSH** 和服务器名。按 `/` 搜会话名、项目路径或程序。搜索时按 `Tab` 保留结果，`Esc` 还原选择。
3. 按 `Enter` 直接进入会话，`→` 先选分屏，`g` 看这台机器的资源。只有一块时，在会话行按 `v` 或 `-`，再按 `Enter` 进入新分屏。进入后，如果底栏有 [PiMux 分屏按钮](shortcuts.zh-CN.md)，点击就能继续分屏。点**离开**或按列表显示的前缀键再按 `d`，保留正在运行的程序。
4. 回到列表后，按 `Esc` 退一级，或按 `b` 回首页。再连一台，按 `G` 比较空闲显存。要同时操作两台机器，可以多开一个终端标签页。

下次启动会高亮上次成功连接的服务器，按回车才会重连。卡片上的 `●` 表示已连接，`▌` 表示你当前选中的目标。进入服务器后，可以[通过工作目录区分会话](hosts.zh-CN.md#从会话卡片认出项目)。

用 `i` 看[跳板、Tailscale 与端口转发](networking.zh-CN.md)。找不到已有会话时，在服务器行或会话页按 `s` 切换 tmux 套接字。

## 等待连接时

选中的服务器会留在原位。**正在连接**包含经过跳板机和 SSH 认证的时间。遇到首次连接提示，先向管理员核对指纹。需要你确认或输入口令时，动效会暂停。看到**正在读取会话**，说明 SSH 已连通，PiMux 在等远端返回会话列表。按 `Ctrl-C` 可取消这次连接。

等待约 300 毫秒后，选中的服务器下方会出现[连接时间线](networking.zh-CN.md#读懂连接时间线)，条尾的小箭头跟随当前进度。连上后按 `i` 或点击**连接耗时**即可回看。关闭动效后仍可按 `i` 看结果。

标题旁的标记会自行停下。进入列表后可以马上移动、搜索或打开会话。首页或服务器列表按 `M` 可[设置终端动效](troubleshooting.zh-CN.md#终端动效)。

## 回到 Mac 本机

在首页选**本机 Mac**，或在没有搜索时按 `Tab`。在本机会话管理器按 `b` 回首页。切换过程中，已有的 SSH 连接会保留，网络中断仍可能导致掉线。选中服务器按 `d` 可以单独断开，在首页按 `q` 退出管理器。

要单独打开本机管理器，运行 `pimux local`。用 `pimux -n notes` 进入名为 notes 的本机会话。运行 `pimux home local` 改为启动时直接进入本机，`pimux home auto` 恢复 Mac 默认首页。

- 在支持这些快捷键的终端里，照常用 `⌘T` 新建标签页、`⌘V` 粘贴。进入本机 PiMux 窗口后，先按下并松开 `Ctrl-a`，再按 `y` 复制目录。用 `pimux doctor --clipboard` 验证终端是否支持 OSC 52。按 `Ctrl-a` 再按 `]` 可粘贴 tmux 缓冲区。
- `pimux gpu` 查看本机 Apple GPU 信息。使用率取决于驱动提供的指标。查看 Linux 显卡请在对应服务器上按 `g`。
- 在服务器列表按 `o` 打开 Mac 本机的代理设置。服务器进程使用自己的环境，需要为远程程序单独配置代理。

## Homebrew 预览版

如果希望固定到仓库配方指定的提交，可以使用 Homebrew。配方使用单独的 Python 环境和 Homebrew 提供的 Bash、tmux、ncurses、Python 3.14，保留原有 shell 启动文件。信任第三方软件源前可以先[阅读配方](../Formula/pimux-preview.rb)。

```sh
brew tap 2-mo/pimux https://github.com/2-mo/pimux
brew trust --formula 2-mo/pimux/pimux-preview
brew install 2-mo/pimux/pimux-preview
pimux
```

已安装过的用户先运行 `brew update`，再运行 `brew upgrade 2-mo/pimux/pimux-preview`。较早的 beta.2 配方只提供远程快照，升级后请用 `command -v pimux` 和 `pimux doctor` 核对。卸载用 `brew uninstall 2-mo/pimux/pimux-preview`。另见[打包与升级说明](../packaging/homebrew/README.md)。

如果依旧打开旧版，运行 `type -a pimux`，再比较 `"$(brew --prefix 2-mo/pimux/pimux-preview)/bin/pimux" doctor` 和 `pimux doctor`。先把希望使用的版本放到 PATH 前面，核对后再决定是否删除其他版本。

## 使用已有运行环境

从审阅过的源码安装时，请准备 Bash 5.1+、tmux 3.2+、Python 3.10+、curl、系统 OpenSSH、ssh-keygen、infocmp 和 `tmux-256color` 终端描述。把 `PIMUX_BASH` 设为新版 Bash 的绝对路径，把 tmux 加到 PATH，在源码目录执行 `bash scripts/setup-tmux.sh`。安装脚本可以在本机用户目录下载 uv。它会把 Bash 路径保存在 `~/.config/pimux/shell.conf`，保留已有的运行环境设置。系统的 Bash 3.2 可以启动引导脚本。

开发者可用 Xcode 命令行工具单独编译固定版本的环境。请选一个新建、可长期保留、路径没有空格和逗号的目录。

```sh
python3 scripts/build-macos-runtime.py "$HOME/.local/share/pimux-build"
export PIMUX_BASH="$HOME/.local/share/pimux-build/prefix/bin/bash"
export PATH="$HOME/.local/share/pimux-build/prefix/bin:$PATH"
bash scripts/setup-tmux.sh
```

已有安装仍依赖这个目录时请保留它。日常安装推荐使用 [Mac 引导脚本](install.zh-CN.md#macos)或上面的配方。
