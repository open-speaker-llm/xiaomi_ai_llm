<a id="每轮升级的实际测试说明"></a>

# 测试索引

[文档中心](../README.md) · [当前能力](../status.md) · [自动化测试](../../TESTING.md) · [人工用例](../../tests/manual_native_first_cases.md) · [历史实验](../history/README.md)

**先找自己的机型，再找改动过的环节。** 测试步骤说明如何复现。确认是否真的测过，请看各篇中的版本、设备、结果和未执行项。主机回归、真机回放与真人听感分开记录。

## LX06 快速安装预览

[Xiang 实机验证清单](lx06-quick-validation.md) · [分阶段记录](lx06-quick-progress.md) · [本地构建](../../tools/lx06-quickstart/README.md) · [Release 草稿](lx06-quick-release-draft.md)

## LX06 Muse 语音

[第七版断电恢复、休眠唤醒、插话与长聊](2026-12-28-lx06-muse-v7.md) · [安装和回退](../../device/muse/INSTALL.md) · [历史记录](../../device/muse/HISTORY.md)

## LX06 豆包实时语音

[2026-12-22 · duplex10 播放中插话、口令退出与告别退出](../../device/doubao/VALIDATION.md) · [本地回归](../../device/doubao/BUILD.md#本地回归测试)

## LX06 首次安装

[2026-11-10 · 原厂机首次接入、临时 SSH 与持久 SSH 断电复验](2026-11-10-lx06-ssh.md)

[2026-12-19 · 免编译试用包真机安装、静默问答、语音合成与恢复](2026-12-15-lx06-trial.md)

## 双机回归

[2026-12-13 至 14 · LX06 播报中开灯、点名补问、联网与连续追问](2026-12-13-lx06-parity.md)

[2026-12-11 · LX06 分流与 S12A 兼容性](2026-12-11-lx06-route-regression.md)

| 实测范围 | 读哪一段 |
|---|---|
| LX06 已安装版本，提示音、原厂报时交接、两次上下文追问和重启 | [真机录音回放与计时](2026-12-11-lx06-route-regression.md#lx06-真机) |
| S12A boot1 候选客户端，真人报时、首答、追问和静默退出 | [boot1 回归](2026-12-11-lx06-route-regression.md#s12a-回归) |
| S12A boot0 候选客户端，首次追问播完。第二次追问的完整播报和静默退出仍待确认 | [boot0 补验](2026-12-11-lx06-route-regression.md#boot0-补验) |

## S12A 按环节复测

### 接管、提示音和播报交接

| 日期 | 检查内容 |
|---|---|
| 11-06 | [S28 接管提示音](2026-11-06-s28-route-beep.md) · [S28b 时序和响度](2026-11-06-s28b-route-beep-sync.md) · [S28c 双声提示](2026-11-06-s28c-dongdong.md) |
| 11-06 | [S28c 预热和欠载](2026-11-06-s28c-prewarm.md) · [S29 首次提交与欠载](2026-11-06-s29-playback-observation.md) |
| 11-06 | [S30 原生播报交接](2026-11-06-s30-native-handoff.md) · [搜索垫话交接](2026-11-06-s30-filler-handoff.md) · [点名直达与早切](2026-11-06-s30-direct-split.md) · [追问收尾](2026-11-06-s30-wake-playback.md) |

### 联网搜索与延迟

| 日期 | 检查内容 |
|---|---|
| 11-02 | [搜索、读取网页和来源](2026-11-02-web-search.md)。音箱独立 API 已验证，逐项语音验收待记录 |
| 11-04 | [重试、垫话和未联网回答](2026-11-04-web-search-retry.md) · [M03 分段计时与声学校准](2026-11-04-latency-trace.md) |
| 11-05 | [搜索阶段计时与垫话缓存](2026-11-05-web-search-latency-cache.md) |
| 11-06 | [S24 首段切分](2026-11-06-search-first-split.md) · [S25 并行判断与正文](2026-11-06-web-speculative.md) · [S27 追问与垫话延迟](2026-11-06-latency-followup.md) |

### 语音合成与播放

| 日期 | 检查内容 |
|---|---|
| 10-30 至 10-31 | [EdgeTTS v2 和握手 403](2026-10-30-tts-v2.md) · [boot0 合成成功却无声](2026-10-31-boot0-tts-playback.md) |
| 11-05 | [首段预连接](2026-11-05-tts-prewarm.md) · [会话内复用](2026-11-05-tts-persistent.md)。两项默认关闭，独立验证与真人验收分开记录 |
| 11-06 | [提前准备](2026-11-06-tts-early-start.md) · [S26 首段 PCM 提交](2026-11-06-first-pcm-commit.md) |

### 服务、会话和整机升级

| 日期 | 检查内容 |
|---|---|
| 10-30 | [第一轮 · 可靠性与恢复](2026-10-30-reliability.md) · [第二轮 · 诊断、轻量 TTS 与结束语](2026-10-30-operations-and-conversation.md) · [第三轮 · 换话题、协议和包预检](2026-10-30-session-and-maintenance.md) |
| 10-31 | [boot1 完整升级、备份和回退](2026-10-31-full-device-upgrade.md) |

以上日期均为 2026 年。10 月 30 日三轮、11 月 4 日 M03 和 11 月 5 日垫话缓存的原始记录均未完成真人验收。后续通过的项目按对应版本单独记录。

## 新增记录

每次改动单独写明版本、机型、固件、准备工作、操作、预期、实际结果、失败现象和恢复方法。将链接加到对应主题。测试没有执行时，保留“未执行”。
