# 小米 AI 音箱 LLM 助手

[![GitHub stars](https://img.shields.io/github/stars/open-speaker-llm/xiaomi_ai_llm?style=flat&logo=github)](https://github.com/open-speaker-llm/xiaomi_ai_llm/stargazers)
[![License: MIT](https://img.shields.io/github/license/open-speaker-llm/xiaomi_ai_llm)](LICENSE)
[![Last commit](https://img.shields.io/github/last-commit/open-speaker-llm/xiaomi_ai_llm)](https://github.com/open-speaker-llm/xiaomi_ai_llm/commits)
[![实测机型](https://img.shields.io/badge/实测机型-S12A%20%2F%20LX06-orange)](docs/reference/hardware.md)
[![Bilibili](https://img.shields.io/badge/Bilibili-视频系列-00A1D6?logo=bilibili&logoColor=white)](#视频系列)
[![YouTube](https://img.shields.io/badge/YouTube-Demo-FF0000?logo=youtube&logoColor=white)](https://www.youtube.com/watch?v=1R8bhbN42KE)

[English](README_en.md) | 简体中文

> **继初代小米 AI 音箱（S12A）之后，小爱音箱 Pro（LX06）也能直连 DeepSeek 了。**

还是喊“小爱同学”。问时间、开灯，小爱照常处理。说“用一句话介绍杭州西湖”，DeepSeek 自动接话，播完还能接着问。两款音箱遇到符合分流规则的开放问题，都不用额外喊“呼叫 DeepSeek”。

本期实测的 LX06 为 `1.94.14 / boot0`，板号 `3`。部署前需有 SSH 和恢复入口，并自备 DeepSeek API 密钥。

[第 5 期 · 看小爱音箱 Pro 实拍](https://www.bilibili.com/video/BV12eCfzKECQ/) · [核对型号和固件](docs/reference/hardware.md) · [LX06 上手](docs/getting-started/quickstart.md#lx06-部署) · [S12A 上手](docs/getting-started/quickstart.md#s12a-部署)

[![第 5 期 · 从初代小米 AI 音箱到小爱音箱 Pro，又一款接上 DeepSeek 了！](docs/assets/bilibili-lx06.jpg)](https://www.bilibili.com/video/BV12eCfzKECQ/)

| 项 | 事实 |
|---|---|
| 实测型号 | [S12A（MDZ-25-DA）](docs/getting-started/quickstart.md#s12a-部署) 和 [小爱音箱 Pro（LX06）](docs/getting-started/quickstart.md#lx06-部署)。固件范围见[设备与准备](docs/reference/hardware.md) |
| 是否离线 | 否。识别、大模型和 EdgeTTS 都在云端；音箱上是客户端 |
| 是否要电脑常驻 | LX06 验证包由音箱直连模型和 TTS。S12A 选用设备端 TTS 时也可直连，保留示例的服务端 TTS 时需对应服务在线 |
| 模型 | LX06 验证包使用 DeepSeek。S12A 可配置 DeepSeek、GLM、Kimi、MiniMax 或其他 OpenAI 兼容接口 |
| 许可证 | 本仓库自有代码 [MIT](LICENSE)。不是小米官方产品 |

常见问题：[docs/faq.md](docs/faq.md)（[English](docs/faq_en.md)）。

## 实机展示

| 初代小米 AI 音箱（S12A） | 小爱音箱 Pro（LX06） |
|:---:|:---:|
| <img src="docs/assets/demo-native-vs-llm.gif" alt="S12A 开灯、问 DeepSeek 并免唤醒追问" width="162"> | [<img src="docs/assets/lx06-deepseek-green.jpg" alt="小爱音箱 Pro（LX06）切到 DeepSeek 时亮绿灯" width="418">](https://www.bilibili.com/video/BV12eCfzKECQ/) |
| [S12A 上手](docs/getting-started/quickstart.md#s12a-部署) | [LX06 上手](docs/getting-started/quickstart.md#lx06-部署) |

## 视频系列

| 期数 | 标题 | 讲什么 | 链接 |
|---|---|---|---|
| 1 | 小爱答不上来的问题，自动转给 DeepSeek：老音箱直连大模型，家电照常控制 | 直连大模型、原生优先 | [Bilibili](https://www.bilibili.com/video/BV1ShjG6tEVz/) |
| 2 | 「小爱同学，呼叫 DeepSeek！」老款小爱直连大模型，原理一次讲清 | 原理 | [Bilibili](https://www.bilibili.com/video/BV1Vzja69ELB/) |
| 3 | 让小爱联网搜最新新闻，播到一半喊"开灯"，灯亮了、新闻没停 | 联网搜新闻、播报中开灯（回声消除） | [Bilibili](https://www.bilibili.com/video/BV1bu4u6GEEL/)（1:40） |
| 4 | 小爱现在是不是大模型在回答？这次听声音就知道 | 声音提示 | [Bilibili](https://www.bilibili.com/video/BV16W4E6XEtv/)（3:57，已发布 2026-11-07） |
| 5 | 从初代小米 AI 音箱到小爱音箱 Pro，又一款接上 DeepSeek 了！ | 小爱音箱 Pro（LX06）实拍，原厂报时、开灯和 DeepSeek 问答 | [Bilibili](https://www.bilibili.com/video/BV12eCfzKECQ/)（1:55，已发布 2026-12-12） |

[YouTube · Demo](https://www.youtube.com/watch?v=1R8bhbN42KE) — 面向海外观众

> **S12A 联网搜索**。音箱直连 DeepSeek（`LLM_PIPELINE=native`、`BACKEND=deepseek`）时默认 `LLM_WEB_SEARCH=auto`：先判断问题是否需要实时信息（新闻、价格、营业状态、指定网页等）；需要时调用 DeepSeek 官方 Search/Fetch 接口，回答时说明来源。每轮会多一次判断请求，首声可能略慢；可设 `LLM_WEB_SEARCH=off` 关闭。LX06 验证包默认关闭自动联网搜索。见[联网搜索参考](docs/reference/native-web-search.md)。

### 哪些在音箱上，哪些在云端

| 环节 | 在哪里运行 |
|---|---|
| 唤醒、收音、路由客户端、音频播放 | **音箱本机** |
| 语音识别、家电控制、小爱原生回答 | 小米云（和原来一样） |
| 大模型（DeepSeek / GLM / Kimi / MiniMax / 任意 OpenAI 兼容接口） | **你配置的云 API**，由音箱直接调用 |
| 语音合成 EdgeTTS | 微软 Edge 在线 TTS 服务，由音箱直接调用；失败时退回小爱原生 TTS |

选择音箱直连模型和设备端 TTS 时，电脑只用于部署和维护。日常语音仍依赖小米云、所选模型和在线 TTS。

### 实测范围与接入条件

| 项 | 说明 |
|---|---|
| 实测固件 | S12A 的 `1.54.8 / boot0`、`1.76.54 / boot1`。LX06 的 `1.94.14 / boot0`，板号 `3` |
| 其他型号 | 未测试。外观相似不代表固件和接口相同，命令不能照搬 |
| 维护入口 | S12A 有从串口建立 SSH 的步骤。LX06 分流包从已具备 SSH 和恢复入口的设备开始 |
| 串口和工具 | 按[设备与准备](docs/reference/hardware.md)确认。S12A 实测使用现成串口插座和 USB-TTL，无需焊接 |
| 软件 | 开发电脑和 SSH 客户端；所选大模型的 API Key；端侧 TTS 要从源码构建的话，还需要 Rust、Zig、cargo-zigbuild |
| 费用 | 大模型 API 按各平台计费；EdgeTTS 免费 |
| 当前边界 | 还不能在 LLM 播报中途用语音打断；全天稳定性仍在验证。详见[当前状态](docs/status.md) |

第一次接入先选机型和固件，再沿对应步骤部署。[上手路线](docs/getting-started/bringup.md)

### 从 mi-gpt / open-xiaoai 迁移过来？

[mi-gpt](https://github.com/idootop/mi-gpt) 和 [open-xiaoai](https://github.com/idootop/open-xiaoai) 都是本项目参考和致谢的先行项目，两者的仓库目前都已归档、停止维护。迁移前请先确认三点：

| 你原来用的是 | 和本项目的主要区别 | 迁移建议 |
|---|---|---|
| **mi-gpt**（通过小米账号接口，由电脑或 NAS 运行程序） | 本项目的客户端在音箱上运行，复用它的原生语音服务 | 先核对[实测机型与部署前提](docs/reference/hardware.md) |
| **open-xiaoai**（刷机接管音频，支持 LX06 / OH2P） | 本项目使用原厂收音、识别和家电控制，按规则接入 LLM | LX06 按本项目的[固件检查和分流包步骤](docs/getting-started/quickstart.md#lx06-部署)接入 |
| 两者共同点 | 本项目同样支持 OpenAI 兼容接口，按机型配置 API 密钥 | 配置项对照见[配置参考](docs/reference/configuration.md) |

想了解三种接入路线的取舍，见[本项目的取舍](docs/concepts/comparison.md)。

## 用起来是什么样

S12A 和 LX06 都可以在符合路由条件时自动转入 DeepSeek，无需额外口令。S12A 上也可以点名 DeepSeek 直接转入。以下是 S12A 的使用例子。

```text
小爱同学，开灯                         → 小米原生执行
小爱同学，今天天气怎么样               → 小米原生回答
小爱同学，让 DeepSeek 搜一下最新新闻    → 先播“搜索中，请稍等。”，再播回答
小爱同学，问问 DeepSeek，介绍一下西湖   → “咚咚” + 绿灯，大模型回答并播报
回答播完“咚”一声、绿灯续听时：那什么时候去呢？ → 不用唤醒词，沿用同一上下文继续聊
保持安静                               → 结束追问，回到待机
```

LX06 可以说“小爱同学，用一句话介绍杭州西湖”。接管时响两声并亮绿灯，播报时是绿色跑马灯。等回答和收尾单声播完后，直接问“那什么时候去最合适”。[LX06 语音验收](docs/getting-started/quickstart.md#lx06-部署)

连续追问需要启用对应组件。S12A `boot1` 还可以增加首轮停顿续说：说话中间停顿、卡壳，再轻声补充，音箱会继续收听（停顿保护有时限，见[逐步完善对话](docs/getting-started/conversation.md)）；它按语音活动判停，不判断句意是否完整。

绿灯状态反馈原本就有；“咚咚”接管提示音、搜索垫话和结束“咚”声来自 2026-11-06 合并的 [PR #17](https://github.com/open-speaker-llm/xiaomi_ai_llm/pull/17)。接管提示音用于设备端流式 LLM 链路；启用 boot1 实时追问后，结束音播完再进入绿灯常亮的收听窗口，不用唤醒词即可追问。固件自行收音的 `native_multirounds` 模式跳过结束音。开关见[配置参考](docs/reference/configuration.md)：`LLM_ROUTE_BEEP`、`LLM_END_BEEP`、`LLM_WEB_FILLER`（空值关闭垫话）。

S12A 客户端还提供可选的[追问结束语](docs/reference/configuration.md#用结束语退出追问)：显式启用后，在续听窗口说“结束对话”即可退出。默认关闭；这项源码增强的实机验收仍待执行，具体步骤见[逐轮测试说明](docs/testing/README.md)。

## 工作原理

项目采用 **native-first（原生优先）**：复用小米的唤醒、识别和设备控制，音箱上的客户端按规则选择原生处理或转入 LLM。LLM 回答通过语音合成播放，播放完成后再进入追问窗口。

```mermaid
flowchart LR
    A["🗣️ 小爱同学，……"] --> B{"音箱上的客户端<br/>判断谁来回答"}
    B -->|开灯、天气、音量等| C["小爱原生执行<br/>和原来一样"]
    B -->|答不上来 / 点名问 DeepSeek| R["咚咚<br/>接管绿灯亮起"]
    R --> D["音箱直连大模型<br/>需要搜索时先播：搜索中，请稍等。"]
    D --> E["EdgeTTS 逐句播报"]
    E --> F["回答播完：咚<br/>绿灯常亮，进入续听<br/>不用唤醒词直接追问"]
    F -->|接着问| R
    F -->|喊小爱同学| B
    F -->|不说话| G["结束，等下次唤醒"]
```

图示对应 S12A `boot1` 的设备端流式链路。两款机型的接管与追问差异见[一次对话的完整过程](docs/concepts/native-first.md)。

运行位置和网络依赖见上方「哪些在音箱上，哪些在云端」；可选服务端用于 TTS、联调或回退。

想继续了解分支如何判断、首轮和追问有什么区别，读[一次对话的完整过程](docs/concepts/native-first.md)。更细的技术流程（boot1 本地 VAD 等）也在这篇里。

<a id="硬件与风险声明"></a>
<a id="首轮停顿续说"></a>
<a id="当前边界"></a>

## 开始之前，先确认适用范围

先确认型号、ROM、当前启动分区和恢复条件。S12A 可从串口与 SSH 步骤开始。LX06 适配限定为 `1.94.14 / boot0`、板号 `3`，部署需要已有 SSH 与已验证的构建输入。[设备与准备](docs/reference/hardware.md)

LX06 已实测原厂报时、DeepSeek 提示音和灯效、连续两次免唤醒追问及重启恢复。S12A 两个已适配固件也验证了原厂报时、DeepSeek 和追问。各项实测范围与计时见[当前状态](docs/status.md)。

## 从哪里开始读

| 你现在的位置 | 下一步 |
|---|---|
| 先确认型号、离线、费用、怎么结束追问 | [常见问题](docs/faq.md)（[English](docs/faq_en.md)） |
| 想先理解整个项目 | [文档导读](docs/README.md)：按问题逐层展开 |
| 手里有音箱，准备确认能否接入 | [从零接入](docs/getting-started/bringup.md) |
| SSH 已可用，准备第一次部署 | [S12A](docs/getting-started/quickstart.md#s12a-部署) · [LX06](docs/getting-started/quickstart.md#lx06-部署) |
| 首轮已可用，想增加追问与停顿续说 | [逐步完善对话](docs/getting-started/conversation.md) |
| 已部署，想维护或排障 | [日常操作](docs/runbooks/operations.md) / [排障](docs/runbooks/troubleshooting.md) |
| 想先做一次不会重启服务的检查 | [S12A 只读诊断](docs/reference/diagnostics.md) · [LX06 包状态与日志](docs/runbooks/operations.md#lx06-日常操作) |
| 只需要电脑提供语音合成 | [TTS 专用服务](docs/reference/server.md)：轻量安装，不加载 Whisper 或 LLM SDK |
| 更新源码后，想知道具体怎么测 | [逐轮实际测试说明](docs/testing/README.md) |
| 想了解探索过程 | [从串口到原生优先的故事](docs/history/journey.md) |

<a id="快速启动已完成部署时"></a>
<a id="服务端能力"></a>
<a id="与同类项目对比"></a>
<a id="测试"></a>

## 仓库结构

| 目录或文件 | 负责什么 |
|---|---|
| `device/` | 音箱主客户端、原生 ASR、判停、TTS 和播放适配 |
| `server/` | 可选 FastAPI 服务，入口和接口见[服务端参考](docs/reference/server.md) |
| `tools/speaker-maintenance/`、`tools/lx06-route/` | S12A 组件维护与 LX06 分流包构建 |
| `docs/` | 阅读路径、原理、操作、参考与历史证据 |
| `tests/`、`TESTING.md` | 自动化回归与[实机验收方法](TESTING.md) |
| `device/native_first.env.example`、`config.yaml` | 设备和服务端的[配置入口](docs/reference/configuration.md) |

选择接入路线时，可继续阅读[本项目的取舍](docs/concepts/comparison.md)。

## 开源与法律免责声明

本项目是个人自有设备的本地研究和学习项目，**不隶属于、关联于或代表小米/小爱官方**。仓库中的“小米”“小爱同学”等名称仅用于说明兼容设备和技术背景。

请在使用或二次分发前理解以下边界：

- 仅在你拥有或已获授权的设备上使用本项目。不要用于未经授权的设备访问、批量控制、绕过他人设备安全限制或任何商业化远程控制服务。
- 本仓库不应包含、分发或托管任何小米固件镜像、系统分区 dump、私有二进制、模型文件、证书、密钥、账号 token、设备序列号或其他非公开资产。
- 本项目可能改变设备启动流程、启用 SSH、修改系统分区或调用本地原生服务；这些操作可能导致设备不可用、数据丢失、保修失效或违反相关服务条款，风险由使用者自行承担。
- 语音、文本、设备控制请求可能被发送到你自行配置的第三方 LLM/TTS/ASR 服务。请在使用前理解对应服务的数据处理和隐私政策，避免上传敏感语音、家庭信息、儿童信息或他人个人信息。
- 请勿将本项目用于攻击、扫描、入侵、破坏、干扰他人设备或服务；如发现安全问题，建议遵循负责任披露原则。

如果你计划公开分发修改版，请只发布自己编写的代码、配置模板和研究说明；不要把从设备中提取的小米原厂文件或个人隐私数据一并发布。

## 许可证

本仓库**自有代码**以 [MIT 许可证](LICENSE) 开源——可自由使用、修改、商用、再分发，只需保留版权与许可声明。

边界说明：MIT 仅覆盖本仓库自己编写的代码；引用的第三方项目、Rust/Python 依赖各自适用其原有许可证；上文免责声明中关于「不分发小米原厂文件/隐私数据、不用于未授权设备」的约定仍然有效。

## 相关项目

本项目在探索过程中参考了这些开源工作，特此致谢：

- [open-xiaoai](https://github.com/idootop/open-xiaoai) —— 小爱音箱接入大模型的先行项目，自启动 `/data/init.sh` 方案来源
- [duhow/xiaoai-patch](https://github.com/duhow/xiaoai-patch) —— squashfs 解包/注入/写回路线参考
- [open-lx01](https://github.com/jialeicui/open-lx01) —— rootfs 只读、`/data` 可写的结论印证
- [xiaoai-crack](https://github.com/birdsofsummer/xiaoai-crack) —— ubus 接口调用参考
