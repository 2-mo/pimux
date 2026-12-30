# 在 Mac 上使用 PiMux

[English](macos.md) · [在 macOS 上安装](install.zh-CN.md#macos)

在常用的终端里运行 PiMux。首次打开先选服务器，终端标签页、字体、系统快捷键和外层 shell 仍由原来的终端应用管理。Mac 预览版面向 Apple 芯片和 macOS 15 及以上系统。Intel Mac 尚未验证。

## 从新标签页回到实验

1. 运行 `pimux`，按 `/` 输入服务器名的一部分。没有看到服务器时，先[添加 SSH 别名](hosts.zh-CN.md#添加第一台服务器)。搜索时按 `Tab` 保留结果再使用字母快捷键，按 `Esc` 则恢复原来的选择。
2. 选中服务器后按 `Enter`。连上后可以按会话名、项目路径或前台命令搜索。按 `→` 展开分屏。小窗口里按 `←` 逐级退回服务器列表。
3. 选中会话按 `g` 看资源，直接按 `Enter` 就能进入该会话。进去以后按远端 tmux 的前缀键再按 `d` 离开，默认一般是 `Ctrl-b` 后按 `d`。
4. 想比较两台机器，按 `←` 回到服务器列表，再连接一台，按 `G` 查看。想同时工作，可以多开终端标签页。

下次启动会选中上次成功连接的服务器，按回车才会重连。按 `p` 置顶常用主机，按 `i` 看[跳板、Tailscale 与端口转发](networking.zh-CN.md)。找不到已有会话时，先选中已连接的服务器，按 `s` 切换 tmux 套接字。

## 回到 Mac 本机

在服务器列表按 `Tab` 关闭当前管理器的远程连接，打开本机列表。也可以另开标签页运行 `pimux local`。运行 `pimux -n notes` 进入名为 notes 的本机会话。想让首页一直显示本机，运行 `pimux home local`，用 `pimux home auto` 恢复 Mac 默认入口。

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
