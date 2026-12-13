<a id="小米-ai-音箱-llm-助手"></a>

# 小爱音箱 × DeepSeek

**开灯、报时，还是喊“小爱同学”。** 问一句“小爱同学，用一句话介绍杭州西湖”，音箱响两声，绿灯亮起，DeepSeek 接话。等收尾音播完，直接追问 **“那什么时候去最好？”**

[▶ 看双机实拍 · 1:55](https://www.bilibili.com/video/BV12eCfzKECQ/)　[选我的音箱](#选择音箱)　[查配置与排障](docs/README.md#按任务查找)　[常见问题](docs/faq.md)　[English](README_en.md)

[![点击播放第 5 期。白色初代小米 AI 音箱 S12A 和黑色小爱音箱 Pro LX06 并排，Pro 顶部亮起绿灯。](docs/assets/bilibili-lx06.jpg)](https://www.bilibili.com/video/BV12eCfzKECQ/)

小米 AI 音箱 LLM 助手在音箱上运行。它保留小爱原有的唤醒、识别和家电控制，把符合规则的问题交给大模型。上面是小爱音箱 Pro 启用提示音和追问后的对话示例。[接管提示音 WAV](asset/route-beep/dongdong_523.wav) · [看原理图](docs/concepts/native-first.md#2-把主线连起来) · [查实测记录](docs/status.md)

<a id="硬件与风险声明"></a>
<a id="开始之前先确认适用范围"></a>
<a id="实测范围与接入条件"></a>

## 选择音箱

先看机身型号，再[核对固件和启动分区](docs/reference/hardware.md)。第一次使用先问“小爱同学，现在几点了”，记住原厂报时的声音。安装后用同一句话做对照。

| 手里的音箱 | 实测版本 | 从这里开始 |
|---|---|---|
| **初代小米 AI 音箱** · S12A（MDZ-25-DA） | `1.54.8 / boot0` 或 `1.76.54 / boot1` | [还不能 SSH 登录](docs/getting-started/bringup.md#s12a) · [已有 SSH，部署客户端](docs/getting-started/quickstart.md#s12a-部署) |
| **小爱音箱 Pro** · LX06 | `1.94.14 / boot0`，板号 `3` | [核对 SSH、恢复入口和四份构建材料](docs/getting-started/bringup.md#lx06) · [试用分流包](docs/getting-started/quickstart.md#lx06-部署) |

> [!IMPORTANT]
> 仅在自有或获授权的设备上操作。拆机、写系统分区可能导致无法启动或保修失效。没有备份和恢复途径时请停在核对步骤。其他机型或固件未经验证，不能照搬命令。[风险与隐私](#开源与法律免责声明)

<a id="哪些在音箱上哪些在云端"></a>
<a id="服务端能力"></a>
<a id="当前边界"></a>

**需要联网，也需要自己的模型 API 密钥。** 小米云负责识别，模型服务生成文字，在线语音合成（TTS）把文字读出来。模型和搜索可能产生费用。[数据去向](docs/faq.md#offline) · [费用](docs/faq.md#cost)

**电脑能关吗？** LX06 验证包可以。S12A 模板默认用电脑合成语音。想关掉电脑，请选[音箱直连模型和设备端 TTS](docs/getting-started/quickstart.md#2-选好回答的声音从哪里来)，追问使用小米识别。

<a id="从哪里开始读"></a>
<a id="快速启动已完成部署时"></a>
<a id="文档导航"></a>

## 已经装好了

| 要做什么 | 直接打开 |
|---|---|
| 查运行状态、看日志、停用 | [S12A 客户端](docs/runbooks/operations.md#s12a) · [S12A 只读诊断](docs/reference/diagnostics.md#在音箱上运行) · [LX06 包管理器](docs/runbooks/operations.md#lx06-日常操作) |
| 换模型、声音或提示音 | [S12A 模型和密钥](docs/reference/configuration.md#选择模型后端) · [音色](docs/reference/configuration.md#再选文字怎样变成声音) · [提示音](docs/reference/configuration.md#转-llm-提示音) · [LX06 包配置](docs/reference/configuration.md#lx06-分流包) |
| 追问、停顿续说、开机运行 | [按固件选追问方式](docs/getting-started/conversation.md) · [配置自启动](docs/runbooks/autostart.md) |
| 出了问题 | [S12A 按症状排查](docs/runbooks/troubleshooting.md#s12a) · [LX06 从 FULL_READY 查起](docs/runbooks/troubleshooting.md#lx06-排障) |

[文档中心](docs/README.md) · [按关键词查文档](https://open-speaker-llm.github.io/xiaomi_ai_llm/#find) · [术语表](docs/concepts/glossary.md) · [从串口到原生优先的故事](docs/history/journey.md)

<a id="用起来是什么样"></a>
<a id="工作原理"></a>
<a id="首轮停顿续说"></a>

## 谁来回答，什么时候接着问

- **问时间、开灯**。小爱处理常见指令。两款音箱判断开放问题的依据不同，同一句话可能由不同的一方回答。[分流规则](docs/concepts/native-first.md#4-识别之后交给谁回答)
- **查新闻**。S12A 直连 DeepSeek 时默认自动判断是否[联网搜索](docs/reference/native-web-search.md)。LX06 验证包关闭搜索。S12A 还可以配置 GLM、Kimi、MiniMax 或其他 OpenAI 兼容接口。
- **追问“那下雨天呢？”** LX06 和 S12A `boot1` 启用实时追问和提示音后，等单声结束再说。S12A `boot0` 先录音，再交给小米识别。保持安静可退出。[追问与停顿续说](docs/getting-started/conversation.md)
- **回答还在播**。S12A 有边播边开灯的实测记录。语音停止正在播放的大模型回答尚未实现。全天稳定性仍待验证。[能力边界](docs/status.md#仍需明确的边界)

## 视频系列

| 想看什么 | 实机视频 | 对应文档 |
|---|---|---|
| 两代音箱怎么用 | [05 · 小爱音箱 Pro 接上 DeepSeek](https://www.bilibili.com/video/BV12eCfzKECQ/) · 1:55 | [LX06 验收](docs/getting-started/quickstart.md#lx06-验收) |
| 听声音分辨谁在回答 | [04 · 两声接管，一声收尾](https://www.bilibili.com/video/BV16W4E6XEtv/) · 3:57 | [灯效和声音](docs/concepts/native-first.md#状态反馈) |
| 播新闻时还能开灯吗 | [03 · 联网搜新闻，播报中开灯](https://www.bilibili.com/video/BV1bu4u6GEEL/) · 1:40 | [并行唤醒实测](docs/history/2026-09-09-parallel-wake-reference.md) |
| 为什么能保留小爱 | [02 · 直连大模型的原理](https://www.bilibili.com/video/BV1Vzja69ELB/) | [一次对话的过程](docs/concepts/native-first.md) |
| 初代音箱能做什么 | [01 · 小爱答不上来，DeepSeek 接话](https://www.bilibili.com/video/BV1ShjG6tEVz/) | [S12A 验收](docs/getting-started/quickstart.md#5-按顺序完成三条验证) |

<a id="实机展示"></a>

<details>
<summary>展开实机动图和绿灯特写</summary>

| 初代小米 AI 音箱（S12A） | 小爱音箱 Pro（LX06） |
|:---:|:---:|
| <img src="docs/assets/demo-native-vs-llm.gif" alt="S12A 开灯、问 DeepSeek 并免唤醒追问" width="162"> | [<img src="docs/assets/lx06-deepseek-green.jpg" alt="小爱音箱 Pro（LX06）切到 DeepSeek 时亮绿灯" width="418">](https://www.bilibili.com/video/BV12eCfzKECQ/) |
| [S12A 上手](docs/getting-started/quickstart.md#s12a-部署) | [LX06 上手](docs/getting-started/quickstart.md#lx06-部署) |

</details>

[YouTube 演示](https://www.youtube.com/watch?v=1R8bhbN42KE) · [项目网站](https://open-speaker-llm.github.io/xiaomi_ai_llm/) · [English FAQ](docs/faq_en.md)

<a id="仓库结构"></a>
<a id="测试"></a>
<a id="与同类项目对比"></a>
<a id="从-mi-gpt--open-xiaoai-迁移过来"></a>

## 一起完善它

想读源码，从[客户端](device/native_first_client.sh)、[分流包](tools/lx06-route/README.md)和[组件索引](docs/README.md#读源码和验证改动)入手。从 mi-gpt 或 open-xiaoai 过来，可以先看[三种接入路线](docs/concepts/comparison.md)。

遇到问题时，先[查已有 Issue](https://github.com/open-speaker-llm/xiaomi_ai_llm/issues)，再按[反馈清单](docs/runbooks/troubleshooting.md#反馈问题)提供机型、固件和脱敏现象。欢迎报告错链、补充测试结果。

如果这个项目让你的旧音箱重新派上了用场，欢迎点一下仓库右上角的 **Star**。想跟进新机型适配，可以在 **Watch** 里选择想接收的通知。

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

本仓库**自有代码**采用 [MIT 许可证](LICENSE)。分发时请保留版权与许可声明。

第三方项目和依赖沿用各自的许可证。`device/ettsc/src/gec_v2.rs` 适用 LGPL-3.0-only，见 [EdgeTTS 许可说明](device/ettsc/NOTICE.edge-tts.md)。

## 相关项目

感谢以下项目提供的思路和实践经验。

- [open-xiaoai](https://github.com/idootop/open-xiaoai) —— 小爱音箱接入大模型的先行项目，自启动 `/data/init.sh` 方案来源
- [duhow/xiaoai-patch](https://github.com/duhow/xiaoai-patch) —— squashfs 解包/注入/写回路线参考
- [open-lx01](https://github.com/jialeicui/open-lx01) —— rootfs 只读、`/data` 可写的结论印证
- [xiaoai-crack](https://github.com/birdsofsummer/xiaoai-crack) —— ubus 接口调用参考
