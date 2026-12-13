<a id="xiaomi-ai-speaker-llm-assistant"></a>

# XiaoAI speakers × DeepSeek

**“小爱同学，开灯。”** XiaoAI turns on the light. **“小爱同学，用一句话介绍杭州西湖。”** Two chimes and a green light signal that DeepSeek will describe West Lake. After the final chime, ask **“那什么时候去最好？”** (“When should I visit?”) without repeating the wake word.

[▶ Watch the demo · 1:55](https://www.bilibili.com/video/BV12eCfzKECQ/) · [Choose a speaker](#getting-started) · [Quick links](#quick-links) · [FAQ](docs/faq_en.md) · [简体中文](README.md)

[![Watch episode 5. The original Xiaomi AI Speaker and the XiaoAI Speaker Pro with its green light on.](docs/assets/bilibili-lx06.jpg)](https://www.bilibili.com/video/BV12eCfzKECQ/)

The Xiaomi AI Speaker LLM Assistant runs on the speaker. It keeps Xiaomi's wake word, recognition and smart-home controls, and routes matching questions to a language model. The example above uses the Pro with audio cues and follow-ups enabled. Voice examples use Mandarin. [Listen to the handoff cue](asset/route-beep/dongdong_523.wav) · [YouTube demo](https://www.youtube.com/watch?v=1R8bhbN42KE)

<a id="tested-speakers"></a>
<a id="is-this-for-you"></a>

## Getting started

Ask for the time before installing anything. Use the same question afterwards to verify native speech. The [FAQ](docs/faq_en.md) is in English. The installation guides and test records are in Chinese.

| Speaker | Tested firmware | Where to start |
|---|---|---|
| **Original Xiaomi AI Speaker** · S12A (MDZ-25-DA) | `1.54.8 / boot0` or `1.76.54 / boot1` | [UART and SSH](docs/getting-started/bringup.md#s12a) · [Already have SSH](docs/getting-started/quickstart.md#s12a-部署) |
| **XiaoAI Speaker Pro** · LX06 | `1.94.14 / boot0`, board `3` | [Check SSH, recovery and four local build inputs](docs/getting-started/bringup.md#lx06) · [Try the package](docs/getting-started/quickstart.md#lx06-部署) |

> [!IMPORTANT]
> Only modify a device you own or have permission to use. Check your [hardware and firmware](docs/reference/hardware.md) first. Opening the case or writing a partition can damage the speaker or void the warranty. Stop before writing if you lack a backup or recovery method. Other firmware and models are untested.

<a id="what-runs-where"></a>

**Internet access and your own model API key are required.** Xiaomi's cloud handles recognition. The LLM generates text and online speech synthesis (TTS) reads it aloud. API and search requests may incur charges. [Data flow](docs/faq_en.md#offline) · [Costs](docs/faq_en.md#cost)

**Can I turn off my computer?** Yes with the verified LX06 package. The S12A example expects a TTS server by default. To run without it, use `LLM_PIPELINE=native`, [install ettsc and set TTS_ENGINE=device](docs/getting-started/quickstart.md#2-选好回答的声音从哪里来), and use Xiaomi recognition for follow-ups.

## Quick links

| Task | Guide |
|---|---|
| Check status, read logs or stop | [S12A](docs/runbooks/operations.md#s12a) · [Read-only diagnostics](docs/reference/diagnostics.md) · [LX06 manager](docs/runbooks/operations.md#lx06-日常操作) |
| Change settings | [S12A voice](docs/reference/configuration.md#再选文字怎样变成声音) · [Chimes](docs/reference/configuration.md#转-llm-提示音) · [LX06 package](docs/reference/configuration.md#lx06-分流包) |
| Enable follow-ups and startup | [By firmware](docs/getting-started/conversation.md) · [Autostart](docs/runbooks/autostart.md) |
| Troubleshoot | [S12A symptoms](docs/runbooks/troubleshooting.md#s12a) · [LX06 status and logs](docs/runbooks/troubleshooting.md#lx06-排障) |

<a id="what-its-like"></a>
<a id="how-it-works--native-first"></a>

## Who answers?

- **Time and light controls** stay with XiaoAI. The two models apply [different routing rules](docs/concepts/native-first.md#4-识别之后交给谁回答). The same question can reach different services.
- **Follow-ups** use live recognition on LX06 and S12A `boot1` when enabled. Wait for the single end cue if enabled. S12A `boot0` records a file for Xiaomi recognition. Silence ends the session. [Follow-up options](docs/faq_en.md#followup)
- **During playback**, S12A can handle a light command while the answer continues. Voice interruption of the LLM answer is still unavailable. All-day stability remains unverified. [On-device results](docs/status.md)

<a id="supported-models"></a>

## LLM options for S12A

Set `BACKEND` in `/data/native_first.env`. Nonempty values for `LLM_API_BASE`, `LLM_MODEL` and `LLM_API_KEY` override the corresponding defaults. Local models such as Ollama are untested. [Switching models](docs/faq_en.md#llm)

| `BACKEND` | Default model |
|---|---|
| `deepseek` (default) | `deepseek-flash` |
| `glm` | `glm-5.3-flash` |
| `kimi` | `kimi-k2.6` |
| `minimax` | `MiniMax-M2.7` |

S12A uses `LLM_WEB_SEARCH=auto` by default when calling DeepSeek directly. Each LLM turn adds a decision request. Set it to `off` to disable search. The verified LX06 package uses DeepSeek with web search off. [Search behavior](docs/reference/native-web-search.md)

## Video series

| Bilibili · Mandarin | Related guide |
|---|---|
| [05 · Two generations of XiaoAI speakers](https://www.bilibili.com/video/BV12eCfzKECQ/) · 1:55 | [LX06 checks](docs/getting-started/quickstart.md#lx06-验收) |
| [04 · Listen for the handoff and end cues](https://www.bilibili.com/video/BV16W4E6XEtv/) · 3:57 | [Audio and lights](docs/faq_en.md#audio-feedback) |
| [03 · Ask for news, then turn on the light](https://www.bilibili.com/video/BV1bu4u6GEEL/) · 1:40 | [Parallel wake test](docs/history/2026-09-09-parallel-wake-reference.md) |
| [02 · How routing works](https://www.bilibili.com/video/BV1Vzja69ELB/) | [Conversation flow](docs/concepts/native-first.md) |
| [01 · DeepSeek on the original speaker](https://www.bilibili.com/video/BV1ShjG6tEVz/) | [S12A checks](docs/getting-started/quickstart.md#5-按顺序完成三条验证) |

<details>
<summary>See the speakers in action</summary>

| Original Xiaomi AI Speaker (S12A) | XiaoAI Speaker Pro (LX06) |
|:---:|:---:|
| <img src="docs/assets/demo-native-vs-llm.gif" alt="S12A turns on a light, answers with DeepSeek, and listens for a follow-up" width="162"> | [<img src="docs/assets/lx06-deepseek-green.jpg" alt="Green light on the XiaoAI Speaker Pro (LX06) during DeepSeek handoff" width="418">](https://www.bilibili.com/video/BV12eCfzKECQ/) |
| [S12A setup](docs/getting-started/quickstart.md#s12a-部署) | [LX06 setup](docs/getting-started/quickstart.md#lx06-部署) |

</details>

<a id="coming-from-mi-gpt-or-open-xiaoai"></a>
<a id="repository-layout"></a>

## Explore and contribute

Browse the [documentation](docs/README.md), [component map](docs/README.md#读源码和验证改动), [tests](TESTING.md) or [comparison with mi-gpt and open-xiaoai](docs/faq_en.md#compare). Check [existing issues](https://github.com/open-speaker-llm/xiaomi_ai_llm/issues) before sharing a report. Include your model, firmware and redacted observations. Leave out keys, recordings and private logs.

## Disclaimer

This is a personal research project for devices you own. It is **not affiliated with, endorsed by, or representing Xiaomi / XiaoAI**. Names are used only to describe compatible hardware.

- Use only on devices you own or are authorized to modify.
- This repo does not and must not contain Xiaomi firmware images, partition dumps, proprietary binaries, keys, tokens or serial numbers.
- Modifying boot flow, enabling SSH or writing system partitions may brick the device, void the warranty or breach terms of service. You take the risk.
- Voice, text and control requests may be sent to the third-party LLM/TTS/ASR services you configure. Check their privacy policies; avoid sensitive or children's data.

## License

Code written for this repository is released under the [MIT License](LICENSE). Third-party projects and dependencies keep their own licenses. See the [LGPL notice for gec_v2.rs](device/ettsc/NOTICE.edge-tts.md).

## Acknowledgements

- [open-xiaoai](https://github.com/idootop/open-xiaoai) — pioneer of LLMs on XiaoAI speakers; source of the `/data/init.sh` autostart approach
- [duhow/xiaoai-patch](https://github.com/duhow/xiaoai-patch) — squashfs unpack/inject/write-back reference
- [open-lx01](https://github.com/jialeicui/open-lx01) — read-only rootfs, writable `/data`
- [xiaoai-crack](https://github.com/birdsofsummer/xiaoai-crack) — ubus interface reference
