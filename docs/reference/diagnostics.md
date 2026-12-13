# 音箱只读诊断

[文档中心](../README.md) · [运行诊断](#在音箱上运行) · [退出码](#读懂结果) · [离线快照](#离线快照) · [分段计时](#m03-分段计时)

`device/speaker_doctor.sh` 把配置、组件、进程、安装包和空间检查集中到一个入口。它不修改配置、不启动或停止服务、不播放声音、不调用云端，也不执行自动修复。

适用主线为 S12A 的 boot0/system0 与 boot1/system1。诊断按 `/data/native_first.env` 中的静态配置区分 `native-device`、`native-server` 和 `server`，不把可选组件缺失统一判成故障。配置正常、文件存在或进程存活，均不代表真实对话已通过验收。

LX06 使用分流包管理器查看包状态，再按日志定位识别、接管、播报和追问。[LX06 日常操作](../runbooks/operations.md#lx06-日常操作)

## 在音箱上运行

开发机进入仓库根目录，使用已经配置好的 `xiaomi` SSH 别名。下面把脚本通过标准输入交给音箱执行，不上传文件：

```sh
ssh xiaomi 'sh -s' < device/speaker_doctor.sh
rc=$?
printf '诊断退出码：%s\n' "$rc"
```

这个命令只诊断，不需要用户说话。没有 SSH 别名时，先按[文档约定](../README.md#文档约定)配置实际设备地址；不要把历史 IP 当作当前地址。SSH 自身返回 `255` 时先排查连接，这不是下面定义的诊断退出码。

希望以后直接在音箱执行，可以单独上传脚本。上传这一步会写入该脚本文件；随后诊断仍然只读，不要求覆盖客户端或其他组件：

```sh
scp -O device/speaker_doctor.sh xiaomi:/data/speaker_doctor.sh
ssh xiaomi 'sh /data/speaker_doctor.sh'
```

脚本使用 POSIX shell 和 BusyBox 常见的 `awk`、`od`、`tr`、`wc`、`grep`、`sha256sum`、`df`，不依赖 Python、jq 或 Mac 服务端。未安装 SHA256 工具时报告未知，不跳过校验后宣称通过。

## 读懂结果

每项以固定标识和中文说明输出，必要时提供下一步。固定标识适合定位同一问题，但不要从中文文案推导设备控制指令。

| 状态 | 含义 |
|---|---|
| `PASS` | 该项可读取的静态证据符合检查条件 |
| `INFO` | 路线、快照迹象或未覆盖边界，不表示产品验收通过 |
| `SKIP` | 当前路线不要求该组件，或开关未启用 |
| `WARN` | 有证据需要复核，例如重复配置、低空间或判停正在排空 |
| `UNKNOWN` | 信息不足、配置无法静态解析、布局未知或离线快照缺失 |
| `FAIL` | 已确认不符合检查条件，例如文件摘要不符或 PID 指向其他进程 |

最后一行为：

```text
DOCTOR_SUMMARY failures=0 uncertainties=0 human_acceptance=not_run
```

| 退出码 | 判断 |
|---|---|
| `0` | 可检查项没有确定缺陷或未知项；真人验收仍未执行 |
| `1` | 至少一项确定缺陷；同时出现未知项时也返回 `1` |
| `2` | 没有确定缺陷，但有未知项或待确认事项 |
| `64` | 命令参数错误 |

例如 `CLIENT_PROCESS` 通过，只表示 PID 文件、进程命令和非僵尸状态相符。`ASR_SNAPSHOT` 与 `ENDPOINT_SNAPSHOT` 最多说明数字状态头、进程和租约的快照迹象相符，不宣称完整的 `healthy` 或 `ENDPOINT_READY`；AEC 硬件状态、原生回调、真实收音和实际出声仍需单独验证。

## 检查范围与下一步

| 检查项 | 读取的证据 | 失败或未知时怎么处理 |
|---|---|---|
| 配置与运行路线 | `/data/native_first.env` 的受支持字面量和客户端默认值 | 按[配置参考](configuration.md)核对最后生效值；不反复覆盖已有私有配置 |
| 型号、ROM、分区 | `/usr/share/mico/version`、`/proc/mounts` | 先核对适配与活动分区；版本识别不替代安装器的 ABI 校验 |
| 客户端、TTS、追问组件 | 所选路线对应的文件、可执行位 | 按对应安装文档补齐；已有判停包使用整包维护路径 |
| 进程 | PID 文件、`/proc/PID/cmdline` 和 `status` | 核对是否缺失、重复或 PID 陈旧，不直接按诊断结果 kill 进程 |
| 原生 ASR 快照 | 状态文件固定数字头、原生 PID、共享库映射 | 核对同版组件和同次启动证据；不输出状态里的对话内容 |
| 判停包与活动文件 | 五项白名单清单、包文件 SHA256、活动客户端和 SO | 恢复完整匹配包，不只替换共享 SO，也不删除目录绕过安装门禁 |
| 判停快照 | 数字状态头、租约、控制器/模型 PID、引用的原生进程 | 新唤醒可能退回原生收音；保留拒绝记录，不清空路由日志 |
| 空间 | 音箱 `df -Pk /data /tmp` | `/data` 少于 1 MiB、`/tmp` 少于 32 MiB 时提示复核；不自动删除文件 |

空间阈值只是排障提示，不是安装容量、模型内存或长期稳定保证。完整回滚后保留的旧包可以继续校验自身清单；判停关闭时，不要求活动客户端必须等于保留包中的版本。

配置只接受独立的 `KEY=字面量`，支持 `export` 前缀、单引号、无展开的双引号以及行尾注释。重复项按最后一条读取并提示清理。变量展开、命令替换、反引号、条件分支、转义或其他复杂 shell 表达式均标未知，绝不 `source` 或 `eval`。脚本不读取进程环境，也不推定自定义启动环境、其他配置路径或未知组件布局的实际值。

密钥只显示已填写、缺失或未知，不验证有效性。URL、认证信息、查询参数和原始日志均不输出。路径中的符号链接不会被跟随；自定义路径无法安全解析时会报告未知或缺陷。清单仅允许 `runtime.tar.gz`、`native_asr.so`、`native_first_client.sh`、`manager.sh`、`lifecycle` 五项；摘要一致只表示内容符合该清单，不证明清单来源可信。

诊断不运行已有 `status/verify` 脚本：客户端入口会先求值私有配置；原生控制器和判停状态读取会使用独占锁。这里只读取文件与数字头，不与实时链路争抢这些锁，也不执行 `ubus`、`amixer`、OTA 或维护拒绝测试。

## 离线快照

```sh
sh device/speaker_doctor.sh --root /绝对路径/音箱快照
```

`--root` 必须是实际快照目录，不能为 `/`。它不会借用当前电脑的进程、分区、uptime 或磁盘空间。缺少对应证据时报告 `UNKNOWN`，不能把未收集的组件判成音箱未安装。

快照使用音箱绝对路径对应的目录结构，主要输入如下：

```text
音箱快照/
  data/native_first.env
  data/native_first_client.sh
  data/ettsc                         # native-device 才需要
  data/native_asr.sh                 # 按所选组件补齐
  data/native_asr_ctl
  data/native_asr.so
  data/native_endpoint/...           # 已安装的五项文件与 package.sha256
  usr/share/mico/version
  proc/mounts
  proc/uptime
  proc/<PID>/cmdline
  proc/<PID>/status
  proc/<模型PID>/cwd.txt              # 相对 loader 路径需要工作目录证据
  proc/<原生PID>/maps
  tmp/native_first_client.pid
  tmp/native_followup/state
  tmp/xiaomi_native_wake_probe/native-pool.state
  doctor/df-k.txt
```

`doctor/df-k.txt` 保存音箱 `df -Pk /data /tmp` 的输出，保留 `/data` 和 `/tmp` 挂载点两行。该文件缺失时不会对快照所在的 Mac 磁盘执行 `df`。模型按当前运行脚本使用相对路径时，`proc/<模型PID>/cwd.txt` 保存音箱 `readlink /proc/<模型PID>/cwd` 的输出；缺少时标未知，工作目录不符时拒绝认作模型。诊断不会跟随该目录读取外部文件。组件文件需保留可执行位，状态、uptime 与进程快照应来自同一次启动和相近时刻。脚本不把离线结果描述为设备此刻状态。

快照是私有排障资料：配置副本应把已填写的密钥替换为非空占位值，原本为空的保持为空；状态文件可能含对话内容，进程参数也可能含敏感信息。不要公开快照、原始日志、模型或原厂组件。诊断报告本身不输出这些值，但脱敏报告不能让原始快照变成可公开资料。

## 可实际执行的验收步骤

以下说明如何验证诊断工具，不表示已经在音箱执行。仅运行诊断不需要说话；只读诊断与真人语音验收分别记录结果。

1. 在开发机运行隔离回归：

   ```sh
   .venv/bin/python -m unittest discover -s tests -p 'test_speaker_doctor.py' -v
   sh -n device/speaker_doctor.sh
   ```

   预期覆盖三种调用路线、危险配置不执行、敏感信息不输出、陈旧 PID、缺失快照、包摘要和越界清单。测试使用临时目录，不连接音箱或云服务；环境没有 BusyBox 时相应测试单列跳过。

2. 需要设备诊断时，执行本页第一条 SSH 命令并记录退出码。预期没有声音、灯效或服务重启；每项结果带固定标识，最后有 `human_acceptance=not_run`。报告 `UNKNOWN` 时先补齐证据，不能把它改写为通过。

3. 对照实际配置确认路线：独立运行应显示 `native-device`；使用自建 TTS 时显示 `native-server`；自建服务调用模型时显示 `server`。服务地址与任何密钥不应出现在输出。路线不符时核对配置，而不是立即重装。

4. 若启用了 boot1 追问或判停，分别检查组件文件、包摘要与快照项。出现 `FAIL` 时按对应“下一步”排查；仅有进程或快照迹象时仍不能记作真实语音验收通过。

5. 后续另行安排真人用例时，按[人工验收](../../tests/manual_native_first_cases.md)检查原生报时、LLM 完整播放、上下文追问、静默退出与首轮停顿续说。诊断不代替听觉、家居动作、重启、断电或全天稳定性测试。


## M03 分段计时

native + 端侧流式在轮末输出一行 `[LATENCY]`，同步追加到 `/tmp/native_first_latency.log`，默认只保留最近 200 行。关闭 `LATENCY_TRACE_ENABLED` 后不生成新计时数据；已存在的日志不会被清空。原有客户端日志仍可能含对话原文，应留在私有环境。

所有时间字段单位为秒，保留三位小数；`-` 表示缺失或时序倒置，不算作零。示例：

```text
[LATENCY] start=wake wake→route=0.600 route→req=0.100 ttft=1.100 split1=0.350 tts1=0.700 commit1=0.050 wake→commit1=2.900 pcm1=1.800 segs=2 retries=0 web=off plan=- search=- filler=- llm=1.700 play=5.000 wake→filler_commit=- wake→answer_commit=2.900 filler→answer_gap=- filler→answer_gap_kind=-
```

| 字段 | 口径 |
|---|---|
| `start` | `wake` 为 `handle_wakeup` 入口，`followup` 为确认本次追问转 LLM 的时刻，`-` 为起点缺失。所有 `wake→*` 字段均从本轮起点计算 |
| `wake→route` | 本轮起点至决定转 LLM。追问在同一时刻确认起点和路由，值为 `0.000` |
| `route→req` | 路由决定至首次启动聊天请求的 curl，取联网规划、投机和正文请求中最早的打点，不含搜索工具请求 |
| `freeze→llm_entry` / `llm_entry→prepare` / `llm_prepare→req` | 首次成功冻结到进入 LLM、从进入到请求准备、从准备到实际启动 curl 的单调时钟时差 |
| `ttft` | 请求开始至首个非垫话回答片段；包含联网规划和工具耗时 |
| `split1` | 首个非垫话片段至消费正文首段；沿用串行消费位置，可能包含管道缓冲等待 |
| `tts1` | 正文首段的整次合成调用，包含既有重试和 PCM 解码 |
| `commit1` | 首个 PCM 段（垫话或正文）从合成结束到写入 FIFO 前的秒数。增量提交从首批解码 PCM 发布算起，缓存垫话从触发发布算起。缺少对应打点时为 `-` |
| `tts1_first` / `tts1_to_commit` | 正文首段开始合成至首批解码 PCM 发布、至首次写入 FIFO 前。完整合成时间仍看 `tts1` |
| `player_prestart_wait` | 首次打开播放 FIFO 到首次提交 PCM 前的等待秒数。缺少任一打点时为 `-` |
| `player_underrun` / `player_underrun_ms` / `player_prestart_underrun_ms` / `player_gap_underrun_ms` | 播放阶段欠载次数和毫秒总长。开播前和紧邻垫话接正文的欠载分别单列。缺失单次时长时，对应总长为 `-`。原始播放日志默认位于 `/tmp/native_first_dirac.log`，只保留最近一次播放 |
| `wake→beep` / `wake→led_green` / `beep` | 从本轮起点至提示音 PCM 提交、触发绿灯的秒数。开始向播放器写入提示音时标为 `played`，策略关闭或当前轮不适用为 `off`，播放未成功时为 `skipped`。两个时间点都是软件打点 |
| `player_open` / `player_ready` | 主播放器启动至 FIFO 打开，以及准备开始至 FIFO 打开，单位为秒。启用预热提示音时，`player_spawn` 指首批提示音写入后启动语音消费者，`player_fifo_open` 指语音消费者接入已预热的 FIFO |
| `beep_start→commit` / `beep_commit→player_spawn` | 触发到首批提示音写入，以及首批提示音写入到语音消费者启动的秒数。`wake→beep_device_spawn` 单列预热 aplay 的启动，`wake→beep_device_ready` 来自 aplay 的 raw stdin 播放提示 |
| `wake→beep_drain` / `wake→beep_end` / `beep_overlap` | 提示音 PCM 最后一次提交或停止写入的时刻、按提交的 PCM 帧估算的提示音结束时刻，以及首段语音是否混入提示音（`0` 或 `1`）。`beep_end` 不含设备缓冲延迟 |
| `player_underrun_at` / `player_underrun_first_at` / `player_underrun_phase` | 全部欠载报告的相对时间、首次报告及其阶段。垫话或无垫话的正文首段提交时刻前后 100 ms 内归 `prestart`，垫话后的正文提交前后 100 ms 内归 `gap`，均从卡顿统计中剔除。窗口外保留原阶段判定 |
| `wake→commit1` | 本轮起点至垫话或正文的第一次 PCM FIFO 提交，路由提示音单列 |
| `pcm1` | 正文首段 PCM 字节数 ÷（采样率 × 2），为单声道 S16LE 音频秒数 |
| `segs` / `retries` | 已结束合成调用的播放段数（含垫话/兜底）；所有句子的额外尝试总次数 |
| `web` | 只读本轮已有 action：`off/answer/search/fetch`；状态不足为 `unknown`，不证明搜索成功 |
| `plan` / `search` / `filler` | 若 marks 中有 `web_plan_start/end`、`web_tool_start/end`、`web_filler`，分别输出规划、工具耗时和请求至垫话的时间 |
| `wake→filler_commit` / `wake→answer_commit` | 本轮起点至垫话或正文首段 PCM 写入 FIFO 前 |
| `filler→answer_gap` / `filler→answer_gap_kind` | 有垫话和正文首段 PCM 提交时，计算两次提交的间隔减去垫话 PCM 时长，最小为零，并标记 `est`。估算不含播放器缓冲及设备输出偏移；缺少任一提交或垫话 PCM 时长时均为 `-` |
| `llm` / `play` | 请求开始至流结束、消费者结束（含失败退出） |

对已下发的原生播报，`[HANDOFF] forced reason=direct` 表示明确调用 DeepSeek 的轮次直接走冻结接管。`[HANDOFF] cancelled reason=new_wake` 表示等待中的旧交接被新的物理唤醒取消。

每轮 marks 为 `name ms`，位于 `/tmp/native_first_stream/marks`（另有段号、字节数、次数及欠载微秒等数值），下一流式轮覆盖。唤醒阶段先用私有 `/tmp/native_first_marks.XXXXXX`，进入流式后合并并删除临时目录；未转 LLM 和客户端清理时也删除待合并目录。追问用新目录记录 `followup_start`，不继承上轮数据。计时写入失败不会改变回答的成功/失败判断。

在开发机仓库根目录手动上传离线汇总脚本：

```sh
scp -O device/latency_summary.sh xiaomi:/data/latency_summary.sh
ssh xiaomi 'sh /data/latency_summary.sh'
```

脚本默认读取 `/tmp/native_first_latency.log`，也可传入一个日志文件路径；只输出固定时间字段的样本数、P50/P90/max，缺失样本不计入。百分位按最近秩第 `ceil(p*n)` 个数取值，不需要 Python 或新工具。脚本不安装或重启任何组件。

`ETTSC_TIMING=1` 时，端侧流式每次尝试日志 `/tmp/native_first_stream/NNNN.attempt-N.log` 中出现 `[T] tcp_ms=… tls_ws_ms=… first_audio_ms=… turn_end_ms=…`。TCP 含 DNS，`tls_ws_ms` 含请求构建和 TLS/WebSocket 握手；后两项从 config/SSML 发送完成起算，分别至首个非空音频负载和真实 `turn.end`。未达到的阶段为 `-`。该行使用 `[T]`，不会触发已有 `[!]` 失败判定；握手失败沿用原有退出路径，可能没有完整计时行。

声学校准仍需真机录音：固定手机位置，保留唤醒词和首段语音，测唤醒词末尾到首个语音波形；同时对齐 `handle_wakeup` 入口和唤醒词末尾的偏移，再与 `wake→commit1` 相减，得到 FIFO 提交至实际出声的偏移。至少记录 5 轮、设备分区/音量和测量误差；存在垫话时单列测量，不能把垫话首声当答案首声。结果未测前不使用固定补偿值。人工验收见[M03 实际测试](../testing/2026-11-04-latency-trace.md)。
