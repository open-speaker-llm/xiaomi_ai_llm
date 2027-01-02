# 在 LX06 上部署豆包实时语音

[使用口令](doubao.md) · [构建源码](../../device/doubao/BUILD.md) · [实机验证](../../device/doubao/VALIDATION.md) · [LX06 日常操作](../advanced/operations.md#lx06-日常操作)

`duplex10` 是带豆包客户端的持久版分流助手。它与 DeepSeek 共用启动管理器，分别读取两份密钥。安装后，音箱直接连接豆包语音服务。

## 先核对条件

以下条件都满足时再部署。缺少运行文件时，可以先做[本地回归测试](../../device/doubao/BUILD.md#本地回归测试)。

- 仅在自己拥有或获授权的设备上操作。实测机型为 **小爱音箱 Pro LX06，板号 3，固件 1.94.14，启动分区 `boot0`**。根分区是只读的 `/dev/mtdblock4`。参见 [LX06 机型与维护](../devices/lx06.md) 或 [bringup · LX06](../getting-started/bringup.md#lx06)。
- 能以 root 通过 SSH 管理音箱。小爱能正常报时。已验证恢复入口可用，已在电脑上备份原有运行包、配置和开机入口。
- 音箱上的 `/data/lx06-full/` 已有匹配的 `core.tar.xz`、`xzdec` 和 DeepSeek 的 `api_key`。设备已有可维护的开机入口。`lx06-1.94.14-trial.zip` 只供临时试用，无法提供这套持久运行环境（见 [LX06 试用](../devices/lx06-trial.md)）。
- 在电脑上按[构建说明](../../device/doubao/BUILD.md#重建稳定版)生成了 `dist/doubao-local-duplex10/`，看到 `LX06_DOUBAO_STABLE_OK duplex10`，7 项校验全部通过。构建所需的设备诊断和共享运行文件由部署者准备。

**已有持久版的设备**，先核对原管理器、开机入口及其固定的摘要。保留整套可恢复的旧文件。用[当前包的管理器](../advanced/operations.md#lx06-停止)停止服务，确认 `RESTORED` 后再切换。不要覆盖正在运行的目录或只替换其中一个程序。

## 准备两份独立的密钥

| 用途 | 音箱上的文件 | 文件内容 |
| --- | --- | --- |
| DeepSeek 问答 | `/data/lx06-full/api_key` | 保留已有的模型密钥 |
| 豆包端到端实时语音 | `/data/lx06-doubao/voice.key` | 从火山引擎「豆包语音」控制台取得的 API Key。只写密钥本身，一行纯文本，不带变量名、引号或 `Bearer` 前缀 |

在电脑上把豆包密钥保存到仓库外的 `~/.config/doubao/voice.key`。目录权限设为 `0700`，文件设为 `0600`。请勿把密钥写进命令行、截图、日志或 Issue。默认构建不会读取这份文件。

## 上传和校验

下面的例子仅用于**已有匹配共享文件，首次创建豆包密钥和分流包目录**的设备。沿用[原有的 SSH 连接参数](../../tools/lx06-route/README.md#临时启动与恢复)。在电脑的仓库根目录设置 `SPEAKER` 为 `root@音箱地址` 或已有的 root SSH 别名，设置 `SSH_PORT` 为实际端口。

先在电脑上核对安装包和音箱上的共享文件。这一步不改变设备。两份清单都需要校验成功。

```sh
OUT="$PWD/dist/doubao-local-duplex10"
PKG="$OUT/persistent"
KEY="$HOME/.config/doubao/voice.key"
: "${SPEAKER:?请先设置音箱地址}" "${SSH_PORT:?请先设置 SSH 端口}"
cmp device/doubao/releases/duplex10.sha256 "$OUT/SHA256SUMS" &&
  (cd "$OUT" && shasum -a 256 -c SHA256SUMS) &&
  ssh -p "$SSH_PORT" "$SPEAKER" 'cd /data/lx06-full && test -s api_key && sha256sum -c -' < "$PKG/shared.sha256"
```

沿用同一个终端。下面两步分别创建新目录。**若任一目录已存在或命令失败，请停下核对，保留已有文件。** 已有有效豆包密钥时，跳过第一步。

1. 上传语音密钥。

   ```sh
   test -s "$KEY" && chmod 600 "$KEY" &&
     ssh -p "$SSH_PORT" "$SPEAKER" 'umask 077 && mkdir -m 700 /data/lx06-doubao' &&
     scp -O -p -P "$SSH_PORT" "$KEY" "$SPEAKER:/data/lx06-doubao/voice.key"
   ```

2. 上传 `persistent/` 中的六个文件。保留构建时的权限。两份清单都应通过校验。

   ```sh
   ssh -p "$SSH_PORT" "$SPEAKER" 'umask 077 && mkdir -m 700 /data/lx06-route' &&
     scp -O -p -P "$SSH_PORT" \
       "$PKG/core.tar.xz" "$PKG/doubao-voice" "$PKG/manager.sh" \
       "$PKG/install.sha256" "$PKG/payload.sha256" "$PKG/shared.sha256" \
       "$SPEAKER:/data/lx06-route/" &&
     ssh -p "$SSH_PORT" "$SPEAKER" 'cd /data/lx06-route && sha256sum -c install.sha256 &&
       cd /data/lx06-full && sha256sum -c /data/lx06-route/shared.sha256'
   ```

音箱上的目录和文件归 `root:root` 所有。目录、`manager.sh`、`doubao-voice` 和 `xzdec` 的权限为 `0700`。配置、密钥、压缩包和校验清单为 `0600`。检查密钥时仅查看文件属性。

## 启动和验收

确认没有其他分流管理器在运行。启动会短暂重启原厂语音服务。在音箱的 SSH 终端执行第一行。看到 `START_REQUESTED` 后稍等，再执行第二行。

```sh
sh /data/lx06-route/manager.sh start
sh /data/lx06-route/manager.sh status
```

看到 `FULL_READY` 后，先确认小爱能报时、DeepSeek 能回答。再征得在场人员同意，按[复测步骤](../../device/doubao/VALIDATION.md#复测步骤)验证双音、插话和退出。`FULL_READY` 只表示分流助手已就绪，不能证明豆包密钥有效。实际语音会话会向豆包发送音频。

确认手动启动正常后，按[原有维护入口的方式](../advanced/autostart.md#lx06-自启动)更新 `manager.sh` 的固定摘要，让入口调用 `sh /data/lx06-route/manager.sh boot`。摘要见[版本清单](../../device/doubao/releases/duplex10.sha256)的 `persistent/manager.sh` 行。只沿用该页的开机步骤，豆包版上传文件以本页六项为准。重启后重新检查状态和语音。

## 停止与回退

说“退出豆包”只结束当前豆包会话。要停用整个分流助手，等音箱空闲后在音箱执行以下命令。

```sh
sh /data/lx06-route/manager.sh stop && cat /tmp/lx06-full/stopped
```

看到 `RESTORED` 后核对小爱报时。若恢复旧版，先还原同一次备份中的运行包、开机入口及其管理器摘要，再按原版本验证启动。若只保留原厂功能，停用维护入口中的分流启动项。密钥单独保管。若没有看到 `RESTORED`，请保留现场文件，按 [LX06 排障](../advanced/troubleshooting.md#lx06-排障)检查。