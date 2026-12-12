# 常见问题

[English](faq_en.md) · [项目首页](../README.md)

下面每条都按当前仓库的代码和文档核对。仓库里没有写明的，这里不补。

**B 站视频系列**

- 第 1 期：[小爱答不上来的问题，自动转给 DeepSeek：老音箱直连大模型，家电照常控制](https://www.bilibili.com/video/BV1ShjG6tEVz/)
- 第 2 期：[「小爱同学，呼叫 DeepSeek！」老款小爱直连大模型，原理一次讲清](https://www.bilibili.com/video/BV1Vzja69ELB/)
- 第 3 期：[让小爱联网搜最新新闻，播到一半喊"开灯"，灯亮了、新闻没停](https://www.bilibili.com/video/BV1bu4u6GEEL/)（1:40）
- 第 4 期：[小爱现在是不是大模型在回答？这次听声音就知道](https://www.bilibili.com/video/BV16W4E6XEtv/)（3:57，已发布 2026-11-07）
- 第 5 期 · [从初代小米 AI 音箱到小爱音箱 Pro，又一款接上 DeepSeek 了！](https://www.bilibili.com/video/BV12eCfzKECQ/)（1:55，已发布 2026-12-12）

<a id="models"></a>

## 支持哪些型号？

| 实测设备 | 固件 |
|---|---|
| 初代小米 AI 音箱（S12A，产品型号 MDZ-25-DA） | `boot0` `1.54.8`、`boot1` `1.76.54` |
| 小爱音箱 Pro（LX06） | `boot0` `1.94.14`、板号 `3` |

核对产品型号、系统代号和固件后，再按对应步骤接入。[设备与准备](reference/hardware.md) · [真机验证](status.md)

<a id="hardware"></a>

## 要不要焊接，要不要刷机？

S12A 主板有现成的 JST 串口插座。首次建立 SSH 时，按接线图使用 USB-TTL 和 SH1.0 转 2.54 mm 杜邦 3P 线，串口参数为 115200 8N1。按实际启动分区使用对应的 SSH 手册。涉及写入时，先确认备份和恢复入口。[S12A 从零接入](getting-started/bringup.md)

LX06 分流包从已有 SSH 开始。试用包上传到 `/tmp`，持久包由设备原有的开机维护入口启动。[LX06 上手步骤](getting-started/quickstart.md#lx06-部署)

<a id="offline"></a>

## 是不是在音箱上跑大模型？能离线吗？

不是，也不能离线做大模型对话。

音箱上运行的是客户端：负责分流，以及播放。语音识别、家电控制、小爱自己的回答走小米云，和原来一样。大模型是你配置的云 API，默认由音箱直接调用；改成 `LLM_PIPELINE=server` 时，由你另外运行的服务去调用。EdgeTTS 是微软的在线语音合成，由音箱或 TTS 服务去调；失败时可以退回小爱原生 TTS。

识别、模型问答和在线合成都需要联网。S12A boot1 可以选装本机 Silero VAD 来判断何时停止首轮收音，文字仍由小米云识别。

<a id="always-on"></a>

## 需要电脑或 NAS 一直开着吗？

部署、拷贝文件和改配置时需要一台电脑。每天对话，不一定需要。

LX06 验证包由音箱直连 DeepSeek 和 EdgeTTS，追问复用小米的实时识别。电脑用于构建、上传与维护。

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

LX06 验证包使用 DeepSeek，自动联网搜索设为关闭。下面的后端选择和联网搜索设置用于 S12A。[配置参考](reference/configuration.md)

S12A 音箱直连时，修改 `/data/native_first.env` 的 `BACKEND`，空闲时重启客户端。各后端的默认模型如下。

| `BACKEND` | 不额外覆盖时的默认模型 |
|---|---|
| `deepseek`（不填也是它） | `deepseek-flash` |
| `glm` | `glm-5.3-flash` |
| `kimi` | `kimi-k2.6` |
| `minimax` | `MiniMax-M2.7` |

`LLM_API_BASE`、`LLM_MODEL`、`LLM_API_KEY` 只要有值，就压过上表。只改 `BACKEND`、却留着旧的覆盖项时，请求仍会走到旧地址或旧模型。对音箱说“呼叫 Kimi”不会切换后端。点名触发词默认是上面三种 DeepSeek 写法，要改就改 `DIRECT_LLM_QUERY_PATTERNS`。

英文 README 写明本地模型（举例 Ollama）还没有测过。其他 OpenAI 兼容接口可以填进那三个覆盖项，不表示它们都在这台音箱上试过。

可选电脑服务的 [`config.yaml`](../config.yaml) 里另外列了 Claude 和 OpenAI。那只在 `LLM_PIPELINE=server` 时由那台服务使用，音箱直连不靠这两项。

联网搜索只在音箱直连、并且 `BACKEND=deepseek` 时有。默认 `LLM_WEB_SEARCH=auto`：先判断要不要实时信息（例如新闻、价格、营业状态、指定网页），需要时调用 DeepSeek 官方 Search 或 Fetch，回答里说明来源。其他后端没有这项，`server` 链路也没有。设为 `off` 就关闭判断和搜索。失败、空结果或判断无效时，固定说“暂时无法联网查询，请稍后再试。”，不会接着生成一条没核对过的实时答案。每一轮会多一次判断请求。说明见 [联网搜索参考](reference/native-web-search.md)。

<a id="audio-feedback"></a>

## 怎么知道是大模型在回答、什么时候说完了？

绿灯状态反馈原本就有。2026-11-06 合并的 [PR #17](https://github.com/open-speaker-llm/xiaomi_ai_llm/pull/17) 增加了声音提示：设备端流式链路确认转给大模型时，听到“咚咚”，并出现接管绿灯；搜索时先播“搜索中，请稍等。”；首段垫话或正文开始播放时，绿灯转圈。

回答完整播完后，“咚”一声表示本轮回答结束。S12A 已安装并启用 boot1 实时追问组件时，结束音播完再进入绿灯常亮的收听窗口，可以不用唤醒词直接追问。播放失败或被新唤醒打断时不应把结束音当作保证；固件自行收音的 `native_multirounds` 模式会跳过结束音。

LX06 启用提示音后，接管时双声和绿灯，正文播放时是绿色跑马灯。回答播完后恢复原厂灯效，单声提示排空后开启续听。[LX06 实测](status.md#已有验证证据)

开关和适用路径见[配置参考](reference/configuration.md)。`LLM_ROUTE_BEEP` 控制接管提示音，`LLM_END_BEEP` 控制结束音，`LLM_WEB_FILLER` 控制搜索垫话（空值关闭）。原生追问的“欸”声隔离是另一项机制，不是这里的“咚咚”。

<a id="followup"></a>

## 能免唤醒连续追问吗？怎么结束？

安装并启用相应组件后可以免唤醒追问。S12A boot1 在大模型回答播完后开启一段原厂续听，使用小米云识别，沿用同一段上下文。绿灯常亮时可以接着说。这段由原生 VAD 判断说完没有。结束音后的实时追问使用 `FOLLOWUP_TIMEOUT`（默认 8 秒）作为本轮收音超时上限；原生 VAD 或会话结束事件可以提前结束收听，并非保证等满 8 秒。未走结束音路径时使用 `NATIVE_ASR_LISTEN_TIMEOUT`（默认 20 秒）作为整轮保护超时。不说话就会结束。

LX06 boot0 使用分流包内的原厂实时追问。S12A boot0 使用本机录音，再走小米文件识别。[逐步完善对话](getting-started/conversation.md)

S12A 示例配置默认关闭口头结束语，LX06 分流包的配置开启。启用 `FOLLOWUP_EXIT_ENABLED=1` 后，在追问窗口单独说出下面五句之一即可结束。该结束语功能的专门真机验证仍待补充。

**结束对话、退出对话、停止对话、不聊了、退下**

允许句首句尾空白和句尾的 `。！？.!?`。规则仅匹配追问时单独说出的这五句。

续听时再喊“小爱同学”，会把这一轮交回小爱。配置细节见 [用结束语退出追问](reference/configuration.md#用结束语退出追问)。

<a id="compare"></a>

## 和 mi-gpt、open-xiaoai 有什么不同？

本仓库 README 把 [mi-gpt](https://github.com/idootop/mi-gpt) 和 [open-xiaoai](https://github.com/idootop/open-xiaoai) 写成参考过的项目，并写明两个仓库已经归档、停止维护。[接入路线与取舍](concepts/comparison.md) 说的是从哪一层接入，材料记于 2026-06，不是对它们当前功能或维护状态的评测。最新情况以它们自己的仓库为准。

mi-gpt 走小米账号相关接口，程序跑在电脑或 NAS 上。本项目的客户端在音箱上运行，复用原厂语音与控制服务。

open-xiaoai 在本仓库的说明里，是刷机后自己管理音频，文档写到的机型包括 LX06 / OH2P。本项目在 LX06 上使用原厂收音和识别，按句式分流到 DeepSeek。接入以本项目的固件和分流包要求为准。[设备与准备](reference/hardware.md)

两边都可以接 OpenAI 兼容接口。这里只说明接入位置不同。

<a id="cost"></a>

## 费用怎么算？

大模型 API 按你使用的服务商计费。本仓库不写单价。DeepSeek 联网搜索使用同一把 `DEEPSEEK_API_KEY`。文档写明：判断要不要搜，以及成功的 Search/Fetch，分别计费，价格以 DeepSeek 官方说明为准。

EdgeTTS 在 README 里标为免费。音箱端 EdgeTTS 客户端没有单独的 EdgeTTS 密钥配置项。小爱原来的识别和家电控制仍走音箱自己的小米服务。这个仓库不代收费用。

<a id="license"></a>

## 有什么风险？用的是什么许可证？

本仓库自己编写的代码是 [MIT](../LICENSE)。MIT 不覆盖第三方依赖。音箱端 EdgeTTS 里的 [`device/ettsc/src/gec_v2.rs`](../device/ettsc/NOTICE.edge-tts.md) 按该目录的说明是 LGPL-3.0-only，根目录的 MIT 不包括这个文件。

这不是小米或小爱的官方项目，没有隶属、关联或代表关系。名称只用来说明设备。只在自己拥有或已经获准改动的设备上使用。拆机、打开 SSH、写入系统分区，可能导致无法启动、数据丢失、保修失效，或违反相关服务条款。语音、文字和家电请求会发到你配置的模型与语音合成服务，以及小米的云识别。不要上传敏感内容。
