# 模型与服务（Layer 3）

[文档中心](../README.md)

按「用哪家大模型 / 语音服务」选阅读路径。安装步骤在 [设备页](../devices/)；本层只讲模型能力与密钥/构建选择。

| 主题 | 说明 |
|---|---|
| [DeepSeek](deepseek.md) | 默认开放问答、S12A 与 LX06 分流、搜索开关概览 |
| [豆包实时语音](doubao.md) | LX06 `duplex10` 全双工口令、灯效与日志 |
| [豆包部署](doubao-deploy.md) | 持久版上传、双密钥、自启动衔接 |
| [其他后端](backends.md) | MiniMax · GLM · Kimi 与 OpenAI 兼容（服务端） |
| [安装与额度](installer.md) | 持久路径上如何选模型与密钥（非 Muse） |
| [Muse](muse.md) | 占位：未合入 main，合入后补全 |

底层构建与校验仍在仓库内：`device/doubao/BUILD.md`、`device/doubao/VALIDATION.md`，[LX06 开发者构建](../../tools/lx06-route/README.md)。