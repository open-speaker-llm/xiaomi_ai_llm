# 豆包实时语音（LX06）

[模型索引](README.md) · [部署与密钥](doubao-deploy.md) · [构建和测试](../../device/doubao/BUILD.md) · [实机验证](../../device/doubao/VALIDATION.md)

**说“小爱同学，呼叫豆包”，听到双音就能聊。** 只唤醒一次。豆包回答时可以直接插话，换个问法或补充条件。说“退出豆包”结束。

`duplex10` 在小爱音箱 Pro LX06 上实测，板号 `3`、固件 `1.94.14`、启动分区 `boot0`。它保留小爱的家控、报时和 DeepSeek 分流。只有两条完整口令会启动豆包。豆包和 DeepSeek 各自保留当前对话的上下文，不共享聊天记录。

全双工行为（等待与播放共用 WebSocket、插话取消旧回答、退出口令与告别判定等）以源码与构建说明为准，详见 [全双工和退出规则](../../device/doubao/BUILD.md#全双工和退出规则)。

## 先看你装的是哪个版本

| 当前情况 | 下一步 |
| --- | --- |
| 还是原厂系统 | 从 [LX06 机型与维护](../devices/lx06.md) 或 [首次接入](../getting-started/bringup.md#lx06) 开始 |
| 下载了 `lx06-1.94.14-trial.zip` | 这是 [DeepSeek 临时试用包](../devices/lx06-trial.md)。它不含豆包客户端，单独填入语音密钥也无法开启豆包 |
| 想从源码构建 | [本地测试](../../device/doubao/BUILD.md#本地回归测试)无需密钥或音箱。设备部署还需匹配的共享运行文件、固件验证材料和原有维护入口，详见[部署条件](doubao-deploy.md) |
| 已装 `duplex10` | 按下面的口令使用。音箱通过 Wi-Fi 直连豆包，无需电脑常驻或自建中转服务器 |

## 开始对话

请先让在场人员知情同意。小米原厂助手负责唤醒和识别启动口令。进入会话后，音箱会把原厂音频通道提供的声音发送给豆包，**等待说话和播放普通回答时也会收音**。声音可能来自旁人。豆包客户端不在音箱上保存录音或对话原文。

| 操作 | 音箱的响应 |
| --- | --- |
| 说“小爱同学，打开豆包”或“小爱同学，呼叫豆包” | 绿灯常亮，响两声短提示音。启动口令和第一个问题要分开说 |
| 听到双音就提问 | 双音播放期间已开始收音。持续说话没有固定的单轮时限 |
| 回答时直接插话 | 绿灯旋转时仍能说话。检测到新的说话事件后，音箱停止旧回答，接收新问题 |
| 继续追问 | 普通回答结束后绿灯恢复常亮。直接说话，无需唤醒词或追问提示音 |
| 说一次“退出豆包” | 识别到完整口令后立即结束，释放豆包灯效。也可以说“知道了，退出豆包” |

回答音量跟随系统媒体音量。原厂提示和静音灯效优先。

## 结束对话

- **豆包明确告别时**，例如“好的，再见”或“好的，先退出”，音箱确认是本轮告别后就停止向豆包发送声音。告别语播放时绿灯仍可旋转，播完后熄灭。无需再说第二次。继续对话需要重新唤醒。
- **没有新语音活动时**，音箱在等待阶段约 15 秒后自动退出。正常播放期间不会因这一时限切断回答。
- **要立即停止收音时**，按静音键。重新唤醒小爱也会结束豆包会话。

退出判定依赖识别结果和当前回复的完整文字。引用、翻译“再见”或说“不要退出豆包”通常不会结束会话。近音匹配也有误判风险。单独说“推出豆包”“推出豆宝”“退出都包”或“退出淘宝”会被当作退出豆包，不会操作其他应用。

<a id="确认会话已关闭"></a>

## 确认会话已关闭

在音箱的 SSH 终端执行以下只读命令。若绿灯一直常亮且无法退出，先按静音键。

```sh
sh /data/lx06-route/manager.sh status | grep -x FULL_READY
grep -E '^DOUBAO_(READY|CHIME|LED|BARGE|ASR_WATCH|ASR_FINAL|EXIT_CONFIRM|FAREWELL|DUPLEX_END|SESSION_CLOSE|FAILED)|followup cleared sequence=duplex|LX06-DOUBAO.*(aborted|exit=)' /tmp/lx06-full/run/client.log | tail -40
pidof doubao-voice
ls /tmp/native_followup/ | grep -E '^(duplex[.-]|doubao-.*\.sock$)'
```

正常待机时管理器输出 `FULL_READY`，最后两条命令无输出。确认语音退出时，检查同一会话内的结束原因、灯效释放和服务端确认。单看 `exit=0` 或 `farewell=true` 无法区分口令退出与超时退出。

| 记录 | 含义 |
| --- | --- |
| `DOUBAO_BARGE` | 插话触发旧回答取消 |
| `DOUBAO_ASR_FINAL command=exit` | 最终结果命中完整口令、确认语后的口令或当前语句的近音口令 |
| `DOUBAO_ASR_WATCH outcome=stable_exit` | 最终结果未到，完整口令已稳定且检测到停顿 |
| `DOUBAO_FAREWELL capture_stopped` | 已停止向豆包发送声音，等待本轮告别播放结束 |
| `DOUBAO_DUPLEX_END reason=exit` | 语音退出或明确告别。其他原因包括 `silence`、`mute`、`wake` |
| `followup cleared sequence=duplex` | 已释放豆包灯效 |
| `DOUBAO_SESSION_CLOSE acknowledged=true` | 本地已释放声音通道，服务端已确认关闭 |

## 用量和文件

待机时豆包客户端不运行。会话中的等待、播放期间的收音和打断前已生成的内容均可能产生用量。在音箱上可查看最近的服务端统计。

```sh
grep '^DOUBAO_USAGE ' /tmp/lx06-full/run/client.log | tail -10
```

`total` 是单次响应的总 token 数。`cached_in` 已计入输入。缺失分项显示为 `-`。部分响应可能没有用量记录，日志也会轮转。实际扣减以火山引擎账单为准。

| 音箱路径 | 用途 |
| --- | --- |
| `/data/lx06-route/` | 分流助手、豆包客户端和版本清单 |
| `/data/lx06-maintenance/ssh-start.sh` | 实测设备的开机入口，校验并启动管理器。其他设备沿用自己的维护入口 |
| `/data/lx06-full/` | 共享运行文件及原助手配置 |
| `/data/lx06-doubao/voice.key` | 豆包语音密钥。目录权限 700，文件权限 600，归 root 所有 |
| `/tmp/lx06-full/run/client.log` | 运行日志，重启后清空 |

DeepSeek 密钥仍在 `/data/lx06-full/api_key`，与豆包语音密钥分开存放，见 [部署](doubao-deploy.md#准备两份独立的密钥)。

## 常见问题

| 现象 | 先检查什么 |
| --- | --- |
| 说了“呼叫豆包”却没有双音 | 先确认装的是豆包版。把口令和问题分开说。若日志出现 `[LX06-DOUBAO] aborted`，核对[程序、密钥、权限和共享文件](doubao-deploy.md)，再查 `DOUBAO_FAILED` |
| 回答结束还亮绿灯 | 常亮表示仍在收音。要结束就说“退出豆包”。若听到告别后仍在等你说话，按静音键，再查 `DOUBAO_DUPLEX_END` |
| 想给小爱下家控命令 | 重新唤醒“小爱同学”，再说原厂指令。需要继续与豆包聊天时重新说启动口令 |

报告问题时，只提供版本、现象和相关状态行。请勿上传密钥、录音、完整日志或设备备份。