# LX06 开发者构建与手动部署

**只想在音箱上试用？** 请先看[原厂机首次接入](../../docs/getting-started/bringup.md#lx06)或[免编译试用包](../../docs/getting-started/quickstart.md#lx06-部署)。下文供自行构建或手动维护的开发者使用。

本工具用于 LX06 `1.94.14`、板号 `3`、`boot0`。需已有 SSH 和适用于该固件的恢复入口。[开始使用](../../docs/getting-started/quickstart.md#lx06-部署) · [原理与机型差异](../../docs/concepts/native-first.md)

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

## 构建

### 从公开源码复现固定试用包

试用包固定使用已发布的 `lx06-1.94.14-trial.1` 源码。脚本在临时目录中构建，保留当前工作区。请使用 Git 克隆。浅克隆缺少该提交时，先执行 `git fetch origin tag lx06-1.94.14-trial.1`。如使用 ZIP，下载该标签对应的源码 ZIP，在解压目录中执行下方命令。新版搜索和点名补问请看[维护者构建](#维护者构建新版本)。

运行环境为 macOS 或 Linux。已在 Apple Silicon 上使用 Python 3、Zig 0.16.0、Rust 1.96.0、cargo-zigbuild 0.22.3、make、tar 和 shasum 复现。首次准备需联网获取依赖。下载 [XZ Utils 5.8.4 源码包](https://github.com/tukaani-project/xz/releases/download/v5.8.4/xz-5.8.4.tar.gz)，保留原文件名放入下载目录。构建脚本会先核对源码包 SHA-256。

在**电脑**的仓库根目录执行。已有对应工具可跳过安装。输出目录不能已存在。

```sh
rustup target add aarch64-unknown-linux-musl
cargo install cargo-zigbuild --version 0.22.3 --locked
cargo fetch --locked --manifest-path device/ettsc/Cargo.toml
mkdir -p dist
sh tools/lx06-route/build_trial.sh "$HOME/Downloads/xz-5.8.4.tar.gz" dist/lx06-build
```

成功时输出 `lx06-1.94.14-trial.zip` 的 SHA-256。ZIP 位于 `dist/lx06-build/`。在一个新的目录解压，运行 `bash lx06-trial/install.sh verify`。这一步仅验证安装文件，不会连接音箱。真机试用请看[安装说明](trial/README.md)。

- [构建脚本](build_trial.sh)从项目源码编译三个分流组件。[只读比对脚本](lx06-compare.sh)中的八项基准生成包内的 `stock.sha256`。首次安装时由 SSH 标准输入传送该清单，避免超出音箱的命令长度限制。语音合成程序在 `device/ettsc` 下以 `aarch64-unknown-linux-musl` 为目标构建。[试用包的构建命令](trial/README.md#对应源码)把 Rust 诊断路径统一为 `/build/lx06-public/.cargo`，避免记录个人目录。解码器由[固定版本的 XZ 源码](build_xz_decoder.sh)构建为静态 ARM 程序。
- `--reproduce-trial` 只允许复现同一份带原厂续听、提示音的临时包。它保留两个程序的固定摘要检查，并在输出前核对完整安装清单的 SHA-256。原始记录通过下节的维护者流程验证。开发者无需生成同名日志，也不会获得新的设备验证结论。公开持久版也会独立校验这个语音合成程序。[真机验收记录](../../docs/testing/2026-12-15-lx06-trial.md)
- 如果编译器、依赖、源码或压缩结果不同，完整清单可能不匹配。请核对工具版本和源码，勿直接替换摘要。带修改的版本需要重新构建和验证。
- [打包工具](bundle_trial.py)只将五个安装文件放进 `trial.tar`。ZIP 还包含安装助手、使用说明、对应的 ettsc 源码、许可证、补丁和 XZ 源码包。源码清单在 [ettsc-sources.sha256](trial/ettsc-sources.sha256)。发布前在干净电脑上重新解压，按用户说明在匹配音箱上完成报时、问答、停止、清理，核对发行包不含私有配置或设备日志。

### 复现 LX06 公开持久版

豆包 duplex10 和 Muse 第七版使用[同一个构建与开机流程](../../device/doubao/PUBLIC.md)。[共享运行文件构建脚本](build_public_runtime.sh)只从源码生成 `ettsc`、`shared/core.tar.xz` 和 `shared/xzdec`，并输出清单。`--public-route` 仅核对已验证版本的完整分流组件摘要，不接受自定义程序、其他共享包或混入的验证记录。不能用它为新固件出具实机验证结论。

### 维护者构建新版本

以下四项是维护者验证包的输入。前两项来自对目标固件 JSON 接口的实机校验，仅保留在构建端。后两项由上述源码编译。获取不到原始验证记录时，使用上面的固定版本复现流程。

| 输入 | 本机文件 |
| --- | --- |
| LX06 JSON ABI 验证结果 | `diagnostics-v1/verified-result.json` |
| 与结果配套的验证日志 | `diagnostics-v1/target-probe.log` |
| 已验证的设备 TTS 程序 | `ettsc-aarch64-v1/ettsc` |
| 已验证的解码器 | `decoder-minimal-v2/xzdec` |

在**电脑**的仓库根目录执行。把两个示例路径替换成实际路径。`VERIFIED_INPUTS` 指向上表四项的共同父目录，`OUTPUT` 选择尚未创建的目录。后续上传请使用同一个终端。

```sh
VERIFIED_INPUTS=/path/to/local/verified-inputs
OUTPUT=/path/to/new-build
mkdir "$OUTPUT" &&
sh tools/lx06-route/build_components.sh "$OUTPUT/components" &&
python3 tools/lx06-route/build_package.py "$OUTPUT/ram-package" \
  --components "$OUTPUT/components" \
  --abi-receipt "$VERIFIED_INPUTS/diagnostics-v1/verified-result.json" \
  --abi-log "$VERIFIED_INPUTS/diagnostics-v1/target-probe.log" \
  --ettsc "$VERIFIED_INPUTS/ettsc-aarch64-v1/ettsc" \
  --decoder "$VERIFIED_INPUTS/decoder-minimal-v2/xzdec" \
  --native-followup --voice-cues
```

[构建器](build_package.py)逐项核对输入摘要。成功后，`"$OUTPUT/ram-package"` 内应有 `core.tar.xz`、`install.sha256`、`manager.sh`、`payload.sha256` 和 `xzdec`。继续[上传临时包](#临时启动与恢复)。

`--native-followup` 开启原厂续听，`--voice-cues` 开启接管提示音。两项都开启时，完整回答播完后会播放收尾单声。

生成试用版基准时，在严格校验上述四份输入后，用 `shasum -a 256 "$OUTPUT/ram-package/install.sha256"` 取得清单摘要。只有完成验证的版本才能更新 `TRIAL_MANIFEST_SHA`。请保留两份原始记录的摘要校验，勿公开设备日志。

### 搜索、追问与模型选择

上例默认直连 DeepSeek，关闭自动搜索。需要查新闻或读取指定网页时，把最后一行换成以下内容。

```sh
  --native-followup --voice-cues --backend deepseek --web-search auto
```

音箱会先判断是否需要联网。搜索、网页读取和回答可能产生额外用量。关闭搜索时将 `auto` 改为 `off` 并重新构建。首轮和追问均保留原厂判停。

换其他模型时，只保留一个 `--backend`，取值为 `glm`、`kimi` 或 `minimax`。省略 `--web-search auto`。构建器会拒绝不支持的组合。各模型的[密钥文件和实测范围](../../docs/reference/configuration.md#lx06-分流包)不同。

播放结束后，等单声提示音结束再直接追问。单独说“换个话题”或“重新开始”，听到确认语后说新问题。单独说“结束对话”退出追问。[查看验收口令与搜索日志](../../docs/testing/2026-12-13-lx06-parity.md#语音复验)。

### 从临时试用转为持久部署

先做完[语音验收](../../docs/getting-started/quickstart.md#lx06-验收)。已有经验证的共享运行时和开机维护入口时，复用 `"$OUTPUT/components"`。仅重跑上面 `python3` 开始的构建命令，把输出目录改为 `"$OUTPUT/compact-package"`，并加上 `--shared-runtime /path/to/verified-shared-runtime`。该目录提供与设备 `/data/lx06-full/` 一致的 `core.tar.xz` 和 `xzdec`。构建器分别核对共享 TTS 和解码器。部署见[持久部署与自启动](../../docs/runbooks/autostart.md#lx06-自启动)。

## 临时启动与恢复

在开发机上设置 SSH 地址和端口。下面的值是示例。

```sh
SPEAKER=root@192.0.2.10
SSH_PORT=22
```

已有有效密钥时，跳过下面的密钥上传。首次部署时，在开发机准备只包含 DeepSeek API 密钥的私有文件，文件末尾也省略换行。`KEY_FILE` 指向它的位置。设备上的目录权限应为 `0700`，密钥文件为 `0600`，均由 root 拥有。不要将密钥写进源码目录。

```sh
KEY_FILE=/path/to/private/deepseek-api-key
chmod 600 "$KEY_FILE" &&
  ssh -p "$SSH_PORT" "$SPEAKER" 'umask 077; mkdir -p /data/lx06-full && chmod 700 /data/lx06-full' &&
  scp -O -p -P "$SSH_PORT" "$KEY_FILE" "$SPEAKER:/data/lx06-full/api_key"
```

上例用于 DeepSeek。选择其他模型时，同时更换本机的 `KEY_FILE` 和上传目标。例如 Kimi 使用自己的密钥，目标为 `"$SPEAKER:/data/lx06-full/api_key.kimi"`。密钥单独留在设备上，部署包不包含密钥。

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

`START_REQUESTED` 表示开始启动，等状态返回 `FULL_READY` 再进行[首轮语音验收](../../docs/getting-started/quickstart.md#lx06-验收)。停止、恢复和查看日志按[LX06 日常操作](../../docs/runbooks/operations.md#lx06-日常操作)执行。

## 用文字检查分流

在运行新版分流包的音箱上执行以下命令。它们只读取输入文字，不启动收音、不请求模型，也不执行家控。示例使用 DeepSeek 和自动搜索。其他配置请替换模型名和搜索开关。

```sh
ctl=/tmp/lx06-full/runtime/native_asr_ctl
printf '%s' '一句话介绍一下北京故宫' | "$ctl" route-intent deepseek auto
printf '%s' '帮我关客厅灯' | "$ctl" route-intent deepseek auto
printf '%s' '呼叫DeepSeek让他一句话介绍一下杭州西湖' | "$ctl" route-text deepseek
```

预期依次输出 `open`、`stock` 和“一句话介绍一下杭州西湖”。`route-intent` 判断首问，`route-text` 预览交给模型的文字。请用示例句测试，避免把个人信息写入终端历史。

| 结果 | 首问处理方式 |
|---|---|
| `stock` | 交给原厂 |
| `open` | 交给当前模型 |
| `named` | 点名当前模型 |
| `listen` | 只识别到点名 DeepSeek 或未说完的转述语。启用 `--native-followup` 时，等一次补问 |
| `web` | 启用搜索的模型判断是否需要联网 |
| `watch` | 等待同一轮小爱的首条语音回复，只有命中失败提示才接管 |

用两行文字模拟一次提前判停。第一条命令应输出 `listen`，第二条应输出“一句话介绍一下杭州西湖”。

```sh
printf '%s' '呼叫DEEPSEEK' | "$ctl" route-intent deepseek auto
printf '%s\n%s' '呼叫DEEPSEEK' '让他一句话介绍一下杭州西湖' | "$ctl" route-join deepseek
```

`route-text` 对只有点名的 DeepSeek 输入返回空文本。未启用 `--native-followup` 的包沿用原来的单轮处理，不启动续听。启用 `--voice-cues` 时，补问前会响一声。补问超时或再次只点名时，音箱回到待机。

绿灯常亮期间，追问沿用当前模型会话。需要在播报中控制家电时，先说“小爱同学”再说指令。
