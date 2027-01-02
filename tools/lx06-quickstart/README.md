# LX06 快速安装预览版的构建与核对

[机主一页说明](../../docs/getting-started/lx06-quick.md) · [Xiang 实机清单](../../docs/testing/lx06-quick-validation.md) · [阶段记录](../../docs/testing/lx06-quick-progress.md)

适用范围为 LX06、固件 `1.94.14`、板号 `3`、`boot0`、只读 `system0`。运行快装需要已授权的 root 公钥登录和已核对的维护入口。快装不会设置 SSH，也不会修改 `system0`。USB 备份与还原是单独的维护工具。首次 SSH、写入持久维护入口和不依赖 `system0` 的临时启动均未交付。

## 从仓库离线测试

在仓库根目录用 Python 3.11+ 执行。需要 POSIX Shell 和 `shasum`。测试用临时目录代替音箱，不运行 USB 后端或访问模型服务。

```sh
python3 -B -m unittest discover -s tests -p 'test_lx06_quickstart.py'
sh -n tools/lx06-quickstart/guard.sh
sh -n tools/lx06-quickstart/manage.sh
sh -n tools/lx06-quickstart/voice-boot.sh
```

## 仅在构建电脑生成 ZIP

预览版使用 [V8 修订 4](../../device/muse/BUILD.md#生成多模型语音助手持久安装版) 的本地归档。原始 ZIP 尚未发布。需要持有这一版本，或用原构建材料重建并核对摘要。只克隆仓库无法直接组包。不要使用其他版本替换，不要将原始归档、编译目录或设备备份加入提交。

| 输入 | SHA-256 |
|---|---|
| `lx06-multimodel-persistent-v8-preview.zip` | `3730d311a51a65cf86f111dcec845cb6b05592aec0afba74c03f1470dd0e814e` |
| ZIP 中的 `lx06-multimodel-persistent-v8.run` | `8ab190652340afddc04b934e1e213b9cabeb71cbf13ea5c6a05f47ec532bda87` |
| certifi 2026.11.20 的公共 CA 文件 | `bb92c6ac31c92f4f553bffd6bf093db02c858c23e111b0b4df9bafa3fdbe00d1` |

本机构建使用 Apple 芯片 Mac、Python 3.14.4、Zig 0.16.0、Rust 1.96.0、rustfmt、`aarch64-unknown-linux-musl` 和 cargo-zigbuild 0.22.3。按 [V8 构建说明](../../device/muse/BUILD.md) 准备 Cargo 缓存和安装了 certifi 的 `MUSE_TEST_PYTHON`。保留同一 `CARGO_HOME`。把 `V8` 设为本地 ZIP 路径。下面的步骤在新目录进行，编译期间无需联网。

```sh
umask 077
export PATH="$(dirname "$(rustup which cargo)"):$HOME/.cargo/bin:$PATH"
V8="$HOME/Downloads/lx06-multimodel-persistent-v8-preview.zip"
WORK=$(mktemp -d)
CA=$("$MUSE_TEST_PYTHON" -c 'import certifi; print(certifi.where())')
export ZIG_GLOBAL_CACHE_DIR="$WORK/zig" ZIG_LOCAL_CACHE_DIR="$WORK/zig-local"
python3 -B tools/lx06-quickstart/runtime.py "$V8" "$WORK/clients" "$CA"
python3 -B tools/lx06-quickstart/package.py "$V8" "$WORK/clients" "$WORK/preview"
python3 -B tools/lx06-quickstart/verify.py "$WORK/preview/lx06-1.94.14-quick-preview.2.zip"
(cd "$WORK/preview" && shasum -a 256 -c lx06-1.94.14-quick-preview.2.zip.sha256)
```

- `runtime.py` 只修改构建副本。移除旧的开发机地址，重编译两份豆包程序和 Muse 语音程序，再从内到外生成运行摘要。未修改 S12A、S12 或 LX06 试用包。
- `package.py` 校验 V8 输入，只取指定组件。用随包源码编译蓝牙程序。手机发现窗口约 600 秒，连接后仍执行 SDK 的认证时限。已开启的米家网关需要用户明确同意暂停。
- `verify.py` 只用于刚构建的归档。它核对外部摘要、清单、路径、归档内各层引用和所需许可。与仓库中的固定摘要和入口比对后，在临时目录运行安装脚本，覆盖七种选择、上传中断、重复暂存和错误凭据。模拟不会执行音箱的 ARM 程序。更新任何构建输入后须独立复查差异和版本。
- 只保留 `preview/` 内的 ZIP 和同名 `.zip.sha256` 作为发布候选。第三方说明在 ZIP 内的 `THIRD-PARTY.md`。不要上传 `WORK` 或原 V8 ZIP。公开发布需要 Xiang 决定。

## 电脑和音箱之间的文件

`quick.py` 只通过 OpenSSH 传输，要求可信的主机指纹和已授权公钥。它使用一个终端。每轮先检查型号、固件、板号、槽位、挂载方式、原厂八份文件和资源。电脑上传 `tasks.tar` 到 `/tmp/lx06-quick.XXXXXX`，核对清单后执行。凭据从标准输入传递。安装器收到完整结束符才交给 V8 保存。DeepSeek 查余额，豆包验证 WebSocket 握手，Muse 在手机配对时确认授权。握手成功不保证实际通话或账户余额。

| 阶段 | 音箱目录与核对 |
|---|---|
| 基础安装 | `base.tar` 优先短存 `/tmp`。内存或临时空间接近下限时直接把输入流送到 V8 在 `/data` 的临时目录。两条路径都需要在 `/data` 解包、核对和安装。基础程序在 `/data/lx06-full`、`/data/lx06-route`、`/data/lx06-voice`、`/data/lx06-doubao`。 |
| 空间下限 | 预检按 KiB 计。不含 Muse 时需内存 35,000、临时空间 12,001、数据空间 4,900。含 Muse 时需内存 35,525、临时空间 24,025、数据空间 5,750，连同豆包时数据空间为 7,000。优先路径还要预留基础包占用。各阶段复查实际余量。估算仍需实测。 |
| Muse | `pair.tar` 通过当前终端传输。绑定留在 `/data/lx06-muse`。`voice.tar` 经 `/tmp` 校验，解包到 `/data/lx06-muse-voice-v7`。 |
| 启用 | `guard.sh` 只接受已知维护脚本。原脚本备份在 `/data/lx06-quick/maintenance`。确认选中服务就绪后才原子替换 `/data/lx06-maintenance/ssh-start.sh`。语音启动依赖启用标记及固定脚本摘要。 |
| 卸载与中断 | `manage.sh` 将拟移除的文件暂存到 `/data/lx06-quick/change`。保留服务就绪后才清理。中断时用 `quick.py recover` 撤销。全卸载恢复原维护脚本和原厂语音，保留原有登录。未知文件、异常临时目录或无法确定回滚状态时停止。连续中断、断电和写入失败仍可能需要人工核对。 |

## 语音开机检查

`voice-boot.sh` 随 `tasks.tar` 校验。安装器将其与已备份的维护脚本组合，核对内容和语法后再替换原文件。语音启动在后台进行。执行前核对 `boot.sh`。启动后检查本批次的运行摘要和客户端标记，选择 Muse 时还要核对对话启用标记。观察到期不终止语音进程。原维护脚本的非零退出码会保留。

[故障码和范围](../../docs/runbooks/autostart.md)包括脚本缺失、版本不符、启动失败、延迟就绪和静音。输出不含原始命令输出、账号、实例路径或录音。日志权限为 600。每类最多一条，先写临时文件再改名。离线用例由 `manage.sh enable` 生成维护脚本，随后在临时目录以 `/bin/sh` 实际执行。它只代替音箱路径、进程和硬件，不能验证原厂引导过程。

## USB 维护边界

仅供 Xiang 在备有恢复工装的授权测试机上验证。断电拆机。稳定供电，使用可传数据的 Micro-USB 线。写入错误可能导致无法启动。切勿故意损坏分区。新工具未连接实机，不能保证救援成功。

`usb_stock.py` 仅支持 Apple 芯片 Mac。将独立获取的 `update`、`libusb.dylib` 和 `libusb-0.1.4.dylib` 放进权限为 700 的 `~/LX06-private/usb/`。程序逐个比对 [BACKEND](usb_stock.py) 中的 SHA-256。可查阅 [Open-XiaoAI 的 macOS 工具目录](https://github.com/idootop/open-xiaoai/tree/main/packages/flash-tool/macos)。尚未核实目前公开文件能否配齐固定版本。没有匹配的工具请停止。Windows 用 [detect 和 verify](../../docs/getting-started/lx06-usb.md) 检查驱动和本地副本。Windows 配置管理器只负责枚举。分区读写依赖上述 Mac 后端。局域网快装不调用 USB 后端。

1. 在解压目录用 `python3 usb_stock.py backup`。听从终端提示连接。设备枚举失败时按 [A2 后的重试说明](../../docs/testing/lx06-quick-validation.md) 操作。程序对照 [原厂基线](../lx06-ssh-setup/baseline.py)，仅把完整匹配的备份标为 `boot0.bin` 和 `system0.bin`。私有目录还包含预读文件。不得上传或跨设备复用。
2. 如已有授权且尚未改动系统分区，另执行 `python3 quick.py backup`。核对原始 `/etc/rc.local` 并在电脑和音箱上各保留一份。此操作不写系统分区。
3. 满足 [D1–D3](../../docs/testing/lx06-quick-validation.md) 的恢复条件后，单独执行 `python3 usb_stock.py restore`。输入这台音箱的原厂 `system0.bin` 路径，核对风险并确认。只接受原厂完整备份。已还原时跳过。其余情况核对启动分区、预读完整系统分区、再次核对启动分区，最多写一次，立即读回逐字节比对并复核启动分区。写入后状态不确定时保持供电，不要重复写入。

核对成功后在电脑本次私有目录查看 `stock-check.txt`。0 次写入表示已经匹配原厂，1 次表示写入并读回。还原后的 `after.bin` 只能用于离线复验。

直接还原依赖可用的引导程序、USB 通道和完整预读。它不启动独立救援系统。原厂还原可能移除持久登录入口。它不会清除用户数据。
