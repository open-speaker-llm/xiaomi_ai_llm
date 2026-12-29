# 小爱音箱 Pro（LX06）SSH 接入准备与验证

**原厂机没有 SSH 时，先运行 `check`。** 它不连接音箱。没有获授权的维护入口时，到这一步就可以停下。保留原固件，无需为核对型号和版本拆机。

本工具可以在机主电脑上生成专用登录密钥，也可以验证已登记公钥的 SSH 服务。**它不负责在未开通 SSH 的音箱上启动服务。** 工具不访问 USB，不修改启动镜像或分区，不切换启动槽，不安装常驻服务。

| 手上的条件 | 可以做的事 |
|---|---|
| 只有原厂机和小爱音箱 App | 对照型号与固件，生成脱敏报告 |
| 另有自己的合法备份 | 离线比对逻辑分区副本或八个原厂语音文件 |
| 有可登记公钥的授权维护入口 | 生成专用登录密钥，登记用户公钥，核实音箱主机公钥 |
| 音箱已接受这把公钥，SSH 服务已运行 | 在局域网里执行一次只读登录验证 |

参考配置为 LX06、固件 `1.94.14`、板号 `3`、`boot0` 和只读的 `system0`。参考值来自一台设备。其他固件包括 `1.94.41` 均未据此获得适配。不要套用其他机型或版本的镜像。参见[项目实测范围](https://github.com/open-speaker-llm/xiaomi_ai_llm/blob/main/docs/getting-started/bringup.md#lx06)。

## 1. 在电脑上准备工具

需要 Python 3.9 或更高版本。密钥与登录操作使用本机的 OpenSSH 客户端和 `ssh-keygen`。本版在 Apple 芯片 Mac 做过离线验证。无需管理员权限、Python 第三方包、设备私钥或作者的恢复包。

拿到 ZIP 和校验文件时，在两者所在目录运行以下命令。先确认文件来自可信来源。校验和相符只说明文件与所用清单一致。

```sh
shasum -a 256 -c lx06-ssh-setup-0.1.0.zip.sha256
unzip lx06-ssh-setup-0.1.0.zip
cd lx06-ssh-setup-0.1.0
python3 lx06_ssh.py --help
```

使用仓库源码时，直接进入 `tools/lx06-ssh-setup`。下文命令都在该工具目录内运行。

## 2. 还没有 SSH，先看型号和固件

看音箱底部型号，再到小爱音箱 App 看固件版本。把示例改为你看到的值。

```sh
python3 lx06_ssh.py check --model LX06 --firmware 1.94.41
```

| 结果 | 含义 |
|---|---|
| `outside` | 型号、固件、板号或启动槽超出参考范围，或至少一项所选文件未通过比对。请保留原状。 |
| `incomplete` | 仍缺少板号或启动槽。不要把参考值填成自己的值。 |
| `declared-match` | 填写的参数与提供的文件符合参考记录。工具未验证这些文件是否来自当前设备，也未验证 SSH。 |

如果已经知道板号、启动槽并持有自己的原厂逻辑分区副本，可追加相应参数。不需要为使用本工具获取备份。示例中的路径都在代码目录外。

```sh
python3 lx06_ssh.py check --model LX06 --firmware 1.94.14 \
  --board 3 --slot boot0 \
  --boot0 "$HOME/lx06-local/boot0.img" \
  --system0 "$HOME/lx06-local/system0.img"
```

`boot0` 应为 6 MiB，`system0` 应为 40 MiB。只对照完整文件长度和 SHA-256，不解包、不挂载、不执行。压缩包、带 OOB 的物理备份和截短的文件不能用于这项比对。

如果已有合法解包的系统目录，可以单独比较[项目列出的八个原厂文件](https://github.com/open-speaker-llm/xiaomi_ai_llm/blob/main/tools/lx06-route/lx06-compare.sh)。目录下应直接包含 `usr` 和 `etc`。

```sh
python3 lx06_ssh.py check --model LX06 --firmware 1.94.41 \
  --rootfs "$HOME/lx06-local/rootfs"
```

`same` 表示内容与 1.94.14 一致，`different` 表示内容或长度不同，`unreadable` 表示缺失、不可读取或文件类型不符合要求。程序拒绝跟随系统目录内的链接。即使全部相同，也不能确认其他固件可用。

**反馈时只复制从 `LX06_OFFLINE_V1` 到 `END_LX06_OFFLINE` 的文字。** 不要发送镜像、原厂文件、私钥、主机记录、完整终端日志或个人设备标识。离线报告不会自动上传。

## 3. 有授权维护入口，再生成登录密钥

仅在自有或已获明确授权的设备上操作。每台音箱使用不同别名。示例使用 `desk`。

```sh
python3 lx06_ssh.py init --name desk
```

按本机 `ssh-keygen` 的提示为私钥设置口令。工具创建 `~/.lx06-ssh/desk/`，目录权限为 `700`，密钥权限为 `600`。已有同名目录时停止。不要把这个目录放入项目、网盘或发布包。

| 本机文件 | 用途 |
|---|---|
| `~/.lx06-ssh/desk/owner` | 用户私钥。仅在机主电脑上使用。 |
| `~/.lx06-ssh/desk/owner.pub` | 用户公钥。只将这个文件交给这台音箱的授权维护入口登记。 |
| `~/.lx06-ssh/desk/known_hosts` | `bind` 核验后生成的单台音箱主机记录。 |

**这里需要设备侧授权。** 维护方需要能在设备上登记你的用户公钥，并提供已启用服务的局域网地址、端口和音箱主机公钥。请通过独立的可信渠道核对主机公钥的 SHA-256 指纹。只有 App、数据线或这个源码包时，这一步无法完成。不要借用他人的登录私钥或音箱主机私钥。

## 4. 在本机核对音箱身份

把音箱主机公钥保存为 `$HOME/lx06-local/speaker_host.pub`。需要单行 OpenSSH RSA 或 Ed25519 公钥。它与上一步的 `owner.pub` 用途不同。按提示输入已核实的信息。不要用待验证的同一份公钥自行生成信任依据。

```sh
printf '音箱局域网 IPv4 地址 '
read -r SPEAKER_HOST
printf '音箱实际 SSH 端口 '
read -r SPEAKER_PORT
printf '经独立渠道确认的主机指纹，含 SHA256 前缀 '
read -r SPEAKER_FP
python3 lx06_ssh.py bind --name desk \
  --host "$SPEAKER_HOST" --port "$SPEAKER_PORT" \
  --host-key "$HOME/lx06-local/speaker_host.pub" \
  --fingerprint "$SPEAKER_FP"
```

`bind` 不联网，不覆盖旧记录。主机密钥不符时停止，联系设备维护方核对。请勿关闭主机密钥检查。

## 5. 验证首次登录

只有这一步会发起 SSH 连接。只连接已登记的一个局域网地址，不扫描设备。只使用这台音箱的专用用户密钥和主机记录。若私钥设置了口令，在本机终端按提示输入。

```sh
python3 lx06_ssh.py verify --name desk
```

`VERIFY_OK` 表示本次登录通过了主机密钥和用户认证，且返回了预期的 root 身份、型号、固件、板号、启动槽和只读根挂载。请另行问“小爱同学，现在几点了”，确认原厂唤醒与报时。一次成功无法证明断电后仍能登录。

若已确认旧服务只支持旧版 RSA 签名，且出现算法协商错误，可对这一次验证使用 `verify --name desk --legacy-rsa`。该选项不会修改全局配置。参见 [OpenSSH 旧算法兼容说明](https://www.openssh.com/legacy.html)和[主机密钥验证选项](https://man.openbsd.org/ssh_config.5#StrictHostKeyChecking)。

退出码 `0` 表示当前步骤成功，`2` 表示输入、权限或操作失败，`3` 表示比对范围不符或信息不完整，`130` 表示用户中断。

## 维护与发布

```sh
python3 -B -m unittest discover -s . -p 'test_lx06_ssh_setup.py'
python3 -B -O -m unittest discover -s . -p 'test_lx06_ssh_setup.py'
python3 -B release.py --out "$HOME/Downloads/lx06-source-0.1.0"
```

测试使用临时目录、独立生成的测试密钥和模拟的 SSH 返回值。`ssh -G` 只核对配置。测试不会连接音箱。发布命令要求新的输出目录。它只收录固定清单中的源码、测试、文档、许可证和忽略规则，拒绝符号链接和常见敏感内容。发布前仍应人工复核 ZIP 清单和文件内容。不要直接压缩开发目录。

采用 [MIT 许可证](LICENSE)。工具不包含小米固件、设备密钥或第三方动态库。非小米官方项目。
