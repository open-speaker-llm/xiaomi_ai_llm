# 逐步完善对话

[文档中心](../README.md) › [准备](../devices/README.md) → [首次问答](../getting-started/quickstart.md) → **追问** → [自启动](autostart.md)

“那什么时候去？”是回答后的**追问**。“我想去……杭州西湖”是首轮说到一半的**停顿**。先确认首轮能完整播出，再按固件选择功能。

| 机型与固件 | 回答后免唤醒追问 | 首轮判停 |
|---|---|---|
| LX06 `boot0` · `1.94.14` | [试用包](../getting-started/quickstart.md#lx06-部署)已开启原厂实时收音和识别。自行构建时启用 `--native-followup` | 原厂 |
| S12A `boot0` · `1.54.8` | 本机录音和小米文件识别 | 原厂 |
| S12A `boot1` · `1.76.54` | 安装并启用原生实时追问 | 原厂，可选首轮本地 VAD 容纳停顿 |

以下步骤适用于 `duplex10` 的 DeepSeek 分流和新版自建包。使用旧版免编译包时，请按[试用包验收](../getting-started/quickstart.md#lx06-验收)操作。

LX06 的实测包同时启用了 `--voice-cues`。等收尾单声播完、绿灯常亮，直接接着问。保持安静，超时后绿灯熄灭。想回到小爱时，再喊“小爱同学”并说出指令，此时会看到原厂蓝灯。验证步骤见[LX06 首轮问答](../getting-started/quickstart.md#lx06-验收)。

### LX06 上分两句问 DeepSeek

1. 说“小爱同学，呼叫 DeepSeek”。
2. 听到单声、看到绿灯常亮后，说“一句话介绍一下杭州西湖”。不用再喊“小爱同学”。
3. 等回答结束，再次看到绿灯时问“几月份去合适”。

如果第一句已经包含完整问题，模型会直接回答。如果小爱只识别到“呼叫 DeepSeek”或“呼叫 DeepSeek，让他”，音箱会等你补问一次，最长约 8 秒。原厂停止收音到绿灯亮起之间说的话可能没有录到。请在绿灯亮起后重说问题。保持安静、再次只点名或说“结束对话”，都会结束本次等待。

S12A `boot0` 先核对 `FOLLOWUP_ENABLED=1`、`FOLLOWUP_MODE=local_record` 和 `FOLLOWUP_ASR_ENGINE=native`。首答播完后直接问“那什么时候去呢？”，确认回答仍在说西湖。实测配置的录音窗口为 8 秒，录完才识别。异常时查[追问排障](troubleshooting.md#8-追问失败或续听时响起欸)。

**下面的组件安装和判停步骤仅适用于 S12A `boot1`。**三种路径的验证范围见[当前状态](../status.md)。

## 1. 先让回答后的追问接起来

在还没有安装本地判停包的设备上，按 [native_asr 组件说明](../../device/native_asr/README.md)准备 Zig 和匹配固件。在开发机仓库根目录构建并安装：

```sh
sh device/native_asr/build.sh /tmp/native-asr-build
python3 tools/speaker-maintenance/install_boot1_native_followup.py \
  --host 192.168.8.152 --build-dir /tmp/native-asr-build
```

安装器校验固件、备份客户端和私有配置，并重启相关服务。记录实际输出的备份路径；安装后无需再手动启动第二个客户端。已有判停包时，`native_asr.so` 是组合库，基础安装器会在上传前拒绝覆盖。完整回滚后保留的包目录也受此保护；应按[整包维护说明](../../device/native_endpoint/README.md)安排版本适配与恢复，不能删除目录绕过检查。

在音箱上检查：

```sh
sh /data/native_asr.sh status
/data/native_asr_ctl status
```

管理器应为 `healthy`。随后做一次真实对话：先问“介绍一下西湖”，等回答结束、绿灯续听时直接问“那什么时候去呢？”。确认第二句沿用上下文，再保持安静，确认退出并能重新唤醒小爱。

这里的收听由原生 VAD 判停。结束音后的实时追问使用 `FOLLOWUP_TIMEOUT`（默认 8 秒）作为本轮收音超时上限；原生 VAD 或会话结束事件可以提前结束收听，并非保证等满 8 秒。未走结束音路径时使用 `NATIVE_ASR_LISTEN_TIMEOUT`（默认 20 秒）作为整轮保护超时。它不调用 Mac 识别程序，仍使用小米云。完整验收包括提示音、再次唤醒交接和重启，见[人工用例](../../tests/manual_native_first_cases.md)。

## 2. 再处理首轮停顿续说

原生追问正常后，如果首轮句中停顿容易丢失后半句，再考虑本地判停。它通过音箱内常驻的 Silero VAD 观察原生 PCM；文字仍由小米云识别，追问也仍使用原生 VAD。

这一步不是只打开一个开关。按 [native_endpoint 构建与安装说明](../../device/native_endpoint/README.md)准备固定依赖、构建安装包，并先暂存校验、再在维护窗口激活。

**当前安装器是基线受限的首次安装工具。** 它核对客户端、共享 SO、管理器及固件摘要；新设备即使完成前一步，也不保证与允许的基线一致。不匹配时先完成适配和回滚验证，不能删目录或跳过校验来强行安装。

安装成功后在音箱执行：

```sh
sh /data/native_endpoint/manager.sh verify
sh /data/native_endpoint/manager.sh status
sh /data/native_asr.sh status
```

需要同时看到 `ENDPOINT_READY` 与 native_asr `healthy`。按 [EP 系列用例](../../tests/manual_native_first_cases.md#ep-首轮本地判停)验证：只唤醒保持安静、停顿后轻声补充、超长输入、再次唤醒、连续轮和恢复。

当前策略是首帧起约 6 秒未开口退出、说话后约 2 秒静音结束、唤醒后整轮最多 20 秒。达到上限、取消或故障的残句不会进入 LLM 和历史。它不保证任意长停顿都被保留，阈值也不是全部能通过 env 调节的参数。

## 3. 把日常体验验收完整

使用 `LLM_PIPELINE=native`、`TTS_ENGINE=device` 并安装对应组件后，模型调用、语音播放和追问可不依赖常驻 Mac。仍需分别核对真实说话、出声和家居动作，进程存活不能替代听觉与动作验收。

蓝灯通常表示原生处理，绿灯表示 LLM 链路。设备端流式 LLM 接管时有“咚咚”提示音并亮接管绿灯，首段垫话或正文播放时绿灯转圈；完整回答播完“咚”一声后，再进入绿灯常亮的实时追问窗口，可以不用唤醒词继续说。绿灯原本已有，声音反馈来自 2026-11-06 合并的 [PR #17](https://github.com/open-speaker-llm/xiaomi_ai_llm/pull/17)；开关见[配置参考](../reference/configuration.md)中的 `LLM_ROUTE_BEEP`、`LLM_END_BEEP`、`LLM_WEB_FILLER`。固件自行收音的 `native_multirounds` 模式跳过结束音。灯效细节见[对话状态反馈](../concepts/native-first.md#状态反馈)。再次唤醒小爱可以交还原生会话，但尚未实现用语音停止正在播报的 LLM。

最后配置[自启动](autostart.md)，把整机重启和断电恢复单独验收。以后调整、停用或回滚从[日常操作](operations.md)进入；现有实机证据集中在[状态页](../status.md)，不代表新设备自动通过。
