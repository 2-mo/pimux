# 安装与更新

[English](install.md) · [第一次使用](quickstart.zh-CN.md)

在你打开终端的电脑上安装 PiMux。用 Mac 管理 Linux 服务器时，远端只需要满足 SSH、Python 和 tmux 等条件。如果希望登录 Linux 后也有 PiMux 的主题、快捷键和本机仪表盘，再在服务器上安装一份。

## 选择安装渠道

| 渠道 | 适合的场景 | 如何更新 |
| --- | --- | --- |
| 当前 main | 在 macOS 或 Linux 使用本站介绍的新功能 | `pimux update` 跟随 main |
| [Homebrew 预览版](macos.zh-CN.md#homebrew-预览版) | 希望使用 Homebrew 管理固定版本的 Mac 安装 | `brew upgrade 2-mo/pimux/pimux-preview` |
| [Linux 正式版](https://github.com/2-mo/pimux/releases/latest) | 使用最近发布的稳定压缩包 | 重新运行正式版安装脚本 |
| 指定源码 | 需要固定到自己审阅过的提交 | 从选定的源码目录重新安装 |

新功能先进入 main。即使版本号接近，已发布的版本也可能缺少本文中的命令。用 `pimux doctor` 核对实际执行文件、安装渠道和提交号。建议同一台机器上的同一个账号只用一种安装方式。

## macOS

已安装 `pimux-preview` 时，直接[升级 Homebrew 配方](macos.zh-CN.md#homebrew-预览版)，避免在同一台电脑上重复安装。

建议使用搭载 Apple 芯片、运行 macOS 15 或更高版本的 Mac。准备好 Git 和 [Homebrew](https://brew.sh/)，在终端、iTerm2 等应用里用自己的账号运行。命令会把引导脚本保存到当前目录。如果这里已有 `install-pimux.sh`，请换到空目录。也可以先阅读下载的脚本，再执行第二行。

```sh
curl -fsSL https://raw.githubusercontent.com/2-mo/pimux/main/install-macos.sh -o install-pimux.sh &&
  bash install-pimux.sh
```

脚本会拉取 main、打印提交号，并用 Homebrew 安装 Bash、tmux、ncurses、Python 3.14 和 uv。交互终端里安装结束会打开 PiMux。想跳过这一步，在 `bash install-pimux.sh` 前加 `PIMUX_NO_OPEN=1`。详见 [Mac 使用指南](macos.zh-CN.md)。

## Linux

使用普通账号，准备好 Bash、Git 和 curl。要使用本站的功能，请保留 `--main`。

```sh
curl -fsSL https://raw.githubusercontent.com/2-mo/pimux/main/install.sh -o install-pimux.sh &&
  bash install-pimux.sh --main
```

希望安装稳定版时，去掉 `--main`，运行 `bash install-pimux.sh`。脚本会下载 Linux 发行包，按发布页提供的校验和检查 SHA-256，需要 `tar` 和 `sha256sum`。不要用 `sudo` 运行整个安装脚本。

主要验证环境是 Ubuntu 24.04、Bash 5.2 和 tmux 3.4。需要 Python 3.10+、tmux 3.2+、`tmux-256color` 终端描述、coreutils、grep、sed、util-linux、iproute2、OpenSSH 客户端和 curl。Bash 4.2 能通过启动版本检查，完整交互仍建议使用较新的 Bash。在 Debian 和 Ubuntu 上，脚本会先列出 apt 变更，征得确认再执行。权限不足时把屏幕上的软件包命令交给管理员。其他发行版请先备齐依赖。

## 验证安装

安装后打开新终端。脚本安装也可以直接在当前终端运行以下命令。

```sh
export PATH="$HOME/.local/bin:$PATH"
command -v pimux
pimux doctor
pimux
```

首次启动时，Mac 首页可选本机和常用服务器，也能直接添加机器。Linux 打开本机会话管理器。用 `pimux home servers` 或 `pimux home local` 固定首页，`pimux home auto` 恢复平台默认值。只改本次启动可运行 `PIMUX_HOME_VIEW=local pimux`。在 PiMux 工作区内执行 `pimux` 则打开当前工作区的管理器。

升级后遇到“未知命令”时，用 `type -a pimux` 检查顺序，排在最前面的命令会生效。如果用脚本安装，比较 `"$HOME/.local/bin/pimux" doctor` 和 `pimux doctor` 的结果。如果不同，在 shell 启动文件中把选定的安装目录放到 PATH 前面。脚本会提示其他同名程序的位置，并保留已有文件。

## 文件与终端设置

- 用户脚本把入口放在 `~/.local/bin/pimux`，运行环境放在 `~/.local/share/pimux`，设置放在 `~/.config/pimux`。Python 依赖由 uv 按锁文件安装。Linux 按需安装 Starship，Mac 可以复用已有的 Starship。
- 想自行管理 PATH，在 Mac 用 `PIMUX_SKIP_PATH=1 bash install-pimux.sh`，Linux 在此基础上加 `--main`。否则脚本会在支持的 Bash 和 Zsh 启动文件里追加命令搜索路径，修改前备份，升级时保留用户改动过的托管文件。
- 默认本机 tmux 套接字为 `pimux`。原有 tmux 会话留在原来的套接字上。参见[已有的 tmux 会话](guide.zh-CN.md)。

## 升级时保留任务

从本站脚本安装后用 `pimux update`。旧版如果还没有记录安装渠道，先按选定的方式重新安装一次。Homebrew 使用上面的升级命令。如果想安装自己审阅过的提交，备齐环境后在相应源码目录运行 `bash scripts/setup-tmux.sh`。

更新磁盘上的程序后，已有 tmux 服务进程仍可能是旧版。PiMux 遇到不兼容的运行中服务会保留它，等重要任务结束再安排迁移。用 `pimux reload` 重载兼容的设置，打开新窗口启用新的 shell 集成。重载会保留程序。

## 卸载

脚本安装用 `pimux uninstall`，Homebrew 用 `brew uninstall 2-mo/pimux/pimux-preview`。脚本只删除托管的启动入口，保留设置、运行环境、备份、PATH 条目和正在运行的会话。仍需要 PiMux 快捷键时请先保留入口。卸载不会撤销服务器上的公钥授权，详见[公钥授权与恢复](hosts.zh-CN.md#确认写入公钥)。
