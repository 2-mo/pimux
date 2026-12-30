# PiMux

在终端里选服务器、看空闲显存、回到正在跑实验的分屏。可以在 Linux 上直接管理本机会话，也可以从 Mac 同时管理多台服务器。

[中文官网](https://2-mo.github.io/pimux/zh/) · [快速上手](quickstart.zh-CN.md) · [快捷键](shortcuts.zh-CN.md) · [English](../README.md)

![PiMux 服务器列表与实验会话，当前选中日志分屏](screenshots/servers-zh.svg)

## 安装

以下命令安装 **main 分支当前版本**。[Linux 稳定版](https://github.com/2-mo/pimux/releases/latest) 单独发布。如果要使用下文的多服务器界面，请安装 main 或更新后的 [Homebrew 预览版](macos.zh-CN.md)。

### macOS

已用 Homebrew 安装 `pimux-preview` 时，直接运行 `brew update && brew upgrade 2-mo/pimux/pimux-preview` 更新。如果仍然打开旧版，用 `type -a pimux` 查看命令顺序。

建议使用 Apple 芯片、macOS 15 或更高版本，先安装 Git 和 [Homebrew](https://brew.sh/)。在交互终端里安装完成后，会直接打开服务器列表。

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
| 运行 `pimux`，按 `/` 搜已有的 SSH 别名。 | 运行 `pimux` 浏览，或用 `pimux -n vision` 开始一个项目。 |
| `Enter` 连接，再按 `/` 搜会话、目录或程序。 | 按 `/` 查找分屏，`d` 预览，`Enter` 进入。 |
| `g` 查看当前机器资源，`G` 对比已连接的服务器。 | 先按 `Ctrl-a` 并松开，再按 `g` 查看本机 GPU。 |
| `Enter` 进入。离开时用远端的 tmux 快捷键，通常是 `Ctrl-b` 后按 `d`。 | `Ctrl-a` 后按 `d` 离开，运行 `pimux -n vision` 回到原会话。 |

两端均可用 `pimux local` 或 `pimux hosts manage` 指定入口。用 `pimux home local`、`pimux home servers` 或 `pimux home auto` 设置首页。按 `L` 切换服务器页语言，或运行 `pimux language zh`、`pimux language en`。

浏览列表只读取本地配置，连接使用系统 OpenSSH。远程工作区需要 Linux、Python 3.10+、tmux 3.2+ 和已核实的 SSH 主机密钥。远端辅助代码在内存中运行。离开会话后程序继续在服务器上运行，关闭共享会话则会结束所有客户端正在使用的程序。

## 使用指南

- [完成第一次连接](quickstart.zh-CN.md) 与[本机会话和工具](guide.zh-CN.md)
- [管理远程服务器](hosts.zh-CN.md) 与[排查跳板机、Tailscale 和隧道](networking.zh-CN.md)
- [多机科研工作流](research.zh-CN.md) 与 [Agent 后台操作](agents.zh-CN.md)
- [安装异常、断线与会话消失排查](troubleshooting.zh-CN.md)

[更新记录](CHANGELOG.md) · [开发验证](development.md) · [Apache-2.0](../LICENSE)
