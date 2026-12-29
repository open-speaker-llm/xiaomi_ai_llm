# 在 LX06 上安装 Muse V8 纯语音版

**V8 修订 4 预览包**　只用 Muse 时先选主菜单 2，再输入服务编号 `6`。无需 DeepSeek 或豆包密钥。选好后助手只要求所选服务的凭据。添加文字模型或豆包时，安装后可用同版 `lx06-manage.run` 的菜单 10 更新对应 API Key。修订 4 只做了离线验证。

请直接使用[LX06 多模型语音助手的安装菜单](installer/README.md)。先通过 SSH 标准输入运行 `lx06-memory-check.sh`。条件满足时，只需上传一个完整包，断电验证后可从同一文件继续。空间不足时按预检建议分步操作。配对包放不下时，预检会评估能否用维护包的菜单 8 直传。下面的 Python 命令用于另一条电脑端安装路径，两种方式请择一使用。

下文的电脑端流程用于安装了[公开豆包持久版](../doubao/PUBLIC.md)的小爱音箱 Pro。使用旧版开机脚本的设备继续使用原版工具包和[原维护路径](dialogue/permanent/README.md)，请勿覆盖或换绑。首次绑定需要手机和电脑。绑定后音箱直连云端，日常使用可以关掉电脑。配好可选的邮件唤醒后，音箱可以尝试独立唤醒休眠的 Muse。

**验证范围**　[修订 3 实机记录](../../docs/testing/2026-12-29-lx06-muse-migration.md#v8-修订-3-的验证范围)覆盖音箱本机助手从空白应用目录安装、iPhone 新增配对、从 `/tmp` 重传续装和断电自启。通话使用恢复后的原绑定。尚未用新绑定完成全程验收或在 `/data` 原地续装。**自动清理待实机验证。**下方电脑端配对命令只做了离线回放。

## 已有安装

- 已装带按键客户端的 V7 公开预览版时，请使用当时保存的同版维护包。可从[旧源码及操作说明](https://github.com/open-speaker-llm/xiaomi_ai_llm/tree/0f91a7327f9be812c2c1ba8c3e2bbeb79eabb370/device/muse)核对版本。旧开机入口会检查按键文件，单独删除会影响全双工启动。
- 使用早期专用开机脚本时，继续走[原维护和回退路径](dialogue/permanent/README.md)。不要用首装工具覆盖安装，不要重复配对。
- 已装提交 `e01d1c1` 的纯语音过渡包或[原版 V8](https://github.com/open-speaker-llm/xiaomi_ai_llm/tree/71defa6ce833fef441959746b9f05b7c18fa4169/device/muse)时，请继续使用原维护包。两批程序与修订 2 的校验清单不同。
- 已装 V8 修订 1～4 时，只使用同批次工具。安装菜单、预检和本机程序的修订号要一致。停用后可复用原绑定重新启用。

## 准备

以下各节只适用于原有电脑端工具包。按需选择模型请使用[本机安装助手](installer/README.md#选择服务和准备密钥)。

1. 确认设备归你管理。型号 LX06，板号 3，固件 1.94.14，当前和下一次启动均为 boot0，根分区为只读的 `/dev/mtdblock4`。
2. 按[构建说明](BUILD.md)在电脑上生成 `$HOME/lx06-muse/kit`。按照[公开持久版首装](../doubao/PUBLIC.md#首次上传)上传共享文件、豆包和开机入口，写入自己的密钥。确认原厂小爱、豆包及开机恢复均正常。
3. 备份自己的开机配置、运行包和个人资料，确认恢复入口可用。公开版校验 `/data/lx06-voice/boot.sh` 和它管理的 `voice-start.sh`，不要求取得任何人的 SSH 启动文件。下列命令在工具包目录运行，需要 Python 3.12 以上版本和 OpenSSH。
4. 在电脑的 `~/.ssh/config` 里给已有的维护连接设置别名 `lx06-muse`。沿用已经验证的主机地址、端口、身份文件和已固定的主机密钥。工具使用 root、批处理模式和严格主机密钥校验。首次连接请先通过可信渠道核对指纹。不要忽略指纹变化。

```sh
cd "$HOME/lx06-muse/kit"
shasum -a 256 -c SHA256SUMS
python3 -I kit.py verify
python3 -I kit.py status
```

本机校验应显示 `KIT_OK`。首次安装前应看到 `ENTRY BASE NO_STAGE` 和 `FULL_READY`。状态查询不唤醒 Muse。若状态不符请停下，检查工具包与音箱的版本是否匹配。

## 首次绑定

电脑端上传公开基础包、配对和切换语音服务时使用短 SSH 引导命令。音箱先按字节读取脚本，校验 SHA-256 和语法，再从同一连接读取后续文件。请从当前源码重新生成完整工具包，保留其中的 `ssh_stream.py`。不要单独替换旧包中的脚本。

**在可信的室内操作。** 社区设备没有厂商身份认证。关闭蓝牙音频连接，保持音箱空闲。工具利用米家网关状态接口核对开关和运行状态。进程缺失不足以证明网关已关闭。查询失败、状态矛盾、配对前状态变化或已有其他蓝牙广播时停止操作，不要强制跳过检查。

1. 用手机 Muse 的同一账号在 [SDK 令牌页](https://gadgets.muse.ai/settings/sdk-tokens) 创建本机专用令牌。运行下方命令，按提示粘贴。终端不回显。完成后清空剪贴板。这一步不开广播。

```sh
python3 -I kit.py sdk
```

2. 在手机 Muse 的设备设置中打开开发者模式，临时允许社区设备。确认手机给 Muse 开放了蓝牙权限。停在设备页，靠近音箱。按网关的原有状态选择一条命令，保持终端开启。

| 原有状态 | 只运行对应的一条命令 | 结束时应看到 |
|---|---|---|
| 已关闭 | `python3 -I pairing/pair.py pairing --gateway-off`，只有确认关闭才能配对，成功、取消、超时都不启停网关 | `GATEWAY_UNCHANGED_OFF` |
| 正在运行 | `python3 -I pairing/pair.py pairing --pause-gateway-once`，仅授权此次临时暂停和恢复。相关门锁远程控制、传感器和自动化可能中断或延迟，请先安排其他控制方式 | `GATEWAY_PROCESS_OK` |
| 无法确认 | 暂停操作。遇到 `GATEWAY_UNKNOWN` 时先检查原厂状态接口。如果看到 `GATEWAY_ACTIVE`，表示已关闭的条件不成立 | 不进入配对窗口 |

3. 等终端打印 `PAIR_WINDOW` 和名称。点手机设备页的“＋”，只选终端显示的 `MuseGadgetXXXXXX`。刷新广播时可能显示成 `MuseGadget-XXXXXX`，核对后六位。iPhone 可能显示旧名称。尾号不一致时先停止授权，不要删除原设备。确认社区设备并在手机上授权。网络选 **Use current connection**。如果出现换绑、输入 Wi-Fi 密码或升级固件提示，请停止。
4. 等手机显示已添加，终端同时显示 `PAIR_SAVED` 和对应的网关结果。关闭允许社区设备，核对米家网关和依赖它的设备。网关进程运行不代表所有外设已恢复。超时或终端断开时，先等约两分钟再核对。出现 `CHECK_GATEWAY` 或 `CHECK_PHONE` 请先查对应状态，避免重复绑定。

配对程序使用音箱自己的蓝牙。安装工具只上传 `radio` 和 `probe.tgz` 到音箱新建的私有临时目录。配对结束后清理临时文件。持久目录 `/data/lx06-muse` 保存 `sdk_token`、`identity.json` 和 `pairing.json`，文件仅 root 可读写。已有配对记录时拒绝重复配对。

## 安装和验收

音箱空闲、未静音时执行。切换会短暂停止语音服务，不重启整机。插话或按键可能让检查中止。执行过程中不要断电。

```sh
python3 -I kit.py install
python3 -I kit.py status
```

安装工具先确认豆包就绪，再校验和展开全双工语音包。经机主确认后，短暂停止豆包基础服务。全双工服务就绪后才切换开机入口。切换失败时尝试恢复豆包。重复安装同一版本只检查状态。

| 在电脑上 | 音箱上的目标和用途 |
|---|---|
| `voice-start.sh` | 豆包基础入口。安装时作为 `boot.before` 保存，供停用和故障恢复使用 |
| `voice/` 的 7 个文件 | 安装时生成 `/data/lx06-muse-voice-v7/voice.tar.xz`、`voice.sh`、`boot.before`、`boot.voice` |
| `kit.py` 及管理脚本 | 只切换 `/data/lx06-voice/voice-start.sh`，保留固定的 `boot.sh`。每次开机校验、解包到 `/tmp/lx06-route-package` 并启动 |

V8 沿用内部目录 `/data/lx06-muse-voice-v7/`，以便保留已验证的启动文件。不要改名，也不要仅凭目录名选择维护包。

正常待机应同时显示 `VOICE_AUTO_ENABLED`、`VOICE_STANDBY_READY` 和 `MUSE_IDLE_NO_LEASE`。此时没有向 Muse 上传语音。

让在场人员知情。任何说出完整口令的人都可能使用你的个人账号。首次测试可先打开手机 Muse，让云端处于运行状态。说“小爱同学，打开 Muse”。绿灯亮、问候或双音结束后，让它数到二十。约 3 秒后插话问“三加五等于几”。回答后安静约 15 秒，确认绿灯熄灭。异常时按静音键。详见[日常用法](dialogue/README.md)。

### 断电与语音验收

首次安装请用本次新增的绑定完成以下验收。安排可短暂中断小爱、网关和自动化的时段。不要在切换服务或写入配置时断电。

1. 完成首次配对和安装。等安装工具退出，断开安装时的 SSH 连接。确认能用语音唤醒 Muse、插话并静默退出。
2. 确认音箱空闲。在新连接中执行 `sync`，等命令完成后断电再通电。等音箱自行启动，不从电脑手动启动语音服务。
3. 运行 `python3 -I kit.py status`，核对上面的三个标记及米家网关原状态。使用音箱安装助手时，改用维护包的菜单 1 查状态。再测试小爱报时、豆包问答和 Muse 全双工对话。修订 1 和 2 播完双音后就开启豆包收音，绿灯可以稍后显示。回答时应直接显示跑马灯。没听清提示时请按静音键。
4. 若测试卸载，确认只剩豆包入口、设备上的邮件授权已移除。只记录结果，勿公开凭据、邮箱地址或原始日志。

## 可选的邮件唤醒

默认关闭。先验证自己的发件邮箱能唤醒自己的 Muse，且该地址已在 Muse 验证。只使用自己独占的专用邮箱。若无法接受管理员读取授权的风险，跳过本节，在云端休眠时打开手机 Muse。

当前使用 Gmail SMTP。**应用专用密码可能允许读取邮箱**。Google 为 [Gmail API 提供仅发送权限](https://developers.google.com/workspace/gmail/api/auth/scopes)，[SMTP 的 OAuth 授权范围](https://developers.google.com/workspace/gmail/imap/xoauth2-protocol)不同。V8 尚未实现 Gmail API 授权。

1. 用以下命令在工具包外设置固定发件人。只输入已经验证过的 Google 账号地址。命令拒绝覆盖已有文件。这个文件只存地址。

```sh
python3 -I kit.py sender "$HOME/lx06-muse/mail-sender"
```

2. 使用该账号创建 [Google 应用专用密码](https://myaccount.google.com/apppasswords)。若页面不可用，参见 [Google 的账号说明](https://support.google.com/accounts/answer/185833?hl=zh-Hans)。不要降低账号安全设置。
3. 执行下方命令。按提示输入两次自己的 Muse 收件地址，再粘贴这台音箱专用的 16 位应用密码。不要输入 Google 登录密码。完成后清空剪贴板。

```sh
python3 -I kit.py mail "$HOME/lx06-muse/mail-sender"
python3 -I kit.py status
```

配置只验证 Gmail 登录，不发送邮件。授权保存在音箱的 `/data/lx06-muse/wake-mail.json`，权限为 0600。状态 `MAIL_PRIVATE_OK` 仅表示文件及权限正常。两次确认同一实例休眠后，音箱才在播放等待提示时尝试发送一封固定邮件。两次发信至少间隔 120 秒。等待期间不向 Muse 传送麦克风音频。详见[等待灯与接通问候](dialogue/README.md#等待灯与接通问候)。

## 停用和回退

每次只执行所需命令。保持音箱空闲。需要停用邮件时，先在 Google 账号撤销对应的专用密码。保留语音功能时使用 `mail-disable`。直接卸载时工具会清除本地邮件授权，暂时停用会保留本地授权。

| 目的 | 命令与结果 |
|---|---|
| 清除本机邮件授权 | `python3 -I kit.py mail-disable`。只删除已验证权限的发信配置，保留配对 |
| 暂时停用 Muse | `python3 -I kit.py rollback`。成功后出现 `ORIGINAL_BOOT`、`FULL_READY`。保留小爱和豆包，停止 Muse 入口 |
| 重新启用语音入口 | `python3 -I kit.py install`。复用已验证的 V8 文件 |
| 卸载 Muse | `python3 -I kit.py uninstall`。恢复豆包入口，清除音箱上的 `wake-mail.json`，移除匹配的程序和语音包。若授权文件权限、归属或链接异常，拒绝卸载 |
| 恢复中断的服务切换 | 仅限启动入口为 `BASE`、语音包完整且遗留切换目录时，运行 `python3 -I kit.py recover`。正常待机时不要执行 |

卸载保留设备身份、SDK 令牌和配对记录。清除本地授权后仍要在 Google 账号中撤销应用专用密码。转让或报废音箱前必须在 Muse 撤销设备和令牌，在 Google 撤销邮件授权，再安全清除设备内的个人数据。不要将私有目录、原始日志或备份提交到 GitHub。

若安装中断，先执行 `status` 确认状态。闪存空间不足、机型或摘要不符时不要删除原有回退文件，也不要手动替换校验值。
