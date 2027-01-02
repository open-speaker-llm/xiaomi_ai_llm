<a id="从零打通小爱音箱到-llm"></a>
<a id="1-最终要实现什么"></a>

# 从零接入（已迁移）

设备分型号指南已迁到 **[docs/devices/](../devices/README.md)**。本页保留旧书签锚点，正文请打开对应机型文档。

[文档中心](../README.md) › [支持的音箱](../devices/README.md) · [S12A](../devices/s12a.md) · [LX06](../devices/lx06.md)

| 锚点 / 主题 | 新位置 |
|---|---|
| S12A 全流程 | [devices/s12a.md](../devices/s12a.md) |
| LX06 原厂首次接入 | [devices/lx06.md](../devices/lx06.md) |
| LX06 只读比对 | [devices/lx06-trial.md#lx06-compare](../devices/lx06-trial.md#lx06-compare) |
| 先在电脑上准备（S12A） | [devices/s12a.md#先在电脑上准备](../devices/s12a.md#先在电脑上准备) |
| 串口与 boot0 SSH | [devices/s12a.md#4-先通过串口进入音箱](../devices/s12a.md#4-先通过串口进入音箱) · [boot0 手册](../advanced/boot0-ssh.md) |
| 补齐另一套系统 | [devices/s12a.md#5-补齐另一套系统](../devices/s12a.md#5-补齐另一套系统) · [boot1 手册](../advanced/boot1-ssh.md) |
| 自启动与日常 | [autostart.md](../advanced/autostart.md) · [conversation.md](../advanced/conversation.md) |

<a id="lx06"></a>

## LX06

**先在小爱音箱 App 中核对固件。** 试用包适用于小爱音箱 Pro（LX06）`1.94.14`、板号 `3`、`boot0`。原厂机还没有 SSH 时，请阅读 **[LX06 首次接入](../devices/lx06.md)**，不要使用 S12A 串口或分区步骤。已能 SSH 登录的机主见 **[试用包](../devices/lx06-trial.md#lx06-部署)**。固件 `1.94.13` 请保留原版本，只做[只读比对](#lx06-compare)。

<a id="lx06-compare"></a>

### 1.94.13 比对

说明与脚本用法见 **[lx06-trial.md#lx06-compare](../devices/lx06-trial.md#lx06-compare)**（与 [lx06.md](../devices/lx06.md#lx06-compare) 摘要一致）。

<a id="3-准备-mac-环境"></a>
<a id="先在电脑上准备"></a>

## 先在电脑上准备

S12A 与自行构建的开发者：见 **[s12a.md#先在电脑上准备](../devices/s12a.md#先在电脑上准备)**。LX06 机主请使用 **[lx06.md](../devices/lx06.md)**。

<a id="2-完整路线图"></a>
<a id="1-先看要走过的几步"></a>
<a id="s12a"></a>

## S12A

完整独立指南：**[devices/s12a.md](../devices/s12a.md)**（串口 → boot0/boot1 SSH → 客户端 → 验收）。

<a id="4-先通过串口进入音箱"></a>

串口接线、日志与恢复条件：**[s12a.md#4-先通过串口进入音箱](../devices/s12a.md#4-先通过串口进入音箱)**。

<a id="5-打通-boot0-ssh"></a>

**[s12a.md#5-打通-boot0-ssh](../devices/s12a.md#5-打通-boot0-ssh)** · [boot0 SSH 手册](../advanced/boot0-ssh.md)

<a id="6-上传音箱端文件并首次联调"></a>

上传客户端与首轮问答：**[s12a.md#s12a-部署](../devices/s12a.md#s12a-部署)**。

<a id="7-打通-boot1"></a>
<a id="5-补齐另一套系统"></a>

**[s12a.md#5-补齐另一套系统](../devices/s12a.md#5-补齐另一套系统)** · [boot1 SSH 手册](../advanced/boot1-ssh.md)

<a id="8-配置断电自启动"></a>
<a id="9-下一步读什么"></a>

自启动与追问：**[autostart.md](../advanced/autostart.md)** · **[conversation.md](../advanced/conversation.md)** · **[troubleshooting.md](../advanced/troubleshooting.md)**