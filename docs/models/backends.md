# 其他模型后端（MiniMax · GLM · Kimi）

[模型索引](README.md) · [配置详解](../reference/configuration.md#选择模型后端)

本页是 Layer-3 入口：在 **DeepSeek 以外** 选 MiniMax、GLM、Kimi，或通过高级项对接 OpenAI 兼容接口。参数默认值、思考模式与密钥变量以 **[配置参考 · 选择模型后端](../reference/configuration.md#选择模型后端)** 为唯一详细来源，此处不重复整张表。

## S12A：切换 `BACKEND`

在音箱 `/data/native_first.env` 填入对应厂商密钥，再改 **`BACKEND`** 一项：

| `BACKEND` | 默认模型 | 设备端密钥变量 |
|---|---|---|
| `deepseek` | `deepseek-flash` | `DEEPSEEK_API_KEY` |
| `minimax` | `MiniMax-M2.7` | `MINIMAX_API_KEY` |
| `glm` | `glm-5.3-flash` | `GLM_API_KEY` |
| `kimi` | `kimi-k2.6` | `KIMI_API_KEY` |

`LLM_API_BASE`、`LLM_MODEL`、`LLM_API_KEY` 为非空时优先于上表；仅改 `BACKEND` 前请确认没有遗留通用覆盖项。  
推理呈现：DeepSeek 默认关闭思考播报；GLM 为 `LLM_REASONING_EFFORT=low`；MiniMax 分离思考内容；Kimi 使用非思考模式。详见配置页。

修改后空闲时重启客户端：[修改后怎么生效](../reference/configuration.md#修改后怎么生效)。首次安装见 [快速上手 · S12A](../getting-started/quickstart.md#s12a-部署) 与 [S12A 设备页](../devices/s12a.md)。

**联网搜索** 当前仅对 native **DeepSeek** 生效；MiniMax / GLM / Kimi 不走 DeepSeek Search 路径。

## LX06：构建时选一个后端

独立分流包 **只配置一个问答模型**。构建时使用单个 `--backend`：

| 构建参数 | 包内模型 | 设备密钥文件 | 验证范围 |
|---|---|---|---|
| `--backend deepseek`（默认） | `deepseek-flash` | `/data/lx06-full/api_key` | [设备联网与文本问答](../dev/2026-12-13-lx06-parity.md) |
| `--backend glm` | `glm-5.3-flash` | `/data/lx06-full/api_key.glm` | 构建与配置校验 |
| `--backend kimi` | `kimi-k2.6` | `/data/lx06-full/api_key.kimi` | 构建与配置校验 |
| `--backend minimax` | `MiniMax-M2.7` | `/data/lx06-full/api_key.minimax` | 构建与配置校验 |

换后端需准备对应密钥并 [重新构建](../../tools/lx06-route/README.md#搜索追问与模型选择)。构建器拒绝不支持的组合（例如非 DeepSeek 后端加 `--web-search auto`）。

密钥上传目标示例见 [开发者构建 · 临时启动](../../tools/lx06-route/README.md#临时启动与恢复)（DeepSeek 用 `api_key`，其他模型用 `api_key.glm` / `.kimi` / `.minimax`）。

## 可选电脑服务端

仓库 `config.yaml` 与 `.env` 还可配置 Claude、OpenAI 等，供 **`LLM_PIPELINE=server`** 使用。音箱显式 `BACKEND` 优先于服务端默认，两边需一致。见 [服务端说明](../reference/server.md) 与配置参考中的服务端段落。

## 与豆包、安装路径的关系

- **豆包实时语音** 不是 `BACKEND` 切换项，使用独立的 `voice.key` 与 `duplex10` 包，见 [豆包](doubao.md)。
- **多模型持久分流** 指 S12A 的 `BACKEND` 与 LX06 的 `--backend` 构建/安装流程，见 [安装与额度](installer.md)。这与未合入 main 的 Muse 无关。