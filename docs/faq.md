# 常见问题

[English](faq_en.md) · [项目首页](../README.md)

[机型](#models) · [拆机与 SSH](#hardware) · [LX06 快装预览](#lx06-quick) · [LX06 试用包](#lx06-trial) · [豆包](#doubao) · [离线](#offline) · [电脑常驻](#always-on) · [原厂功能](#native) · [换模型与搜索](#llm) · [声音与灯效](#audio-feedback) · [追问](#followup) · [项目特点](#compare) · [费用](#cost) · [风险与许可](#license)

[观看实机视频](../README.md#视频系列) · [S12A 排障](runbooks/troubleshooting.md#s12a) · [LX06 排障](runbooks/troubleshooting.md#lx06-排障)

<a id="models"></a>

## 支持哪些型号？

| 实测设备 | 固件 |
|---|---|
| 初代小米 AI 音箱（S12A，产品型号 MDZ-25-DA） | `boot0` `1.54.8`、`boot1` `1.76.54` |
| S12（社区实测，系统代号 S12） | `boot1` `1.74.18`（黑板）；边界见[与 S12A 的差异](reference/s12-model-comparison.md) |
| 小爱音箱 Pro（LX06） | `boot0` `1.94.14`、板号 `3` |

核对产品型号、系统代号和固件后，再按对应步骤接入。[设备与准备](reference/hardware.md) · [真机验证](status.md)

<a id="hardware"></a>

## 要不要焊接，要不要刷机？

S12A 主板有现成的 JST 串口插座。首次建立 SSH 时，按接线图使用 USB-TTL 和 SH1.0 转 2.54 mm 杜邦 3P 线，串口参数为 115200 8N1。按实际启动分区使用对应的 SSH 手册。涉及写入时，先确认备份和恢复入口。[S12A 从零接入](getting-started/bringup.md)

LX06 原厂机[首次接入](getting-started/bringup.md#lx06)需拆机连接主板上的 Micro-USB。文字教程说明自写辅助脚本的要求。项目不分发首次接入的成品工具、镜像、固件或密钥。试用包不会开通 SSH 或刷写固件。

<a id="lx06-quick"></a>

## LX06 能在 Windows 或 Mac 上选装 DeepSeek、豆包和 Muse 吗？

[快装预览](getting-started/lx06-quick.md)支持单选和组合。已有公钥 SSH 和指定开机入口时，电脑执行一条校验命令和一条安装命令。Muse 还需手机确认。卸载可保留其他服务。

快装中断时先用 `quick.py status` 查状态。基础包未放完时可以续装。卸载中断时按提示运行 `quick.py recover`，撤销未完成的卸载或清理已完成的卸载。若提示临时目录残留，请等音箱空闲后重启。Muse 已保存绑定但未确认手机授权时，先核对手机，按[重配说明](getting-started/lx06-quick.md)处理。不要手动删文件。

预览包尚未发布。原厂首次 SSH 和独立救援仍未打通，无法给出从原厂到首答的命令总数。Windows 可[检查 USB 驱动并离线核对备份](getting-started/lx06-usb.md)。分区还原需另备受支持的 Mac 和工具。开机后用 `quick.py status` 查看[历史启动错误](runbooks/autostart.md)。断电和还原见[实机清单](testing/lx06-quick-validation.md)。

<a id="lx06-trial"></a>

## LX06 已有 SSH，还需要找四份构建材料吗？

不用。固件为 `1.94.14`、板号为 `3`、从 `boot0` 启动的机主，请[下载免编译试用包](https://github.com/open-speaker-llm/xiaomi_ai_llm/releases/tag/lx06-1.94.14-trial.1)，按[安装步骤](getting-started/quickstart.md#lx06-部署)核对设备。维护者在打包时使用 `verified-result.json` 和 `target-probe.log`。运行所需的 `ettsc` 和 `xzdec` 已包含在包内。

**固件为 `1.94.13` 时请保留现有版本。** 这个包不支持该版本。已能登录的机主可以参与[只读比对](getting-started/bringup.md#lx06-compare)，无需上传固件或私有日志。

<a id="doubao"></a>

## 小爱音箱 Pro 能像打电话一样和豆包聊天吗？

在装有 `duplex10` 的 LX06 上，说“小爱同学，打开豆包”或“小爱同学，呼叫豆包”。听到双音就能提问，回答时可以插话。说“退出豆包”结束。原有的 DeepSeek 分流仍可用。

会话期间，音箱直接向豆包发送声音，等待提问和播放普通回答时也会收音。请先征得在场人员同意。要立即停止收音，按静音键。

[豆包版](../device/doubao/README.md)提供源码，需要匹配的持久版运行环境和独立的豆包语音 API Key。DeepSeek 免编译试用包不含豆包。[部署条件](../device/doubao/DEPLOY.md) · [实机记录](../device/doubao/VALIDATION.md)

<a id="offline"></a>

## 是不是在音箱上跑大模型？能离线吗？

音箱运行客户端，负责判断谁来回答和播放语音。**识别、模型问答和在线语音合成都需要联网。**

- 小米云负责识别语音、处理家电控制和小爱自己的回答。S12A `boot1` 可选装本地 Silero VAD 判断首轮何时停止收音，文字仍由小米云识别。
- 大模型在所选服务商的服务器上运行。默认由音箱调用。S12A 配置 `LLM_PIPELINE=server` 后，由你运行的服务调用。
- EdgeTTS 使用微软的在线语音合成服务。LX06 验证包从音箱直连。S12A 可由音箱或电脑发起请求，失败时可以尝试小爱原生语音合成。

<a id="always-on"></a>

## 需要电脑或 NAS 一直开着吗？

部署、拷贝文件和改配置时需要一台电脑。每天对话，不一定需要。

LX06 验证包由音箱直连 DeepSeek 和 EdgeTTS，追问复用小米的实时识别。电脑用于安装与维护。

S12A 满足以下条件时也可脱离常驻电脑。

- `LLM_PIPELINE=native`（客户端没写这项时的默认值就是 native）
- `TTS_ENGINE=device`（音箱上的 `ettsc` 直连 EdgeTTS）
- 使用小米的识别处理追问

这时模型调用和语音合成都从音箱发出，识别仍走小米云。

仓库示例 [`device/native_first.env.example`](../device/native_first.env.example) 里 `TTS_ENGINE` 写的是 `server`。客户端在这项没有设置时也会退回 `server`。示例地址是 `http://192.168.8.150:8080`。保持这个默认，回答的时候那台 TTS 服务得在线。`LLM_PIPELINE=server` 时，可选的 FastAPI 服务要一直运行，由它调模型并合成语音。boot1 还有一条旧的追问路径，把音频送到 Mac 做识别，那种用法也要电脑在线。


<a id="native"></a>

## 开灯、天气这些原来的功能还能用吗？

开灯、报时和常见设备控制由小爱处理。LX06 和 S12A 都能在符合条件时自动转给模型，首轮只需用“小爱同学”唤醒。两款机型在不同阶段判断是否接管。

- LX06 从原厂最终识别文本判断。先排除报时和常见控制句式，再匹配开放问题，未匹配的表达继续交给小爱。
- S12A boot0 结合原厂结果的能力类别和失败文本判断。
- S12A boot1 可从原厂失败播报自动接管，也可以点名 DeepSeek 直接触发。

播放期间并行使用小爱有 S12A 的实测记录。LX06 已实测在续听阶段再次唤醒小爱并完成原厂报时。查看行为差异和验收范围。[对话原理](concepts/native-first.md#4-识别之后交给谁回答) · [当前状态](status.md)

<a id="llm"></a>

## 支持哪些大模型？怎么切换？能联网搜索吗？

LX06 免编译试用包使用 DeepSeek，自动联网搜索设为关闭。`duplex10` 的 DeepSeek 分流启用按需搜索，支持[点名后补问一次](getting-started/conversation.md#lx06-上分两句问-deepseek)。自建分流包可在[构建时选择模型和搜索模式](../tools/lx06-route/README.md#搜索追问与模型选择)。以下设置用于 S12A。[配置参考](reference/configuration.md)

S12A 音箱直连时，修改 `/data/native_first.env` 的 `BACKEND`，空闲时重启客户端。各后端的默认模型如下。

| `BACKEND` | 不额外覆盖时的默认模型 |
|---|---|
| `deepseek`（不填也是它） | `deepseek-flash` |
| `glm` | `glm-5.3-flash` |
| `kimi` | `kimi-k2.6` |
| `minimax` | `MiniMax-M2.7` |

`LLM_API_BASE`、`LLM_MODEL`、`LLM_API_KEY` 的非空值会覆盖对应默认项。切换后端前先检查是否还保留旧值。S12A `boot1` 可用“问问 DeepSeek”加完整问题[直接触发](reference/configuration.md#选择模型后端)。切换服务商需要修改配置。

其他 OpenAI 兼容接口可以使用上述覆盖项。本地模型（如 Ollama）尚未实测。可选电脑服务在 [config.yaml](../config.yaml) 里还列有 Claude 和 OpenAI，仅用于 `LLM_PIPELINE=server`。

S12A 直连 DeepSeek 时，`LLM_WEB_SEARCH=auto` 每轮多一次请求，判断是否需要查实时信息。需要时调用 Search 或 Fetch。设为 `off` 可同时关闭判断和搜索。其他后端和 `server` 模式不使用这项搜索。

**搜索失败后还会回答吗？** 默认 `LLM_WEB_FALLBACK=answer`。一般检索失败时，客户端要求模型说明未查到实时信息，继续回答能确认的部分。设为 `fail` 后改播固定失败提示。判断阶段遇到密钥或余额错误时会直接提示相应原因。[失败处理和日志](reference/native-web-search.md#回答来源和失败)

<a id="audio-feedback"></a>

## 怎么知道是大模型在回答、什么时候说完了？

S12A 使用设备端流式播放并开启提示音时，转给大模型会响“咚咚”并亮绿灯。开启联网搜索时，可能先听到“搜索中，请稍等。”。绿灯在语音开始播放时转圈。[声音提示的实现](https://github.com/open-speaker-llm/xiaomi_ai_llm/pull/17)

回答完整播完后，“咚”一声表示本轮回答结束。S12A 已安装并启用 boot1 实时追问组件时，结束音播完再进入绿灯常亮的收听窗口，可以不用唤醒词直接追问。播放失败或被新唤醒打断时不应把结束音当作保证；固件自行收音的 `native_multirounds` 模式会跳过结束音。

LX06 的 DeepSeek 分流启用提示音后，接管时双声和绿灯，正文播放时是绿色跑马灯。回答播完后恢复原厂灯效，单声提示排空后开启续听。[LX06 实测](status.md#已有验证证据)

开关和适用路径见[配置参考](reference/configuration.md)。`LLM_ROUTE_BEEP` 控制接管提示音，`LLM_END_BEEP` 控制结束音，`LLM_WEB_FILLER` 控制搜索垫话（空值关闭）。原生追问的“欸”声隔离是另一项机制，不是这里的“咚咚”。

<a id="followup"></a>

## 能免唤醒连续追问吗？怎么结束？

安装并启用相应组件后可以免唤醒追问。S12A boot1 在大模型回答播完后开启一段原厂续听，使用小米云识别，沿用同一段上下文。绿灯常亮时可以接着说。这段由原生 VAD 判断说完没有。结束音后的实时追问使用 `FOLLOWUP_TIMEOUT`（默认 8 秒）作为本轮收音超时上限；原生 VAD 或会话结束事件可以提前结束收听，并非保证等满 8 秒。未走结束音路径时使用 `NATIVE_ASR_LISTEN_TIMEOUT`（默认 20 秒）作为整轮保护超时。不说话就会结束。

LX06 的[豆包会话](#doubao)可直接插话，不用等提示音。LX06 的 DeepSeek 会话使用分流包内的原厂实时追问。S12A boot0 使用本机录音，再走小米文件识别。[逐步完善对话](getting-started/conversation.md)

S12A 示例配置默认关闭口头结束语，LX06 的 DeepSeek 分流包开启该选项。启用 `FOLLOWUP_EXIT_ENABLED=1` 后，在追问窗口单独说出下面五句之一即可结束。该结束语功能的专门真机验证仍待补充。

**结束对话、退出对话、停止对话、不聊了、退下**

允许句首句尾空白和句尾的 `。！？.!?`。规则仅匹配追问时单独说出的这五句。

续听时再喊“小爱同学”，会把这一轮交回小爱。配置细节见 [用结束语退出追问](reference/configuration.md#用结束语退出追问)。

<a id="compare"></a>

## 这个项目有什么特点？

本项目把客户端直接跑在音箱上：免中转电脑或 Docker，保留小爱原生唤醒、识别和家控。直连配置下，音箱直接访问模型和语音服务。安装需要 SSH 和匹配固件。LX06 的 DeepSeek 试用包包含所需的语音合成程序和解码器；豆包实时语音另需匹配的持久版运行环境。[检查机型](reference/hardware.md) · [相关参考项目致谢](../README.md#相关项目)

<a id="cost"></a>

## 费用怎么算？

大模型 API 由服务商计费。S12A 自动联网还会发起判断、搜索或网页读取请求，可能增加用量。计费规则以服务商为准。[关闭搜索](reference/native-web-search.md#关闭与维护)

音箱端 EdgeTTS 客户端无需单独配置语音合成密钥。小爱识别和家电控制继续使用设备原有的小米服务。

<a id="license"></a>

## 有什么风险？用的是什么许可证？

本仓库自己编写的代码是 [MIT](../LICENSE)。MIT 不覆盖第三方依赖。音箱端 EdgeTTS 里的 [`device/ettsc/src/gec_v2.rs`](../device/ettsc/NOTICE.edge-tts.md) 按该目录的说明是 LGPL-3.0-only，根目录的 MIT 不包括这个文件。

这不是小米或小爱的官方项目，没有隶属、关联或代表关系。名称只用来说明设备。只在自己拥有或已经获准改动的设备上使用。拆机、打开 SSH、写入系统分区，可能导致无法启动、数据丢失、保修失效，或违反相关服务条款。小米云接收识别和设备控制请求。进入模型问答的文字和待播内容可能发往所选模型与语音合成服务。不要上传敏感内容。
