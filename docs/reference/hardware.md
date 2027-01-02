# 设备与准备

[文档中心](../README.md) · [还没有 SSH](../getting-started/bringup.md) · [已能登录](../getting-started/quickstart.md)

先看机身标签，再看系统代号、固件版本和实际根分区。产品型号、系统代号和主板丝印可能不同。外观相似的设备也可能使用不同固件。

## 实测设备

| 系统代号 | 已实测固件 | 上手入口 |
|---|---|---|
| 初代小米 AI 音箱（S12A，产品型号 MDZ-25-DA） | `boot0` `1.54.8`、`boot1` `1.76.54` | [核对系统](#核对-s12a-系统) · [准备串口](../getting-started/bringup.md#s12a) |
| S12（社区实测；零售型号未核实） | `boot1` `1.74.18`（黑板） | [与 S12A 的差异与边界](s12-model-comparison.md) |
| 小爱音箱 Pro（LX06） | `boot0` `1.94.14`、板号 `3`、只读根分区 `/dev/mtdblock4` | [核对条件](../getting-started/bringup.md#lx06) · [核对系统](../../tools/lx06-route/README.md#安装前核对) · [接豆包](../../device/doubao/DEPLOY.md) |

### S12A

#### 核对 S12A 系统

已有 SSH 时，登录**音箱**执行以下只读命令。第一条显示设备代号和 ROM。第二条显示当前挂载为 `/` 的分区。

```sh
awk '$1=="option" && ($2=="HARDWARE" || $2=="ROM") {print $2, $3}' /usr/share/mico/version
awk '$2=="/" {print $1, $3, $4}' /proc/mounts
```

| `HARDWARE` | `ROM` | 根分区 | 走哪条路线 |
|---|---|---|---|
| `S12A` | `1.54.8` | `/dev/mtdblock4` | [boot0 首次部署](../getting-started/quickstart.md#s12a-部署) |
| `S12A` | `1.76.54` | `/dev/mtdblock5` | [boot1 首次部署](../getting-started/quickstart.md#s12a-部署)，留意第 3 步 |

输出缺失或组合不匹配时，先核对[启动和分区关系](../concepts/boot-and-partitions.md)。`mtdblock4` 也可能出现在 LX06 上，不能单凭它判断机型。

#### 主板与串口

[查看接线与线材](../getting-started/bringup.md#2-接上串口确认恢复条件)

| 项 | 值 |
|---|---|
| 产品型号 | MDZ-25-DA |
| 系统 hostname / 内部代号 | S12A |
| PCB 丝印 | `DKSND-S12C-ECHO-AB-20180820` |
| 主控 SoC | Amlogic A113X（四核 Cortex-A53） |
| 内核 | Linux 4.9.61 (aarch64) |
| WiFi / 蓝牙 | Marvell 88W8977-NMV2，双频 Wi-Fi 4 (802.11 a/b/g/n) + Bluetooth 5.2（含 BLE） |
| 存储 | 江波龙（Longsys）FORESEE 品牌 SPI NAND，1Gb（128MB），存 OS / 固件 / 启动代码（分区布局见 [docs/concepts/boot-and-partitions.md](../concepts/boot-and-partitions.md)） |
| 音频 ADC | ES7243 |
| 麦克风采集 | PDM，设备 `/dev/snd/pcmC0D2c`（被 `mipns` 独占） |
| 调试串口 | 主板 JST 插座，115200 8N1 |

![小米 AI 音箱 S12A 主板上的 JST 串口插座位置](../assets/s12a-mainboard-uart-jst.jpg)

上图是拆开后的 S12A 主板参考，左下角白色 JST 插座为调试串口位置；不同批次的丝印和插座朝向可能略有差异，接线前先确认 `TX/RX/GND`。

> 型号标识有不一致：PCB 丝印是 `S12C-ECHO`、系统 hostname 是 `S12A`、产品型号是 `MDZ-25-DA`。这里如实并列，以实测为准。

**风险声明**：

- 首次通过串口建立 SSH 需要拆机。实测主板有 JST 插座，无需焊接。已有可靠 SSH 时跳过建立 SSH 的步骤，保留恢复入口。
- 过程涉及 **读写 NAND 系统分区**，操作失误可能导致设备无法启动（变砖）。本仓库操作手册都附带了备份和回退步骤，但请确保理解每条命令再执行，风险自担。
- 项目设计为保留小爱原有功能，但修改后的每套系统仍需实测；拆机与系统修改可能影响保修。


### LX06

[接入前检查](../getting-started/bringup.md#lx06) · [免编译试用包](../getting-started/quickstart.md#lx06-部署)

部署前通过现有 SSH 核对 `micocfg_model`、ROM、板号、启动分区和实际根分区。命令和预期值见[安装前核对](../../tools/lx06-route/README.md#安装前核对)。分流包复用原厂收音和判停，软件运行内存及私有包目录由管理器检查。

## 开始前应具备什么

| 准备项 | 用途 |
|---|---|
| 自有或获授权的音箱、稳定供电和网络 | 运行原生服务及所选云服务 |
| 开发电脑与 SSH 客户端 | 构建、传输文件和维护；主线不要求电脑常驻 |
| S12A 的 USB-TTL 与转接线 | 首次建立串口维护入口时准备 |
| LX06 的 Micro-USB 数据线 | 原厂机首次接入需要连接机内主板，已有 SSH 可跳过 |
| 所选 LLM 的 API 密钥 | S12A 写入设备私有配置，LX06 保存到设备的私有密钥文件 |
| 已核验的固件备份与可用恢复路径 | 系统分区修改前的前提 |

S12A 自建端侧 TTS 时需要 Rust、Zig 和 cargo-zigbuild，原生追问及本地判停还要匹配所在分区的固件。LX06 使用试用包无需安装编译工具。[开发者构建说明](../../tools/lx06-route/README.md#构建)单独列出依赖。

小米识别与设备原生服务继续沿用音箱自身的联网环境。本项目无需额外的小米云账号轮询程序，这不意味着摆脱小米云依赖。

下一步按机型选择 [S12A 串口与 SSH](../getting-started/bringup.md#s12a)、[S12A 已有 SSH](../getting-started/quickstart.md#s12a-部署)或 [LX06 接入条件](../getting-started/bringup.md#lx06)。
