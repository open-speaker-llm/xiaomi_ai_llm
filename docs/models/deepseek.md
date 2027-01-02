# DeepSeek 深度推理对话

[模型索引](README.md) · [配置参考](../reference/configuration.md) · [联网搜索](../reference/configuration.md#联网搜索) · [搜索细则](../reference/native-web-search.md)

音箱直连 **DeepSeek** 处理开放问答，保留小爱家控、报时和天气等原生能力。本节只讲 DeepSeek 选型与对话相关配置；安装与维护分别见机型页，不在此重复步骤。

| 机型 | 设备指南 |
|---|---|
| 初代小米 AI 音箱（S12A） | [S12A 上手](../devices/s12a.md) |
| 小爱音箱 Pro LX06（免编译试用 / DeepSeek 分流） | [LX06 试用包](../devices/lx06-trial.md) |

豆包实时语音是独立服务，与 DeepSeek 分流并存但不共享聊天记录，见 [豆包](doubao.md)。

## 默认模型与推理风格

仓库当前默认聊天模型为 **`deepseek-flash`**（LX06 分流包与 S12A `BACKEND=deepseek` 一致）。DeepSeek 默认 **`LLM_THINKING=disabled`**，语音链路只播放回答正文，不把思考过程读出来。完整参数与覆盖项见 [选择模型后端](../reference/configuration.md#选择模型后端)。

S12A 在音箱 `/data/native_first.env` 中设置：

```sh
BACKEND=deepseek
LLM_PIPELINE=native
DEEPSEEK_API_KEY=sk-...
```

首次部署示例见 [快速上手 · S12A](../getting-started/quickstart.md#s12a-部署)。修改后端或密钥后，在音箱空闲时重启客户端，见 [修改后怎么生效](../reference/configuration.md#修改后怎么生效)。

## LX06：试用包与自建分流

| 路径 | DeepSeek 行为 |
|---|---|
| **免编译试用包** `lx06-1.94.14-trial.zip` | 直连 `deepseek-flash`，设备端 `ettsc` + EdgeTTS；**自动联网搜索为 `off`**；已启用原厂续听与 `--voice-cues` 双声接管、单声收尾 |
| **自建 / 持久分流包** | 默认 `--backend deepseek`；`duplex10` 的 DeepSeek 路径可启用按需搜索；独立包只配置一个问答模型 |

试用包不含豆包客户端；单独填语音密钥无法开启豆包。试用目录为 `/tmp/lx06-route-package`，密钥可保留在 `/data/lx06-full/api_key`。验收对话见 [快速上手 · LX06](../getting-started/quickstart.md#lx06-验收)；发布与边界见 [试用包验收](../dev/2026-12-15-lx06-trial.md)。

自行构建时，密钥放在 `/data/lx06-full/api_key`（一行纯文本 API Key）。换模型需对应密钥文件并重新构建，见 [LX06 自建分流包](../reference/configuration.md#lx06-自建分流包) 与 [构建参数](../../tools/lx06-route/README.md#搜索追问与模型选择)。

## 怎么开口问

两款机型都可用“小爱同学”唤醒首轮。S12A `boot1` 可识别“呼叫 DeepSeek”“问问 DeepSeek”或以 DeepSeek 开头的明确提问；音量或播放指令里的设备名不会误触发。

| 说法 | 效果 |
|---|---|
| 小爱同学，用一句话介绍杭州西湖 | 开放问题转入 DeepSeek（LX06 试用包验收用例） |
| 小爱同学，问问 DeepSeek，用一句话介绍西湖 | S12A 首轮验证用例 |
| 小爱同学，呼叫 DeepSeek →（绿灯后）一句话介绍杭州西湖 | 分两句点名补问，见 [LX06 上分两句问 DeepSeek](../advanced/conversation.md#lx06-上分两句问-deepseek) |
| 只说到“呼叫 DeepSeek，让他” | 启用原厂追问时等待补问，不提交模型 |

`duplex10` 上 DeepSeek 与豆包各自保留上下文，不共享记录；家控仍通过重新唤醒小爱完成。

## 联网搜索（概要）

搜索仅适用于 **`LLM_PIPELINE=native`** 且 **`BACKEND=deepseek`** 的音箱直连路径；可选 `server` 链路不包含此能力。

| 场景 | `LLM_WEB_SEARCH` / 构建 |
|---|---|
| S12A 默认（`native_first.env.example`） | `auto`：结合会话判断是否调用 DeepSeek Search / Fetch |
| LX06 免编译试用包 | 关闭（包内固定） |
| LX06 自建包 | 构建时加 `--backend deepseek --web-search auto` 启用；改为 `off` 并重新构建可关闭 |

高层开关与超时、重试、垫话等完整表格见 **[联网搜索](../reference/configuration.md#联网搜索)**。语义规则、并行规划与失败兜底见 **[DeepSeek 联网搜索](../reference/native-web-search.md)**。不要在本页重复整张参数表。

按需搜索与点名补问的实测范围见 [LX06 parity](../dev/2026-12-13-lx06-parity.md)。

## 会话与提示音

- 默认保留最近 **6** 轮完整问答对（`LLM_HISTORY_TURNS=6`），配置见 [会话与可选组件](../reference/configuration.md#会话与可选组件)。
- LX06 试用 / 自建包启用 `--voice-cues` 时：接管双声、回答结束单声收尾；续听规则见 [逐步完善对话](../advanced/conversation.md)。
- 系统提示默认要求口语、完整句子，不使用 Markdown（`LLM_SYSTEM_PROMPT`）。

## 相关链接

- [配置参考 · LX06 分流包](../reference/configuration.md#lx06-分流包)
- [原生优先 · 识别之后交给谁](../concepts/native-first.md)
- [持久安装与后端切换](installer.md)（多模型构建路径，非 Muse）