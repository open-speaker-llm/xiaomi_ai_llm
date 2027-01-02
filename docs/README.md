<a id="文档导航"></a>
<a id="文档导读"></a>

# 小爱音箱文档中心

[项目首页](../README.md) · [第一次接入](#第一次接入) · [按任务查找](#按任务查找) · [看懂原理](#看懂原理) · [读源码和验证改动](#读源码和验证改动) · [SSH 别名](#文档约定) · [English FAQ](faq_en.md)

知道症状或参数名时，按 `⌘ F` 或 `Ctrl F` 搜本页。也可以[打开网站搜索](https://open-speaker-llm.github.io/xiaomi_ai_llm/#find)。要确认一个功能在哪台真机上测过，直接查[能力对照表](status.md#双系统能力对照)。

<a id="推荐阅读路径"></a>
<a id="把音箱用起来"></a>

## 第一次接入

**先听原厂报时，再验证模型回答，最后加追问和自启动。** 每次只改一项。下面两列分别对应不同的硬件，沿自己那一列向下读。

**原厂 LX06** 先看[首次接入文字教程（草稿）](https://github.com/open-speaker-llm/xiaomi_ai_llm/blob/b2dc6f83eb03882f9cc7f7def5002b42a9d1acd8/docs/getting-started/lx06-first-access.md)。这条路线需要拆机。教程说明自行编写辅助脚本的要求，不附成品接入工具、镜像、固件或密钥。

**已具备授权和维护入口的 LX06** 可直接看第 3 步。[快装预览 3](getting-started/lx06-quick.md)支持续装和卸载，尚未发布。

| 阶段 | 初代小米 AI 音箱 · S12A | 小爱音箱 Pro · LX06 |
|---|---|---|
| 1　确认能否接入 | [MDZ-25-DA 和两套固件](reference/hardware.md#s12a) · [S12 差异](reference/s12-model-comparison.md) | [1.94.14、板号 3、boot0](reference/hardware.md#lx06) · [1.94.13 只读比对](getting-started/bringup.md#lx06-compare) |
| 2　准备维护入口 | [串口、恢复与 SSH](getting-started/bringup.md#s12a) | [原厂机准备](getting-started/bringup.md#lx06) · [首次 root 与跨重启 SSH（文字流程，无随附脚本）](getting-started/lx06-first-access.md) |
| 3　第一次安装 | [上传四个文件，选语音合成方式](getting-started/quickstart.md#s12a-部署) | [三模型快装预览（未发布）](getting-started/lx06-quick.md) · [Windows USB 检查与备份还原](getting-started/lx06-usb.md) · [接 DeepSeek（免编译试用包）](getting-started/quickstart.md#lx06-部署) · [接豆包（需持久版）](../device/doubao/DEPLOY.md) |
| 4　开口验证 | [原厂报时、天气和模型问答](getting-started/quickstart.md#5-按顺序完成三条验证) | [DeepSeek：报时、西湖和两次追问](getting-started/quickstart.md#lx06-验收) · [豆包口令](../device/doubao/README.md) |
| 5　日常使用 | [选追问方式](getting-started/conversation.md) · [检查自启动](runbooks/autostart.md#s12a) | [停止试用](runbooks/operations.md#lx06-停止) · [持久部署](runbooks/autostart.md#lx06-自启动) |

[电脑能关吗](faq.md#always-on) · [能否离线](faq.md#offline) · [需要什么工具](reference/hardware.md#开始前应具备什么) · [费用](faq.md#cost) · [风险与隐私](../README.md#开源与法律免责声明)

<a id="按问题查找"></a>

## 按任务查找

### 查状态和日志

| 要做什么 | 入口和识别标记 |
|---|---|
| LX06 按需搜索与点名补问 | [分两句问 DeepSeek](getting-started/conversation.md#lx06-上分两句问-deepseek) · [实测范围](testing/2026-12-13-lx06-parity.md) |
| LX06 呼叫豆包、插话和退出 | [口令与灯效](../device/doubao/README.md) · [部署条件和语音密钥](../device/doubao/DEPLOY.md) · [确认已退出](../device/doubao/README.md#确认会话已关闭) |
| LX06 查运行包、日志或停止 | [临时包与持久包](runbooks/operations.md#lx06-日常操作) · `FULL_READY` / `RESTORED` |
| LX06 没接管、没出声、不能追问 | [逐段排查](runbooks/troubleshooting.md#lx06-排障) · `LX06-ROUTE-RECEIVED` / `LX06-ROUTE-POST` / `LX06-FOLLOWUP` |
| S12A 检查配置和安装，不重启 | [运行 speaker_doctor](reference/diagnostics.md#在音箱上运行) · [读退出码](reference/diagnostics.md#读懂结果) · `DOCTOR_SUMMARY` |
| S12A 查进程、看日志、停止或重启 | [状态](runbooks/operations.md#s12a) · [客户端](runbooks/operations.md#客户端) · `HOOK` / `IDLE` |
| S12A 查已安装的追问与判停组件 | [native_asr](runbooks/operations.md#boot1-原生连续追问) · [native_endpoint](runbooks/operations.md#boot1-首轮本地判停) · `healthy` / `ENDPOINT_READY` |
| 第一句慢 | [S12A 分段计时](reference/diagnostics.md#m03-分段计时) · `LATENCY` / [LX06 请求计时](runbooks/operations.md#lx06-日常操作) · `final_to_post_ms` |
| 复现问题，准备反馈 | [哪些信息可以公开](runbooks/troubleshooting.md#反馈问题) |

### 改模型、声音和对话

| 要改什么 | 去哪里改 |
|---|---|
| LX06 的密钥、提示音、追问 | [分流包配置](reference/configuration.md#lx06-分流包) · [构建参数](../tools/lx06-route/README.md#构建) |
| S12A 换 DeepSeek、GLM、Kimi、MiniMax 或兼容接口 | [BACKEND 与 LLM_API_BASE](reference/configuration.md#选择模型后端) · [重启生效](reference/configuration.md#修改后怎么生效) |
| S12A 联网搜索、失败后如何回答 | [LLM_WEB_SEARCH 与 LLM_WEB_FALLBACK](reference/configuration.md#联网搜索) · [来源和失败处理](reference/native-web-search.md#回答来源和失败) |
| S12A 换音色、改用电脑合成语音 | [TTS_ENGINE 与 DEVICE_TTS_VOICE](reference/configuration.md#再选文字怎样变成声音) · [启动 tts-only](reference/server.md#准备与启动) · [健康检查](reference/server.md#确认服务可用) |
| S12A 调整“咚咚”、结束音、搜索垫话 | [LLM_ROUTE_BEEP 与 LLM_END_BEEP](reference/configuration.md#转-llm-提示音) · [LLM_WEB_FILLER](reference/configuration.md#联网搜索) |
| S12A 结束追问、换话题、保留上下文 | [FOLLOWUP_EXIT_ENABLED](reference/configuration.md#用结束语退出追问) · [FOLLOWUP_RESET_ENABLED](reference/configuration.md#在追问中换话题) · [LLM_HISTORY_TURNS](reference/configuration.md#native-历史缓存的范围) |

### 排查 S12A 常见问题

| 现象 | 先检查 |
|---|---|
| `Connection refused`、重启后 SSH 不通 | [当前分区](runbooks/troubleshooting.md#ssh-连接被拒绝或启动分区改变) · [双系统与 OTA](runbooks/owner-maintenance.md) |
| 唤醒后没反应、只听到“欸” | [启动检查](runbooks/troubleshooting.md#2-启动后没反应) · [原厂结果](runbooks/troubleshooting.md#3-有欸但没有动作) |
| 没说完就停，或没有接着听 | [首轮截断](runbooks/troubleshooting.md#首轮提前截断或启用判停后没有回答) · [追问失败](runbooks/troubleshooting.md#8-追问失败或续听时响起欸) |
| 小爱答对了却转模型、先说“还在学习中” | [分流误判](runbooks/troubleshooting.md#4-原生成功却转了-llm) · [失败提示拦截](runbooks/troubleshooting.md#5-原生不支持时听到还在学习中) |
| 有文字没声音、EdgeTTS 403、音量跳变 | [TTS 故障](runbooks/troubleshooting.md#9-tts-路线排障) · [音量映射](runbooks/troubleshooting.md#7-llm-音量忽大忽小) |

<a id="先建立全貌"></a>
<a id="理解它为什么这样工作"></a>

## 看懂原理

1. **一句话怎么走完**。先看[对话流程图](concepts/native-first.md#2-把主线连起来)。语音识别（ASR）把声音变成字，分流规则决定谁回答，语音合成（TTS）把回答读出来。
2. **为什么没说完就停**。看[首轮收音](concepts/native-first.md#首轮收音与结果提交)和[追问窗口](concepts/native-first.md#6-回答之后怎样继续聊)。语音活动检测（VAD）判断是否还有人声。
3. **为什么换系统后又要验收**。读[S12A 启动和分区](concepts/boot-and-partitions.md#2-分区各自保存什么)。两套系统共用 `/data`，各自运行不同的语音服务。
4. **为什么选原生优先**。先看[本项目特点](faq.md#compare)，再读[项目故事](history/journey.md)。术语不熟时随时查[词表](concepts/glossary.md)。

## 读源码和验证改动

| 从哪个环节入手 | 实现、构建与验证 |
|---|---|
| 客户端和可选服务端 | [主脚本](../device/native_first_client.sh) · [协议模块与内嵌校验](reference/native-protocol.md) · [服务端接口](reference/server.md#常用接口) |
| LX06 豆包全双工 | [源码、构建与回归](../device/doubao/BUILD.md) · [duplex10 实机记录](../device/doubao/VALIDATION.md) |
| LX06 原厂分流 | [构建与校验](../tools/lx06-route/README.md) · [双机回归](testing/2026-12-11-lx06-route-regression.md) |
| S12A 原生语音 | [失败提示拦截](../device/aivs_guard/README.md) · [实时追问](../device/native_asr/README.md) · [首轮判停](../device/native_endpoint/README.md) · [离线预检](../device/native_endpoint/RELEASE.md) |
| 合成与播放 | [ettsc](../device/ettsc/README.md) · [Dirac](../device/dirac/README.md) |
| S12A 固件维护 | [boot0 SSH](runbooks/boot0-ssh.md) · [boot1 SSH](runbooks/boot1-ssh.md) · [切换与恢复](runbooks/operations.md#切换系统) |
| 验证一次修改 | [自动化测试](../TESTING.md) · [人工用例](../tests/manual_native_first_cases.md) · [逐版测试索引](testing/README.md) |
| 查当前结论和历史依据 | [当前状态](status.md) · [历史专题](history/README.md) · [原始快照](archive/2026-06-07-pre-doc-reorg/README_ARCHIVE.md) |
| 了解未来方向 | [产品与架构路线](plans/2026-10-30-product-architecture-roadmap.md) · [功能审查](plans/2026-10-30-functional-review.md) |

查“现在能用什么”先看状态页。历史记录保留当时的版本和结论。规划中的能力需有实现和验证记录后，才能列为已验证。

## 文档约定

文中的 IP、串口名都是示例；执行前替换成自己的值。**开发机命令**在仓库根目录执行，**音箱命令**在 SSH 登录后执行。各步骤会说明运行位置。

| 项 | 示例值 | 说明 |
|---|---|---|
| 音箱 IP | `192.168.8.152` | 在路由器中确认实际地址 |
| 可选服务端 IP | `192.168.8.150` | 仅选择相应 server 路线时使用 |
| 服务端端口 | `8080` | 配置默认值；启动器读取 `server.port`，自定义时同步调整客户端地址 |
| Mac 串口设备 | `/dev/tty.usbserial-3120` | 用 `ls /dev/tty.*` 查实际名称 |

**LX06** 沿用已有的地址、端口和认证方式，见[首次接入](getting-started/bringup.md#lx06)和[试用包说明](getting-started/quickstart.md#lx06-部署)。

**S12A** 教程使用 `ssh xiaomi`。在电脑的 `~/.ssh/config` 中添加下面的配置。首次连接时核对音箱身份。

```text
Host xiaomi
    HostName 192.168.8.152
    User root
    HostKeyAlgorithms +ssh-rsa
    PubkeyAcceptedKeyTypes +ssh-rsa
```

不使用别名时，等价命令是：

```sh
ssh -o HostKeyAlgorithms=+ssh-rsa -o PubkeyAcceptedKeyTypes=+ssh-rsa root@192.168.8.152
```

SSH 与镜像写入手册保留完整命令，便于在救援环境查阅。型号、分区和校验值必须按实际设备核对。

## 文档怎样继续维护

面向 AI 助手的简短规则见根目录 [AGENTS.md](../AGENTS.md)。[项目网站](https://open-speaker-llm.github.io/xiaomi_ai_llm/)由本目录的静态页面提供。修改[中文 FAQ](faq.md) 或 [English FAQ](faq_en.md) 后，在仓库根目录运行 `python3 tools/build_pages_faq.py`，生成中英文 HTML 和 `llms-full.txt`。保留问题标题前的锚点，并用 `python3 tools/build_pages_faq.py --check` 检查生成文件。新增主题时同步检查网站入口、`find.js` 的搜索词和 `llms.txt`。

| 内容 | 唯一主要维护位置 |
|---|---|
| 项目定位和阅读入口 | 根目录 `README.md` |
| 当前能力、验收日期、剩余边界 | `docs/status.md` |
| 第一次安装与验证顺序 | `docs/getting-started/` |
| 机制与设计理由 | `docs/concepts/` |
| 日常动作、故障诊断与恢复 | `docs/runbooks/` |
| 硬件、配置和服务端接口 | `docs/reference/` |
| 组件构建、ABI、安装基线、回滚限制 | 对应 `device/*/README.md` |
| 某次实验的事实、反例和证据 | `docs/history/`；原始快照保留在 `docs/archive/` |

新增能力时，先修改它所属的说明，再更新状态页和必要的入口链接。不要把同一段验收日志追加到首页、教程、架构和运维各处。历史记录保留当时的结论，后续变化由状态页指向新的证据；测试数量必须注明对应版本，不能跨版本累加。
