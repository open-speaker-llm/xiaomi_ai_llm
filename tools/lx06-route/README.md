# LX06 原厂语音分流

本工具用于 LX06 `1.94.14`、板号 `3`、`boot0`。需已有 SSH 和适用于该固件的恢复入口。[开始使用](../../docs/getting-started/quickstart.md#lx06-部署) · [原理与机型差异](../../docs/concepts/native-first.md)

## 构建

在开发机上准备 Python 3、Zig 和下表列出的本机输入。仓库提供构建源码和脚本，这四项输入需要从保存在本机的已验证材料取得。构建器会逐项核对摘要，并生成包清单。

| 输入 | 本机文件 |
| --- | --- |
| LX06 JSON ABI 验证结果 | `diagnostics-v1/verified-result.json` |
| 与结果配套的验证日志 | `diagnostics-v1/target-probe.log` |
| 已验证的设备 TTS 程序 | `ettsc-aarch64-v1/ettsc` |
| 已验证的解码器 | `decoder-minimal-v2/xzdec` |

在仓库根目录设置变量并构建。`VERIFIED_INPUTS` 指向保存在本机的输入目录。`OUTPUT` 选择一个尚未创建的目录。

```sh
VERIFIED_INPUTS=/path/to/local/verified-inputs
OUTPUT=/path/to/new-build
mkdir "$OUTPUT"
sh tools/lx06-route/build_components.sh "$OUTPUT/components"
python3 tools/lx06-route/build_package.py "$OUTPUT/ram-package" \
  --components "$OUTPUT/components" \
  --abi-receipt "$VERIFIED_INPUTS/diagnostics-v1/verified-result.json" \
  --abi-log "$VERIFIED_INPUTS/diagnostics-v1/target-probe.log" \
  --ettsc "$VERIFIED_INPUTS/ettsc-aarch64-v1/ettsc" \
  --decoder "$VERIFIED_INPUTS/decoder-minimal-v2/xzdec" \
  --native-followup --voice-cues
```

上述命令生成临时包。`--native-followup` 开启原厂续听，`--voice-cues` 开启接管提示音。两项都开启时，完整回答播完后会播放收尾单声。

如果设备已有经验证的共享运行时，可以在同一构建命令中把输出目录改为 `"$OUTPUT/compact-package"`，并加上 `--shared-runtime /path/to/verified-shared-runtime`。该目录提供与设备 `/data/lx06-full/` 一致的 `core.tar.xz` 和 `xzdec`。构建器分别核对共享 TTS 和解码器。部署见[持久部署与自启动](../../docs/runbooks/autostart.md#lx06-自启动)。

## 安装前核对

使用已有的 SSH 连接，在音箱上读取设备信息。五项应依次对应 `LX06`、`1.94.14`、`3`、`boot0`、`/dev/mtdblock4 squashfs`，且根分区为只读挂载。

```sh
micocfg_model
uci -c /usr/share/mico get version.version.ROM
fw_env -g board_id
fw_env -g boot_part
awk '$2=="/" { print $1, $3, $4 }' /proc/mounts
```

管理器启动前会核对包摘要。`MemAvailable` 的启动门槛为 `35000 KiB`，运行门槛为 `12288 KiB`。在音箱先确认原厂语音可用，再安装或更新包。

## 临时启动与恢复

在开发机上设置 SSH 地址和端口。下面的值是示例。

```sh
SPEAKER=root@192.0.2.10
SSH_PORT=22
```

首次部署时，在开发机准备只包含 DeepSeek API 密钥的私有文件，文件末尾也省略换行。`KEY_FILE` 指向它的位置。设备上的目录权限应为 `0700`，密钥文件为 `0600`，均由 root 拥有。已配置密钥时可以沿用。

```sh
KEY_FILE=/path/to/private/deepseek-api-key
chmod 600 "$KEY_FILE" &&
  ssh -p "$SSH_PORT" "$SPEAKER" 'umask 077; mkdir -p /data/lx06-full && chmod 700 /data/lx06-full' &&
  scp -O -p -P "$SSH_PORT" "$KEY_FILE" "$SPEAKER:/data/lx06-full/api_key"
```

临时包的设备目录是 `/tmp/lx06-route-package`。在开发机执行以下命令。若目录已存在，先核对现有包和状态。已有活动包时，先用它自己的管理脚本停用并确认恢复。

```sh
ssh -p "$SSH_PORT" "$SPEAKER" 'umask 077; mkdir -m 700 /tmp/lx06-route-package' &&
  scp -O -p -P "$SSH_PORT" \
    "$OUTPUT/ram-package/core.tar.xz" "$OUTPUT/ram-package/install.sha256" \
    "$OUTPUT/ram-package/manager.sh" "$OUTPUT/ram-package/payload.sha256" \
    "$OUTPUT/ram-package/xzdec" "$SPEAKER:/tmp/lx06-route-package/"
```

然后在设备上核对文件、启动和检查状态。

```sh
cd /tmp/lx06-route-package && sha256sum -c install.sha256 && sh manager.sh start
sh /tmp/lx06-route-package/manager.sh status
```

`START_REQUESTED` 表示开始启动，等状态返回 `FULL_READY` 再进行[首轮语音验收](../../docs/getting-started/quickstart.md#lx06-部署)。停止、恢复和查看日志按[LX06 日常操作](../../docs/runbooks/operations.md#lx06-日常操作)执行。
