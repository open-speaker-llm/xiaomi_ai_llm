# Xiaomi AI Speaker LLM Assistant

[![GitHub stars](https://img.shields.io/github/stars/open-speaker-llm/xiaomi_ai_llm?style=flat&logo=github)](https://github.com/open-speaker-llm/xiaomi_ai_llm/stargazers)
[![License: MIT](https://img.shields.io/github/license/open-speaker-llm/xiaomi_ai_llm)](LICENSE)
[![Last commit](https://img.shields.io/github/last-commit/open-speaker-llm/xiaomi_ai_llm)](https://github.com/open-speaker-llm/xiaomi_ai_llm/commits)
[![Tested on](https://img.shields.io/badge/tested%20on-S12A%20%2F%20LX06-orange)](docs/reference/hardware.md)
[![YouTube](https://img.shields.io/badge/YouTube-Demo-FF0000?logo=youtube&logoColor=white)](https://www.youtube.com/watch?v=1R8bhbN42KE)
[![Bilibili](https://img.shields.io/badge/Bilibili-Video%20series-00A1D6?logo=bilibili&logoColor=white)](#video-series)

English | [简体中文](README.md)

> **The original Xiaomi AI Speaker (S12A) and the XiaoAI Speaker Pro (LX06) can both connect directly to DeepSeek.**

Say “小爱同学” as usual. XiaoAI handles lights and time checks. Ask for a one-sentence introduction to West Lake and DeepSeek answers without an extra command. The speaker uses Xiaomi's speech recognition and online EdgeTTS.

The LX06 in episode 5 runs `1.94.14 / boot0` on board `3`. You need working SSH, a recovery method and your own DeepSeek API key.

[Watch episode 5 · XiaoAI Speaker Pro](https://www.bilibili.com/video/BV12eCfzKECQ/) · [Check your firmware](docs/reference/hardware.md) · [LX06 setup](docs/getting-started/quickstart.md#lx06-部署) · [S12A setup](docs/getting-started/quickstart.md#s12a-部署)

[![Episode 5 · The original Xiaomi AI Speaker and XiaoAI Speaker Pro with DeepSeek](docs/assets/bilibili-lx06.jpg)](https://www.bilibili.com/video/BV12eCfzKECQ/)

| Item | Fact |
|---|---|
| Tested hardware | [S12A (MDZ-25-DA)](docs/getting-started/quickstart.md#s12a-部署) and [XiaoAI Speaker Pro (LX06)](docs/getting-started/quickstart.md#lx06-部署). See [firmware requirements](docs/reference/hardware.md) |
| Offline | No. Recognition, the LLM and EdgeTTS are cloud services; the speaker runs the client |
| Always-on computer | The verified LX06 package calls DeepSeek and EdgeTTS directly. S12A can do the same with on-device TTS. The S12A example uses `TTS_ENGINE=server`, which requires the TTS server to stay online |
| Models | The verified LX06 package uses DeepSeek. S12A can use DeepSeek, GLM, Kimi, MiniMax, or another OpenAI-compatible API |
| License | [MIT](LICENSE) for code written in this repo. Not an official Xiaomi product |

Common questions: [docs/faq_en.md](docs/faq_en.md) ([中文](docs/faq.md)).

## Tested speakers

| Original Xiaomi AI Speaker (S12A) | XiaoAI Speaker Pro (LX06) |
|:---:|:---:|
| <img src="docs/assets/demo-native-vs-llm.gif" alt="S12A turns on a light, answers with DeepSeek, and listens for a follow-up" width="162"> | [<img src="docs/assets/lx06-deepseek-green.jpg" alt="Green light on the XiaoAI Speaker Pro (LX06) during DeepSeek handoff" width="418">](https://www.bilibili.com/video/BV12eCfzKECQ/) |
| [S12A setup](docs/getting-started/quickstart.md#s12a-部署) | [LX06 setup](docs/getting-started/quickstart.md#lx06-部署) |

## Video series

Bilibili episodes use their original Chinese titles.

| Episode | Title | What it covers | Link |
|---|---|---|---|
| 1 | 小爱答不上来的问题，自动转给 DeepSeek：老音箱直连大模型，家电照常控制 | Direct LLM access, native-first routing | [Bilibili](https://www.bilibili.com/video/BV1ShjG6tEVz/) |
| 2 | 「小爱同学，呼叫 DeepSeek！」老款小爱直连大模型，原理一次讲清 | How it works | [Bilibili](https://www.bilibili.com/video/BV1Vzja69ELB/) |
| 3 | 让小爱联网搜最新新闻，播到一半喊"开灯"，灯亮了、新闻没停 | Web news search and light control during playback (echo cancellation) | [Bilibili](https://www.bilibili.com/video/BV1bu4u6GEEL/) (1:40) |
| 4 | 小爱现在是不是大模型在回答？这次听声音就知道 | Audio cues | [Bilibili](https://www.bilibili.com/video/BV16W4E6XEtv/) (3:57, Published 2026-11-07) |
| 5 | 从初代小米 AI 音箱到小爱音箱 Pro，又一款接上 DeepSeek 了！ | XiaoAI Speaker Pro (LX06) demo with native light control, time checks and DeepSeek | [Bilibili](https://www.bilibili.com/video/BV12eCfzKECQ/) (1:55, Published 2026-12-12) |

[YouTube · Demo](https://www.youtube.com/watch?v=1R8bhbN42KE) — Native XiaoAI vs. LLM on the same speaker

> **S12A web search.** With the speaker calling DeepSeek directly (`LLM_PIPELINE=native`, `BACKEND=deepseek`), `LLM_WEB_SEARCH=auto` is the default. The speaker first decides whether a question needs live information (news, prices, opening hours, a given web page). If it does, it calls DeepSeek's official Search/Fetch API and names its sources in the answer. This adds a routing request to each LLM turn, so the first audio may come a little later. Set `LLM_WEB_SEARCH=off` to disable it. The verified LX06 package has automatic web search turned off. See [docs/reference/native-web-search.md](docs/reference/native-web-search.md).

## What it's like

Both speakers can send matching open questions to DeepSeek without naming it. Naming DeepSeek is also a direct route on S12A. The example below uses S12A.

```text
"XiaoAI, turn on the light"                    → handled natively by Xiaomi
"XiaoAI, what's the weather today?"            → answered natively by Xiaomi
"XiaoAI, ask DeepSeek to search for news"       → “搜索中，请稍等。” (Searching, please wait), then the answer
"XiaoAI, ask DeepSeek, tell me about West Lake" → “dong-dong” + green light, then the LLM answer
(answer ends with “dong”, steady green light) "When should I go?" → same context, no wake word
Silence                                       → ends the follow-up, back to idle
```

On LX06, the two sounds and green light signal handoff. The light turns into a green chase during playback. After the single end sound finishes, ask the next question without the wake word. [LX06 quickstart](docs/getting-started/quickstart.md#lx06-部署)

Follow-ups require the matching component to be installed and enabled. On S12A boot1, optional first-turn pause handling keeps listening through a mid-sentence pause or hesitation, within the [pause-handling limits](docs/getting-started/conversation.md); it uses voice activity, not whether the sentence is semantically complete.

The green status light already existed. The route cue “dong-dong”, search filler and end cue “dong” are included in [PR #17](https://github.com/open-speaker-llm/xiaomi_ai_llm/pull/17), merged on 2026-11-06. The route cue applies to the on-device streaming LLM path. With boot1 real-time follow-up enabled, the end cue finishes before listening resumes with a steady green light; no wake word is needed. Firmware-managed `native_multirounds` skips the end cue. See [configuration](docs/reference/configuration.md) for `LLM_ROUTE_BEEP`, `LLM_END_BEEP` and `LLM_WEB_FILLER` (empty disables the filler).

The examples use Chinese voice commands. S12A's direct trigger phrase is configurable via `DIRECT_LLM_QUERY_PATTERNS`.

## How it works — native-first

The project reuses Xiaomi's wake word, speech recognition and device control. A client running **on the speaker** reads each recognition result and decides: keep it native, or send it to the LLM. LLM answers are split into sentences, synthesized and played as they stream in; then the speaker opens a short follow-up window.

```mermaid
flowchart LR
    A["🗣️ XiaoAI, …"] --> B{"On-speaker client<br/>decides who answers"}
    B -->|lights, weather, volume| C["Native XiaoAI<br/>same as before"]
    B -->|can't answer / ask DeepSeek| R["dong-dong<br/>green takeover light"]
    R --> D["Speaker calls the LLM<br/>search filler before web results when needed"]
    D --> E["EdgeTTS, sentence by sentence"]
    E --> F["dong when the answer ends<br/>steady green light for follow-up<br/>no wake word needed"]
    F -->|follow-up question| R
    F -->|say XiaoAI| B
    F -->|silence| G["End, wait for the next wake"]
```

The diagram shows the on-device streaming path with audio cues and boot1 real-time follow-up enabled.

The detailed technical flow (boot1 VAD and the two system images) is in [一次对话的完整过程](docs/concepts/native-first.md) (Chinese).

### What runs where

| Part | Runs on |
|---|---|
| Wake word, mic capture, routing client, audio playback | **The speaker** |
| Speech recognition, smart-home control, native XiaoAI answers | Xiaomi cloud (unchanged) |
| LLM (DeepSeek / GLM / Kimi / MiniMax / any OpenAI-compatible API) | **Your configured cloud API**, called directly by the speaker |
| TTS (EdgeTTS) | Microsoft Edge online TTS, called directly by the speaker; falls back to native XiaoAI TTS |

With direct LLM access and on-device TTS, the computer is used for deployment and maintenance. Daily use depends on Xiaomi services, the LLM provider, and online TTS.

<a id="supported-models"></a>

## LLM options for S12A

Set `BACKEND` in `/data/native_first.env`, or override `LLM_API_BASE` / `LLM_MODEL` / `LLM_API_KEY` for any OpenAI-compatible endpoint.

| `BACKEND` | Default model |
|---|---|
| `deepseek` (default) | `deepseek-flash` |
| `glm` | `glm-5.3-flash` |
| `kimi` | `kimi-k2.6` |
| `minimax` | `MiniMax-M2.7` |
| anything else | custom — set `LLM_API_BASE`, `LLM_MODEL`, `LLM_API_KEY` |

The client streams `/chat/completions` over SSE and speaks only the `content` field (reasoning output is not read aloud). Local models (e.g. Ollama) have not been tested.

## Is this for you?

| | |
|---|---|
| Tested firmware | S12A `1.54.8 / boot0` and `1.76.54 / boot1`. LX06 `1.94.14 / boot0`, board `3` |
| Other models | Untested. Similar-looking speakers may have different firmware; commands are not portable. |
| SSH | S12A has a UART-to-SSH bring-up guide. The LX06 package requires working SSH and a recovery path |
| Soldering | S12A uses an existing JST UART connector (115200 8N1) |
| S12A UART tools | USB-TTL adapter (e.g. CH340), SH1.0-to-2.54 mm Dupont 3-pin cable, Phillips screwdriver |
| Software | A computer with SSH; an API key for your LLM; Rust, Zig and cargo-zigbuild only if you build the on-device TTS yourself |
| Known limits | No voice barge-in during LLM playback yet; all-day stability still being validated. See [status](docs/status.md). |

## Getting started

Docs are currently in Chinese; the commands and config files are universal. Common questions: [FAQ](docs/faq_en.md) ([中文](docs/faq.md)).

Choose the path for your device. [Firmware support and on-device results](docs/status.md)

- **LX06** [Verify the device and try the route package](docs/getting-started/quickstart.md#lx06-部署). Use the [existing maintenance entry for startup](docs/runbooks/autostart.md#lx06-自启动) after the voice checks.
- **S12A** Follow the steps below.

1. **Check your device** — [Hardware & preparation](docs/reference/hardware.md)
2. **UART → SSH** — [Bring-up from zero](docs/getting-started/bringup.md)
3. **First conversation** — [Quickstart](docs/getting-started/quickstart.md). In short:

```sh
# on your computer, from the repo root
scp -O device/native_first_client.sh device/native_first.env.example \
    device/vad_record.sh device/data_init_native_first.sh xiaomi:/data/

# on the speaker
[ -f /data/native_first.env ] || cp /data/native_first.env.example /data/native_first.env
chmod +x /data/native_first_client.sh /data/vad_record.sh /data/data_init_native_first.sh
vi /data/native_first.env   # BACKEND=deepseek, DEEPSEEK_API_KEY=sk-..., TTS_FALLBACK_NATIVE=1
```

Then choose a TTS route and start the client as described in the quickstart.

4. **Follow-ups & pause-tolerant first turn** — [Improve the conversation](docs/getting-started/conversation.md)
5. **Operate & troubleshoot** — [Operations](docs/runbooks/operations.md) · [Troubleshooting](docs/runbooks/troubleshooting.md) · [Read-only diagnostics](docs/reference/diagnostics.md)

## Coming from mi-gpt or open-xiaoai?

Both [mi-gpt](https://github.com/idootop/mi-gpt) and [open-xiaoai](https://github.com/idootop/open-xiaoai) — pioneering projects this work learned from — are now archived.

| You used | Key difference | Suggestion |
|---|---|---|
| **mi-gpt** (Xiaomi account API, program runs on a PC/NAS) | Here the client runs on the speaker and uses native voice services | Check the [device and firmware requirements](docs/reference/hardware.md) |
| **open-xiaoai** (custom firmware takes over audio; LX06 / OH2P) | Here native XiaoAI recognition and device control handle their usual commands. The client routes matching open questions to the LLM | See the [LX06 quickstart](docs/getting-started/quickstart.md#lx06-部署) for this project's package and firmware requirements |
| Both | Configure the API key for your speaker | See [configuration](docs/reference/configuration.md) |

## Repository layout

| Path | Purpose |
|---|---|
| `device/` | On-speaker client, native ASR, endpointing, TTS and playback adapters |
| `server/` | Optional FastAPI service (TTS, debugging, fallback) |
| `tools/speaker-maintenance/` | Firmware patching, component install, maintenance checks |
| `docs/` | Guides, concepts, runbooks, reference, history |
| `tests/`, `TESTING.md` | Automated regression tests and on-device acceptance |

## Disclaimer

This is a personal research project for devices you own. It is **not affiliated with, endorsed by, or representing Xiaomi / XiaoAI**. Names are used only to describe compatible hardware.

- Use only on devices you own or are authorized to modify.
- This repo does not and must not contain Xiaomi firmware images, partition dumps, proprietary binaries, keys, tokens or serial numbers.
- Modifying boot flow, enabling SSH or writing system partitions may brick the device, void the warranty or breach terms of service. You take the risk.
- Voice, text and control requests may be sent to the third-party LLM/TTS/ASR services you configure. Check their privacy policies; avoid sensitive or children's data.

## License

Code written for this repository is released under the [MIT License](LICENSE). Third-party projects and dependencies keep their own licenses.

## Acknowledgements

- [open-xiaoai](https://github.com/idootop/open-xiaoai) — pioneer of LLMs on XiaoAI speakers; source of the `/data/init.sh` autostart approach
- [duhow/xiaoai-patch](https://github.com/duhow/xiaoai-patch) — squashfs unpack/inject/write-back reference
- [open-lx01](https://github.com/jialeicui/open-lx01) — read-only rootfs, writable `/data`
- [xiaoai-crack](https://github.com/birdsofsummer/xiaoai-crack) — ubus interface reference
