# 在 LX06 上安装 Muse 第七版

这套工具适用于已安装 [duplex10 持久版](../doubao/DEPLOY.md) 的小爱音箱 Pro。首次绑定需要手机和电脑。绑定后音箱直连云端，日常使用可以关掉电脑。配好可选的邮件唤醒后，音箱可以尝试独立唤醒休眠的 Muse。

**验证范围**　[第七版在已配对的 LX06 上通过了断电恢复、插话、长聊和自动邮件唤醒](../../docs/testing/2026-12-28-lx06-muse-v7.md)。公开工具包的首次配对和安装只做了构建及离线验证，还需要另一台兼容设备做完整验收。已经绑定的音箱不要重做配对。

## 准备

1. 确认设备归你管理。型号 LX06，板号 3，固件 1.94.14，当前和下一次启动均为 boot0，根分区为只读的 `/dev/mtdblock4`。原厂小爱和已部署的豆包都要能正常工作。只有原厂系统或 DeepSeek 临时包时，请先看[部署条件](../doubao/DEPLOY.md#先核对条件)。
2. 保留原开机脚本、运行包和个人配置的私有备份，先验证恢复入口。脚本只接受与实测基线摘要相同的开机入口和运行包。自定义过这些文件时立即停止。不要使用其他人的密钥、启动文件或整机备份。
3. 按[构建说明](BUILD.md)在电脑上生成私有目录 `$HOME/lx06-muse/kit`。以下命令都从这个目录执行。需要 Python 3.12 以上版本和 OpenSSH。安装通过 SSH 标准输入传输，无需手工复制到音箱。
4. 在电脑的 `~/.ssh/config` 里给已有的维护连接设置别名 `lx06-muse`。沿用已经验证的主机地址、端口、身份文件和已固定的主机密钥。工具使用 root、批处理模式和严格主机密钥校验。首次连接请先通过可信渠道核对指纹。不要忽略指纹变化。

```sh
cd "$HOME/lx06-muse/kit"
shasum -a 256 -c SHA256SUMS
python3 -I kit.py verify
python3 -I kit.py status
```

本机校验应显示 `KIT_OK`。首次安装前应看到 `ENTRY BASE NO_STAGE` 和 `FULL_READY`。状态查询不唤醒 Muse。原维护机的早期安装包可用这套工具查询，变更继续使用[原有维护流程](dialogue/permanent/README.md)。

## 首次绑定

**在可信的室内操作。** 社区设备没有厂商身份认证。首次配对会临时暂停这台音箱的米家蓝牙网关，相关门锁远程控制、传感器和自动化可能中断或延迟。安排好其他控制方式。关闭音箱上的蓝牙音频连接，保持音箱空闲。网关未运行或已有其他蓝牙广播时，工具会停止。

1. 用手机 Muse 的同一账号在 [SDK 令牌页](https://gadgets.muse.ai/settings/sdk-tokens) 创建本机专用令牌。运行下方命令，按提示粘贴。终端不回显。完成后清空剪贴板。这一步不开广播。

```sh
python3 -I kit.py sdk
```

2. 在手机 Muse 的设备设置中打开开发者模式，临时允许社区设备。确认手机给 Muse 开放了蓝牙权限。停在设备页，靠近音箱。下面的参数仅同意这一次临时暂停。执行后保持终端开启。

```sh
python3 -I pairing/pair.py pairing --pause-gateway-once
```

3. 等终端打印 `PAIR_WINDOW` 和名称。点手机设备页的“＋”，只选终端显示的 `MuseGadgetXXXXXX`。刷新广播时可能显示成 `MuseGadget-XXXXXX`，核对后六位。确认社区设备并在手机上授权。网络选 **Use current connection**。如果出现换绑、输入 Wi-Fi 密码或升级固件提示，请停止。
4. 等手机显示已添加，终端同时显示 `PAIR_SAVED` 和 `GATEWAY_PROCESS_OK`。关闭允许社区设备，核对米家网关和依赖它的设备。网关进程运行不代表所有外设已恢复。超时或终端断开时，先等约两分钟再核对。出现 `CHECK_GATEWAY` 或 `CHECK_PHONE` 请先查对应状态，避免重复绑定。

配对程序使用音箱自己的蓝牙。安装工具只上传 `radio` 和 `probe.tgz` 到音箱新建的私有临时目录。网关恢复后清理临时文件。持久目录 `/data/lx06-muse` 保存 `sdk_token`、`identity.json` 和 `pairing.json`，文件仅 root 可读写。已有配对记录时拒绝重复配对。

## 安装和验收

音箱空闲、未静音时执行。切换会短暂停止语音服务，不重启整机。插话或按键可能让检查中止。执行过程中不要断电。

```sh
python3 -I kit.py install
python3 -I kit.py status
```

安装过程先核对或建立四键回退入口，再校验语音包、短暂停止旧语音服务并启动第七版。确认新服务就绪后才切换开机脚本。重复安装已启用的同一版本只检查状态。此工具支持从同一套工具安装的四键回退状态恢复第七版。其他开发版本无法直接覆盖。

| 在电脑上 | 音箱上的目标和用途 |
|---|---|
| `lx06-muse-keys`、`standby.sh` | `/data/lx06-muse/lx06-muse` 和 `standby.sh`，供回退时使用。原启动入口保存在同目录的 `boot.before-muse` |
| `voice/` 的 7 个文件 | 安装时生成 `/data/lx06-muse-voice-v7/voice.tar.xz`、`voice.sh`、`boot.before`、`boot.voice` |
| `kit.py` 及管理脚本 | 校验并更新 `/data/lx06-maintenance/ssh-start.sh`。每次开机校验、解包到 `/tmp/lx06-route-package` 并启动 |

正常待机应同时显示 `VOICE_AUTO_ENABLED`、`VOICE_STANDBY_READY`、`STANDBY_STOPPED` 和 `MUSE_IDLE_NO_LEASE`。其中停止的是备用四键程序。此时没有向 Muse 上传语音。

让在场人员知情。任何说出完整口令的人都可能使用你的个人账号。首次测试可先打开手机 Muse，让云端处于运行状态。说“小爱同学，打开 Muse”。绿灯亮、问候或双音结束后，让它数到二十。约 3 秒后插话问“三加五等于几”。回答后安静约 15 秒，确认绿灯熄灭。异常时按静音键。详见[日常用法](dialogue/README.md)。

## 可选的邮件唤醒

默认关闭。先验证自己的发件邮箱能唤醒自己的 Muse，且该地址已在 Muse 验证。只使用自己独占的专用邮箱。若无法接受管理员读取授权的风险，跳过本节，在云端休眠时打开手机 Muse。

当前使用 Gmail SMTP。**应用专用密码可能允许读取邮箱**。Google 为 [Gmail API 提供仅发送权限](https://developers.google.com/workspace/gmail/api/auth/scopes)，[SMTP 的 OAuth 授权范围](https://developers.google.com/workspace/gmail/imap/xoauth2-protocol)不同。第七版尚未实现 Gmail API 授权。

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

每次只执行所需命令。保持音箱空闲。需要停用邮件时，先在 Google 账号撤销对应的专用密码。趁第七版仍在运行时清除设备本地的邮件授权。

| 目的 | 命令与结果 |
|---|---|
| 清除本机邮件授权 | `python3 -I kit.py mail-disable`。只删除已验证权限的发信配置，保留配对 |
| 回退到豆包和四键待机 | `python3 -I kit.py rollback`。成功后出现 `ORIGINAL_BOOT`、`FULL_READY`。四键仍能调用个人账号 |
| 重新启用语音入口 | `python3 -I kit.py install`。复用已验证的第七版文件 |
| 移除两个 Muse 入口 | `python3 -I kit.py uninstall`。恢复保存的原启动脚本，移除匹配的程序和语音包，保留绑定及尚未删除的授权 |
| 恢复中断的服务切换 | 仅限启动入口为 `KEYS` 且遗留切换目录时，运行 `python3 -I kit.py recover`。正常待机时不要执行 |

卸载保留设备身份和账号数据。转让或报废音箱前必须在 Muse 撤销设备和令牌，在 Google 撤销邮件授权，再安全清除设备内的个人数据。不要将私有目录、原始日志或备份提交到 GitHub。

若安装中断，先执行 `status` 确认状态。闪存空间不足、机型或摘要不符时不要删除原有回退文件，也不要手动替换校验值。
