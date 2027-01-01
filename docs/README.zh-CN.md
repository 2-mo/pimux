# PiMux

在终端里选服务器、看空闲显存、回到正在跑实验的分屏。可以在 Linux 上直接管理本机会话，也可以从 Mac 同时管理多台服务器。

[中文官网](https://2-mo.github.io/pimux/zh/) · [快速上手](quickstart.zh-CN.md) · [快捷键](shortcuts.zh-CN.md) · [English](../README.md)

![PiMux 首页，可选本机会话、两台常用服务器，也能直接添加服务器](screenshots/servers-zh.svg)

## 安装

以下命令安装 **main 分支当前版本**。[Linux 稳定版](https://github.com/2-mo/pimux/releases/latest) 单独发布。如果要使用下文的多服务器界面，请安装 main 或更新后的 [Homebrew 预览版](macos.zh-CN.md)。

### macOS

已用 Homebrew 安装 `pimux-preview` 时，直接运行 `brew update && brew upgrade 2-mo/pimux/pimux-preview` 更新。如果仍然打开旧版，用 `type -a pimux` 查看命令顺序。

建议使用 Apple 芯片、macOS 15 或更高版本，先安装 Git 和 [Homebrew](https://brew.sh/)。在交互终端安装完成后，会直接打开首页。

```sh
curl -fsSL https://raw.githubusercontent.com/2-mo/pimux/main/install-macos.sh -o install-pimux.sh &&
  bash install-pimux.sh
```

### Linux

需要 Git 和 Bash。安装器会检查终端依赖，在修改 apt 软件包前征求确认。

```sh
curl -fsSL https://raw.githubusercontent.com/2-mo/pimux/main/install.sh -o install-pimux.sh &&
  bash install-pimux.sh --main
```

重新打开终端，或执行 `export PATH="$HOME/.local/bin:$PATH"`。依赖、启动文件改动、稳定版、升级和卸载方式见[安装指南](install.zh-CN.md)。

## 开始工作

| 在 Mac 上 | 在 Linux 服务器上 |
| --- | --- |
| 运行 `pimux`，选本机、常用服务器或**全部服务器**。 | 运行 `pimux` 浏览，或用 `pimux -n vision` 开始一个项目。 |
| 按 `p` 收藏 SSH 别名，或按 `a` [手动添加服务器](hosts.zh-CN.md)。 | 按 `/` 查找分屏，`d` 预览，`Enter` 进入。 |
| 按 `Enter` 连接，`/` 搜索，`→` 查看分屏，`g` 看资源。 | 先按 `Ctrl-a` 并松开，再按 `g` 查看本机 GPU。 |
| `Enter` 进入。只有一个分屏时，在会话行按 `v` 就能在旁边开一个。 | 点**离开**或按 `Ctrl-a` 再按 `d`，用 `pimux -n vision` 回到原会话。 |

**进入 PiMux 工作区后**，点底栏的**左右分屏**或**上下分屏**，新终端会沿用当前目录。点**放大**专注一块，点**还原**回到原布局。可点击底栏需要由 PiMux 管理的 tmux 3.4 及以上版本，终端需允许鼠标上报。tmux 3.2 起可用[键盘操作](shortcuts.zh-CN.md)。原生远端 tmux 沿用自己的按键，通常按 `Ctrl-b` 再按 `d` 离开。

首页用 `●` 标出已连接的服务器。`▌` 和底色标出当前选中的目标。[会话卡片](hosts.zh-CN.md#从会话卡片认出项目)显示活动分屏的程序和工作目录。会话多时自动切回单行列表。

按 `Esc` 逐层返回，`b` 回首页切换机器，`G` 对比已连接机器的显存。按 `Tab` 打开本机会话时，首页会保留 SSH 连接。

连接慢时，看[连接时间线](networking.zh-CN.md#读懂连接时间线)就能知道正在等哪一步。连上后按 `i` 可以回看。首页按 `M` 可开关动效。运行 `pimux motion off` 后仍有文字进度和耗时详情。

两端均可用 `pimux local` 或 `pimux hosts manage --home` 指定入口。用 `pimux home local`、`pimux home servers` 或 `pimux home auto` 设置首页。按 `L` 切换服务器页语言，或运行 `pimux language zh`、`pimux language en`。

浏览列表只读取本地配置，连接使用系统 OpenSSH。远程工作区需要 Linux、Python 3.10+、tmux 3.2+ 和已核实的 SSH 主机密钥。远端辅助代码在内存中运行。离开会话后程序继续在服务器上运行，关闭共享会话则会结束所有客户端正在使用的程序。

## 使用指南

- [完成第一次连接](quickstart.zh-CN.md) 与[本机会话和工具](guide.zh-CN.md)
- [管理远程服务器](hosts.zh-CN.md) 与[排查跳板机、Tailscale 和隧道](networking.zh-CN.md)
- [多机科研工作流](research.zh-CN.md) 与 [Agent 后台操作](agents.zh-CN.md)
- [安装异常、断线与会话消失排查](troubleshooting.zh-CN.md)

[更新记录](CHANGELOG.md) · [开发验证](development.md) · [Apache-2.0](../LICENSE)
