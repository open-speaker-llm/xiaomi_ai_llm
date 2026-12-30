# LX06 安装帮助

[首次登录](#首次登录) · [校验安装包](#检查安装包) · [选择模型](#模型选择) · [预检结果](#预检结果) · [开机续装](#开机与续装) · [配对异常](#配对异常) · [维护](#维护菜单)

## 首次登录

**先判断自己属于哪种情况。**

| 目前的情况 | 下一步 |
|---|---|
| 已经能用 root 登录 | 沿用原来的登录方式，直接回到快速安装 |
| 有音箱的 SSH 地址、端口和登录凭据 | 看下面的登录命令 |
| 维护方可以在音箱登记你的公钥 | 看[准备专用密钥](#准备专用密钥) |
| 只有原厂音箱和小爱音箱 App | 只能[核对固件](#核对固件)，先不要上传安装包 |

### 登录命令

电脑与音箱连到同一个局域网，在路由器设备列表中核对音箱 IP。

在电脑终端输入下面的命令，换成自己的端口和 IP。

```sh
ssh -p 22 root@192.0.2.10
```

1. 首次连接时，通过可信渠道核对音箱主机指纹，一致后才输入 `yes`。
2. 按提示使用已有的 SSH 密码或私钥登录。
3. 输入 `id -u`，看到 `0` 表示已进入音箱的 root 终端。
4. 输入 `exit` 回到电脑，再做安装预检。

使用默认端口 22 时，把快速安装里的 `lx06-test` 全部换成音箱 IP 即可。其他端口请用[SSH 别名](#设置-ssh-别名)。

### 核对固件

音箱底部看型号，小爱音箱 App 中看固件。安装要求 LX06、`1.94.14`、板号 3、当前和下次启动均为 `boot0`、只读根分区。

[SSH 工具](https://github.com/open-speaker-llm/xiaomi_ai_llm/tree/main/tools/lx06-ssh-setup)需单独获取，已能登录的机主可跳过。下载 [main 源码 ZIP](https://github.com/open-speaker-llm/xiaomi_ai_llm/archive/refs/heads/main.zip)，解压后进入 `tools/lx06-ssh-setup`。以下命令在电脑上执行，需 Python 3.9 及以上和 OpenSSH。

把型号和固件换成实际读数，再离线核对。

```sh
python3 lx06_ssh.py check --model LX06 --firmware 1.94.14
```

`outside` 表示不适用，`incomplete` 表示信息不全，`declared-match` 只表示所填信息匹配。不要猜填板号或启动槽。

**SSH 工具和 V8 安装包都不能开启原厂机的 SSH。** 没有授权维护入口时请停在这里，保留原固件。

### 准备专用密钥

未下载工具时，先看[核对固件](#核对固件)。在 SSH 工具目录逐步操作。示例把这台音箱的密钥目录命名为 `desk`。

1. 在电脑运行 `python3 lx06_ssh.py init --name desk`，按提示给私钥设口令。
2. 只把 `~/.lx06-ssh/desk/owner.pub` 交给授权维护方登记，私钥 `owner` 留在电脑。
3. 确认音箱已启用 SSH，取得实际 IP、端口和**音箱主机公钥**，另行核对其 SHA256 指纹。
4. 将音箱主机公钥保存为 `$HOME/lx06-local/speaker_host.pub`，按提示固定音箱身份。

```sh
printf '音箱 IP '
read -r SPEAKER_HOST
printf 'SSH 端口 '
read -r SPEAKER_PORT
printf '独立核实的主机指纹，含 SHA256 前缀 '
read -r SPEAKER_FP
python3 lx06_ssh.py bind --name desk --host "$SPEAKER_HOST" --port "$SPEAKER_PORT" \
  --host-key "$HOME/lx06-local/speaker_host.pub" --fingerprint "$SPEAKER_FP"
```

5. 在电脑执行 `python3 lx06_ssh.py verify --name desk`，看到 `VERIFY_OK` 后再继续。

`verify` 只做只读验证，完成后仍在电脑终端。`desk` 是密钥目录名，不会自动变成 SSH 别名。

### 设置 SSH 别名

用上面的专用密钥时，把这段配置放到电脑 `~/.ssh/config` 的 `Host *` 之前，替换 IP、端口和实际目录名。已有同名配置时先核对，避免覆盖。

```sshconfig
Host lx06-test
    HostName 192.0.2.10
    Port 22
    User root
    IdentityFile ~/.lx06-ssh/desk/owner
    IdentitiesOnly yes
    UserKnownHostsFile ~/.lx06-ssh/desk/known_hosts
    GlobalKnownHostsFile /dev/null
    StrictHostKeyChecking yes
    UpdateHostKeys no
    ForwardAgent no
```

使用原有凭据、只需指定端口时，只填前四行并按[登录命令](#登录命令)核对主机指纹。

在电脑执行 `ssh root@lx06-test`，登录后用 `id -u` 检查身份，再用 `exit` 返回电脑。预检、上传和登录都可沿用这个别名。

连接失败时核对地址、端口和授权。主机指纹变化时停止，勿关闭校验。[SSH 工具说明](https://github.com/open-speaker-llm/xiaomi_ai_llm/blob/main/tools/lx06-ssh-setup/README.md)提供旧设备的兼容检查。

## 检查安装包

从可信来源取得同批次 ZIP 和校验文件，在电脑执行以下命令，任一步失败就停止。

```sh
shasum -a 256 -c lx06-multimodel-persistent-v8-preview.zip.sha256
unzip lx06-multimodel-persistent-v8-preview.zip
cd lx06-multimodel-persistent-v8-preview
shasum -a 256 -c SHA256SUMS
```

目录已存在、权限不符或摘要不一致时先停止，勿覆盖已有文件。每批使用空目录解压。预检和菜单均应显示“持久安装版 V8 修订 4”。已装旧版时使用原批次工具和备份，勿直接覆盖或重复配对。

## 模型选择

主菜单选 `2` 后，再输入下表的服务编号。**主菜单的 6 是卸载。**

| 编号 | 服务 | 准备什么 |
|---|---|---|
| 1 | DeepSeek | DeepSeek API Key |
| 2 | MiniMax | MiniMax 国内开放平台 API Key |
| 3 | GLM | 智谱开放平台 API Key |
| 4 | Kimi | 月之暗面国内开放平台 API Key |
| 5 | 豆包 | 火山引擎实时语音 API Key |
| 6 | Muse | [同账号的设备专用 SDK 令牌](https://gadgets.muse.ai/settings/sdk-tokens)和手机授权 |

连续输入编号，不加空格、不重复。`6` 只装 Muse，`56` 装豆包和 Muse，`413` 装三个文字模型并默认用 Kimi。

- 第一个文字模型处理未点名且需要转给大模型的问题，没选文字模型就保留小爱问答。
- 输入 `BASE` 后固定选择，续装只补缺少的密钥。
- 按提示逐项确认 `KEY`，隐藏输入两遍对应的 API Key。Muse 在 `SDK` 提示后只输入一次令牌。
- 设备管理员能读取密钥。不要把密钥写进命令或日志，用完清空剪贴板。

**不装 Muse** 时，只需用下节的 `base` 预检并安装 `lx06-base.run`，完成开机设置后结束，不操作蓝牙和网关。

## 预检结果

快速安装第 1 步只检查空间，不上传安装包。按最后的建议选择上传位置。程序装在 `/data`，安装完成后重启无需再上传。

| 预检建议 | 如何继续 |
|---|---|
| 完整包放 `/tmp`（优先） | 按快速安装第 2、3 步操作，断电后需重新上传 |
| 完整包放 `/data` | 只把第 2、3 步中的 `/tmp/lx06-setup` 换成 `/data/lx06-setup`，断电后复用原包 |
| 分步安装 | 按下表顺序，每次只上传一个包到 `/tmp/lx06-setup/` |
| 选 8 直传 | 基础服务就绪后，按[直传配对](#直传配对)操作 |
| 暂缓上传或无法确认余量 | 停止安装，勿删除旧备份或停用原厂服务 |

### 分步安装

每步只保留当前安装文件，开始前先预检。下列命令中的 `base` 可换成 `pair`、`direct` 或 `voice`。

```sh
ssh -T -o StrictHostKeyChecking=yes root@lx06-test 'sh -s -- base' < lx06-memory-check.sh
```

| 阶段 | 文件 | 菜单 |
|---|---|---|
| 基础服务 | `lx06-base.run` | 2，完成后验证开机 |
| 手机配对 | `lx06-pair.run` | 2，已有绑定则跳过 |
| 全双工语音 | `lx06-voice.run` | 2，确认 `INSTALL` |
| 后续维护 | `lx06-manage.run` | 见[维护菜单](#维护菜单) |

### 上传到临时目录

以下用维护包举例，安装其他包时替换文件名。目录只建一次，已存在时先确认归 root 所有、权限为 700，勿覆盖不明文件。

在电脑的解压目录中逐行执行。

```sh
ssh root@lx06-test 'mkdir -m 700 /tmp/lx06-setup'
scp -O lx06-manage.run root@lx06-test:/tmp/lx06-setup/
ssh root@lx06-test
```

在音箱终端逐行执行，先核对 `SHA256SUMS` 中同名文件的摘要，再运行最后一行。

```sh
cd /tmp/lx06-setup
chmod 600 lx06-manage.run
sha256sum lx06-manage.run
sh ./lx06-manage.run
```

## 开机与续装

1. 在 `READY` 提示处直接回车，等助手退出后再操作。
2. 在已有开机机制中设置 `/data` 挂载后由 root 执行一次 `sh /data/lx06-voice/boot.sh`，不要另启 `manager.sh`。
3. 问“小爱同学，现在几点？”，确认音箱正常报时。
4. 仅在可短暂中断网关和自动化时，等音箱空闲，在音箱终端执行 `sync`，完成后再断电重启。
5. 重新登录后核对小爱报时、网关和已选服务，按下表继续。

| 上次用的包 | 这次怎么做 |
|---|---|
| `/tmp` 的完整包 | 在电脑原解压目录重新预检，按[预检结果](#预检结果)上传同批安装包并核对摘要 |
| `/data` 的完整包 | 回到 `/data/lx06-setup`，重新核对文件摘要，运行原来的 `.run`，无需重传 |
| 分步包或改为分步安装 | 跳过已完成的步骤，预检并上传下一步的包 |

先选 `1` 确认基础服务已就绪，再运行同一个包选 `2`，输入 `READY` 继续配对。没有可靠的开机或恢复入口时先停止。

## 直传配对

1. 已选 Muse 且尚未绑定时，[上传维护包](#上传到临时目录)并选 `8`，将 `lx06-pair.run` 留在电脑。
2. 完成 `READY`、令牌和网关确认后，在电脑另开终端进入同一解压目录。
3. 核对屏幕命令末尾为 `< lx06-pair.run`，换成已验证的 SSH 别名，120 秒内执行一次。
4. 回到第一个终端，看到 `PAIR_WINDOW` 再在手机上配对。
5. 成功后退出维护包，预检并上传 `lx06-voice.run`，选 `2`。

## 配对异常

- 先断开蓝牙音频，允许手机 Muse 访问蓝牙。请在可信环境中操作。
- 网关关闭时用 `PAIR`，结束应显示 `GATEWAY_UNCHANGED_OFF`。
- 网关开启时，`PAUSE` 只允许本次临时暂停，门锁远控、传感器和自动化可能中断，结束应显示 `GATEWAY_PROCESS_OK`。
- 网关状态不明、手机尾号不符、要求换绑或更改网络时停止，不要移除原设备。
- 出现 `CHECK_GATEWAY`、超时或 SSH 中断时，先等待约两分钟，再查网关、关联设备和菜单 `1`，勿直接重绑。

## 维护菜单

[上传同批次维护包](#上传到临时目录)，每次运行只选一项。

| 菜单 | 用途 |
|---|---|
| 1 | 只查状态，断开安装终端后可重新登录复查 |
| 2 | 继续安装，或在保留完整程序时重新启用 Muse |
| 3 | 可选邮件唤醒，默认关闭 |
| 4 | 移除音箱上的邮件授权 |
| 5 | 停用 Muse，保留程序、绑定和邮件配置 |
| 6 | 卸载 Muse 并清除本机邮件授权，保留基础服务、模型密钥、身份和配对 |
| 7 | 仅在语音切换中断且基础入口仍有效时尝试恢复基础服务 |
| 8 | [直传配对](#直传配对) |
| 10 | [修改一个已选模型的密钥](#安装后修改密钥) |

邮件唤醒使用在 Muse 验证过的专用 Gmail 发件账号。应用专用密码可能允许读取邮箱，设备管理员也可读取。配置只验证登录，唤醒时才发信。停用发信后请在 Google 撤销对应密码。

## 安装后修改密钥

音箱空闲时选 `10`，输入一个已选服务编号，确认 `CHANGE`，按隐藏提示输入两次新 API Key。

下一次新对话生效，无需重启。助手不验证云端授权，请确认新密钥能用后再撤销旧密钥。生成 Muse 设备身份后保留原 SDK 令牌，菜单 10 不能增删服务。

## 安装成功后的清理

**自动清理待实机验证。** 断电前检查助手显示的清理结果。断电会清空 `/tmp`。

- 成功后只清理当前标准包，分步过程中保留预检脚本，临时目录完成最后阶段才清理匹配的预检脚本。
- 基础服务已就绪但原基础包还在时，重新运行 `lx06-base.run` 选 `9`，核对后输入 `CLEAN`。
- 只查状态、取消、失败或使用维护包时保留文件。文件名、权限或内容不符时也会保留。
- 只见 `VOICE_AUTO_ENABLED` 而没有 `VOICE_STANDBY_READY` 时，等助手退出后选 `1` 复查，不要立即断电或重复安装。

附近的人也能用你的服务，通话会上传周围声音。豆包双音结束即开始收音，绿灯可能稍后亮。异常时按静音键。请勿公开日志、账号和备份。
