# LX06 原厂语音分流

适用范围为 LX06、ROM `1.94.14`、板号 `3`、`boot0`。原厂负责唤醒、识别和判停。客户端收到最终识别文本后，将匹配开放问答的请求交给 DeepSeek。报时和家控继续由小米处理。DeepSeek 播完可用原厂收音继续追问。

## 构建

需要 Python 3、Zig 和在本机保存的已验证输入。构建器会核对每份输入的摘要，再生成包内清单。构建过程在主机完成，设备 API 密钥由设备上的客户端读取。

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

对于已装有验证过的共享运行时的设备，在同一构建命令中改用新的输出目录，并加上 `--shared-runtime /path/to/verified-shared-runtime`。该目录提供 `core.tar.xz` 和 `xzdec`，对应音箱上 `/data/lx06-full/` 的两份文件。紧凑包使用它们提供 TTS 和解码器。

## 临时启动与恢复

先确认设备的型号、ROM、板号和启动分区。通过设备已配置的 SSH 连接执行下列检查。

```sh
micocfg_model
uci -c /usr/share/mico get version.version.ROM
fw_env -g board_id
fw_env -g boot_part
```

API 密钥单独保存为音箱的 `/data/lx06-full/api_key`，文件权限为 `0600`，目录权限为 `0700`，所有者为 root。测试或发布中提交的是源码和脱敏验收结论。

临时包的设备目录是 `/tmp/lx06-route-package`。在音箱上创建此目录后，从 Mac 将构建目录里的 `core.tar.xz`、`install.sha256`、`manager.sh`、`payload.sha256` 和 `xzdec` 上传进去。`SPEAKER` 和 `SSH_PORT` 使用已核对的设备 SSH 地址和端口。

```sh
ssh -p "$SSH_PORT" "$SPEAKER" 'umask 077; mkdir -m 700 /tmp/lx06-route-package'
scp -O -P "$SSH_PORT" \
  "$OUTPUT/ram-package/core.tar.xz" "$OUTPUT/ram-package/install.sha256" \
  "$OUTPUT/ram-package/manager.sh" "$OUTPUT/ram-package/payload.sha256" \
  "$OUTPUT/ram-package/xzdec" "$SPEAKER:/tmp/lx06-route-package/"
```

然后在设备上核对文件、启动和检查状态。

```sh
cd /tmp/lx06-route-package
sha256sum -c install.sha256
sh manager.sh start
sh manager.sh status
```

看到 `FULL_READY` 后再进行语音试验。停用时执行原包的 `sh manager.sh stop`，核对 `/tmp/lx06-full/stopped` 为 `RESTORED`。已有活动包时，先用它自己的管理脚本停止。这样原厂服务能够按原归属恢复。

紧凑包的设备目录是 `/data/lx06-route`。开机启动由设备已有的维护入口调用 `/data/lx06-route/manager.sh boot`。已有自启动配置时，先备份活动包和入口，按该设备的维护流程更新入口中固定的 `manager.sh` 摘要。更新后重启并检查 `FULL_READY`。

## 验收

从报时、开放问答和连续两次追问开始。转 DeepSeek 时亮绿灯并响两声。正文播报时是绿色跑马灯。收尾单声播完后，原厂麦克风再开启追问。静默时应回到待机。[设备与兼容性验证](../../docs/testing/2026-12-11-lx06-route-regression.md)
