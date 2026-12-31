# 第一次进入会话

[English](quickstart.md) · [安装 PiMux](install.zh-CN.md)

打开一个新终端，试着启动一个每五秒报时的程序，离开后再回来检查它是否一直运行。如果已有名为 `first-run` 的会话，请换一个新名字。

## 从 Mac 开始

运行 `pimux`，首页会高亮一行。按 `L` 切换中英文，方向键移动，`Enter` 打开选中项。

| 想在哪里工作 | 怎么做 |
| --- | --- |
| 这台 Mac | 按 `Tab`。还没有本机会话时，按 `Enter` 输入名称并确认。 |
| 已经配置过的服务器 | 打开**全部服务器**，选中 SSH 别名，按 `p` 收藏，`Enter` 连接。 |
| 只有地址的新服务器 | 按 `a`，输入 `user@host:port`，按 `Enter` 检查并保存。选中记录后再连接。[核对首次指纹或配置跳板机](hosts.zh-CN.md#添加第一台服务器)。 |

连上后，先核对顶部的 **SSH** 和服务器名。按 `n`，输入 `first-run`，按 `Enter` 创建，再按一次进入。要找已有会话，按 `/` 搜索，或按 `s` 查看另一组 tmux 会话。远端 Linux 需要 Python 和 tmux，PiMux 只装在 Mac 上也能使用。

会话页一次只看一台机器。按 `→` 查看所选会话的分屏，`Esc` 退一级，`b` 回首页。记不清按键时，按 `:` 或 `Ctrl-P` 搜「显存」或 `Tailscale`。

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

如果 PiMux 底栏显示**左右分屏**，点一下就能打开第二个终端。左边的时钟会继续走。点回时钟所在的分屏，再点**离开**，两边的程序都会保留。

用键盘时，先按下并松开 tmux 前缀键，再按 `d`。PiMux 工作区用 `Ctrl-a`，原生远端 tmux 通常用 `Ctrl-b`。远程列表会尽量显示当前会话的前缀键。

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
