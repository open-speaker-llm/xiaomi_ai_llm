<a id="排障手册"></a>

# 排障：从症状找到所在链路

[文档中心](../README.md) · [LX06](#lx06-排障) · [S12A](#s12a) · [反馈问题](#反馈问题)

先问“小爱同学，现在几点了”，再用对应机型的[首轮用例](../getting-started/quickstart.md)验证模型出声。记录异常出现的时间和最后一个正常动作。**重启前先保存相关日志**，`/tmp` 中的现场信息可能丢失。

LX06 看[当前运行包](operations.md#lx06-日常操作)。S12A 可先做[只读诊断](../reference/diagnostics.md#在音箱上运行)。下表除第一行外均为 S12A。

| 症状 | 从这里检查 |
|---|---|
| LX06 无法启动、分流、播放或续听 | [LX06 排障](#lx06-排障) |
| SSH 连接被拒绝，或启动系统变化 | [连接与分区](#ssh-连接被拒绝或启动分区改变) |
| 客户端没有进入待机 | [启动后没反应](#2-启动后没反应) |
| 能唤醒，却不能执行原生命令 | [有“欸”但没有动作](#3-有欸但没有动作) |
| 说话被截断，或启用判停后不回答 | [首轮收音与提交](#首轮提前截断或启用判停后没有回答) |
| 原生问题错误转 LLM | [路由判断](#4-原生成功却转了-llm) |
| 转 LLM 前漏出失败提示 | [失败播报拦截](#5-原生不支持时听到还在学习中) |
| 原生短播报晚到 | [控制播报延迟](#6-原生控制播报延迟) |
| 回答忽大忽小 | [音量](#7-llm-音量忽大忽小) |
| 回答后追问失败或有提示音 | [追问](#8-追问失败或续听时响起欸) |
| 有文本却不出声、EdgeTTS 报错 | [TTS 路线](#9-tts-路线排障) |

## LX06 排障

先用[实际运行包的管理器](operations.md#lx06-日常操作)查状态，用同一时间段的日志核对语音动作。

使用[免编译试用包](../devices/lx06-trial.md#lx06-部署)时，在电脑的 `lx06-trial` 目录运行 `bash install.sh check` 做安装前检查。安装后运行 `bash install.sh status`。

- **固件不匹配。** `1.94.13` 暂不支持。请保留原固件，只做[只读比对](../devices/lx06-trial.md#lx06-compare)。
- **已有服务或未确认恢复。** 先找出当前运行包并用它自己的管理器查看状态。不要直接删除、覆盖或移动运行目录。已有常驻服务的机主无需安装临时包。
- **原厂文件校验失败。** 请保留现状，核对是否在正常系统、有无服务临时挂载文件。不要用其他音箱的文件替换。只反馈只读比对结果。

| 现象 | 检查 |
|---|---|
| 等不到 `FULL_READY` | 核对型号、ROM、板号、根分区、`sha256sum -c install.sha256`、密钥文件权限和 `MemAvailable`。可看 `/tmp/lx06-full/run/client-launch.log`。若有 `resource-first-failure`，查看其中的内存与空间记录 |
| 报时能播，开放问题仍由小爱回答 | 先用“用一句话介绍杭州西湖”对照。日志里的 `[LX06-ROUTE-RECEIVED]` 表示已有接管事件。缺少该事件时，先核对唤醒和句式是否命中 |
| 接管后没有 DeepSeek 声音 | 有 `[LX06-ROUTE-POST]` 时继续查看 HTTP 结果、模型流和 TTS 日志。确认设备可连接 DeepSeek 和 EdgeTTS，并已准备有效密钥 |
| 播报中喊小爱开灯，音箱的绿色跑马灯消失 | 查看 `/tmp/lx06-full/run/client.log` 中的 `[LX06-LED]`。原厂灯效占用灯环时记录 `chase paused`。灯环恢复空闲且回答仍在播放时，应出现 `chase resumed`。若回答已结束，灯环直接交还原厂。[复验步骤](../dev/2026-12-13-lx06-parity.md#播报期间开灯) |
| 回答后追问未识别 | 确认构建时用了 `--native-followup`。启用提示音时等单声播完再问。用 `[LX06-FOLLOWUP]` 核对是否收到有效追问 |
| 停止后状态异常 | 用原包管理器再次核对停止结果及 `/tmp/lx06-full/stopped`，保留日志和恢复记录，再按设备维护入口处理 |

<a id="s12a"></a>

## S12A 排障

以下命令只适用于 S12A。[按症状选择](#排障手册) · [查日志](#1-先看与当前链路有关的日志) · [没声音](#9-tts-路线排障) · [不追问](#8-追问失败或续听时响起欸)

- 登录失败先查[连接与分区](#ssh-连接被拒绝或启动分区改变)。能登录时，先做[只读诊断](../reference/diagnostics.md#在音箱上运行)。
- 有唤醒声却没回答时，先查[识别结果](#3-有欸但没有动作)。误转模型时查[分流规则](#4-原生成功却转了-llm)。
- 模型已有文本时，单独验证[语音合成和播放](#9-tts-路线排障)。

## SSH 连接被拒绝或启动分区改变

`Connection refused` 表示连接在认证前被拒绝，尚未到校验密码或公钥的阶段。先核对路由器上的设备 IP/MAC；串口启动日志可确认实际启动的是 boot0 还是 boot1。不要仅凭旧文档的“已打通”判断当前分区已有 SSH。

如果备用系统没有 SSH，通过串口进入 U-Boot，记录启动环境，再切回已验证可用的系统。随后备份两套系统并检查 `S45sshen`、公钥挂载与 Dropbear，操作见 [双系统 SSH 与受控升级](owner-maintenance.md)。

原生 OTA 会更新另一套系统并切换启动选择，启动失败计数也可能触发切换。只有发现 boot1 或 SSH 失联，不能认定发生过自动升级。本次证据与处理结果见 [2026-09-05 恢复记录](../dev/archive/history/2026-09-05-ssh-ota-recovery.md)。

<a id="1-必看的三份日志"></a>

## 1. 先看与当前链路有关的日志

音箱状态机日志：

```sh
tail -f /tmp/native_first_client.log
```

原生唤醒事件日志：

```sh
tail -f /tmp/native_first_events.log
```

仅选用了 Mac 服务端时，在开发机查看服务端日志：

```sh
tail -f /tmp/server.log | grep -E '📥|🎤|🌐|🔊|🤖|✅|⚠️'
```

## 2. 启动后没反应

先看是否进入待机：

```text
[IDLE] 等待原生唤醒词：小爱同学
```

再看 hook 是否挂载：

```text
[HOOK] mounted /bin/wakeup.sh -> /tmp/wakeup.sh.native_first_client
```

如果没有：

```sh
sh /data/native_first_client.sh stop
sh /data/native_first_client.sh > /tmp/native_first_client.log 2>&1 &
```

## 3. 有“欸”但没有动作

重点看结果源：

```text
[NATIVE] result source=...
domain=...
action=...
query=...
speak=...
```

判断：

- boot0 通常使用 `ubus_nlp_result`。
- boot1 通常使用 `aivs_lab_instruction`。
- 如果长时间没有 result，先确认小米原生链路是否正常，再看 `NATIVE_RESULT_SOURCE=auto` 是否被覆盖。

## 首轮提前截断或启用判停后没有回答

先判断出问题的是普通唤醒首轮，还是绿灯下免唤醒追问；本地判停只覆盖前者。

```sh
sh /data/native_endpoint/manager.sh status
sh /data/native_asr.sh status
tail -n 80 /tmp/xiaomi_native_wake_probe/daily.log
tail -n 60 /tmp/native_followup/events.log
```

按同一 dialog 对齐判停原因、`RecognizeResult.is_final`、`Dialog.Finish` 和客户端请求。partial 中出现触发词不应提交 LLM；云端 final 也不一定意味着正常说完，硬上限同样可能产生 final。

| 现象 | 核对与处理 |
|---|---|
| 仍然提前回答 | 先核对开关、READY 和实际加载版本；未就绪的新轮仍可能走原生判停。约 2 秒以上停顿属于当前边界，不用短语特判掩盖 |
| 只唤醒不说话 | 约 6 秒 `no-speech` 结束，空 final 不请求 LLM、不写历史；不应出现错误语音 |
| 连续说超过 20 秒后无回答 | `limit` 是有意拒绝残句；重新唤醒说一个较短的完整问题，不重放残句 |
| 正常问题也无回答 | 检查 `helper-failed`、`backlog`、`stalled`、模型状态及同轮完成记录；临时队列可追平 50 帧，超过保护仍拒绝。不要删除拒绝记录或把异常强制标成 quiet |
| 再次唤醒后旧问题仍出现 | 核对新旧 dialog 与取消记录；停止客户端、归档证据并按安装备份恢复，不能简单清空日志后继续判通过 |
| 静默后网络提示或重叠音 | 检查 SDK `50010005` 和播放时间线。旧候选曾因 TTS timeout 触发两条错误播放路径；这不直接证明网络断连或有两个 LLM。确认是否为含 6 秒 no-speech 修正的版本 |

[最终反例与修正记录](../dev/archive/history/first-turn-endpoint/native-daily-20260919.md)包括静默提示、短时积压和修正版验收。组件版本不匹配时按[运维手册](operations.md#boot1-首轮本地判停)恢复；本次修正没有处理历史播放卡顿。

## 4. 原生成功却转了 LLM

先确认结果源。以下 `domain` 检查适用于 boot0 的 `ubus_nlp_result`：

```text
domain=weather
domain=smartMiot
domain=soundboxControl
```

这些应该走原生成功，不应 fallback。这里使用 `domain/action` 与失败文本辅助路由，`query` 作为 LLM 输入。天气里出现 `query=token` 是小米内部值，不代表要转 LLM。

检查配置：

```sh
grep '^NATIVE_SUCCESS_DOMAINS' /data/native_first.env
```

boot1 使用 `aivs_lab_instruction` 时，应检查提问触发词与原生 `Speak.text` 是否误命中规则；日志里的 `michat/model` 是客户端填入的。正常原生回答含“不会/不知道”等词也可能误转。

## 5. 原生不支持时听到“还在学习中”

2026-09-06 已在 S12A 的 boot1/system1（ROM 1.76.54）实测：匹配到的小爱失败提示可被拦截并转 LLM，修正版重启后用户确认正常转接、没有先播失败提示。部署和版本证据见 [实测记录](../dev/archive/history/2026-09-06-boot1-fallback-guard.md)。再次漏播应排查版本、helper、配置与文案，不应直接认定 boot1 不支持拦截。

这是原生失败播报没有被完全拦截。boot0 重点看：

```text
NATIVE_PRE_FREEZE args=think
[NATIVE] unsupported
[NATIVE] mediaplayer frozen
[LLM] fallback
```

boot0 配置（boot1 仍需开启 fallback 冻结，但跳过 think 预冻结）：

```sh
FREEZE_NATIVE_PLAYER_ON_THINK=1
FREEZE_NATIVE_PLAYER_ON_FALLBACK=1
STOP_NATIVE_SECONDS=15
```

boot1 会跳过 think 预冻结，因此仅设置 `FREEZE_NATIVE_PLAYER_ON_THINK=1` 无法关闭漏播。可部署 [AIVS 快速拦截器](../../device/aivs_guard/README.md)，查看 `/tmp/native_first_aivs_guard.log` 是否出现 `GUARD_BLOCK`，再用实际听觉测试验证。没有 helper 时仍使用原轮询。

如果完全没有转 LLM，还要核对失败文案是否匹配 `UNSUPPORTED_PATTERNS`。例如“这可把我难住了，看来要更努力学习了”曾漏掉；后续复测又出现“被难住了诶，看来我还要再学习一下”；新版按“难住 / 问住”和第一人称再次学习的表达族识别，不只列举一条原句。不要用修改 ASR 结果来掩盖分类缺失。

判定仍依赖文本规则，未知文案可能漏判，正常回答含相似词也可能误判；不保证所有文案、时序或固件都无漏音。LLM 请求与播报期间 guard 受 busy 标记保护，LLM 回答本身不走这套文本分类。

## 6. 原生控制播报延迟

boot0 为拦截失败播报，会在 `think` 阶段 freeze 原生播放器；原生成功后按配置 replay `speak/to_speak`。boot1 不采用 think 预冻结，guard 只在失败文案命中后暂停播放器。

控制类短播报可被下一次唤醒取消：

```sh
NATIVE_REPLAY_CANCEL_ON_WAKE=1
NATIVE_REPLAY_CANCEL_DOMAINS="smartMiot soundboxControl volume system"
```

不要把天气这类纯语音回答放进取消列表，否则可能导致天气结果不播报。

## 7. LLM 音量忽大忽小

看音量映射日志：

```text
[AUDIO] native media volume=...
[AUDIO] set LLM Master ...
[AUDIO] restore native Master=...
```

推荐让 LLM 跟随原生音量：

```sh
LLM_MASTER_VOLUME=auto
LLM_MASTER_SCALE=145
LLM_MASTER_CURRENT_SCALE=112
LLM_MASTER_MIN=96
LLM_MASTER_MAX=196
```

## 8. 追问失败或续听时响起“欸”

先区分路线：boot0 是本地录音 + 小米文件 ASR；boot1 当前已实现原生实时 `native_live`，旧 `native_pcm` + Mac ASR 保留回退。旧的下行 reopen 失败记录不代表 boot1 无法追问。

在音箱核对配置。`boot0` 用本机录音和文件识别，优先看 `FOLLOWUP_ENABLED`、`FOLLOWUP_MODE` 和 `FOLLOWUP_ASR_ENGINE`。

```sh
grep -E '^(FOLLOWUP|SYSTEM1_FOLLOWUP|NATIVE_ASR|LLM_PIPELINE|TTS_ENGINE)' /data/native_first.env
```

仅 `boot1` 已装原生追问时，再检查管理器和事件。

```sh
sh /data/native_asr.sh status
/data/native_asr_ctl status
tail -n 40 /tmp/native_followup/events.log
```

配置若有重复赋值，以最后一次为准。boot1 原生路线应为 `SYSTEM1_FOLLOWUP_ENABLED=1`、`SYSTEM1_FOLLOWUP_RECORD_MODE=native_live`、`SYSTEM1_FOLLOWUP_ASR_ENGINE=native_live`，且客户端采用 `FOLLOWUP_MODE=local_record`。安装/启用步骤见 [组件说明](../../device/native_asr/README.md)，不能只把开关改成 1 而缺少组件。

- **没有打开续听**：先检查客户端是否已实际播完 LLM 回答，再检查 `native ASR-only ready`。固件 ABI 不匹配或原生进程加载失败会关闭追问，应处理日志所示原因或用备份回退，不要强行关闭校验。
- **有续听但没识别到**：等结束音播完且绿灯常亮再开口。结束音后的 `FOLLOWUP_TIMEOUT` 默认上限为 8 秒，原生判停可能提前结束。未走结束音路径时由 `NATIVE_ASR_LISTEN_TIMEOUT` 保护，默认上限为 20 秒。查看 `final` 字节数和 `finish`；静默空结果返回 124 是正常退出。
- **意外要求 Mac 在线**：检查是否仍是 `native_pcm/mac`，或 LLM/TTS 选用了 `server`。原生 `native_live` 不调用 Mac ASR；设备直连模式仍依赖小米云、LLM 和 TTS 网络。
- **每轮 LLM 后有“欸”**：这来自 `mipns-xiaomi` 直接播放的本地 WAV，会绕过 `wakeup.sh`。当前修复按续听线程归属静音其读取缓冲区，应出现 `cue silenced seq=… bytes=…`；若缺失，核对组件版本和实际加载。不要删除唤醒音文件或一直保持全局静音。首次正常唤醒的提示音不属于此拦截范围。
- **退出时还有残余声音或原生报时失声**：核对清队列时临时静音、音量恢复及解除自有静音的顺序；正常退出后应回到 IDLE，随后执行报时对照。

boot0 的文件接口与录音检查、boot1 新入口及实测范围分别见 [探索记录](../dev/archive/history/followup-exploration.md)、[正式集成记录](../dev/archive/history/2026-09-06-boot1-native-followup.md)。

## 9. TTS 路线排障

先看最后一个成功的环节。如果模型还没返回正文，查[后端和密钥覆盖](../reference/configuration.md#选择模型后端)。已有正文时，先核对语音合成路线。

```sh
grep -E 'TTS_ENGINE|TTS_SERVER|TTS_FALLBACK_NATIVE|DEVICE_TTS' /data/native_first.env
```

等音箱空闲后，在音箱上单独测试 TTS。它会实际播放一句话。

```sh
sh /data/native_first_client.sh tts_test "TTS 链路测试。"
```

确认**听到了整句话**。`tts_test done rc=0` 不能证明扬声器有声音。若合成成功却无声，直接检查[播放适配](#94-合成成功但听不到声音)。

### 9.1 Mac/迷你 TTS 服务端不通

`TTS_ENGINE=server` 时，音箱会访问 `TTS_SERVER/api/v1/tts/stream`。先在音箱上检查服务。把示例地址和端口换成配置中的 `TTS_SERVER`。SSH 窗口不会自动加载客户端变量。

```sh
curl -sS -m 5 http://192.168.8.150:8080/
```

Mac 日志里如果出现 EdgeTTS 连接错误：

```text
Cannot connect to host speech.platform.bing.com
Connection timeout
```

这是 TTS 网络连接问题，不是 DeepSeek 模型本身超时。可以稍后重试、升级 Mac 端 `edge-tts`，或临时改用 `TTS_ENGINE=device` / 原生兜底。

### 9.2 音箱端 EdgeTTS 失败

`TTS_ENGINE=device` 时，先确认二进制存在：

```sh
ls -l /data/ettsc
/data/ettsc probe
```

如果日志里看到握手 `403`，先核对设备时间、客户端鉴权算法和协议版本。2026 年 10 月的 v2 迁移需要更新 `ettsc` 的算法，并设置 `DEVICE_TTS_GEC_VERSION=2-143.0.3650.75`；仅修改版本号不能修复旧二进制。按 [ettsc 维护说明](../../device/ettsc/README.md) 备份、构建、验证后部署。合成失败时可能触发小米原生 TTS 兜底，听到不同音色不等于音色配置被修改。

### 9.3 原生 mibrain 兜底

保持：

```sh
TTS_FALLBACK_NATIVE=1
```

当 `server` 或 `device` 路线失败时，脚本会退回 `mibrain text_to_speech`。如果听到原生小爱音色，说明兜底生效；如果完全无声，再看日志中的 `[TTS] 微服务不可用，降级原生 mibrain`、`native fallback playback started/finished`。


### 9.4 合成成功但听不到声音

在音箱上查 S12A 播放组件。先看最近一次播放的错误，再做下一次测试，新播放器会覆盖这份日志。

```sh
ls -l /data/dirac_aplay.sh /data/native_first_dirac.so
tail -n 40 /tmp/native_first_dirac.log
```

- 有 `[DIRAC] initialize rc=0` 时，再查是否有 `Dirac_create`、`Dirac_prepareToPlay` 或 `Dirac_processBlock` 错误。
- 组件缺失、显示 `bypass` 或初始化失败时，核对固件和[播放适配的构建与接入](../../device/dirac/README.md#构建和接入)。日志缺失本身不足以定位故障。
- [boot0 无声案例](../dev/2026-10-31-boot0-tts-playback.md)中，模型已回答，TTS 也生成了音频。修复播放初始化后才恢复出声。案例中的备份和摘要仅适用于当时的设备。

## 反馈问题

先查[已有 Issue](https://github.com/open-speaker-llm/xiaomi_ai_llm/issues)。需要反馈时，用下面的格式整理一次可复现的现象。

```text
机型 / ROM / 启动分区 / 板号（LX06）
代码版本或包版本 / 临时或持久部署
最后一次正常的步骤
复现用的非敏感例句
预期结果 / 实际动作、灯效和声音
对应时间 / 脱敏后的状态标记或错误码
停止助手后原厂报时是否正常
```

只摘录必要的状态和错误码。不要粘贴完整日志、私有配置、API 密钥、令牌、设备序列号、家庭信息或原始录音。
