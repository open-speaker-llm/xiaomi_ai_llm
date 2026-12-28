# 构建 LX06 Muse 第七版

[使用方法](README.md) · [安装和回退](INSTALL.md) · [第七版实测](../../docs/testing/2026-12-28-lx06-muse-v7.md)

需要仓库内的 `device/muse`、`device/doubao` 及[分流源码清单](../doubao/releases/duplex10-route.sha256)指向的文件。请保留完整仓库目录结构。从仓库根目录执行下列命令。构建和打包不连接音箱，不需要个人密钥、令牌、邮件授权或作者的 `backups/`。

## 准备工具和依赖

实测主机为 Apple Silicon Mac，使用 Python 3.14.4、Rust 1.96.0（含 rustfmt 和 `aarch64-unknown-linux-musl` 目标）、Zig 0.16.0、cargo-zigbuild 0.22.3、Git、uv 和系统 C 工具链。配对运行时和 SDK 测试单独使用 Python 3.12.13。运行下面的下载命令前请先安装这些工具。Rust 工具链可使用 rustup 管理。保持 cargo-zigbuild 所在目录在 PATH 中。

```sh
export WORK="$HOME/lx06-muse"
umask 077
mkdir -p "$WORK"
export CARGO_HOME="$WORK/cargo"
export MUSE_TEST_PYTHON="$WORK/py/bin/python3"
export MUSE_SDK_DIR="$WORK/pair/sdk"
cargo fetch --locked --manifest-path device/doubao/Cargo.toml
cargo fetch --locked --manifest-path device/muse/Cargo.toml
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

脚本下载 [Muse Gadget SDK](https://github.com/meta/muse-gadget-sdk/tree/e09d853cb949c707c443a98f8463cd83226885dc)、[BlueZ](https://github.com/bluez/bluez/tree/fc302ab6774cbf2ad20bd7a020bb0eff353863de) 和[指定版本的 Alpine ARMv7 包](pairing/stage/apk.sha256)。请查看各上游项目的许可证。此仓库不提供这些第三方组件的预编译包。

- `radio` 是 AArch64 的蓝牙服务和私有文件写入程序。配对逻辑在限制权限的子进程中运行。为降低内存占用，使用 ARMv7 的 32 位运行库生成 `probe.tgz`，其中包括 Python 运行库、证书和 SDK 模块。
- 回放程序只使用官方测试数据，覆盖 4 种 MTU 和网络不可用场景。正式配对使用 SDK 生成的本机随机身份和手机确认。测试数据不进入正式配对包。
- 看到 `PAIR_PACKAGE_OK` 表示两个文件均与预期摘要一致。会话测试使用临时目录模拟授权成功、取消、已有配对、广播失败和网关恢复。测试不会操作蓝牙设备。

若下载超时，可复用上次的 APK 缓存。使用新目录重建并同步更新 SDK 路径。每个 APK 都会重新校验。

```sh
MUSE_APK_CACHE="$WORK/pair/arm" PATH="$WORK/py/bin:$PATH" \
  sh device/muse/pairing/build.sh "$WORK/pair-retry"
export MUSE_SDK_DIR="$WORK/pair-retry/sdk"
```

## 构建全双工和四键回退程序

要求机主已准备好 [duplex10 的 6 个输入文件](../doubao/BUILD.md#重建稳定版)。它们必须与目标音箱的持久版运行环境一致。默认示例放在 `$HOME/lx06-build-inputs`。

| 子目录 | 文件 |
|---|---|
| `diagnostics-v1/` | `verified-result.json`、`target-probe.log` |
| `ettsc-aarch64-v1/` | `ettsc` |
| `decoder-minimal-v2/` | `xzdec` |
| `package-v27/` | `core.tar.xz`、`xzdec` |

下列步骤只使用本机文件和回环地址。输出目录必须是新目录。始终使用同一终端或重新设置上面的环境变量。

```sh
export CARGO_NET_OFFLINE=true UV_OFFLINE=1 PIP_NO_INDEX=1
python3 device/muse/build_release.py "$WORK/build" --inputs "$HOME/lx06-build-inputs"
python3 device/muse/test_provision_mail.py
python3 device/muse/dialogue/trial/test_guard.py
python3 device/muse/dialogue/trial/test_sleep_probe.py
python3 device/muse/dialogue/test_wait_led.py "$WORK/build/dialogue/out/persistent"
```

预期输出包含 `LX06_MUSE_DIALOGUE_OFFLINE_OK` 和 `LX06_MUSE_FULL_DUPLEX_OK`。新工具默认使用原厂全双工，启用等待灯、提示语和可选邮件唤醒逻辑。只有机主配置邮件后才可发信。待机守护、开机切换和凭据管理都由安装工具负责。

## 生成私有安装工具包

```sh
python3 -I device/muse/kit.py pack "$WORK/build" "$(dirname "$MUSE_SDK_DIR")" "$WORK/kit"
python3 -I device/muse/test_kit.py "$WORK/kit"
python3 -I device/muse/dialogue/permanent/test_deploy.py --kit "$WORK/kit"
(
  cd "$WORK/kit" && shasum -a 256 -c SHA256SUMS && python3 -I kit.py verify
)
```

`kit.py pack` 只复制列入清单的管理源码、2 个配对文件、四键客户端和 7 个运行文件。不会复制整个构建目录。核对代码来源后再运行工具。包内的 `SHA256SUMS` 可检测意外变化，不能替代可信分发渠道。

| 第七版校验项 | SHA-256 |
|---|---|
| `voice/install.sha256` | `6b05860d8ab863e924a73a550b36eafe4f211ea8131deb19e5ef11cd934bfabd` |
| `voice/lx06-muse-dialogue` | `cc9eae2fa87d97c20b73a30769674e154c47e20142fd6c284c27654708328e93` |
| 新编译的 `lx06-muse-keys` | `a8890b0c14af46707089ea725c893c2e948846badb8e2917e7b2ec24d4d5bcac` |

`KIT_OK` 表示本地检查通过。新四键回退程序的摘要与早期实机版本不同，因此新安装使用独立的待机脚本和开机摘要。已有早期维护归档的机主可以继续使用[旧版管理工具](dialogue/permanent/README.md)。下一步参见[安装与回退](INSTALL.md)。
