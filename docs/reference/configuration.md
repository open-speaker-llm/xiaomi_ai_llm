# 配置参考：模型、声音与会话

[文档中心](../README.md) · [LX06 分流包](#lx06-分流包) · [S12A 模型](#选择模型后端) · [搜索](#联网搜索) · [语音](#再选文字怎样变成声音) · [提示音](#转-llm-提示音) · [延迟](#m03-延迟观测) · [追问](#会话与可选组件)

首次部署先读[快速上手](../getting-started/quickstart.md)。本页用于部署后的选择和调整；参数的完整默认值以 [device/native_first.env.example](../../device/native_first.env.example) 及客户端为准。

## 配置放在哪里

| 机型 | 设备配置入口 |
|---|---|
| LX06 · DeepSeek | 分流包自带经过清单校验的配置。DeepSeek 密钥单独存放在 `/data/lx06-full/api_key` |
| LX06 · 豆包实时语音 | [duplex10 持久版](../../device/doubao/DEPLOY.md)另读 `/data/lx06-doubao/voice.key`。文件只写一行豆包语音 API Key，属主为 root，权限为 `0600`。保留原 DeepSeek 密钥 |
| S12A | 使用 `/data/native_first.env` 配置模型、语音合成和可选组件 |

### LX06 分流包

下表说明 DeepSeek 试用包。豆包版另有[会话与灯效规则](../../device/doubao/README.md)。

LX06 分流包从[设备配置模板](../../device/profiles/lx06-1.94.14-full.env)生成。以构建器最终生成的配置为准。修改包内配置时，通过开发机重新构建并校验清单；设备上的密钥文件可以单独更换。

| 项 | 已验证包的配置 |
|---|---|
| 模型与语音合成 | 音箱直连 `deepseek-flash`，以设备端 `ettsc` 调用 EdgeTTS |
| 开放问答 | 启用原厂最终结果事件。自动联网搜索设为 `off` |
| 续听与提示音 | 构建时使用 `--native-followup --voice-cues`，启用原厂实时追问和双声接管、单声收尾 |
| 首轮判停 | `NATIVE_ENDPOINT_ENABLED=0`，使用原厂判停 |

### LX06 自建分流包

`duplex10` 的 DeepSeek 路径启用按需搜索，保留原厂判停。自行构建独立分流包时，搜索默认关闭。要启用搜索和网页读取，请使用 `--backend deepseek --web-search auto`。这会增加模型判断和按需检索的用量。[构建参数](../../tools/lx06-route/README.md#搜索追问与模型选择)

独立分流包只配置一个问答模型。点名只会请求包内配置的模型。换模型时，先准备对应密钥，再[重新构建并试用](../../tools/lx06-route/README.md#构建)。[构建器](../../tools/lx06-route/build_package.py)会覆盖模板中的部分值，始终保留原厂判停。

| 构建参数 | 包内模型 | 设备密钥文件 | 验证范围 |
|---|---|---|---|
| `--backend deepseek`（默认） | `deepseek-flash` | `/data/lx06-full/api_key` | [设备联网与文本问答](../testing/2026-12-13-lx06-parity.md) |
| `--backend glm` | `glm-5.3-flash` | `/data/lx06-full/api_key.glm` | 构建与配置校验 |
| `--backend kimi` | `kimi-k2.6` | `/data/lx06-full/api_key.kimi` | 构建与配置校验 |
| `--backend minimax` | `MiniMax-M2.7` | `/data/lx06-full/api_key.minimax` | 构建与配置校验 |

**以下设置用于 S12A 和可选电脑服务。**

### S12A 和可选服务端

| 文件 | 管哪一侧 | 如何生效 |
|---|---|---|
| 音箱 `/data/native_first.env` | 客户端、LLM、TTS、追问和判停开关 | 空闲时重启客户端 |
| 仓库 `config.yaml` | 可选 FastAPI 服务的模型、ASR、TTS | 重启服务端 |
| 仓库 `.env` | 可选服务端使用的私有密钥 | 重启服务端 |
| 音箱 `/data/init.sh` | 开机等待及启动入口 | 下次执行或整机启动 |

设备配置会作为 shell 文件读取：只写受信任的配置，不把识别文本或模型输出当作配置执行。不要提交真实密钥。同一变量只保留一条有效赋值，后面的赋值会覆盖前面的；客户端还会读取配置文件，不能假设命令行临时值一定优先。

## 先选 LLM 在哪里调用

| `LLM_PIPELINE` | 行为 | 需要在线的自建服务 |
|---|---|---|
| `native`（默认主线） | 音箱直接调用模型，再按 `TTS_ENGINE` 播放 | TTS 可选 |
| `server` | 音箱向 `/api/v1/stream/text_chat` 发文字，服务端调用模型并合成音频 | FastAPI 服务 |

选用 server 时，先按[服务端说明](server.md)配置 `SERVER` 和对应后端。它是一条 LLM/TTS 一体链路；下面独立选择 TTS 的表针对 native 主线。

## 选择模型后端

在音箱 `/data/native_first.env` 填好相应密钥，再修改 `BACKEND`。下表是仓库当前默认配置，不是对厂商最新型号的声明。

| `BACKEND` | 默认模型 | 设备端密钥变量 |
|---|---|---|
| `deepseek` | `deepseek-flash` | `DEEPSEEK_API_KEY` |
| `minimax` | `MiniMax-M2.7` | `MINIMAX_API_KEY` |
| `glm` | `glm-5.3-flash` | `GLM_API_KEY` |
| `kimi` | `kimi-k2.6` | `KIMI_API_KEY` |

`LLM_API_BASE`、`LLM_MODEL`、`LLM_API_KEY` 是高级覆盖项，非空时优先于后端默认值。只是切换 `BACKEND` 时，先确认没有遗留的通用覆盖项，否则请求可能仍发往旧地址或旧模型。

后端由配置选择。boot1 从 ASR 最终文本识别“呼叫 DeepSeek”“问问 DeepSeek”或以 DeepSeek 开头的明确提问，在分发前拦截同一会话的小爱 Speak。音量或播放指令里提到的设备名 DeepSeek 不触发这个拦截。其他直达词由 `DIRECT_LLM_QUERY_PATTERNS` 配置。

DeepSeek 默认 `LLM_THINKING=disabled`，GLM 使用 `LLM_REASONING_EFFORT=low`；MiniMax 分离思考内容，Kimi 使用非思考模式。语音链路只播回答内容，首声时间还受网络、切句和 TTS 影响。

服务端另支持 Claude/OpenAI 等配置，地址和模型见 `config.yaml`，密钥放 `.env`。音箱发送的显式 `BACKEND` 优先于服务端默认后端，两边需要保持一致。

## 联网搜索

`LLM_PIPELINE=native`、`BACKEND=deepseek` 时默认 `LLM_WEB_SEARCH=auto`：进入 LLM 的问题先结合当前会话做语义判断，明确搜索、实时信息及需要新事实的追问调用 DeepSeek 官方 Search API；指定网页调用 Fetch API。稳定知识、创作、翻译和整理上一回答直接回答。小爱原生已处理的家控、天气和报时保持原路由。

| 配置 | 默认值 | 含义 |
|---|---|---|
| `LLM_WEB_SEARCH` | `auto` | `auto` 按语义联网（`on/1/true/yes` 同义）；`off` 关闭判断和搜索，恢复纯聊天 |
| `LLM_WEB_PLAN_TIMEOUT` | `4` | 单次联网判断的最长秒数，允许 1–20 |
| `LLM_WEB_TIMEOUT` | `8` | 单次搜索或网页读取的最长秒数，允许 1–20 |
| `LLM_WEB_RETRIES` | `1` | 规划和工具各自最多重试 0–2 次，只重试返回类别 10 |
| `LLM_WEB_RETRY_BACKOFF_MS` | `500` | 网络错误或 5xx 的退避毫秒，允许 0–3000；429 默认 1 秒，整数 `Retry-After` ≤2 秒时采用它，>2 秒不重试 |
| `LLM_WEB_TOTAL_BUDGET` | `12` | 规划、退避、重试及工具共用秒数，允许 4–30；最终回答仍由 `LLM_DIRECT_TIMEOUT` 控制 |
| `LLM_WEB_FILLER` | `搜索中，请稍等。` | 仅流式链路在规划准备重试或调用工具前输出，每轮最多一次；空值关闭；不接受换行 |
| `LLM_WEB_FILLER_CACHE` | `0` | `0` 关闭、`1` 缓存成功合成的垫话 PCM；命中时从 0000 段播放，缺失/越界时回到 SSE；非法值告警并用 0 |
| `LLM_WEB_SPECULATIVE` | `1` | native DeepSeek 的端侧句级流式并行启动规划与离线候选正文，规划授权后才放行候选。设 `0` 恢复先规划后请求正文 |
| `LLM_WEB_FALLBACK` | `answer` | 联网失败后附加“未联网”system 提示并正常回答；`fail` 只播固定失败提示 |
| `LLM_WEB_TEST_FAULT` | 空 | 调试故障：`plan_timeout/plan_429/plan_401/plan_402/plan_403`、`tool_timeout/tool_429/tool_401/tool_402/tool_403/tool_503`；非空启动时醒目警告，使用后清空 |

搜索使用 `DEEPSEEK_API_KEY`；只有官方 DeepSeek 聊天地址才允许回用通用 `LLM_API_KEY`，不会把其它服务商的通用密钥发送给 DeepSeek。需要系统已有的 `jsonfilter`，不需要 Python、jq 或 Mac 搜索服务。判断本身每轮增加一次模型请求；搜索最多返回三条来源，Search/Fetch 及模型调用分别计费。

配置模式非法、缺 `jsonfilter`、缺可用搜索 key 或超时配置非法时，启动只记一次 warning 并按 off 处理，普通回答继续。新增配置非法时记一次警告并用表中默认值。规划/工具的网络临时故障各自重试，预算不足则停止；200 但规划内容损坏或 `finish_reason` 不是 stop 时不重试。默认联网失败、空结果或无效判断后追加“未联网、不得声称查过、实时信息无法确认”的提示并继续回答；`LLM_WEB_FALLBACK=fail` 可恢复固定失败提示。规划 HTTP 401/403 直接提示“大模型密钥无效，请检查配置。”，402 提示“大模型账户余额不足，请充值后再试。”，不请求最终回答；工具鉴权或余额错误只降级。垫话与固定错误提示不写入历史，ttft 不把垫话当答案首片。只有本轮经过规划、最终传输失败且没有答案（或只有垫话）时，补播一次“暂时无法联网查询，请稍后再试。”。回答用口语说明来源，原始网址保留在客户端日志的 `[WEB] source=` 行。具体行为和限制见[联网搜索参考](native-web-search.md)，操作见[重试与兜底测试](../testing/2026-11-04-web-search-retry.md)。可选 `server` 链路不包含此功能。

## 再选文字怎样变成声音

| 配置 | 所需部署 | 音色配置 |
|---|---|---|
| `TTS_ENGINE=device` | 音箱 `/data/ettsc`，直连 EdgeTTS | `DEVICE_TTS_VOICE` |
| `TTS_ENGINE=server`（模板默认） | `TTS_SERVER` 指向可用的 `/api/v1/tts/stream` | 服务端 `tts.edgetts.voice` |
| `TTS_FALLBACK_NATIVE=1` | 允许 EdgeTTS 失败时尝试小爱原生 TTS | 沿用原生语音 |

端侧 `DEVICE_TTS_STREAM=1` 默认逐句合成，PCM 按顺序播放；单句失败会重试，仍失败时可按序原生补播，补播也失败则结束本轮。端侧 TTS 并非只能等待整段 MP3 合成完再播放。组件和协议版本参数见 [ettsc](../../device/ettsc/README.md)。

本机现有的 Dirac 播放适配、音量恢复与参考通道各有固件限制；音效的构建和验证见 [Dirac 组件](../../device/dirac/README.md)，出现音量异常从[排障](../runbooks/troubleshooting.md#7-llm-音量忽大忽小)进入。

### TTS 正文首段提前切分

| 配置 | 默认值 | 含义 |
|---|---|---|
| `STREAM_FIRST_SPLIT_ENABLED` | `1` | `1` 开启，`0` 恢复原有 `。！？` 切句 |
| `STREAM_FIRST_SPLIT_MIN_CHARS` | `8` | 到达此字符数后允许在 `，、；：,;` 处切 |
| `STREAM_FIRST_SPLIT_MAX_CHARS` | `24` | 达到上限时优先在最近的空格或逗号处切，其次按完整 UTF-8 字符硬切 |
| `STREAM_EARLY_SPLIT_SENTENCES` | `1` | 从正文开始应用提前切分的段数，之后恢复 `。！？` |

适用于 native + device 句级流式，普通和搜索正文共用规则，垫话不占正文段数。三个数值键接受无前导零的整数 1–999，最小字符数不得大于上限。非法值使用对应默认值，范围倒置时恢复两个字符阈值，客户端至多告警一次。已有配置可以继续使用。

开启时检查正文首段的实际 PCM 字节数。诊断按 8 字/秒估算时长，以单声道 S16_LE 采样率换算字节并留两倍余量，默认 24 字和 24 kHz 对应 288000 字节。超过预算记录 `[WARN] sent1_too_long`，播放照常继续。

### TTS 正文首段边合成边播放

| 配置 | 默认值 | 含义 |
|---|---|---|
| `DEVICE_TTS_STREAM_COMMIT` | `1` | 端侧句级流式提前提交正文首段。设 `0` 后等待每段完整合成 |
| `DEVICE_TTS_STREAM_MIN_MS` | `300` | 首次提交前至少累计的 PCM 毫秒数，整数 1–5000 |

非法值启动告警并使用默认值。默认 24 kHz 单声道 S16_LE 对应 14400 字节。需部署配套 ettsc，增量解码沿用现有 24 kHz 单声道 48 kbps MP3。旧 ettsc、其它格式和采样率沿用整段发布。垫话、固定错误提示和后续正文段沿用整段发布。

首段断流后继续使用既有重试预算。已提前提交时，只在重试 PCM 的已提交前缀逐字节相同后继续提交剩余 PCM。无法安全对齐时结束本轮并保留已播放部分，不提交完整历史。原生兜底在首段尚未提交时可用。

### TTS 首段预连接（实验）

`DEVICE_TTS_PREWARM=0` 默认关闭，允许 `0/1`；非法值启动告警一次并使用 `0`。仅作用于 native + device 句级流式路径。开启后，在 LLM 请求开始前异步启动同一 `ettsc` 二进制的 `prewarm` 模式：提前完成 TCP/TLS/WebSocket 握手，保留连接等待首个待合成段，使用该连接合成一次后退出。首段可能是未命中 PCM 缓存的搜索垫话；缓存已命中时用于答案首段。后续段继续使用原一次性模式。

必须配套支持 `prewarm` 的新 ettsc。设备旧配置无需增加此项。握手、空闲退出、未完成音频或超时等故障回到普通合成，原有重试和原生兜底预算保持；预连接等待最多 `DEVICE_TTS_TIMEOUT`，失败回退会额外花时间。连接建立后无文本空闲 20 秒退出；回答结束或客户端中断时回收本轮子进程并删除其私有任务目录。IPC、音频及日志仅写私有 `/tmp` 轮次目录，不改私有 env，不新增常驻系统服务。启用和恢复步骤见[实际测试说明](../testing/2026-11-05-tts-prewarm.md)。

### TTS 会话内连接复用（实验）

| 配置 | 默认值 | 含义 |
|---|---|---|
| `DEVICE_TTS_PERSISTENT` | `0` | `0/1`；同会话多句与追问复用一个 ettsc worker 和 WebSocket，优先于 `DEVICE_TTS_PREWARM` |
| `DEVICE_TTS_EARLY_START` | `0` | `0/1`；依赖 `DEVICE_TTS_PERSISTENT=1`，唤醒预连接、LLM 路由时静默预合成搜索垫话、提前启动等待 PCM 的播放器 |
| `ETTSC_IDLE_SECS` | `20` | 空闲秒数，允许 1–120；非法值告警后使用 20，前导零按十进制处理 |

仅作用于 native + device 句级流式链路。开启后，在本轮 LLM 请求开始前建立连接；后续句子复用，连续追问同 session 继续保留。换会话、音色/增益等合成配置改变时回收旧 worker。正常对话结束、换话题、新唤醒和客户端退出均清理自己的进程和私有任务目录，不关闭其它进程。关闭时保持旧行为；非法开关告警并使用 0。

IPC 使用 `/tmp/native_first_tts.*` 私有目录。每句独立任务目录先写文本与音色，再发布 `queued`；完整 turn 结束并解码成功后发布 PCM 和 `done`。同一时刻仅一个任务，超时任务标记取消并隔离，不能被下一句误用。连接失败时丢弃未完成连接并最多重建一次；仍失败或 worker 不可用时回到原一次性合成、原重试及原生兜底。单句等待最多沿用 `DEVICE_TTS_TIMEOUT`，故障回退可能增加等待。

没有任务时达到空闲阈值会关闭连接并退出 worker；下一轮按需重建。模型仍在生成的轮次有 `round_active` 标记：空闲连接照常释放，worker 等待本轮任务并按需重新建链，轮末移除标记；因此慢回答的后续句子仍能复用。需要配套升级支持 `serve` 的 ettsc，真实生产和声学验收见[实际测试说明](../testing/2026-11-05-tts-persistent.md)。

### TTS 提前准备（实验）

`DEVICE_TTS_EARLY_START=0` 默认关闭；非法值告警一次并使用 0。仅在 `DEVICE_TTS_PERSISTENT=1` 且 native + device 句级流式路径生效，不需要更换已有支持 `serve` 的 ettsc 二进制。

启用后，首轮唤醒创建会话时异步建立连接，与原生识别并行；原生成功、忽略或无结果时只回收连接，不合成、不播放垫话。确定转 LLM 时、冻结原生播放器之前，若联网模式为 auto 且后端为 DeepSeek，则向同一个 worker 静默提交固定垫话任务；追问在提交 LLM 之前按轮提交。仍由原联网流程确认需要搜索、抓取或失败重试时授权播放；普通 answer、搜索关闭或空垫话均不播放预备垫话。未使用 PCM 随轮次/会话清理，不写历史。默认不开启 PCM 持久缓存；缓存开关为 1 时，仅实际使用的完整垫话按原规则保存。

播放器在 LLM 流开始前异步启动、等待 FIFO 数据；这不会提前发声。授权后的垫话使用独立 0000 槽，PCM 就绪即按序发布播放，不经过正文 SSE/切句管道，因此可在正文首 token 之前播放。正文仍从 0001 开始，不改变切句规则或与垫话混入历史。连接保持单任务顺序：正文如果遇到尚未完成的垫话合成，只等待从垫话提交算起的 `DEVICE_TTS_TIMEOUT` 原预算；故障沿用一次性合成、原重试和原生兜底，可能增加等待。预合成也会用于最终走普通 answer 的轮次，产生一小段未播放的合成请求，并可能短暂占用连接。

原消费者本来就不要求正文首 token 到达才播放；此前合成完成到 FIFO 提交的等待，不能直接归因于等待正文。新增计时在提前准备生效时追加 `player_open`（启动播放器到 FIFO 打开）、`wake→filler_commit`、`wake→answer_commit`。`sent0_*` 对应提前准备垫话，`sent1_*` 对应第一段正文；`sent0_tts_end` 为播放器检测并发布预备结果的时刻，可能晚于 worker 实际合成结束，不应用于精确服务耗时。TCP/TLS 和服务端音频耗时继续查看各句 `[T]`。原有 `[LATENCY]` 键名保持，`tts1`/`pcm1` 对应首段正文，而 `wake→commit1` 是垫话或正文的首次 FIFO 提交，不等于声学出声。`commit1` 按首次提交的 PCM 段计算，垫话与正文的独立提交时刻仍可分别查看。

恢复原时序：设 `DEVICE_TTS_EARLY_START=0` 后按原维护流程在空闲时重启；仍可保留会话内复用。验证步骤与尚未执行的真人验收见[提前准备测试说明](../testing/2026-11-06-tts-early-start.md)。

### 转 LLM 提示音

| 配置 | 默认值 | 含义 |
|---|---|---|
| `LLM_ROUTE_BEEP` | `1` | 物理唤醒确定转端侧句级流式 LLM 且原生失败语音已拦截或播放器已冻结时，播放两声提示音。设 `0` 恢复原 PCM 序列 |
| `LLM_ROUTE_BEEP_FOLLOWUP` | `1` | 主开关开启时，追问识别得到有效问题并转入端侧句级流式 LLM 后播放 |
| `LLM_ROUTE_BEEP_FILE` | `dongdong_523.pcm` | 内置提示音（兼容 `builtin`）或自定义裸 PCM 绝对路径。要求 24 kHz、S16_LE、单声道，最长 1.30 秒 |
| `LLM_ROUTE_BEEP_GAIN` | `0.5` | 提示音的额外 PCM 增益，允许 0.5–2.0。已有显式配置继续生效 |
| `LLM_END_BEEP` | `1` | 完整回答确认播完后播放单声提示音。boot1 实时追问在提示音结束后按 `FOLLOWUP_TIMEOUT` 开始收音，默认 8 秒。固件接管收音的 `native_multirounds` 模式跳过此提示音 |
| `LLM_END_BEEP_FILE` | `builtin` | 复用内置 523 Hz 音色的单次敲击（0.75 秒）。也可填自定义裸 PCM 的绝对路径，要求 24 kHz、S16_LE、单声道，最长 1.30 秒 |

端侧 24 kHz 流式播放可由同版 Dirac 播放组件复用回答的 ALSA 句柄，回答排空后立即提交结束音。独立播放器作为兼容路径。实时追问在结束音排空后开始收音，并同时预热已启用的 TTS 持久连接与接管播放器。原生音频已在分发前被拦截或该轮使用 ASR-only 时，可直接恢复原生播放器。其他轮次先清理原生队列再收音。

唤醒后预备提示音 PCM，并预先启动一个读取 raw stdin 的 Dirac aplay。确认转 LLM 并达到安全接管条件后才写入提示音，随后启动语音消费者，将垫话与正文接入同一个 aplay。原生失败语音已经拦截时，在设置 LLM Master 后触发提示音和绿灯。明确调用 DeepSeek 且已选中 LLM 路由时，已下发的原生播报直接冻结并接管。普通自动转接已下发的播报仍最多等待 4 秒。已识别为原生域的指令继续交给原生。等待期间的新物理唤醒取消旧交接。首段语音就绪时，最多取 100 ms 未提交的提示音混入语音开头并淡出，其余提示音丢弃。

内置 PCM 长 1.30 秒，基频 523 Hz，两声各长 750 ms，第二声在 550 ms 处开始。素材峰值 −1 dBFS，默认以 0.5 倍 PCM 增益对齐 `DEVICE_TTS_GAIN=2.0` 的参考回答。修改 `DEVICE_TTS_GAIN` 时提示音按比例跟随，双方沿用同一 LLM Master 和 Dirac。端侧句级流式使用 `DEVICE_TTS_GAIN`，`LLM_VOLUME` 用于服务端播放路径。自定义 PCM 由提供方保证采样率、位深和声道，文件不可用时记告警并继续回答。开发机可用 `python3 scripts/generate_dongdong.py` 重新生成仓库中的 WAV 和裸 PCM。

## M03 延迟观测

仅 `LLM_PIPELINE=native`、`TTS_ENGINE=device`、`DEVICE_TTS_STREAM=1` 的轮次生成分段数据。计时不改变切句、播放顺序、超时、重试次数或间隔；旧配置文件无需增加参数。

| 配置 | 默认值 | 含义 |
|---|---|---|
| `LATENCY_TRACE_ENABLED` | `1` | `0/1`，关闭时不新增打点和 `[LATENCY]` 汇总 |
| `LATENCY_LOG_MAX_LINES` | `200` | `/tmp/native_first_latency.log` 最近行数，允许 20–2000 |
| `ETTSC_TIMING` | `0` | `0/1`，端侧流式 ettsc 输出可选 `[T]` 毫秒计时到各次合成日志 |

非法值只警告一次并回退到表中默认值，警告不打印输入值。新增计时日志只记阶段、时间、PCM 长度、分段数和重试次数，保存在 `/tmp`；原有对话日志的内容保持现状。FIFO 提交时间不等于声学首声。字段、离线统计和录音校准见[诊断参考](diagnostics.md#m03-分段计时)，实际操作见[M03 验收说明](../testing/2026-11-04-latency-trace.md)。

## 会话与可选组件

| 项 | 用途 |
|---|---|
| `LLM_HISTORY_TURNS=6` | native 主线保存并发送最近最多 6 个完整问答对；允许 0–100，0 不保存对话内容 |
| `LLM_HISTORY_DIR` | 默认 `/tmp/native_first_llm_hist`；新格式仅管理其中 `.native_first_history_v1` 子目录，整机重启清空默认缓存 |
| `LLM_HISTORY_MAX_SESSIONS=16` | 新格式缓存保留最多 16 个会话，允许 1–64；保护本轮，按文件修改时间淘汰其他托管会话 |
| `LLM_HISTORY_MAX_BYTES=65536` | 每会话最多 64 KiB，允许 1024–1048576；只删除完整旧问答对，不截断文本 |
| `LLM_SYSTEM_PROMPT` | 控制语音回答风格；默认要求口语、完整句子，不使用 Markdown |
| `SYSTEM1_FOLLOWUP_ENABLED` | boot1 追问开关，须先安装匹配原生组件 |
| `FOLLOWUP_EXIT_ENABLED=0` | 默认关闭；设为 `1` 后，允许在追问窗口用独立结束语直接结束会话 |
| `FOLLOWUP_RESET_ENABLED=0` | 默认关闭；设为 `1` 后，允许在追问窗口用“换个话题/重新开始”开启新会话 |
| `NATIVE_ENDPOINT_ENABLED` | boot1 首轮判停开关，须先完整安装判停包 |
| `NATIVE_DIALOG_INPUT_GUARD` | 对少量明确缺对象短句提示补充，不是收音判停 |

不要仅凭开关为 1 判断组件可用。安装与验证顺序见[逐步完善对话](../getting-started/conversation.md)，运行健康状态见[日常操作](../runbooks/operations.md)。

### 用结束语退出追问

在音箱实际使用的 `/data/native_first.env` 中将 `FOLLOWUP_EXIT_ENABLED` 的唯一有效赋值设为 `1`，再在空闲时重启客户端。不要只在启动命令前临时设置变量：配置文件中的赋值仍会覆盖它。

回答结束、进入追问窗口后，独立说出以下任一短句即可结束：**结束对话、退出对话、停止对话、不聊了、退下**。允许两端空白及句尾 `。！？.!?`；命中后直接恢复待机，不发送新的 LLM 请求、不播结束确认、不写入新一轮历史，也不再开启下一轮收听。此行为覆盖原生实时追问、本地录音追问和实验性原生多轮模式。

首问与首问输入补全中的这些词仍正常交给模型；已进入追问后的输入补全可以被结束语取消。`不要结束对话`、`解释结束对话的意思`、带引号的 `“结束对话”` 及含其它词的句子不匹配。开关不改变播放期间的原生唤醒和家居控制。

恢复原行为时，将实际文件中的 `FOLLOWUP_EXIT_ENABLED` 改回 `0`，空闲时重启客户端。主机回归不代表真人听觉与设备状态已经验收。

### 在追问中换话题

将实际 `/data/native_first.env` 中 `FOLLOWUP_RESET_ENABLED` 的唯一有效赋值设为 `1`，空闲时重启客户端。此开关独立于 `FOLLOWUP_EXIT_ENABLED`，不会改变首问、播放中的原生唤醒或并行家居控制。

回答播完、进入追问窗口后，独立说 **换个话题** 或 **重新开始**。音箱切换到新的会话标识，固定确认“好，我们换个话题。你想聊什么？”，确认播完后再收听下一问。控制词和确认语不调用 LLM、不写成问答历史；下一问不携带旧会话上下文。确认播报失败时清理并回到待机，不继续开启监听。原生实时、本地录音和实验性原生多轮追问使用相同语义；native 与 server 链路均通过新会话标识隔离后续上下文。

成功换话题后的下一问即使与旧会话最后一问相同，也会正常提交；这次放行只属于新会话的下一问，不清空全局防重记录，之后继续使用原有防重规则。

仅允许外侧空白和句尾 `。！？.!?`；`不要重新开始`、`“换个话题”`、`解释换个话题的意思` 不触发。首问和首问补全正常提交模型；已经进入追问后的补全过程可以换话题，未完成的旧问题片段不会带入新会话。恢复原行为时设回 `FOLLOWUP_RESET_ENABLED=0`，空闲时重启客户端。

“换话题”表示后续请求使用新上下文，**不表示永久删除旧数据**。音箱缓存、服务端记录或云端数据分别遵循各自保留策略。

### native 历史缓存的范围

生成完整结束、传输与播放均成功后，客户端才把一个完整的 `user/assistant` 对原子提交。新格式同时限制轮数、字节数和会话数量；最后一个新问答对本身超出字节上限，或写入失败时，不保存该轮完整历史并结束追问，避免下一轮假定未保存内容仍在上下文中。

目录须为不含符号链接和 `..` 的绝对路径。客户端只读写带本项目格式标记的普通文件；读取和清理均先验证文件大小、原始 NUL 字节及完整问答格式。损坏格式、符号链接和未知的同名存储目录会被拒绝，损坏文件不会被缓存清理删除。旧版直接放在 `LLM_HISTORY_DIR` 下的文件、其他文件和未知格式均不会自动迁移、覆盖或删除。默认缓存位于 `/tmp`；改成持久路径不会增加跨唤醒自动续聊，仍需自行决定旧文件的保留与清理。

以上容量设置只管理音箱 native 历史，不能视为服务端或云端的数据删除接口。恢复旧缓存参数时使用表中默认值；新唤醒仍按新会话处理。

## 修改后怎么生效

S12A 先[备份实际配置](../runbooks/operations.md#修改配置)，在音箱空闲时停止客户端，编辑 `/data/native_first.env`。按[原来的启动方式](../runbooks/operations.md#客户端)启动。只有已配置自启动时才使用 `/data/init.sh`。随后复测原厂报时和模型回答，确认后端、声音和追问行为。
