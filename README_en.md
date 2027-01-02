<a id="xiaomi-ai-speaker-llm-assistant"></a>

# XiaoAI speakers × DeepSeek and Doubao Realtime Voice

<p>
  <img src="docs/assets/logo-deepseek.svg" height="18" alt="">&nbsp;DeepSeek
  &nbsp;&nbsp;·&nbsp;&nbsp;
  <img src="docs/assets/logo-doubao.png" height="18" alt="">&nbsp;Doubao
</p>

**“小爱同学，呼叫豆包” (“XiaoAI, call Doubao”).** On the LX06 Pro, start talking at the double chime. Full-duplex chat lets you interrupt a reply or ask a follow-up without another wake word. Say “退出豆包” to return to XiaoAI home controls.

**Both the original S12A and the Pro can reach DeepSeek directly.** With direct access configured, you can turn off your computer—no relay host or Docker in the middle. XiaoAI still handles the wake word, time checks and lights. Recognition, the model and speech synthesis need the internet.

[Supported speakers](#supported-speakers) · [Everyday examples](#six-everyday-examples) · [Quick links](#quick-links) · [FAQ](docs/faq_en.md) · [Project site](https://open-speaker-llm.github.io/xiaomi_ai_llm/en/) · [简体中文](README.md)

<table>
  <tr>
    <td width="50%" align="center">
      <a href="https://www.bilibili.com/video/BV18hS3zsEMN/">▶ Pro · Call Doubao, interrupt anytime · 4:41</a>
    </td>
    <td width="50%" align="center">
      <a href="https://www.bilibili.com/video/BV1bu4u6GEEL/">▶ S12A · Lights during the news · 1:40</a>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <a href="https://www.bilibili.com/video/BV18hS3zsEMN/"><img src="docs/assets/bilibili-lx06-doubao.jpg" width="100%" alt="XiaoAI Speaker Pro with green light and Doubao icon"></a>
    </td>
    <td width="50%" align="center">
      <a href="https://www.bilibili.com/video/BV1bu4u6GEEL/"><img src="docs/assets/bilibili-news-demo.jpg" width="100%" alt="The original Xiaomi AI Speaker beside a lit lamp"></a>
    </td>
  </tr>
</table>

<a id="what-its-like"></a>
<a id="how-it-works--native-first"></a>

<a id="who-answers"></a>

## Six everyday examples

| What you do | What happens |
|---|---|
| **Say “小爱同学，呼叫豆包”** | On LX06, start talking at the double chime. Interrupt mid-reply. Say “退出豆包” to return to XiaoAI. [Commands and lights](device/doubao/README.md) |
| **Say “小爱同学” as usual** | XiaoAI handles time checks and lights. [Matching questions](docs/concepts/native-first.md#4-识别之后交给谁回答) go to the model without a second command. |
| **Turn off the computer** | The LX06 package contacts the cloud directly. On S12A [use on-speaker TTS](docs/faq_en.md#always-on), direct model access and Xiaomi recognition for follow-ups. |
| **Ask for AI news from the last three days** | S12A with direct DeepSeek access [decides when to search](docs/reference/native-web-search.md) using your question and its context. News calls for dates and sources. A description of West Lake can come straight from the model. |
| **Ask XiaoAI to turn on a light during playback** | In the [S12A `boot1` test](docs/history/2026-09-09-parallel-wake-reference.md#验证), the answer continued while the light switched on and off. Voice interruption of DeepSeek playback is unavailable on the S12A. |
| **After hearing about West Lake, ask “When should I visit?”** | With [follow-ups enabled](docs/faq_en.md#followup), speak again without the wake word. For DeepSeek, LX06 and S12A `boot1` listen live. If cues are on, wait for the chime to end. S12A `boot0` records first, then sends the file to Xiaomi. |

The LX06 DeepSeek trial disables automatic web search and local first-turn endpoint detection. The persistent Doubao build supports on-demand DeepSeek search and a separate question after you call DeepSeek by name. Voice examples are in Mandarin. [Test results](docs/status.md) · [Handoff cue](asset/route-beep/dongdong_523.wav) · [YouTube demo](https://www.youtube.com/watch?v=1R8bhbN42KE)

<a id="tested-speakers"></a>
<a id="is-this-for-you"></a>
<a id="getting-started"></a>
<a id="supported-speakers"></a>

## Supported speakers

Ask for the time before installing anything. Use the same question afterwards to verify native speech. The [FAQ](docs/faq_en.md) is in English. The installation guides and test records are in Chinese.

| Speaker | Tested firmware | Where to start |
|---|---|---|
| **Original Xiaomi AI Speaker** · S12A (MDZ-25-DA) | `1.54.8 / boot0` or `1.76.54 / boot1` | [UART and SSH](docs/getting-started/bringup.md#s12a) · [Already have SSH](docs/getting-started/quickstart.md#s12a-部署) |
| **S12 (community-tested)** · hardware id S12 | `1.74.18 / boot1` (blackboard unit) | [Differences vs S12A](docs/reference/s12-model-comparison.md) |
| **XiaoAI Speaker Pro** · LX06 | `1.94.14 / boot0`, board `3` | [First access on a stock speaker (draft in Chinese)](https://github.com/open-speaker-llm/xiaomi_ai_llm/blob/b2dc6f83eb03882f9cc7f7def5002b42a9d1acd8/docs/getting-started/lx06-first-access.md) · [Board photo and requirements](docs/getting-started/bringup.md#lx06) · [DeepSeek (downloadable trial)](docs/getting-started/quickstart.md#lx06-部署) · [Doubao realtime voice (needs persistent runtime)](device/doubao/DEPLOY.md) · [Developer build](tools/lx06-route/README.md#构建) |

**[LX06 quick installer preview](docs/getting-started/lx06-quick.md)** for Mac and Windows lets you select DeepSeek, Doubao Realtime Voice and Muse. It requires authorized SSH and a supported startup script. [Windows USB checks and backup verification](docs/getting-started/lx06-usb.md) are available in the local preview. After an interrupted install or removal, run `quick.py status` for recovery instructions. The installer is unpublished and cannot enable SSH. Cold starts await hardware tests.

**Already have root SSH on an LX06?** For firmware `1.94.14`, board `3`, `boot0`, [download the trial ZIP](https://github.com/open-speaker-llm/xiaomi_ai_llm/releases/tag/lx06-1.94.14-trial.1) and [run the read-only check](docs/getting-started/quickstart.md#lx06-部署). No compilation or private build files are needed. The trial stops at reboot and **does not include Doubao**.

**Want “呼叫豆包”?** You need a matching persistent runtime and a separate Doubao Voice API key. See [deployment requirements](device/doubao/DEPLOY.md) and [voice commands](device/doubao/README.md) (in Chinese). The DeepSeek trial does not include Doubao.

**On `1.94.13`?** Keep your current firmware. This ZIP does not support it. If you have SSH, you can share a [read-only comparison](docs/getting-started/bringup.md#lx06-compare).

**First access on a stock LX06 requires opening the case.** The project provides written steps and describes the checks your own helper scripts must perform. It does not distribute ready-to-run first-access tools, boot images, firmware or keys.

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

This project runs the client on the speaker: no relay PC or Docker, and native XiaoAI wake and home controls stay. [Switch models on S12A](docs/faq_en.md#llm) when needed.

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

<a id="coming-from-mi-gpt-or-open-xiaoai"></a>
<a id="compare-projects"></a>

## Video series

| Bilibili · Mandarin | Related guide |
|---|---|
| [06 · Doubao on the Pro — interrupt anytime](https://www.bilibili.com/video/BV18hS3zsEMN/) · 4:41 | [Doubao commands](device/doubao/README.md) · [Deployment](device/doubao/DEPLOY.md) |
| [05 · Two generations of XiaoAI speakers](https://www.bilibili.com/video/BV12eCfzKECQ/) · 4:37 | [LX06 checks](docs/getting-started/quickstart.md#lx06-验收) |
| [04 · Listen for the handoff and end cues](https://www.bilibili.com/video/BV16W4E6XEtv/) · 3:57 | [Audio and lights](docs/faq_en.md#audio-feedback) |
| [03 · Ask for news, then turn on the light](https://www.bilibili.com/video/BV1bu4u6GEEL/) · 1:40 | [Parallel wake test](docs/history/2026-09-09-parallel-wake-reference.md) |
| [02 · How routing works](https://www.bilibili.com/video/BV1Vzja69ELB/) | [Conversation flow](docs/concepts/native-first.md) |
| [01 · DeepSeek on the original speaker](https://www.bilibili.com/video/BV1ShjG6tEVz/) | [S12A checks](docs/getting-started/quickstart.md#5-按顺序完成三条验证) |

<a id="repository-layout"></a>

## Explore and contribute

Browse the [documentation](docs/README.md), [component map](docs/README.md#读源码和验证改动) or [tests](TESTING.md). Check [existing issues](https://github.com/open-speaker-llm/xiaomi_ai_llm/issues) before sharing a report. Include your model, firmware and redacted observations. Leave out keys, recordings and private logs.

## Disclaimer

This is a personal research project for devices you own. It is **not affiliated with, endorsed by, or representing Xiaomi / XiaoAI**. Names are used only to describe compatible hardware.

- Use only on devices you own or are authorized to modify.
- This repo does not and must not contain Xiaomi firmware images, partition dumps, proprietary binaries, keys, tokens or serial numbers.
- Modifying boot flow, enabling SSH or writing system partitions may brick the device, void the warranty or breach terms of service. You take the risk.
- Voice, text and control requests may be sent to the third-party LLM/TTS/ASR services you configure. Check their privacy policies; avoid sensitive or children's data.

## License

Code written for this repository is released under the [MIT License](LICENSE). Third-party projects and dependencies keep their own licenses. See the [LGPL notice for gec_v2.rs](device/ettsc/NOTICE.edge-tts.md).

## Acknowledgements

Thanks to these projects for ideas and practical experience.

- [open-xiaoai](https://github.com/idootop/open-xiaoai) — pioneer of LLMs on XiaoAI speakers; source of the `/data/init.sh` autostart approach
- [duhow/xiaoai-patch](https://github.com/duhow/xiaoai-patch) — squashfs unpack/inject/write-back reference
- [open-lx01](https://github.com/jialeicui/open-lx01) — read-only rootfs, writable `/data`
- [xiaoai-crack](https://github.com/birdsofsummer/xiaoai-crack) — ubus interface reference
