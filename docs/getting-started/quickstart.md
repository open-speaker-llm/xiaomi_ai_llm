<a id="快速上手"></a>

<a id="0-前提"></a>

# 跑通第一轮对话

[文档中心](../README.md) › [准备](bringup.md) → **首次问答** → [追问](conversation.md) → [自启动](../runbooks/autostart.md)

**只做自己机型的部分。** 本页从已有 SSH、备份与恢复入口开始。原厂 LX06 先看[首次接入](bringup.md#lx06)，S12A 先[准备源码](bringup.md#先在电脑上准备)。先问“小爱同学，现在几点了”，确认原厂语音可用。

| 机型 | 第一次安装 | 只想复测 |
|---|---|---|
| 小爱音箱 Pro（LX06） | [查看免编译试用包](#lx06-部署) | [报时、问答和追问](#lx06-验收) |
| 初代小米 AI 音箱（S12A） | [上传文件并配置声音](#s12a-部署) | [三条首轮验证](#5-按顺序完成三条验证) |

<a id="lx06-部署"></a>

## LX06

已有持久 SSH 和指定开机入口，想在 Mac 或 Windows 选装 DeepSeek、豆包或 Muse，请看[快装预览](lx06-quick.md)。校验和安装共 2 条命令。原厂机请先看 [USB 检查和接入限制](lx06-usb.md)。尚未发布，请勿混装。

本节安装 **DeepSeek 临时试用包**。要用“呼叫豆包”进入全双工对话，请先核对[豆包版的部署条件](../../device/doubao/DEPLOY.md)。试用包不含豆包客户端。

**仅适用于 LX06、`1.94.14`、板号 `3`、`boot0`，根分区为只读的 `/dev/mtdblock4`。** 固件为 `1.94.13` 时请保留原版本，按[只读比对说明](bringup.md#lx06-compare)反馈。其他固件请停止安装。

在 macOS 或 Linux 电脑上操作。需要 Bash、SSH 和自己的 DeepSeek API 密钥。音箱须能用 root SSH 登录正常运行的原厂系统，有可用恢复途径，并能正常报时。[首次登录检查](bringup.md#lx06) · [真机验收范围](../testing/2026-12-15-lx06-trial.md)

1. 下载 [lx06-1.94.14-trial.zip](https://github.com/open-speaker-llm/xiaomi_ai_llm/releases/download/lx06-1.94.14-trial.1/lx06-1.94.14-trial.zip) 和 [校验文件](https://github.com/open-speaker-llm/xiaomi_ai_llm/releases/download/lx06-1.94.14-trial.1/lx06-1.94.14-trial.zip.sha256)。[发布页](https://github.com/open-speaker-llm/xiaomi_ai_llm/releases/tag/lx06-1.94.14-trial.1)中的 Source code 只含源码。机主无需准备四份材料。[开发者构建](../../tools/lx06-route/README.md#构建)
2. 在下载目录运行下面的命令。Linux 如果没有 `shasum`，把第一行换成 `sha256sum -c lx06-1.94.14-trial.zip.sha256 &&`。如果已有 `lx06-trial` 文件夹，请换一个空目录解压。

   ```sh
   shasum -a 256 -c lx06-1.94.14-trial.zip.sha256 &&
     unzip lx06-1.94.14-trial.zip &&
     cd lx06-trial &&
     bash install.sh check
   ```

3. 输入音箱 IP 或已有 SSH 别名和端口。助手只读检查机型、固件、分区、内存、空间和八个原厂文件。看到“设备检查通过”后，在同一终端运行 `bash install.sh`。如有冲突或文件不匹配，请停止并[查看排障说明](../runbooks/troubleshooting.md#lx06-排障)。
4. 按提示输入连接信息和密钥。已有密钥会沿用。助手会上传、校验并启动试用包，期间会短暂重启原厂语音服务。看到 `FULL_READY` 后进行下方语音验收。只有 `START_REQUESTED` 时请等候。超时后用 `bash install.sh status` 检查状态。

结束时在同一目录运行 `bash install.sh stop`，确认小爱可以报时。要移除试用包和本次新建的密钥，**重启前**再运行 `bash install.sh clean`。试用目录是 `/tmp/lx06-route-package`。重启会清空它，单独存放在 `/data/lx06-full/api_key` 的密钥仍保留。助手不会删除已有密钥或归属不明的密钥。[包内使用说明](../../tools/lx06-route/trial/README.md)

### LX06 验收

免编译试用包关闭自动搜索。已安装 `duplex10` 的机主可另试[点名补问](conversation.md#lx06-上分两句问-deepseek)和[按需联网](../testing/2026-12-13-lx06-parity.md#语音复验)。

按[第 5 期实拍](https://www.bilibili.com/video/BV12eCfzKECQ/)试下面的对话。试用包已开启提示音和原厂续听。

| 什么时候说 | 说什么 | 听到或看到什么 |
|---|---|---|
| 启动就绪 | 小爱同学，现在几点了？ | 小爱报时。已绑定灯具时可再试开灯 |
| 报时结束 | 小爱同学，用一句话介绍杭州西湖。 | 双声提示，绿灯亮起。播报时绿色跑马灯转动 |
| 单声收尾播完 | 那什么时候最适合去呢？ | 不用再唤醒，回答仍围绕西湖 |
| 下一次单声收尾播完 | 下雨天适合去哪儿？ | 回答沿用上下文。保持安静，等设备回待机 |

**试用到这里结束。** [停止临时包并确认原厂恢复](../runbooks/operations.md#lx06-停止)。有共享运行时和既有开机维护入口时，再按 [LX06 持久部署](../runbooks/autostart.md#lx06-自启动)操作。

---

<a id="s12a-部署"></a>

## S12A

先[准备电脑和源码](bringup.md#先在电脑上准备)，[核对 S12A 系统](../reference/hardware.md#核对-s12a-系统)并配置[登录别名 xiaomi](../README.md#文档约定)。在**电脑**上执行以下命令。看到 `DATA_OK` 再继续。

```sh
ssh xiaomi 'test -w /data && echo DATA_OK'
```

> [!CAUTION]
> 以下上传命令适用于首次安装，会替换同名文件。已有客户端时，先[查状态和备份配置](../runbooks/operations.md#修改配置)。已安装本地判停包时，改走[整包维护](../../device/native_endpoint/README.md#安装)，避免覆盖配套的客户端和共享库。

<a id="1-上传音箱端文件"></a>

### 1. 上传客户端，建立私有配置

在**电脑**的仓库根目录执行。四个文件都上传到音箱的 `/data/`，保留原名。

| 仓库中的文件 | 音箱上的用途 |
|---|---|
| [device/native_first_client.sh](../../device/native_first_client.sh) | 主客户端，负责分流和播放 |
| [device/native_first.env.example](../../device/native_first.env.example) | 无密钥模板，下一步在音箱上创建私有配置 |
| [device/vad_record.sh](../../device/vad_record.sh) | 本地录音辅助脚本 |
| [device/data_init_native_first.sh](../../device/data_init_native_first.sh) | 自启动模板，先存放，首轮通过后再启用 |

```sh
scp -O device/native_first_client.sh device/native_first.env.example \
    device/vad_record.sh device/data_init_native_first.sh \
    xiaomi:/data/
```

传输成功后在**电脑**上执行 `ssh xiaomi`。以下命令在**音箱**上执行。已有私有配置时沿用原文件。

```sh
if [ ! -f /data/native_first.env ]; then
    (umask 077 && cp /data/native_first.env.example /data/native_first.env)
fi
chmod 600 /data/native_first.env
chmod +x /data/native_first_client.sh /data/vad_record.sh /data/data_init_native_first.sh
vi /data/native_first.env
```

在编辑器中找到下面几项。示例使用 DeepSeek。把 `sk-...` 换成真实密钥。**这是文件内容，请勿粘贴到命令行。**

```sh
BACKEND=deepseek
NATIVE_RESULT_SOURCE=auto
LLM_PIPELINE=native
DEEPSEEK_API_KEY=sk-...
TTS_FALLBACK_NATIVE=1
```

每项只保留一行。`vi` 中按 `i` 编辑，完成后按 `Esc`，输入 `:wq` 并回车保存。不要公开配置或把密钥提交到 Git。其他模型见[配置参考](../reference/configuration.md#选择模型后端)。

<a id="2-选择-tts-路线"></a>

### 2. 选好回答的声音从哪里来

LLM 产生文字，TTS 把文字变成声音。音箱直连模型时，TTS 仍有两条路线，选一条部署即可。

| 你的部署方式 | 设置 | 前置工作 |
|---|---|---|
| 音箱独立运行 | `TTS_ENGINE=device` | 按 [ettsc 说明](../../device/ettsc/README.md)准备 Rust/Zig 工具链，构建并部署 `/data/ettsc` |
| 有常驻电脑提供 TTS | `TTS_ENGINE=server` | 按[服务端说明](../reference/server.md)启动服务，配置 `TTS_SERVER` |

通用模板默认 `TTS_ENGINE=server`。若要不依赖常驻电脑，需要显式切到 `device` 并完成组件安装。`TTS_FALLBACK_NATIVE=1` 允许 EdgeTTS 失败时尝试小爱原生 TTS，兜底也需单独验证。

#### 方案 A · 电脑可以关机

按 [ettsc 构建说明](../../device/ettsc/README.md#构建与部署)装好工具链。在**电脑**的仓库根目录执行，`xiaomi` 使用前面配置的 SSH 别名。

```sh
device/ettsc/build.sh && device/ettsc/deploy.sh xiaomi
```

在**音箱**上执行 `vi /data/native_first.env`，修改对应行。

```sh
TTS_ENGINE=device
DEVICE_TTS_BIN=/data/ettsc
DEVICE_TTS_VOICE=zh-CN-YunjianNeural
```

保存后跳到[第 3 步](#3-boot1-补齐失败提示拦截)。

#### 方案 B · 电脑提供语音合成

在**电脑**上先按[轻量服务说明](../reference/server.md#准备与启动)安装依赖并启动 `tts-only`，再从音箱做[健康检查](../reference/server.md#确认服务可用)。保持服务运行。在**音箱**上执行 `vi /data/native_first.env`，替换为电脑的实际局域网地址和端口。

```sh
TTS_ENGINE=server
SERVER=http://192.168.8.150:8080
TTS_SERVER=http://192.168.8.150:8080
```

<a id="boot1-失败提示快速拦截"></a>

### 3. boot1 补齐失败提示拦截

`boot0` 直接跳到[第 4 步](#4-启动并确认已进入待机)。`boot1` 需要在电脑上用 Zig 编译拦截程序。按 [guard 构建部署说明](../../device/aivs_guard/README.md#构建与部署)安装 `/data/aivs_speech_guard`，保留 `AIVS_GUARD_ENABLED=1` 与 `FREEZE_NATIVE_PLAYER_ON_FALLBACK=1`。

缺少拦截程序时，客户端会轮询日志，可能先听到小爱的失败提示。后续安装原生语音识别（ASR）组件后，匹配的固件可更早拦截提示。文本规则仍可能误判或漏判。

<a id="3-启动音箱客户端"></a>

<a id="4-确认启动成功"></a>

### 4. 启动，并确认已进入待机

在音箱执行。若已有客户端运行，先按[日常操作](../runbooks/operations.md#客户端)在空闲时停止，不启动第二个实例。

```sh
sh /data/native_first_client.sh > /tmp/native_first_client.log 2>&1 &
tail -f /tmp/native_first_client.log /tmp/native_first_events.log
```

配置沿用 `/data/native_first.env`。预期日志包括：

```text
[HOOK] mounted /bin/wakeup.sh -> /tmp/wakeup.sh.native_first_client
[IDLE] 等待原生唤醒词：小爱同学
```

`IDLE` 表示客户端正在等你唤醒。按 `Ctrl+C` 停止查看日志，后台客户端继续运行。如果没有进入待机，先查[启动日志](../runbooks/troubleshooting.md#2-启动后没反应)。

<a id="5-三条验证用例"></a>

### 5. 按顺序完成三条验证

每条等播报完成后再说下一条。没有智能家居设备也可以完成。

| 说什么 | 检查什么 |
|---|---|
| 小爱同学，现在几点了 | 小爱正常报时，和安装前一致 |
| 小爱同学，今天天气怎么样 | 原生播报仍可用 |
| 小爱同学，问问 DeepSeek，用一句话介绍西湖 | LLM 回答并完整播放 |

已绑定灯具时，另试“小爱同学，开灯”，确认灯实际亮起。模型已有回答却没有声音时，检查 [TTS 和播放适配](../runbooks/troubleshooting.md#9-tts-路线排障)。

boot1 再执行 [P3 失败提示用例](../../tests/manual_native_first_cases.md#p3-boot1-失败提示漏播对照)：用实际会触发失败提示的问题验证转接，再用正常报时作对照。直接说出 DeepSeek 触发词通过，不等于失败提示拦截也已验证。

出现问题时，带着这一步的日志进入[排障手册](../runbooks/troubleshooting.md)。全部通过后，再开启追问或配置自启动。

<a id="boot1-开启原生免唤醒追问"></a>
<a id="boot1-首轮本地判停"></a>

<a id="6-之后"></a>

## 下一步：让对话自然接续

试用结束时，先等音箱空闲，再在音箱上执行 `sh /data/native_first_client.sh stop`。重试原厂报时。要继续使用，可按需要选下一步。

- [准备另一套系统](bringup.md#5-补齐另一套系统)。S12A 两套系统各自验收。
- [增加追问和首轮停顿续说](conversation.md)。先按固件选择组件。
- [开机自动运行](../runbooks/autostart.md#s12a)。重启后重新验证报时和模型问答。
