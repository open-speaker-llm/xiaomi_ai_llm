# LX06 用自身蓝牙进入 iPhone 的 Muse 配对确认页面

2026 年 12 月 27 日 · 小爱音箱 Pro LX06 · 板号 3 · 固件 1.94.14 · boot0 · 豆包 duplex10

**后续测试已完成正式绑定。** 见[正式授权及独立联网实测](2026-12-27-lx06-muse-account.md)。以下内容保留 16:58 至 17:06 的首次确认页测试结果。

**iPhone 上的 Muse 已通过 LX06 自带的蓝牙进入社区设备或配对确认页面。** 这次没有再出现“需要更新固件”的提示。音箱没有升级固件。手机与音箱直接通信，Mac 只负责编译、临时投放程序和查看状态。

测试按约定停在确认前。手机没有完成账号授权。音箱没有保存账号凭据，也没有发起云端语音会话。能否共用手机的免费额度仍待验证。音箱上没有安装常驻服务或独立启动入口。

## 实际 iPhone 测试

16:58 至 16:59，LX06 以 `MuseGadgetXXXXXX` 广播。其中 `XXXXXX` 代表已隐藏的设备尾号。

| 阶段 | 证据 | 结论 |
|---|---|---|
| 开始连接 | `LINUX_SDK_READY`、`PHONE_CONNECTED attempt=1`、`NOTIFY=1`、`GATT_MTU=517` | 手机连到音箱并订阅通知 |
| 获取设备信息 | `LINK_GET_DEVICE_INFO`，音箱提交 160 和 135 字节的两条通知 | 设备信息分片长度与官方 Linux 实现一致 |
| 手机显示 | 用户反馈“出现社区设备或配对确认页面” | 本次通过了此前显示升级提示的步骤。未进一步区分两类页面 |
| 截止点 | 音箱未记录 `LINK_CLIENT_HELLO` 或 `auth_ok` | 尚未验证真机握手、账号绑定或额度 |

### 和首轮测试的差异

音箱使用 [Meta Linux SDK](https://github.com/meta/muse-gadget-sdk/tree/e09d853cb949c707c443a98f8463cd83226885dc/linux) 的原版 `SetupController` 和 `PairingSession`。自编的 64 位程序使用 [BlueZ 共享组件](https://github.com/bluez/bluez/tree/fc302ab6774cbf2ad20bd7a020bb0eff353863de/src/shared) 提供 GATT 服务，通过本机套接字调用 32 位 Python 配对组件。配对组件以 UID 65534 在临时目录内运行。程序只向组件转交设备信息请求和握手起始请求。它拒绝继续处理加密授权记录。

| 对照项 | [首轮 C 组件的最后一次连接](2026-12-27-lx06-muse-ble.md#实际-iphone-测试) | 本轮 Linux 组件 |
|---|---|---|
| 设备名 | `MuseGadget-XXXXXX` | `MuseGadgetXXXXXX` |
| 确认方式 | `confirm_press`，设备按键 | `confirm_app`，手机确认 |
| 网络字段 | `wifi=none` | `network_ready=true` |
| 设备信息通知 | 160、130 字节 | 160、135 字节 |
| 服务 | GAP、Muse Link 和标准设备信息服务 | GAP 和 Muse Link |
| 米家蓝牙网关 | 同时运行 | 临时暂停一次 |

两次都使用配对协议 5 和广播标志 `0x00`。[设备信息生成逻辑](https://github.com/meta/muse-gadget-sdk/blob/e09d853cb949c707c443a98f8463cd83226885dc/linux/src/musegadget/ble_setup.py#L225-L260)和[确认策略](https://github.com/meta/muse-gadget-sdk/blob/e09d853cb949c707c443a98f8463cd83226885dc/linux/src/musegadget/pairing.py#L233-L245)采用 SDK 的 Linux 实现。实测前，音箱向 Muse 服务发出未携带凭据的 HTTPS 请求。证书校验通过，服务返回 HTTP 401。此检查只验证服务可达。多项条件同时改变，暂时不能确定首轮升级提示的唯一原因。

## 米家网关恢复记录

首轮测试出现过[延迟硬件重置](2026-12-27-lx06-muse-ble.md#米家网关的影响)。本轮只临时暂停了一次原厂网关服务，并设置独立的超时恢复流程。网关开关、米家配网、Wi-Fi 和开机配置均未修改。暂停至检测到服务恢复约 **84 秒**。这段时间依赖该网关的远程控制和自动化可能受影响。

- 16:59:41，原厂日志重新出现 `GAP Ready` 和 Mesh 初始化完成记录。网关状态为已启用、运行中、`BTMESH_IDLE`。
- 从开窗到恢复初期，日志筛选命中两条蓝牙异常记录。17:00 日志轮换后已无法复核原文，不能确定具体类型。17:00 到 17:06 未再检出同类记录。内核最近一次蓝牙串口重注册仍对应首轮的 16:29 左右。
- 17:05:53 复查，`bluetoothd`、`bluez_mibt_classical`、`bluealsa` 和 `mibt_mesh_rtl` 均在运行。网关程序摘要与测试前一致。助手状态为 `FULL_READY`。豆包客户端与 [duplex10 清单](../../device/doubao/releases/duplex10.sha256)一致。测试广播实例、ATT 监听和音箱上的测试目录均为 0。

未逐一检查家庭外设。服务恢复时间无法代表每台外设的恢复时间。此次没有验证 Muse 配对广播和米家网关可长期并行运行。

## 音箱上的离线复测

使用 Alpine 3.23 ARMv7 的 CPython 3.12.16 和 cryptography 46.0.7。原始 64 位 Python 方案触发内存保护后改用 32 位运行库。复测使用 SDK 自带测试数据，无需手机、账号或蓝牙广播。

| 检查项 | 结果 |
|---|---|
| SDK 新建临时会话 | 返回 `pairing_ready` 后关闭 |
| SDK 模拟手机在线 | MTU 23、185、247、517 全部返回 `pairing_confirmed` 和 `auth_ok`。只写模拟内存，均未持久化 |
| SDK 模拟手机断网 | 返回 `wifi_failed`，无写入 |
| 本机 GATT 回环 | MTU 517。设备信息分为 160 和 135 字节。模拟握手响应分为 160、160、160 和 32 字节。收到模拟加密记录后停止，`confirmed=0 saved=0`、`GATT_LINUX_LOOPBACK_OK` |
| 资源占用 | 最后一次 SDK 模拟运行的文件占用 12,540 KiB，Python 进程峰值 RSS 为 13,528 KiB，监测到的系统可用内存最低为 19,564 KiB。这些值不能直接相加，也不代表完整语音客户端的峰值 |

本次离线复测使用独立的 Linux 验证包。该包与后续的[语音客户端](../../device/muse/README.md)分开维护。

## 首次确认页测试结束时的待验证项

1. 给音箱增加本地启动与退出配对的入口。保留独立设备身份。验证内存、持久存储和网关兼容性。
2. 由机主明确同意正式绑定后，在可信的本地环境使用[设备专用 SDK 令牌](https://gadgets.muse.ai/settings/sdk-tokens)。确认真实握手、凭据保存、刷新和撤销。不要在聊天、日志或仓库中传递令牌。
3. 按[额度验证步骤](2026-12-27-lx06-muse.md#额度验证步骤)验证短语音的用量。最后关掉 Mac，让手机临时离线，实测音箱能否独立完成唤醒、问答、追问和退出。
