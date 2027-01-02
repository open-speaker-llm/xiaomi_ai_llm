<a id="lx06-部署"></a>

# 小爱音箱 Pro（LX06）：试用包路线（已有 SSH）

[设备目录](README.md) · [文档中心](../README.md) › **LX06 试用**

**适用于已能用 root SSH 登录原厂运行系统的情况。** 原厂机还没有 SSH 时，请用 [LX06 首次接入](lx06.md)，不要套用 S12A 步骤。

先问「小爱同学，现在几点了」，确认原厂语音可用。

| 目的 | 链接 |
|---|---|
| 安装 DeepSeek 临时试用包 | 下方 [部署](#lx06-部署) |
| 语音复测 | [验收](#lx06-验收) |
| 固件 `1.94.13` 只读比对 | [比对](#lx06-compare) |

## 部署试用包

本节安装 **DeepSeek 临时试用包**。要用「呼叫豆包」进入全双工对话，请先核对[豆包版的部署条件](../../device/doubao/DEPLOY.md)。试用包不含豆包客户端。

**仅适用于 LX06、`1.94.14`、板号 `3`、`boot0`，根分区为只读的 `/dev/mtdblock4`。** 固件为 `1.94.13` 时请保留原版本，按[只读比对](#lx06-compare)反馈。其他固件请停止安装。

在 macOS 或 Linux 电脑上操作。需要 Bash、SSH 和自己的 DeepSeek API 密钥。音箱须能用 root SSH 登录正常运行的原厂系统，有可用恢复途径，并能正常报时。[真机验收范围](../dev/2026-12-15-lx06-trial.md)

### 验证首次登录（可选）

在已获授权且已开通 SSH 的设备上，在**电脑**终端执行只读检查。示例端口 `2222`，请换成自己的地址、端口和密钥参数。首次连接先核对主机指纹。

```sh
ssh -p 2222 root@192.0.2.10 'id -u && micocfg_model && uci -c /usr/share/mico get version.version.ROM'
```

三行结果应依次为 `0`、`LX06`、`1.94.14`。结果不符时停止。符合后继续下方安装。机主无需下载源码或准备构建文件。

1. 下载 [lx06-1.94.14-trial.zip](https://github.com/open-speaker-llm/xiaomi_ai_llm/releases/download/lx06-1.94.14-trial.1/lx06-1.94.14-trial.zip) 和 [校验文件](https://github.com/open-speaker-llm/xiaomi_ai_llm/releases/download/lx06-1.94.14-trial.1/lx06-1.94.14-trial.zip.sha256)。[发布页](https://github.com/open-speaker-llm/xiaomi_ai_llm/releases/tag/lx06-1.94.14-trial.1)中的 Source code 只含源码。[开发者构建](../../tools/lx06-route/README.md#构建)
2. 在下载目录运行下面的命令。Linux 如果没有 `shasum`，把第一行换成 `sha256sum -c lx06-1.94.14-trial.zip.sha256 &&`。如果已有 `lx06-trial` 文件夹，请换一个空目录解压。

   ```sh
   shasum -a 256 -c lx06-1.94.14-trial.zip.sha256 &&
     unzip lx06-1.94.14-trial.zip &&
     cd lx06-trial &&
     bash install.sh check
   ```

3. 输入音箱 IP 或已有 SSH 别名和端口。助手只读检查机型、固件、分区、内存、空间和八个原厂文件。看到「设备检查通过」后，在同一终端运行 `bash install.sh`。如有冲突或文件不匹配，请停止并[查看排障说明](../advanced/troubleshooting.md#lx06-排障)。
4. 按提示输入连接信息和密钥。已有密钥会沿用。助手会上传、校验并启动试用包，期间会短暂重启原厂语音服务。看到 `FULL_READY` 后进行下方语音验收。只有 `START_REQUESTED` 时请等候。超时后用 `bash install.sh status` 检查状态。

结束时在同一目录运行 `bash install.sh stop`，确认小爱可以报时。要移除试用包和本次新建的密钥，**重启前**再运行 `bash install.sh clean`。试用目录是 `/tmp/lx06-route-package`。重启会清空它，单独存放在 `/data/lx06-full/api_key` 的密钥仍保留。助手不会删除已有密钥或归属不明的密钥。[包内使用说明](../../tools/lx06-route/trial/README.md)

<a id="lx06-验收"></a>

## 语音验收

免编译试用包关闭自动搜索。已安装 `duplex10` 的机主可另试[点名补问](../advanced/conversation.md#lx06-上分两句问-deepseek)和[按需联网](../dev/2026-12-13-lx06-parity.md#语音复验)。

按[第 5 期实拍](https://www.bilibili.com/video/BV12eCfzKECQ/)试下面的对话。试用包已开启提示音和原厂续听。

| 什么时候说 | 说什么 | 听到或看到什么 |
|---|---|---|
| 启动就绪 | 小爱同学，现在几点了？ | 小爱报时。已绑定灯具时可再试开灯 |
| 报时结束 | 小爱同学，用一句话介绍杭州西湖。 | 双声提示，绿灯亮起。播报时绿色跑马灯转动 |
| 单声收尾播完 | 那什么时候最适合去呢？ | 不用再唤醒，回答仍围绕西湖 |
| 下一次单声收尾播完 | 下雨天适合去哪儿？ | 回答沿用上下文。保持安静，等设备回待机 |

**试用到这里结束。** [停止临时包并确认原厂恢复](../advanced/operations.md#lx06-停止)。有共享运行时和既有开机维护入口时，再按 [LX06 持久部署](../advanced/autostart.md#lx06-自启动)或 [lx06.md 持久与重启验证](lx06.md#lx06-自启动)。

<a id="lx06-compare"></a>

## 1.94.13 已有 SSH，怎样参与兼容性验证？

**保留现有固件，先不要安装。** USB 能连上 SSH，只说明可以登录。试用包要求在正常启动的原厂语音系统里运行。若当前只进入了临时恢复系统，先说明这一点，不要为了比对切换分区或写入固件。

只在自己的或已获授权的 LX06 上操作。在电脑上单独下载 [lx06-compare.sh](https://github.com/open-speaker-llm/xiaomi_ai_llm/releases/download/lx06-1.94.14-trial.1/lx06-compare.sh) 和 [校验文件](https://github.com/open-speaker-llm/xiaomi_ai_llm/releases/download/lx06-1.94.14-trial.1/lx06-compare.sh.sha256)。无需下载 ZIP。可先[查看脚本](../../tools/lx06-route/lx06-compare.sh)。它只读取机型、固件版本、板号、启动和挂载信息，比对八个原厂语音文件。它不写文件、不重启服务、不读取密钥，也不会自动提交结果。

1. 在下载目录运行 `shasum -a 256 -c lx06-compare.sh.sha256`。Linux 也可用 `sha256sum -c lx06-compare.sh.sha256`。看到 `lx06-compare.sh: OK` 后继续。
2. 在**电脑**终端沿用已能登录的 SSH 命令。把下面的示例端口和地址换成自己的。若原命令用了私钥或 SSH 别名，保留原参数，在末尾加上 `'sh -s' < lx06-compare.sh`。

   ```sh
   ssh -p 22 root@192.0.2.10 'sh -s' < lx06-compare.sh
   ```

3. 如愿意协助测试，请在 [Issue #33](https://github.com/open-speaker-llm/xiaomi_ai_llm/issues/33) 只粘贴 `LX06_COMPARE_V1` 到 `END_LX06_COMPARE` 的内容，并注明是正常系统还是临时恢复系统。请勿上传完整终端截图、SSH 命令、IP、序列号、固件、日志或密钥。

`same` 表示文件与 `1.94.14` 基准一致，`different` 表示不同，`mounted` 表示路径被临时挂载覆盖，`unreadable` 表示无法读取。即使八项全是 `same`，仍需在 `1.94.13` 真机验证启动、问答和恢复。请勿绕过版本检查。