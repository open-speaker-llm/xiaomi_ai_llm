# LX06 公开持久版首装

**机主使用 V8 修订 4 安装包时，请直接看[本机安装助手](../muse/installer/README.md)。** 助手允许只装豆包或只装 Muse。下文的两份密钥用于原有电脑端安装流程。维护旧设备时请继续用同批次工具。

这套流程为豆包和 Muse 提供同一个开机入口。先让小爱和豆包正常工作，再按需[绑定 Muse](../muse/INSTALL.md)。**未绑定音箱的全流程仍待实机验证**。本页适用于愿意参加验证的机主。只想试用时，请用[临时包](../../docs/getting-started/quickstart.md#lx06-部署)。

| 设备现状 | 操作 |
| --- | --- |
| LX06，板号 3，固件 1.94.14，当前和下次启动均为 boot0，根分区为只读的 `/dev/mtdblock4` | 接着核对下面的维护条件 |
| 已有旧版持久包、四键程序或 Muse 绑定 | 保留原始工具包、启动文件和备份。走[原豆包部署流程](DEPLOY.md)或[原 Muse 维护路径](../muse/INSTALL.md#已有安装)。不要叠加第二个启动命令 |
| 其他固件、现有文件来源不明或缺少恢复通道 | 只做离线构建。不要改写摘要或复制别人的设备文件 |

需要有权管理这台音箱、已固定主机密钥的 root SSH 连接，以及能在 `/data` 挂载后以 root 执行一条命令的开机机制。先验证自己的维护和恢复通道，备份自己的开机配置。本文不安装 SSH，不修改分区、启动槽或固件。只有原厂系统时，先看[机型与维护入口](../../docs/getting-started/bringup.md#lx06)。**只有临时 SSH 时不能保证断电恢复。**

## 在电脑上构建

在完整仓库根目录操作。使用新的仓库外目录。测试环境为 Apple Silicon Mac，Python 3.14.4、Rust 1.96.0、目标 `aarch64-unknown-linux-musl`、cargo-zigbuild 0.22.3、Zig 0.16.0。还需要 C 编译器、make、tar 和 shasum。先把 [XZ Utils 5.8.4 源码包](https://github.com/tukaani-project/xz/releases/download/v5.8.4/xz-5.8.4.tar.gz)保存在下载目录。下载依赖时需要联网。已按 [Muse 构建说明](../muse/BUILD.md)设置变量的机主沿用同一终端和工作目录。

```sh
umask 077
export WORK="$HOME/lx06-muse"
mkdir -p "$WORK"
export PATH="$(dirname "$(rustup which cargo)"):$HOME/.cargo/bin:$PATH"
export CARGO_HOME="$WORK/cargo"
unset DOUBAO_ROUTE_ARCHIVE CARGO_ENCODED_RUSTFLAGS
cargo fetch --locked --manifest-path device/ettsc/Cargo.toml
cargo fetch --locked --manifest-path device/doubao/Cargo.toml
```

以下命令不连接音箱，不使用个人密钥。看到 `LX06_PUBLIC_RUNTIME_OK`、`LX06_DOUBAO_STABLE_OK duplex10-public` 和 `PUBLIC_STAGE_CHECK_OK` 后再继续。构建失败时保留原输出，换新的输出目录重试。

```sh
export INPUTS="$WORK/runtime/inputs"
sh tools/lx06-route/build_public_runtime.sh "$HOME/Downloads/xz-5.8.4.tar.gz" "$WORK/runtime"
CARGO_NET_OFFLINE=true sh device/doubao/build.sh "$INPUTS" "$WORK/doubao" --public
python3 -I device/doubao/stage_public.py "$INPUTS" "$WORK/doubao" --check
python3 -I device/doubao/test_public.py "$INPUTS" "$WORK/doubao"
```

要同时构建 Muse，请回到 [Muse 的全双工构建步骤](../muse/BUILD.md#构建全双工语音程序)。两套程序使用同一份 `INPUTS`。准备好本机工具包后再开始上传。

### 公开构建怎样替代原有材料

| 原维护包的输入 | 公开流程 |
| --- | --- |
| `diagnostics-v1/verified-result.json` 和 `diagnostics-v1/target-probe.log` | 结果与目标设备的原始日志配套，可能包含设备信息。不发布原件，也不生成模拟验证记录。[打包工具](../../tools/lx06-route/build_package.py)只接受两个已核验版本的分流组件清单摘要。除单独验证的语音合成程序外，清单覆盖原生库、控制器、守护程序、脚本、配置和能力声明。安装时再核对设备的 8 个原厂文件 |
| `ettsc-aarch64-v1/ettsc` 和 `decoder-minimal-v2/xzdec` | 用仓库里的 `device/ettsc`、锁文件和固定的 XZ 源码重建，分别校验程序摘要 |
| `package-v27/core.tar.xz` 和 `package-v27/xzdec` | 无需提取或分发旧整包。用新生成的 `shared/core.tar.xz` 和 `shared/xzdec` 替代。前者只含 `ettsc`，后者是同一个已核验的解码器 |

公开流程只复现指定版本。校验失败请核对工具链和[版本清单](releases/duplex10-public.sha256)。适配其他固件或更改分流组件时，需要重新验证目标固件接口，见[维护者构建说明](../../tools/lx06-route/README.md#维护者构建新版本)。

## 首次上传

在 `~/.ssh/config` 中为已经验证的连接配置别名 `lx06-muse`，保留正确的设备地址、端口、身份文件和已核对的主机密钥。确保原厂小爱报时正常，音箱空闲。若用过临时包，先按[停止和清理说明](../../docs/runbooks/operations.md#lx06-停止)恢复原厂语音。

```sh
python3 -I device/doubao/stage_public.py "$INPUTS" "$WORK/doubao" --stage lx06-muse
```

上传前检查机型、分区、[原厂文件](../../tools/lx06-route/lx06-compare.sh)、剩余空间和目标目录。工具在音箱上校验传输内容后才移动目录。遇到已有目录会停止。成功显示 `PUBLIC_STAGED_NO_KEYS_NO_AUTOSTART`。此时服务尚未启动。若传输中断或未确认成功，请先检查下面四个目录，保留现场，不要反复覆盖。

| 电脑上的输入 | 音箱上的目标 |
| --- | --- |
| `$INPUTS/shared/` 内的 `core.tar.xz`、`xzdec` | `/data/lx06-full/` |
| `$WORK/doubao/persistent/` 内的 `core.tar.xz`、`manager.sh`、`doubao-voice`、`install.sha256`、`payload.sha256`、`shared.sha256` | `/data/lx06-route/` |
| `device/doubao/releases/` 内的 [boot.sh](releases/boot.sh) 和 [voice-start.sh](releases/voice-start.sh) | `/data/lx06-voice/` |
| 无 | 创建空目录 `/data/lx06-doubao/`，供机主放置豆包密钥 |

## 配置密钥并手动验收

在电脑上准备自己的 [DeepSeek 和豆包密钥](DEPLOY.md#准备两份独立的密钥)。每个文件只有一行密钥。私有目录权限为 `0700`，文件为 `0600`。不要把密钥写入命令、仓库、日志或截图。通过已核对的 SSH 连接分别写入新文件。以下命令禁止覆盖已有的密钥。

```sh
speaker() {
  ssh -T -o StrictHostKeyChecking=yes -o BatchMode=yes -o ForwardAgent=no \
    -o ControlPath=none -o ClearAllForwardings=yes -l root lx06-muse "$1"
}
speaker 'set -euC; umask 077; cd /data/lx06-full; cat > api_key; test -s api_key' < "$HOME/.config/deepseek/api_key"
speaker 'set -euC; umask 077; cd /data/lx06-doubao; cat > voice.key; test -s voice.key' < "$HOME/.config/doubao/voice.key"
```

两次写入都成功后，确保未静音。启动时会短暂切换语音服务。先等待 `START_REQUESTED`，再单独查询状态，直到出现 `FULL_READY`。

```sh
speaker 'sh /data/lx06-route/manager.sh start'
speaker 'sh /data/lx06-route/manager.sh status'
```

确认小爱报时。V8 修订 2 播完两声提示音就开启豆包收音。原厂灯效可能稍后才结束。让在场人员知情，再按[豆包使用说明](README.md#开始对话)验证对话和退出。语音会上传到对应服务，可能产生费用。未通过时先停止服务。

## 设置唯一的开机入口

在自己已有的开机机制里，等 `/data` 挂载后执行一次下列命令。保留原有的网络和维护流程。不要同时启动 `manager.sh boot` 或 Muse。

```sh
sh /data/lx06-voice/boot.sh
```

若机主的启动机制要求固定校验值，`boot.sh` 的 SHA-256 为 `16416a7d338363796f450f4ce19c832a35a2479ac363bd2c7c1e670b33ef6d39`。它只接受本版的豆包基础入口和全双工入口。旧启动器无法识别新入口，请勿混用。安装和卸载 Muse 都沿用这条命令。工具不读取或改写自定义 SSH 脚本。

安排可中断语音和米家网关的时段，确认写盘完成后再做断电测试。恢复供电、解除静音，确认 SSH 可用、网关状态与原来一致、管理器显示 `FULL_READY`。再按 [Muse 安装步骤](../muse/INSTALL.md)绑定。启用 Muse 后用 `kit.py status` 检查新入口。

## 停止和回退

已经安装 Muse 时，先按 [Muse 卸载说明](../muse/INSTALL.md)恢复豆包入口。要退回原厂语音，从自己的开机机制里去掉上面那一条命令，保留维护通道。在音箱上执行下列命令。

```sh
sh /data/lx06-route/manager.sh stop && cat /tmp/lx06-full/stopped
```

确认 `RESTORED` 和原厂报时。停止不会删除程序或密钥。恢复失败时保留备份，按[排障说明](../../docs/runbooks/troubleshooting.md#lx06-排障)检查，不要删除个人目录。
