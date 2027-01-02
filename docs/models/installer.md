# 选模型与额度（持久安装路径）

[模型索引](README.md) · [DeepSeek](deepseek.md) · [其他后端](backends.md) · [豆包](doubao.md)

本页说明 **main 分支上已有** 的「选哪家模型、密钥放哪、包从哪来」。  
**多模型能力来自 S12A 客户端配置 + LX06 分流包构建/安装助手**，不是未合入 main 的 Muse（见 [Muse 占位](muse.md)）。仓库 **没有** `PUBLIC.md` 一类机主文档；切勿与 PR 草稿混淆。

## 你需要准备什么

各厂商控制台申请的 **API Key**（额度与计费以厂商账单为准）。密钥只写在音箱私有文件或本机私密路径，不要提交到 Git 或 Issue。

| 服务 | 典型密钥位置（音箱） |
|---|---|
| DeepSeek | S12A：`/data/native_first.env` 内 `DEEPSEEK_API_KEY`；LX06：`/data/lx06-full/api_key` |
| MiniMax / GLM / Kimi | S12A：同名 `*_API_KEY`；LX06：`/data/lx06-full/api_key.minimax` 等 |
| 豆包实时语音 | `/data/lx06-doubao/voice.key`（与 DeepSeek 分开，[部署](doubao-deploy.md)） |

## S12A：上传客户端后选 `BACKEND`

持久路线是把仓库中的客户端与模板放到 `/data/`，在 **`/data/native_first.env`** 里选后端并写入密钥，例如 DeepSeek：

```sh
BACKEND=deepseek
LLM_PIPELINE=native
DEEPSEEK_API_KEY=sk-...
```

换 MiniMax、GLM、Kimi 时改 `BACKEND` 并填写对应密钥变量，见 [backends](backends.md) 与 [配置参考](../reference/configuration.md#选择模型后端)。步骤见 [快速上手](../getting-started/quickstart.md#s12a-部署)、设备页 [S12A](../devices/s12a.md)。首轮通过后按需配置 [自启动](../advanced/autostart.md#s12a)。

## LX06：试用助手 vs 自建持久包

| 阶段 | 做什么 | 模型选择 |
|---|---|---|
| **免编译试用** | 下载 `lx06-1.94.14-trial.zip`，在解压目录运行 `bash install.sh` | 固定 **DeepSeek**，搜索关闭；见 [试用页](../devices/lx06-trial.md) |
| **自建 RAM/持久分流包** | 在电脑用 `build_package.py` 生成 `ram-package` 或 `compact-package` | 构建参数 **`--backend deepseek|glm|kimi|minimax`**，单次只选一个；DeepSeek 可选 `--web-search auto` |
| **试用转持久** | 已有验证过的 `/data/lx06-full/` 共享运行时，加 `--shared-runtime` 构建 compact 包 | 同上，见 [从临时试用转为持久部署](../../tools/lx06-route/README.md#从临时试用转为持久部署) |

安装助手会校验机型与清单、上传包内文件、提示输入或沿用 DeepSeek 密钥；**不会**在试用路径里提供 MiniMax/GLM/Kimi 下拉菜单——换模型需用对应 `--backend` 重新构建并部署密钥文件。

持久分流与自启动见 [advanced · LX06 自启动](../advanced/autostart.md#lx06-自启动)、日常操作 [operations](../advanced/operations.md#lx06-日常操作)。

## LX06 豆包（额外密钥）

豆包不在 `--backend` 枚举里。要在同一台 LX06 上保留 DeepSeek 分流并启用全双工豆包，需 **`duplex10` 持久包** 与独立的 `voice.key`，流程见 [doubao-deploy](doubao-deploy.md)。试用 ZIP **不能** 代替该持久环境。

## 修改生效

- **S12A**：编辑 `/data/native_first.env`，空闲时按 [operations · 客户端](../advanced/operations.md) 重启。
- **LX06 分流包**：改构建参数后重新构建、校验清单并上传；仅换 DeepSeek 密钥可只替换 `api_key` 文件（须与当前包声明的后端一致）。