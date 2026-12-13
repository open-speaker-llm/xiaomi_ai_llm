<a id="名词解释"></a>

# 名词速查

[文档中心](../README.md) · [对话](#对话中发生的事) · [音频](#音频与原生服务) · [启动](#系统怎样启动)

## 先认清机型和状态

| 看到的词 | 含义和下一步 |
|---|---|
| S12A / LX06 | 初代小米 AI 音箱 / 小爱音箱 Pro 的系统代号。[核对固件](../reference/hardware.md) |
| ROM / 板号 | 系统固件版本 / 主板标识。相同商品名可能对应不同实机组合 |
| SSH / SCP | 从电脑远程登录音箱 / 在电脑和音箱间传文件。[命令约定](../README.md#文档约定) |
| 原生优先 / 分流 | 沿用原厂语音能力，按规则把部分问题交给大模型。[各机型的判断依据](native-first.md#4-识别之后交给谁回答) |
| 分流包 / 管理器 | LX06 用的整套客户端与适配组件 / 包内负责启动、检查和恢复的 `manager.sh` |
| `START_REQUESTED` / `FULL_READY` / `RESTORED` | LX06 已请求启动 / 客户端和原生适配就绪 / 停止后已恢复。还要听原厂报时确认。[查状态](../runbooks/operations.md#lx06-日常操作) |
| 追问 / 停顿续说 | 回答播完后继续聊 / 首轮还没说完，停顿后继续说。[按固件选择](../getting-started/conversation.md) |

下文关于 `boot0` 和 `boot1` 的双系统术语指 S12A。LX06 也使用 `boot0`，其追问走原厂实时识别。

## 对话中发生的事

| 名词 | 全称/来源 | 解释 |
|---|---|---|
| KWS | Keyword Spotting | 唤醒词检测。早期路线用开源 KWS 检测“你好小智”，当前主线使用小米原生“小爱同学”。 |
| ASR | Automatic Speech Recognition | 语音转文字。首轮使用小米原生识别；追问时 boot0 使用小米文件 ASR，boot1 native_live 使用原生实时云 ASR。Mac Whisper 仅为可选旧路线。 |
| TTS | Text To Speech | 文字转语音。可由音箱端或可选 Mac 客户端调用 EdgeTTS 云服务，失败时用小爱原生 TTS；设备直连不等于离线合成。 |
| VAD | Voice Activity Detection | 语音活动检测，不判断语义完整。boot1 可选本机 Silero 控制真实唤醒首轮；免唤醒追问仍使用原生 VAD。 |
| 判停 / endpoint | 输入结束判定 | 决定何时结束音频上行；约 2 秒句末静音与 20 秒硬上限是不同结束原因，后者的残句不能提交 LLM。 |
| partial / final | ASR 中间候选 / 最终识别 | 客户端只提交非空 final；受本地判停控制的首轮还必须同轮正常 quiet 完成，不能把任何 final 都当作完整问题。 |
| LLM | Large Language Model | 大语言模型，例如 DeepSeek、MiniMax、Claude、OpenAI。 |
| NLP | Natural Language Processing | 自然语言理解。小米原生把 ASR 文本解析成 `domain`/`action`/`query` 等结构化意图，boot0 可据此路由；boot1 的失败判定使用 AIVS `Speak.text` 文本规则。 |
| IDLE / idle | 状态机状态 | `native_first_client.sh` 的待机状态，等待原生唤醒词；日志 `[IDLE] 等待原生唤醒词：小爱同学`。其余状态如 `NATIVE_PROCESSING`、`LLM_SPEAKING`、`FOLLOWUP_WINDOW` 表示处理流程的不同阶段。 |
| `native_live` / ASR-only | boot1 当前追问模式 | LLM 播放后创建 NONWAKEUP 原生识别会话，关闭该轮 NLP/TTS，只把最终文字送入同一 LLM session；仍用小米云，不需 Mac。 |
| `dialog_id` | aivs 对话标识 | 一轮对话的唯一 id。新 `dialog_id` 出现通常意味着开启了一次新的识别会话。 |

## 音频与原生服务

| 名词 | 全称/来源 | 解释 |
|---|---|---|
| ALSA | Advanced Linux Sound Architecture | Linux 音频子系统，提供录音/播放设备接口，例如 `arecord`、`aplay`、`Capture`。 |
| PCM | Pulse-code Modulation | 原始数字音频格式，常见参数包括采样率、声道数、位深。 |
| WAV | Waveform Audio File Format | 常见音频文件容器，内部通常保存 PCM 音频。 |
| `arecord` | ALSA 工具 | 命令行录音工具。 |
| `aplay` | ALSA 工具 | 命令行播放工具。 |
| `mediaplayer` | 小米播放器进程 | 小米原生 TTS/媒体播放相关进程，native-first 会在关键阶段 freeze/resume。 |
| `mipns-xiaomi`（简称 mipns） | 小米原生语音前端进程 | 负责唤醒词检测、录音、音频前端处理、ASR 上传。**独占麦克风设备** `/dev/snd/pcmC0D2c`，随意暂停/抢占会影响原生唤醒和 ASR（这也是 boot1 自录音追问困难的根因）。 |
| `mibrain` | 小米大脑服务 | 通过 `ubus call mibrain ...` 暴露部分 ASR/NLP/TTS 能力，例如 `text_to_speech`、`nlp_result_get`、`ai_service`。 |
| `ai_service` | 小米原生服务接口（mibrain 方法） | 可做 ASR/NLP/TTS 组合调用，但需传入已录好的音频文件（`asr_audio`），不支持自录音。boot0 追问使用其文件识别能力；boot1 此文件接口不支持，但已通过独立的原生实时入口实现追问。 |
| `aivs` / `mico_aivs_lab` | 小米 AVS 语音服务进程 | boot1/system1（2023 ROM）的语音处理进程，基于 AVS（Alexa Voice Service）风格协议。原生 ASR/TTS 指令（`RecognizeResult`/`Speak`/`ExpectSpeech` 等）写入 `/tmp/mico_aivs_lab/instruction.log`。boot0/system0 没有它。 |
| `instruction.log` | aivs 指令日志 | `/tmp/mico_aivs_lab/instruction.log`，boot1 上原生 ASR/NLP/TTS 指令的落地日志，native-first 在 boot1 从这里读取 `RecognizeResult` 和 `Speak.text`；JSON 指令结构不等于已提供业务失败状态。会定期清空重写。 |
| `domain` | 小米 NLP 字段 | 表示原生识别到的能力域，例如 `weather`、`smartMiot`。 |
| `action` | 小米 NLP 字段 | 表示动作类型，例如 `query`、`operate`。 |
| `query` | 小米 NLP 字段 | 用户文本或内部字段。不能单独作为路由标准。 |
| `speak` / `to_speak` | 小米播报字段 | 小米原生准备说出的文字，原生成功 replay 主要使用它。 |

## 系统怎样启动

| 名词 | 全称/来源 | 解释 |
|---|---|---|
| boot0 / boot1 | 启动分区 | U-Boot 使用的启动槽位，通常决定启动哪套内核/系统组合。 |
| system0 / system1 | 系统分区 | rootfs 所在分区，当前 system0 是 2019 ROM，system1 是 2023 ROM。 |
| kernel | Linux 内核 | 硬件驱动、进程调度、文件系统挂载等由内核负责。 |
| initramfs | initial RAM filesystem | 内核早期启动用的临时根文件系统，用于加载驱动、决定挂载哪个真正 rootfs。 |
| rootfs | root filesystem | Linux 运行后的根文件系统 `/`，包含 `/bin`、`/etc`、`/usr` 等。 |
| mount | 挂载 | 把某个分区或文件系统接到目录树上，例如把 system1 挂成 `/`。 |
| OpenWrt/LEDE | 嵌入式 Linux 发行版 | 小米音箱底层系统基于 OpenWrt/LEDE 风格。 |
| U-Boot | Bootloader | 上电后负责选择 boot 分区并加载 kernel 的引导程序。 |
| failsafe | OpenWrt 救援模式 | 某些原始启动环境提供的早期救援入口；boot0 内核被替换后可能丢失，不能按槽位名推断可用。 |
