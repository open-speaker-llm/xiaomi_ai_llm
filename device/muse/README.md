# LX06 直连个人 Muse

**本机已启用原厂全双工语音待机，并已设置开机自动启动。** 说“小爱同学，打开 Muse”。配好邮件唤醒后，橙色跑马灯表示正在等待云端。确认休眠后，音箱会在播放本地提示时发送唤醒邮件。等绿灯亮起，听完 Muse 的问候或两声提示音后再提问。可以连续追问，也可以在长回答中插话。立即结束请按静音键。详见[语音版用法](dialogue/README.md)、[当前版本管理和回退](dialogue/permanent/README.md)及[第四版实测记录](../../docs/testing/2026-12-28-lx06-muse-memory.md)。

**下文只适用于回退后的四键版。** 全双工版运行时四键待机已停用。请勿同时启用两个入口。原四键版适用于小爱音箱 Pro LX06 板号 3、boot0、固件 1.94.14 和本项目的豆包 duplex10 音频适配器。查看[首次配对和按键版实测记录](../../docs/testing/2026-12-27-lx06-muse-account.md)。

## 四键版用法

1. 保持音箱 Wi-Fi 联网。日常使用不需要启动 Mac 或连接蓝牙。首次配对后可关闭手机 Muse 的“允许社区设备”。如果音箱迟迟连不上，先在 iPhone 上打开同一账号的 Muse，让云端实例恢复。实测成功的那次，iPhone 上的 Muse 保持打开。
2. 确认在场人员知情同意，音箱未静音，其他助手空闲，账号没有其他通话。一次新通话可能替代已有通话。能接触音箱的人都能通过这组按键使用你的账号和额度。
3. 在 **10 秒内**依次短按 **音量减、音量加、音量减、音量加**，每次都松开。不要喊“小爱同学”。音量键的原厂功能仍有效，在音量上下限附近，最后音量可能变化。
4. 听到 **两声提示音** 后稍停半秒再提问，例如“请用中文回答，三加五等于几”。每次最多收音约七秒。通话接通且播放器返回成功后，客户端会自动收音，即使现场没听到声音。**没听清两声时请按静音键中止。**
5. 等待音箱播报。每组按键只发起一轮问答。再次提问请等播报结束几秒后重复第 3 步。语音客户端收到服务端结束确认后才播放回复，暂不支持直接追问或播放中打断提问。

**隐私与费用。** 待机时 Muse 只等按键，不连接云端，不收音。小爱仍保留原厂唤醒能力。问答复用原厂识别通路，小爱也可能处理语音并播放网络故障提示。客户端不保存录音或转写，不为 Muse 开放命令执行、文件管理或局域网访问。云端数据处理受账号设置约束。个人免费账号已完成问答。周用量没有可比较的读数，未确认共用手机免费额度。没有配置付费模型接口。

## 四键版待机管理

日常按键不依赖维护端。需要管理时，在 Mac 的项目根目录运行下表命令。使用 Python 3.9 或更高版本、本机已有的固定主机密钥连接脚本和 `backups/lx06-doubao-stable-duplex10-20261222/installed.tar`。工具会核对目标、启动文件和待机脚本。上述备份及连接配置不随客户端压缩包分发。

| 目的 | 命令 |
|---|---|
| 核对当前状态 | `python3 device/muse/standby.py status` |
| 立即停用并取消开机待机，保留配对 | `python3 device/muse/standby.py disable` |
| 恢复待机及开机自动启动 | `python3 device/muse/standby.py enable` |
| 彻底撤下待机脚本并恢复原开机入口，保留客户端和配对 | `python3 device/muse/standby.py remove` |
| 撤下后检查环境 | `python3 device/muse/standby.py check` |
| 重新安装待机脚本和启动段，安装后再执行 `enable` | `python3 device/muse/standby.py install` |

正常待机显示 `HOOK_OK`、`AUTO_ENABLED`、`STANDBY_RUNNING` 和 `WAITING_FOR_KEYS`。启用后先等原厂音频和豆包就绪。每轮等待最多 180 秒，到期后自动重新进入等待，无需手动开窗。窗口交替的短暂间隔可能漏掉按键。状态记录只保留当前与最近一轮的阶段、计数和时间。

如需在 Mac 上离线检查待机脚本，运行 `python3 -B device/muse/test_standby.py`。它读取稳定版备份，检查启动段、原入口摘要、客户端版本和管理操作，不连接音箱。

- 按静音键可以中止当前语音。静音时显示 `MUTED`，解除静音后自动恢复按键等待。静音影响整台音箱。只想停用 Muse 请使用 `disable`。
- 出现 `BLOCKED` 时，先核对账号授权、周额度、最近一次退出状态及版本。排除原因后执行 `enable`。避免重复触发付费或额度受限的请求。
- 开机入口为 `/data/lx06-maintenance/ssh-start.sh`。新增段独立启动 `/data/lx06-muse/standby.sh`，原入口保存在 `/data/lx06-muse/boot.before-muse`。**回退豆包前先执行 `remove`**，以便恢复豆包回退工具要求的原启动摘要。如果入口已被其他维护操作修改，本工具拒绝覆盖。
- 首次安装已在这台音箱完成。管理操作不会重启音箱、重新配对或暂停米家网关。

## 四键版单次诊断

先用 `disable` 停用自动待机，避免两个客户端争用设备。完成后运行 `enable` 恢复。下列四种命令均在本机延迟六秒启动，命令返回后管理连接即可断开。

单独播放两声提示音。不连接 Muse，不收音，不修改系统音量。请在现场确认能听清。

```sh
connect=backups/lx06-recovery-20261110-final/connect.command
"$connect" '/bin/sh -s -- cue-test' < device/muse/session.sh
```

只核对授权和云端服务。此操作不发起通话，不刷新凭据。

```sh
connect=backups/lx06-recovery-20261110-final/connect.command
"$connect" '/bin/sh -s -- check' < device/muse/session.sh
```

单独检查加密连接。音箱在连接成功后立即断开。此操作不申请通话，不播放，不收音。连接返回 502、503 或 504 时，客户端最多请求唤醒一次当前账号选定的云端实例。仅在唤醒成功后尝试恢复连接，不重试语音通话。

```sh
connect=backups/lx06-recovery-20261110-final/connect.command
"$connect" '/bin/sh -s -- check-link' < device/muse/session.sh
```

仅在机主准备好后使用以下命令。它等待一次实体按键操作。一次等待最多允许发起一场短通话。超时后自动退出。

```sh
connect=backups/lx06-recovery-20261110-final/connect.command
"$connect" '/bin/sh -s -- wait-once' < device/muse/session.sh
```

启动命令打印 `DETACHED` 和本次的结果目录。维护端稍后可使用同一连接脚本查看该目录里的 `status`。只包含阶段、计数、时间和退出码。不要读取或传输配对文件。看到 `DONE 0` 后结合具体阶段判定结果。

| 标记 | 含义 |
|---|---|
| `DEVICE_AUTH_OK UNIQUE_SERVICE_OK` | 账号凭据通过验证，且明确选中一个租用实例 |
| `TRANSPORT_AUTH_OK NO_CALL` | 加密连接已验证并关闭，没有通话 |
| `EDGE_HTTP=502` 后接 `WAKE_HTTP=401` | 连接失败，设备唤醒请求被拒绝。用同一账号打开手机 Muse，稍后检查连接。保留已有配对 |
| `STOP wake_cooldown` | 等待期内仍连不上实例。为保护账号请求额度，不重复请求唤醒 |
| `WAIT_PHYSICAL_TRIGGER` | 等待按键，不收音 |
| `KEY_STEP=1` 至 `KEY_STEP=4` | 已识别的按键次数，每次按下并松开算一次 |
| `STOP wrong_keymap` | 设备树中的按键定义不匹配。此型号实测音量减为 115，音量加为 139，播放为 114，静音为 102 |
| `LOCAL_TRIGGER_OK` | 本次按键顺序正确 |
| `VOICE_SESSION_READY` | 服务确认了本次通话身份 |
| `CAPTURE_START`、`CAPTURE_STOP` | 原厂单轮收音开始和结束 |
| `INPUT_FRAMES`、`REPLY_BYTES`、`END_ACK=1` | 发送的输入帧数、收到的回复字节数和通话结束确认 |
| `PLAYBACK_DONE` | 本机播放器正常退出，实际听感还需机主确认 |
| `STOP quota_or_rate_limit` | 额度或速率限制。停止测试，查看手机用量 |
| `STOP access_expired` | 只读检查发现凭据已过期。按键发起的测试才会尝试一次刷新 |
| `STOP refresh_locked` | 上次刷新结果不明。拒绝自动重试，避免重复提交旧凭据 |

## 本机文件

- 音箱的 `/data/lx06-muse/` 权限为 0700。客户端 `lx06-muse` 权限为 0700。文件 `sdk_token`、`identity.json`、`pairing.json` 权限为 0600。只有设备管理员可直接读取。文件未做硬件加密。不要上传该目录、备份到共享仓库或在聊天里粘贴内容。
- `LX06-Muse.command` 仅用于首次配对前将专用 SDK 令牌写入尚未配置的目标音箱。机主在终端隐藏输入。若已有设备目录，脚本拒绝覆盖。已绑定的机主无需再次运行。
- 机主若不再使用，请在手机 Muse 的设备页移除对应设备，在[官方令牌页](https://gadgets.muse.ai/settings/sdk-tokens)撤销这台音箱的专用令牌。撤销设备授权和撤销 SDK 令牌分别处理。转让设备前还需清除音箱上的专用文件。
- `session.sh` 核对本次实测客户端的 SHA-256。仅有 `wait-once` 会等待按键。单次调用结束后程序退出。`standby.sh` 负责再次进入等待。`enabled` 是待机启用标记，`.wake-after` 只记录下次允许请求唤醒的时间。

## 复现构建

在 Mac 上准备 Rust 1.96.0、目标 `aarch64-unknown-linux-musl`、cargo-zigbuild、Zig 0.16.0、Python 3.12 和 Git。使用单独目录放 SDK 与测试依赖。以下命令从项目根目录运行。回环测试只使用本地 Python 模拟端。构建命令不访问音箱。

```sh
work=$(mktemp -d)
git clone --filter=blob:none --no-checkout https://github.com/meta/muse-gadget-sdk.git "$work/sdk"
git -C "$work/sdk" sparse-checkout set linux
git -C "$work/sdk" checkout --detach e09d853cb949c707c443a98f8463cd83226885dc
python3.12 -m venv "$work/venv"
"$work/venv/bin/python" -m pip install 'certifi==2026.11.20' 'cryptography==46.0.7' 'websockets==16.1.1'
export MUSE_SDK_DIR="$work/sdk" MUSE_TEST_PYTHON="$work/venv/bin/python"
sh device/muse/build.sh
```

主程序默认生成至 `device/muse/target/aarch64-unknown-linux-musl/release/lx06-muse`。本次安装包中的客户端摘要为 `ab6e6298aaee70f2169677c01c3106f6cf9db8fd24afbfbb1b4de046fdb6fc53`。编译路径、工具链和证书版本可能影响摘要。请核对来源和构建结果，保留启动前的摘要校验。

`install.py` 用于已配对、还未安装客户端的设备。它核对型号、固件、存储和原厂音频适配器后，只添加 `/data/lx06-muse/lx06-muse`，拒绝覆盖已有文件。当前实机已经安装。首次安装的命令为 `python3 device/muse/install.py device/muse/target/aarch64-unknown-linux-musl/release/lx06-muse`。
