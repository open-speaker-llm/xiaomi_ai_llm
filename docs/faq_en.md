# FAQ

[简体中文](faq.md) · [Project README](../README_en.md)

[Models](#models) · [SSH](#hardware) · [LX06 installer preview](#lx06-quick) · [LX06 trial](#lx06-trial) · [Doubao](#doubao) · [Offline use](#offline) · [Computer](#always-on) · [Native commands](#native) · [Models and search](#llm) · [Audio cues](#audio-feedback) · [Follow-ups](#followup) · [Project traits](#compare) · [Cost](#cost) · [Risks and license](#license)

[Watch a demo](../README_en.md#video-series) · Troubleshooting in Chinese for [S12A](runbooks/troubleshooting.md#s12a) and [LX06](runbooks/troubleshooting.md#lx06-排障)

<a id="models"></a>

## Which speaker models are supported?

| Tested speaker | Firmware |
|---|---|
| Original Xiaomi AI Speaker (S12A, MDZ-25-DA) | `boot0` `1.54.8`, `boot1` `1.76.54` |
| S12 (community-tested, hardware id S12) | `boot1` `1.74.18` (blackboard); see [differences vs S12A](reference/s12-model-comparison.md) |
| XiaoAI Speaker Pro (LX06) | `boot0` `1.94.14`, board `3` |

Check the model and firmware before choosing the installation path. [Hardware and preparation](reference/hardware.md) · [On-device results](status.md)

<a id="hardware"></a>

## Do I have to solder or flash the speaker?

S12A has a JST UART connector. To establish SSH, follow the wiring guide for a USB-TTL adapter and an SH1.0 to 2.54 mm 3-pin cable. Use 115200 8N1 and follow the guide for the active system. Confirm your backup and recovery access before writing a system partition. [S12A bring-up](getting-started/bringup.md)

The tested [stock LX06 setup](getting-started/bringup.md#lx06) requires opening the case to reach the internal Micro-USB port. The written guide describes what your own helper scripts must do. The project does not supply ready-to-run first-access tools, images, firmware or keys. The trial does not enable SSH or flash firmware.

<a id="lx06-quick"></a>

## Can I select DeepSeek, Doubao and Muse on Windows or Mac?

The [LX06 installer preview](getting-started/lx06-quick.md) supports individual services and combinations. With authorized SSH and a supported startup script, run one checksum command and one installation command. Muse also requires approval on your phone. You can remove one service and keep the others.

After an interruption, run `quick.py status`. Resume a partial installation or follow the prompt to run `quick.py recover`. Recovery reverses an unfinished removal or clears files left after a completed removal. Restart an idle speaker if the installer reports leftover temporary files. A saved Muse pairing still needs phone approval. Check the phone before pairing again.

The preview is unpublished. First SSH access and independent recovery on stock speakers remain unavailable. There is no verified command count from factory settings to the first answer. Windows can [check the USB driver and verify local backups](getting-started/lx06-usb.md). Restoring the partition requires a compatible Mac and separate tools. Use `quick.py status` for startup errors. See the [device checklist](testing/lx06-quick-validation.md) for cold starts and restoration.

<a id="lx06-trial"></a>

## I have SSH on LX06. Do I need the four build files?

No. On `1.94.14`, board `3`, `boot0`, [download the trial ZIP](https://github.com/open-speaker-llm/xiaomi_ai_llm/releases/tag/lx06-1.94.14-trial.1) and [check your speaker](getting-started/quickstart.md#lx06-部署). Maintainers use `verified-result.json` and `target-probe.log` to verify the build. The ZIP includes `ettsc` and `xzdec`.

**On `1.94.13`, keep your current firmware.** This trial does not support it. If you have SSH, you can share a [read-only comparison](getting-started/bringup.md#lx06-compare). Please keep firmware and private logs on your device.

<a id="doubao"></a>

## Can I talk to Doubao on the LX06 Pro like a phone call?

On an LX06 running `duplex10`, say “小爱同学，打开豆包” or “小爱同学，呼叫豆包”. Start speaking at the double chime. You can interrupt a reply. Say “退出豆包” to end the call. DeepSeek routing remains available.

Get everyone’s consent first. During a session the speaker streams audio directly to Doubao, including while waiting for a question or playing a regular reply. Press mute to stop capture immediately.

[Doubao source](../device/doubao/README.md) requires a matching persistent runtime and a separate Doubao Voice API key. The downloadable DeepSeek trial does not include Doubao. [Deployment requirements](../device/doubao/DEPLOY.md) · [Device tests](../device/doubao/VALIDATION.md)

<a id="offline"></a>

## Does the speaker run the LLM? Does it work offline?

The speaker runs the client that routes questions and plays audio. **Speech recognition, model answers and online speech synthesis need internet access.**

- Xiaomi's cloud handles speech recognition, home controls and XiaoAI's answers. Optional Silero VAD on S12A `boot1` detects when you stop speaking in the first turn. Xiaomi still transcribes your speech.
- The model runs on your provider's servers. The speaker calls it directly by default. On S12A, `LLM_PIPELINE=server` routes the call through a service you run.
- EdgeTTS uses Microsoft's online speech service. The LX06 package calls it directly. S12A can call it from the speaker or a computer and can try XiaoAI's voice if synthesis fails.

<a id="always-on"></a>

## Does a computer or NAS have to stay on?

The verified LX06 package calls DeepSeek and EdgeTTS from the speaker and uses Xiaomi for follow-up recognition. A computer is used for installation and maintenance. The settings below apply to S12A.

You need a computer to deploy, copy files, and change configuration. You do not necessarily need one for everyday conversation.

Conversation does not depend on an always-on computer or NAS when all of these are true:

- `LLM_PIPELINE=native` (this is the client default when the variable is unset)
- `TTS_ENGINE=device` (on-speaker `ettsc` calls EdgeTTS directly)
- follow-up recognition uses Xiaomi's service

Model calls and speech synthesis then leave from the speaker. Recognition still uses Xiaomi's cloud.

In [`device/native_first.env.example`](../device/native_first.env.example), `TTS_ENGINE` is `server`. If the variable is unset, the client also falls back to `server`. The example address is `http://192.168.8.150:8080`. Leave that default in place and the TTS service has to be up while the speaker answers. With `LLM_PIPELINE=server`, the optional FastAPI service has to keep running and it calls the model and synthesizes speech. An older boot1 follow-up path sends audio to a Mac for recognition; that path also needs the computer on.


<a id="native"></a>

## Do lights, weather, and the other native features still work?

XiaoAI keeps time announcements, lights, and common smart-home commands. Both LX06 and S12A can hand matching open questions to the model after the usual wake word.

- LX06 checks the final recognition text. It checks common native commands before matching open-question patterns. Unmatched utterances stay with XiaoAI.
- S12A boot0 uses fields and failure text in the native result.
- S12A boot1 can hand off automatically on a matching native failure message. Naming DeepSeek also gives a direct route.

S12A has an on-device test for native control during LLM playback. On LX06, a new wake word during follow-up listening returned control to XiaoAI and played a time announcement. [How routing works](concepts/native-first.md) · [On-device results](status.md)

<a id="llm"></a>

## Which LLMs are supported, how do I switch, and is there web search?

The LX06 trial uses DeepSeek with automatic web search turned off. On `duplex10`, DeepSeek searches on demand and waits for a question if you say only the model name. For custom builds, [choose the backend and search mode at build time](../tools/lx06-route/README.md#搜索追问与模型选择). The settings below apply to S12A. [Configuration](reference/configuration.md)

On the direct-from-speaker path, set `BACKEND` in `/data/native_first.env` on the device and restart the client when it is idle. Defaults in the current script:

| `BACKEND` | Default model when not overridden |
|---|---|
| `deepseek` (also the default if unset) | `deepseek-flash` |
| `glm` | `glm-5.3-flash` |
| `kimi` | `kimi-k2.6` |
| `minimax` | `MiniMax-M2.7` |

Nonempty values for `LLM_API_BASE`, `LLM_MODEL` and `LLM_API_KEY` override the respective defaults. Check for old values before switching. On S12A `boot1`, saying “问问 DeepSeek” with a complete question can [trigger the configured model](reference/configuration.md#选择模型后端). Switching providers requires a configuration change.

Use the overrides for other OpenAI-compatible endpoints. Local models such as Ollama are untested. The optional server has additional Claude and OpenAI settings in [config.yaml](../config.yaml) for `LLM_PIPELINE=server`.

On S12A with direct DeepSeek access, `LLM_WEB_SEARCH=auto` adds a decision request per turn. If the question needs live information, the speaker calls Search or Fetch. Set it to `off` to disable the decision and search. Other backends and the `server` pipeline skip this feature.

**What if search fails?** The default `LLM_WEB_FALLBACK=answer` asks the model to disclose that it could not verify live information and answer what it can. Set it to `fail` for a fixed failure message. Authentication or balance errors during the decision step trigger a specific warning. [Error handling and logs](reference/native-web-search.md#回答来源和失败)

<a id="audio-feedback"></a>

## How do I know the LLM is answering, and when it has finished?

On LX06 with DeepSeek cues enabled, two sounds and a green light signal handoff. The light becomes a green chase during playback. After the complete answer, the native light effect returns and a single sound plays before follow-up listening starts. [On-device results](status.md#已有验证证据)

On S12A with on-device streaming and [audio cues](https://github.com/open-speaker-llm/xiaomi_ai_llm/pull/17) enabled, “dong-dong” and the green takeover light signal routing to the LLM. Web search first says “搜索中，请稍等。” (Searching, please wait). The green light rotates when the first filler or answer audio starts playing.

A single “dong” after the complete answer signals that the turn has finished. With the S12A boot1 real-time follow-up component installed and enabled, listening resumes after the end cue, with a steady green light; you can continue without the wake word. Do not rely on an end cue after playback failure or a new wake interrupting the turn. Firmware-managed `native_multirounds` skips the end cue.

See [configuration](reference/configuration.md) for supported paths and controls: `LLM_ROUTE_BEEP` for the route cue, `LLM_END_BEEP` for the end cue, and `LLM_WEB_FILLER` for the search filler (empty disables it). Suppression of the native “欸” follow-up prompt is separate from the new “dong-dong” cue.

<a id="followup"></a>

## Can I ask follow-ups without the wake word, and how does that end?

In a [Doubao session](#doubao) you can interrupt a reply without waiting for a cue. DeepSeek on LX06 boot0 uses live Xiaomi recognition with the matching package and follow-up enabled. Wait until the end cue finishes before speaking. The deployed LX06 profile enables spoken exit phrases. The S12A example leaves them off. That exit behavior is still pending a dedicated on-device test. [Follow-up setup](getting-started/conversation.md)

With the matching component installed and enabled, S12A boot1 can listen again after the answer and keep the same context. The words still come from Xiaomi's cloud. A steady green light means it is ready for the next utterance. Native VAD decides when speech has stopped. After the end cue, real-time follow-up uses `FOLLOWUP_TIMEOUT` (8 seconds by default) as the listening turn’s timeout limit. Native VAD or a session-end event may stop listening earlier; it is not a guaranteed full 8-second wait. Without the end-cue path, `NATIVE_ASR_LISTEN_TIMEOUT` (20 seconds by default) is the whole-turn safety timeout. Staying quiet ends the session.

S12A boot0 records on the speaker, then sends the audio file to Xiaomi for recognition. A contextual follow-up has passed on-device testing.

When `FOLLOWUP_EXIT_ENABLED=1`, the client ends a follow-up session if you say one of these five phrases by itself.

**结束对话, 退出对话, 停止对话, 不聊了, 退下**

Leading and trailing space and trailing `。！？.!?` are allowed. The match applies to these phrases during follow-up listening.

Saying “小爱同学” again during follow-up hands the turn back to XiaoAI. Details: [exit phrases](reference/configuration.md#用结束语退出追问).

<a id="compare"></a>

## What makes this project different?

The client runs on the speaker: no relay PC or Docker. Xiaomi’s wake word, recognition and home controls stay. Direct mode calls the model and speech services from the speaker. Installation requires SSH and matching firmware. The LX06 DeepSeek trial includes its speech client and decoder; Doubao realtime voice needs a matching persistent runtime. [Check hardware](reference/hardware.md) · [Acknowledgements](../README_en.md#acknowledgements)

<a id="cost"></a>

## What does it cost?

The model provider bills for API calls. Automatic web search can add decision, search and page retrieval requests. Check your provider's pricing. [Disable search](reference/native-web-search.md#关闭与维护)

The on-speaker EdgeTTS client requires no separate speech synthesis key. Recognition and device control still use the speaker's Xiaomi services.

<a id="license"></a>

## What are the risks, and what license is this?

Code written in this repository is [MIT](../LICENSE). MIT does not cover third-party dependencies. [`device/ettsc/src/gec_v2.rs`](../device/ettsc/NOTICE.edge-tts.md) is LGPL-3.0-only, as that directory's notice says. The repository MIT license does not cover that file.

This is not an official Xiaomi or XiaoAI project, and it is not affiliated with, endorsed by, or representing them. The names only identify the hardware. Use it only on a device you own or are allowed to modify. Opening the case, enabling SSH, or writing system partitions can brick the device, lose data, void the warranty, or conflict with terms of service. Xiaomi handles recognition and device controls. The model and speech synthesis services may receive routed questions and text for playback. Avoid sensitive content.
