<a id="与同类开源项目对比"></a>
<a id="定位与取舍"></a>

# 接入路线与本项目的取舍

[项目首页](../../README.md) · [机型和固件](../reference/hardware.md) · [安装前检查](../getting-started/bringup.md) · [实测范围](../status.md)

**先想一个日常问题。电脑关机后，音箱还需要接着回答吗？** 如果家里已经有常开的电脑或 NAS，可以让它运行对话程序。如果家里没有常开的主机，可以选本项目的直连方案。音箱自己判断问题交给谁，直接向云端发出请求。前提是有匹配的固件和可用的网络。

<a id="一张表看清差异"></a>

## 四个项目怎么选

| 项目 | 接入与日常运行 | 适合的需求 |
|---|---|---|
| **[本项目](../faq.md#always-on)** | 通过 SSH 安装与固件匹配的客户端。直连时音箱向模型和语音服务发送请求 | 想沿用原厂家控和唤醒习惯，日常无需另开电脑或中转服务 |
| **[XiaoGPT](https://github.com/yihong0618/xiaogpt/blob/b6bc8666bdad24119f73d79df3cae42618706c94/README.md#L38-L82)** | 通过小米账号关联音箱，在外部主机上运行 Python 程序或 [Docker 容器](https://github.com/yihong0618/xiaogpt/blob/b6bc8666bdad24119f73d79df3cae42618706c94/README.md#L179-L198) | 想从账号配置开始，试用多种模型和持续对话 |
| **[MiGPT](https://github.com/idootop/mi-gpt/blob/1aea52ef27e79ca705f597559f73b8ef6b7287b1/README.md#L73-L117)** | 配置小米账号和设备，使用 Docker 或 Node.js 运行程序 | 想定制[角色、音色和长短期记忆](https://github.com/idootop/mi-gpt/blob/1aea52ef27e79ca705f597559f73b8ef6b7287b1/README.md#L39-L45) |
| **[Open-XiaoAI](https://github.com/idootop/open-xiaoai/blob/bc3396c64e2a435f354eb5cb12a203981f1fe422/README.md#L45-L57)** | 音箱端安装客户端，与服务端程序配合。官方教程覆盖 LX06、OH2P | 想自己设计语音交互，例如自定义唤醒词或接入 Gemini Live |

<a id="相关链接"></a>

上表按 2026 年 12 月 13 日核对的官方入门文档整理。项目名链接到对应版本。各项目还有其他部署方式。三个外部项目未经同机实测，本文只比较部署步骤和运行条件。

<a id="三种接入哲学"></a>

## 三种介入位置

- **账号接口**。XiaoGPT 和 MiGPT 的入门示例从小米账号和设备配置开始。家里已有常开的主机时，这条路线可以先从软件入手。这些程序可以在家里的主机上运行，无需租用云服务器。
- **音频输入与输出**。Open-XiaoAI 让开发者直接利用音箱的[收音和播放能力](https://github.com/idootop/open-xiaoai/blob/bc3396c64e2a435f354eb5cb12a203981f1fe422/README.md#L24-L26)。希望自行安排语音处理流程时，可以从它的客户端和服务端示例开始。
- **设备上的原厂识别结果**。本项目复用小爱的唤醒、语音识别和家控。音箱上的程序按机型和规则分配问题。LX06 读取最终识别文本，S12A 还可参考原厂处理结果或失败提示。[查看分流规则](native-first.md#4-识别之后交给谁回答)

<a id="本项目的实现重点"></a>

## 本项目为什么走原生优先

一台音箱常常由全家人共用。有人想查新闻，另一个人只想开灯。两个人都可以照常喊“小爱同学”。

**[看初代实拍 · 新闻还在播，灯已经亮了](https://www.bilibili.com/video/BV1bu4u6GEEL/)**

1. **等人说完。** “说明日期和来源……”停一下，再补一句“最好每条一句话”。S12A `boot1` 启用首轮本地判停后，可以保留短暂停顿后的补充。[另一场独立测试](../dev/archive/history/first-turn-endpoint/native-daily-20260919.md#最终接入与-c2-验收2026-09-20-0000)记录了约 1.5 秒的停顿。更长的停顿仍可能结束收音。
2. **按问题查资料。** S12A 直连 DeepSeek 并启用自动搜索时，会结合上下文判断是否查资料。近期新闻需要核对日期和来源，常识问题可以直接回答。[搜索规则](../reference/native-web-search.md)
3. **播报中仍能唤醒小爱。** S12A `boot1` 把播放声音送回原厂回声消除通道，帮助音箱在自己说话时听清人声。实测播报期间能开关灯，回答继续播放。语音叫停回答尚未实现。[原理和实测](../dev/archive/history/2026-09-09-parallel-wake-reference.md)

**[看 Pro 实拍 · 介绍西湖以后，接着问什么时候去](https://www.bilibili.com/video/BV12eCfzKECQ/)**

LX06 采用独立分流包。开启原厂续听和提示音后，回答末尾响一声，等声音结束就能接着问。[真机回归](../dev/2026-12-11-lx06-route-regression.md#lx06-真机)记录了两次连续追问。Pro 在构建时可选 [DeepSeek 搜索](../dev/2026-12-13-lx06-parity.md)，首轮沿用原厂判停。[Pro 实测](../dev/2026-12-13-lx06-parity.md#播报期间开灯)中，播报期间喊小爱开灯，回答结束后仍能直接追问。

<a id="可借鉴--未来方向"></a>

## 这些取舍怎样影响使用

- **电脑何时能关。** LX06 验证包已直连。S12A 默认模板由电脑合成语音。要脱离常驻电脑，需同时使用模型直连、[设备端 TTS](../getting-started/quickstart.md#方案-a--电脑可以关机)和小米追问识别。两款音箱都需要联网和自己的模型 API 密钥，语音和文本会发往相应服务。[数据去向](../faq.md#offline) · [费用](../faq.md#cost)
- **上手前要准备什么。** 先核对固件、SSH、备份和恢复入口。S12A 首次开通 SSH 可能需要拆机使用串口。LX06 原厂机[首次接入](../getting-started/bringup.md#lx06)需拆机连接 Micro-USB。已有 SSH 时查看[试用包说明](../getting-started/quickstart.md#lx06-部署)。
- **升级后要复测什么。** 固件、原厂服务或在线语音协议变化时，先核对兼容性。按[首次问答](../getting-started/quickstart.md)重测报时、模型回答和追问。已有包校验失败时停止安装，保留旧包与恢复入口。

[查看各机型实测范围](../status.md) · [从串口到原生优先](../dev/archive/history/journey.md)
