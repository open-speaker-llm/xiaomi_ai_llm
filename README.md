<a id="小米-ai-音箱-llm-助手"></a>

# 小爱音箱直连 DeepSeek 和豆包实时语音

<p>
  <img src="docs/assets/logo-deepseek.svg" height="18" alt="">&nbsp;DeepSeek
  &nbsp;&nbsp;·&nbsp;&nbsp;
  <img src="docs/assets/logo-doubao.png" height="18" alt="">&nbsp;豆包
</p>

**“小爱同学，呼叫豆包。”** 小爱音箱 Pro 听到双音后，就能像打电话一样全双工聊天，随时插话。说“退出豆包”，再喊小爱，家控照常。

**初代 S12A 和 Pro 都能直连 DeepSeek。** 配置好设备直连后，电脑可以关机，无需中转主机；小爱继续管唤醒、报时和家控。识别、模型和语音合成仍需联网。

[支持的音箱](#支持的音箱) · [使用场景](#使用场景) · [查配置与排障](docs/README.md#按任务查找) · [常见问题](docs/faq.md) · [项目网站](https://open-speaker-llm.github.io/xiaomi_ai_llm/) · [English](README_en.md)

<table>
  <tr>
    <td width="50%" align="center">
      <a href="https://www.bilibili.com/video/BV18hS3zsEMN/">▶ Pro · 呼叫豆包随时插话 · 4:41</a>
    </td>
    <td width="50%" align="center">
      <a href="https://www.bilibili.com/video/BV1bu4u6GEEL/">▶ 初代 S12A · 边播新闻边开灯 · 1:40</a>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <a href="https://www.bilibili.com/video/BV18hS3zsEMN/"><img src="docs/assets/bilibili-lx06-doubao.jpg" width="100%" alt="小爱音箱 Pro 亮绿灯，屏幕上显示豆包图标"></a>
    </td>
    <td width="50%" align="center">
      <a href="https://www.bilibili.com/video/BV1bu4u6GEEL/"><img src="docs/assets/bilibili-news-demo.jpg" width="100%" alt="初代小米 AI 音箱和亮起的台灯"></a>
    </td>
  </tr>
</table>

<a id="用起来是什么样"></a>
<a id="工作原理"></a>
<a id="首轮停顿续说"></a>
<a id="六个使用场景"></a>

<a id="谁来回答什么时候接着问"></a>

## 使用场景

| 你说或做什么 | 音箱怎样回应 |
|---|---|
| **“小爱同学，呼叫豆包”** | LX06 听到双音后即可提问；回答中途可插话。说“退出豆包”回到小爱。[口令与灯效](device/doubao/README.md) |
| **照常喊“小爱同学”** | 小爱负责报时和家控。符合[分流规则](docs/concepts/native-first.md#4-识别之后交给谁回答)的开放问题自动交给大模型，无需另喊口令。 |
| **关掉电脑** | LX06 验证包直接访问模型和在线语音服务。S12A 需[配置模型直连和设备端语音合成](docs/faq.md#always-on)，追问用小米识别。 |
| **“最近三天有什么 AI 新闻？”** | S12A 直连 DeepSeek 时会[按问题和上下文决定是否搜索](docs/reference/native-web-search.md)。近期新闻查日期和来源，介绍西湖可以直接答。 |
| **新闻播到一半，喊“小爱同学，开灯”** | S12A `boot1` [实测开关灯时播报仍在继续](docs/history/2026-09-09-parallel-wake-reference.md#验证)。这台初代音箱暂不支持语音打断 DeepSeek 播报。 |
| **听完西湖介绍，接着问“那什么时候去最好？”** | 开启追问后可直接接着聊。DeepSeek 分流在 LX06 和 S12A `boot1` 上实时收音，启用提示音时等单声播完再说。S12A `boot0` 先录音再送小米识别。[选择追问方式](docs/getting-started/conversation.md) |

LX06 的 DeepSeek 试用包关闭自动搜索和首轮本地判停。Pro 持久版的 DeepSeek 分流支持按需搜索和点名补问。[机型和实测范围](docs/status.md) · [分流原理图](docs/concepts/native-first.md#2-把主线连起来) · [接管提示音 WAV](asset/route-beep/dongdong_523.wav)

<a id="硬件与风险声明"></a>
<a id="开始之前先确认适用范围"></a>
<a id="实测范围与接入条件"></a>
<a id="选择音箱"></a>

## 支持的音箱

先看机身型号，再[核对固件和启动分区](docs/reference/hardware.md)。第一次使用先问“小爱同学，现在几点了”，记住原厂报时的声音。安装后用同一句话做对照。

| 手里的音箱 | 实测版本 | 从这里开始 |
|---|---|---|
| **初代小米 AI 音箱** · S12A（MDZ-25-DA） | `1.54.8 / boot0` 或 `1.76.54 / boot1` | [还不能 SSH 登录](docs/getting-started/bringup.md#s12a) · [已有 SSH，部署客户端](docs/getting-started/quickstart.md#s12a-部署) |
| **S12（社区实测）** · 系统代号 S12 | `1.74.18 / boot1`（黑板） | [与 S12A 的差异与边界](docs/reference/s12-model-comparison.md) |
| **小爱音箱 Pro** · LX06 | `1.94.14 / boot0`，板号 `3` | [原厂机首次接入（文字教程草稿）](https://github.com/open-speaker-llm/xiaomi_ai_llm/blob/b2dc6f83eb03882f9cc7f7def5002b42a9d1acd8/docs/getting-started/lx06-first-access.md) · [主板照片与接入条件](docs/getting-started/bringup.md#lx06) · [接 DeepSeek（免编译试用包）](docs/getting-started/quickstart.md#lx06-部署) · [接豆包实时语音（需持久版运行环境）](device/doubao/DEPLOY.md) · [DeepSeek 构建](tools/lx06-route/README.md#构建) |

**[LX06 快速安装预览](docs/getting-started/lx06-quick.md)** 支持在 Mac 或 Windows 上选择 DeepSeek、豆包实时语音、Muse。仅限已有授权 SSH 和指定开机入口的设备。[Windows USB 检查与备份说明](docs/getting-started/lx06-usb.md)可帮助核对驱动和本地备份。安装或卸载中断后，先运行 `quick.py status` 查看恢复提示。快装包尚未发布，不能用于首次开通 SSH。断电恢复待实机验证。

**LX06 已有 root SSH？** 固件 `1.94.14`、板号 `3`、`boot0` 的机主可[下载免编译试用包](https://github.com/open-speaker-llm/xiaomi_ai_llm/releases/tag/lx06-1.94.14-trial.1)，按[安装步骤](docs/getting-started/quickstart.md#lx06-部署)先做只读检查。无需收集四份构建材料。试用包重启后失效，且**不含豆包客户端**。

**要用“呼叫豆包”？** 需要匹配的持久版运行环境与独立的豆包语音 API Key，见[部署条件](device/doubao/DEPLOY.md)和[口令说明](device/doubao/README.md)。DeepSeek 试用包不含豆包。

**固件是 `1.94.13`？** 请保留原版本。这个包不支持该固件。已有 SSH 的机主可自愿参与[只读比对](docs/getting-started/bringup.md#lx06-compare)。

**原厂 LX06 首次接入需拆机。** 文字教程列出接入步骤，说明自写辅助脚本的要求。项目不分发首次接入的成品工具、镜像、固件或密钥。

> [!IMPORTANT]
> 仅在自有或获授权的设备上操作。拆机、写系统分区可能导致无法启动或保修失效。没有备份和恢复途径时请停在核对步骤。其他机型或固件未经验证，不能照搬命令。[风险与隐私](#开源与法律免责声明)

<a id="哪些在音箱上哪些在云端"></a>
<a id="服务端能力"></a>
<a id="当前边界"></a>

**需要自己的模型 API 密钥。** 模型和搜索可能产生费用。S12A 模板默认由电脑合成语音，要关机请选[方案 A](docs/getting-started/quickstart.md#方案-a--电脑可以关机)。[数据去向](docs/faq.md#offline) · [费用](docs/faq.md#cost)

<a id="从哪里开始读"></a>
<a id="快速启动已完成部署时"></a>
<a id="文档导航"></a>
<a id="与同类项目对比"></a>
<a id="从-mi-gpt--open-xiaoai-迁移过来"></a>

## 已经装好了

| 要做什么 | 直接打开 |
|---|---|
| 查运行状态、看日志、停用 | [S12A 客户端](docs/runbooks/operations.md#s12a) · [S12A 只读诊断](docs/reference/diagnostics.md#在音箱上运行) · [LX06 包管理器](docs/runbooks/operations.md#lx06-日常操作) |
| 换模型、声音或提示音 | [S12A 模型和密钥](docs/reference/configuration.md#选择模型后端) · [音色](docs/reference/configuration.md#再选文字怎样变成声音) · [提示音](docs/reference/configuration.md#转-llm-提示音) · [LX06 包配置](docs/reference/configuration.md#lx06-分流包) |
| 追问、停顿续说、开机运行 | [按固件选追问方式](docs/getting-started/conversation.md) · [配置自启动](docs/runbooks/autostart.md) |
| 出了问题 | [S12A 按症状排查](docs/runbooks/troubleshooting.md#s12a) · [LX06 从 FULL_READY 查起](docs/runbooks/troubleshooting.md#lx06-排障) |

本项目把客户端直接跑在音箱上：免中转电脑/Docker，保留小爱原生唤醒与家控。S12A 也能[切换到 GLM、Kimi、MiniMax 或其他 OpenAI 兼容接口](docs/reference/configuration.md#选择模型后端)。

[文档中心](docs/README.md) · [按关键词查文档](https://open-speaker-llm.github.io/xiaomi_ai_llm/#find) · [术语表](docs/concepts/glossary.md) · [从串口到原生优先的故事](docs/history/journey.md)

## 视频系列

| 想看什么 | 实机视频 | 对应文档 |
|---|---|---|
| 喊一声就能随时插话 | [06 · 小爱音箱 Pro 接入豆包](https://www.bilibili.com/video/BV18hS3zsEMN/) · 4:41 | [豆包口令](device/doubao/README.md) · [部署条件](device/doubao/DEPLOY.md) |
| 两代音箱怎么用 | [05 · 小爱音箱 Pro 接上 DeepSeek](https://www.bilibili.com/video/BV12eCfzKECQ/) · 4:37 | [LX06 验收](docs/getting-started/quickstart.md#lx06-验收) |
| 听声音分辨谁在回答 | [04 · 两声接管，一声收尾](https://www.bilibili.com/video/BV16W4E6XEtv/) · 3:57 | [灯效和声音](docs/concepts/native-first.md#状态反馈) |
| 播新闻时还能开灯吗 | [03 · 联网搜新闻，播报中开灯](https://www.bilibili.com/video/BV1bu4u6GEEL/) · 1:40 | [并行唤醒实测](docs/history/2026-09-09-parallel-wake-reference.md) |
| 为什么能保留小爱 | [02 · 直连大模型的原理](https://www.bilibili.com/video/BV1Vzja69ELB/) | [一次对话的过程](docs/concepts/native-first.md) |
| 初代音箱能做什么 | [01 · 小爱答不上来，DeepSeek 接话](https://www.bilibili.com/video/BV1ShjG6tEVz/) | [S12A 验收](docs/getting-started/quickstart.md#5-按顺序完成三条验证) |

<a id="实机展示"></a>

[YouTube 演示](https://www.youtube.com/watch?v=1R8bhbN42KE) · [项目网站](https://open-speaker-llm.github.io/xiaomi_ai_llm/) · [English FAQ](docs/faq_en.md)

<a id="仓库结构"></a>
<a id="测试"></a>

## 一起完善它

想读源码，从[客户端](device/native_first_client.sh)、[分流包](tools/lx06-route/README.md)和[组件索引](docs/README.md#读源码和验证改动)入手。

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

感谢以下参考项目提供的思路和实践经验。

- [open-xiaoai](https://github.com/idootop/open-xiaoai) —— 小爱音箱接入大模型的先行项目，自启动 `/data/init.sh` 方案来源
- [duhow/xiaoai-patch](https://github.com/duhow/xiaoai-patch) —— squashfs 解包/注入/写回路线参考
- [open-lx01](https://github.com/jialeicui/open-lx01) —— rootfs 只读、`/data` 可写的结论印证
- [xiaoai-crack](https://github.com/birdsofsummer/xiaoai-crack) —— ubus 接口调用参考
