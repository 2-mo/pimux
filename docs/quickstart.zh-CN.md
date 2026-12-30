# 第一次进入会话

[English](quickstart.md) · [安装 PiMux](install.zh-CN.md)

打开一个新终端，试着启动一个每五秒报时的程序，离开后再回来检查它是否一直运行。如果已有名为 `first-run` 的会话，请换一个新名字。

## 从 Mac 开始

1. 运行 `pimux`。列表来自 SSH 配置和已保存的 PiMux 主机。按 `L` 切换中英文，按 `Tab` 转到本机。
2. 按 `/` 输入 SSH 别名，按 `Enter` 连接。想先看连接路径，可以用方向键选中服务器，按 `i`。
3. 连上后按 `n`，输入 `first-run`，按 `Enter` 创建，再按一次 `Enter` 进入。如果已有会话没出现，按 `←` 回到服务器行，按 `s` 查看原生 tmux 套接字。
4. 在刚进入的远端会话里执行下文的报时命令。服务器需要 Python 和 tmux，无需预装 PiMux。

不记得按键时，在服务器或会话行按 `:` 或 `Ctrl-P` 搜索操作。试试「显存」或 `Tailscale`。

还没有 SSH 别名？先看[添加第一台服务器](hosts.zh-CN.md#添加第一台服务器)。也可用 `pimux local` 在 Mac 本机试用，按 `n` 新建并命名会话。

## 从 Linux 开始

在哪台机器上跑程序，就在哪台机器上执行下面的命令。

```sh
pimux -n first-run
```

如果会话不存在，PiMux 会创建并进入它。单独运行 `pimux` 打开管理列表。在已有 PiMux 工作区内运行时，列表会在弹窗中打开。

## 启动报时程序，再离开

在新会话内运行下面的命令。

```sh
while true; do date; sleep 5; done
```

先按下并松开 tmux 前缀键，再按 `d`。PiMux 管理的本机会话用 `Ctrl-a`，原生远端 tmux 通常用 `Ctrl-b`。远程列表会尽量显示当前会话的前缀键。服务器自定义配置也可能修改离开键。

## 返回并停止报时

在 Mac 的服务器页选中 `first-run`，按 `Enter` 返回。Linux 上再次运行 `pimux -n first-run`。时间戳能告诉你离开期间程序是否还在运行。在该分屏按 `Ctrl-C` 停止报时。不再需要这个 shell 时，执行 `exit`。

离开会话可以保留该机器上的进程。主机重启、调度任务到期或会话关闭仍会结束程序。请另行保存训练检查点。

## 设置下次启动方式

```sh
pimux home servers
pimux language zh
pimux theme auto
```

首页还可以选 `local` 或 `auto`，语言可选 `en`，主题可选 `light` 或 `dark`。不同界面的按键含义见[快捷键速查](shortcuts.zh-CN.md)。
