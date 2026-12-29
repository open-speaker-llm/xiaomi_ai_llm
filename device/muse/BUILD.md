# 构建 LX06 Muse V8 纯语音版

[使用方法](README.md) · [安装和回退](INSTALL.md) · [V8 各批次验证记录](../../docs/testing/2026-12-29-lx06-muse-migration.md)

新装请先构建公开豆包持久版和 Muse 工具包。旧设备使用原包和原维护命令。两套程序清单不可互换。

需要仓库内的 `device/muse`、`device/doubao` 及[分流源码清单](../doubao/releases/duplex10-route.sha256)指向的文件。请保留完整仓库目录结构。从仓库根目录执行下列命令。构建和打包不连接音箱，不需要个人密钥、令牌、邮件授权或作者的 `backups/`。

## 准备工具和依赖

实测主机为 Apple Silicon Mac，使用 Python 3.14.4、Rust 1.96.0（含 rustfmt、Clippy 和 `aarch64-unknown-linux-musl` 目标）、Zig 0.16.0、cargo-zigbuild 0.22.3、Git、uv 和系统 C 工具链。配对构建和 SDK 测试在电脑上单独使用 Python 3.12.13。音箱端只运行 C 和 Rust 配对程序。运行下面的下载命令前请先安装这些工具。Rust 工具链可使用 rustup 管理。保持 cargo-zigbuild 所在目录在 PATH 中。

```sh
export WORK="$HOME/lx06-muse"
umask 077
mkdir -p "$WORK"
export PATH="$(dirname "$(rustup which cargo)"):$HOME/.cargo/bin:$PATH"
export CARGO_HOME="$WORK/cargo"
export MUSE_TEST_PYTHON="$WORK/py/bin/python3"
export MUSE_SDK_DIR="$WORK/pair/sdk"
cargo fetch --locked --manifest-path device/doubao/Cargo.toml
cargo fetch --locked --manifest-path device/muse/Cargo.toml
cargo fetch --locked --manifest-path device/muse/pairing/native/Cargo.toml
uv venv --python 3.12.13 "$WORK/py"
uv pip install --python "$MUSE_TEST_PYTHON" certifi==2026.11.20 cryptography==46.0.7 websockets==16.1.1
```

只需验证公开分流和音频适配器时，完成 Rust 依赖下载后执行下面的命令。无需 SDK、设备固件或实机。预期最后一行是 `LX06_DOUBAO_CHECK_OK`。

```sh
python3 device/muse/build_release.py "$WORK/check" --check
```

## 构建蓝牙配对程序

```sh
PATH="$WORK/py/bin:$PATH" sh device/muse/pairing/build.sh "$WORK/pair"
python3 device/muse/pairing/test_session.py
```

脚本下载 [Muse Gadget SDK](https://github.com/meta/muse-gadget-sdk/tree/e09d853cb949c707c443a98f8463cd83226885dc) 和 [BlueZ](https://github.com/bluez/bluez/tree/fc302ab6774cbf2ad20bd7a020bb0eff353863de)。请查看各上游项目的许可证。仓库不包含预编译包。详情见[本机蓝牙配对](pairing/README.md)。

- 两个音箱程序均为 AArch64 静态可执行文件。C 程序 `radio` 管理蓝牙、进程隔离和首次写入。Rust 程序 `pair-worker` 处理手机确认和 HTTPS 账号校验。压缩归档 `probe.tgz` 只包含后者。
- 构建会回放 SDK 参考数据，运行 Clippy、Rust 单元测试以及模拟手机和本地 TLS 测试。模拟测试使用进程间套接字，覆盖 4 种 MTU、手机断开、拒绝授权、网络和存储异常。正式程序不启用测试功能。
- 看到 `PAIR_PACKAGE_OK` 表示配对归档和蓝牙程序与预期摘要一致。配对会话测试另行检查取消、已有配对、网关恢复、原本关闭和状态不明等情况。

已有完整缓存时可离线重建。新目录只需复制上次构建中版本正确、没有本地改动的两个 Git 检出目录。保留前面的 Cargo 缓存和 Python 环境。

```sh
mkdir "$WORK/pair-retry"
cp -R "$WORK/pair/sdk" "$WORK/pair/bluez" "$WORK/pair-retry/"
PATH="$WORK/py/bin:$PATH" sh device/muse/pairing/build.sh "$WORK/pair-retry" --offline
export MUSE_SDK_DIR="$WORK/pair-retry/sdk"
```

## 构建共享文件和豆包

在同一终端按[公开持久版的电脑构建步骤](../doubao/PUBLIC.md#在电脑上构建)下载 XZ 源码，获取 `device/ettsc` 的 Rust 依赖，构建共享文件和豆包。运行到 `test_public.py` 即可，先不要上传。已经构建过的机主直接复用工作目录。公开流程不读取 `diagnostics-v1` 或 `package-v27`。具体替代方法和适用范围见[原有材料说明](../doubao/PUBLIC.md#公开构建怎样替代原有材料)。

## 构建全双工语音程序

下列步骤只使用本机文件和回环地址。输出目录必须是新目录。始终使用同一终端或重新设置上面的环境变量。

```sh
export INPUTS="$WORK/runtime/inputs"
export CARGO_NET_OFFLINE=true UV_OFFLINE=1 PIP_NO_INDEX=1
python3 device/muse/build_release.py "$WORK/build" --public-inputs "$INPUTS"
python3 device/muse/test_provision_mail.py
python3 device/muse/dialogue/trial/test_guard.py
python3 device/muse/dialogue/trial/test_sleep_probe.py
python3 device/muse/dialogue/test_wait_led.py "$WORK/build/dialogue/out/persistent"
```

预期输出包含 `LX06_MUSE_DIALOGUE_OFFLINE_OK` 和 `LX06_MUSE_FULL_DUPLEX_OK`。公开构建在独立副本中启用 Rust 的 `voice-only` 特性。全双工客户端不再包含 `wait-once` 命令，启动检查不打开音量按键设备。安装包不构建独立按键客户端。新工具使用原厂全双工，启用等待灯、提示语和可选邮件唤醒逻辑。只有机主配置邮件后才可发信。待机守护、开机切换和凭据管理都由安装工具负责。

## 生成多模型语音助手持久安装版

完成上面的公开构建后，维护者可按[本机安装助手的打包步骤](installer/README.md#维护者打包)生成上传前的容量预检脚本、独立运行的 `.run` 和带校验清单、说明、[迁移实测记录](../../docs/testing/2026-12-29-lx06-muse-migration.md)及对应源码的预览 ZIP。无需下文的电脑端安装工具包。

V8 修订 4 的基础程序使用 `device/doubao/build.sh` 的 `--models` 参数。全双工程序使用 `build_release.py` 的 `--model-inputs` 参数。两者均在独立构建目录启用服务选择，运行同一组离线分流测试，校验各自的运行清单。压缩文件和安装文件的名称与旧批次相同，请分目录保存。

安装助手在写入前校验基础程序和全双工程序的完整构建产物。写入时会根据服务选择保留或移除豆包客户端。启动时分别检查共享清单和可选程序。模型选择保存在音箱私有目录 `/data/lx06-full/models`，只含编号，不含密钥。按需分流尚未实机验证。

电脑端旧工具包仍使用 `--public` 和 `--public-inputs` 生成的程序。它没有服务选择菜单。维护旧设备时请用原批次工具。

## 生成私有安装工具包

```sh
python3 -I device/muse/kit.py pack "$WORK/build" "$(dirname "$MUSE_SDK_DIR")" "$WORK/kit"
python3 -I device/muse/test_kit.py "$WORK/kit"
python3 -I device/muse/dialogue/permanent/test_deploy.py --kit "$WORK/kit"
(
  cd "$WORK/kit" && shasum -a 256 -c SHA256SUMS && python3 -I kit.py verify
)
```

`kit.py pack` 只复制列入清单的管理源码、公开启动脚本基线、2 个配对文件和 7 个全双工运行文件。不会复制整个构建目录。核对代码来源后再运行工具。包内的 `SHA256SUMS` 可检测意外变化，不能替代可信分发渠道。

| V8 纯语音版校验项 | SHA-256 |
|---|---|
| `voice/install.sha256` | `92b258149abc5dfb6f8714964a397f39b8b196f3795166026d3cc7c27b78900a` |
| `voice/lx06-muse-dialogue` | `04078926a11706b88f8f3a082230df8ecfe71813d9e9051108a24daac14911da` |
| 全双工 `boot.voice` | `5663233029f98bee5fd91ee43abb27a865fd14607fc26867442ab8a1133a772d` |

`KIT_OK` 表示本地包及由它生成的启动入口均通过校验。下一步先[上传豆包、配置密钥并验证开机](../doubao/PUBLIC.md#首次上传)，再做 [Muse 安装与回退](INSTALL.md)。不要向其他人发送工具包或个人配置。

## 保留旧设备的维护方式

原维护者仍可用[原 6 个输入](../doubao/BUILD.md#重建稳定版)和 `python3 device/muse/build_release.py "$WORK/legacy" --inputs "$HOME/lx06-build-inputs"` 复现旧运行包。旧包的 `voice/install.sha256` 摘要为 `6b05860d8ab863e924a73a550b36eafe4f211ea8131deb19e5ef11cd934bfabd`。本版 `kit.py pack` 仅接收纯语音公开版清单。已有设备按[原安装方式](INSTALL.md#已有安装)维护。早期实机使用的四键程序有独立摘要，变更和回退请继续使用[旧版管理工具](dialogue/permanent/README.md)。无需迁移或重新绑定。
