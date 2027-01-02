<a id="native-first-自启动-init-hook"></a>

<a id="1-当前结论"></a>

<a id="11-2026-09-06-实机补齐与验证"></a>

<a id="12-2026-06-06-历史写入记录"></a>

<a id="2-和-ssh-hook-的关系"></a>

<a id="3-开源项目参考"></a>

<a id="4-不推荐的方案"></a>

<a id="41-直接写-dataai-crontabcrontabdat"></a>

<a id="42-直接改-etccrontabsroot"></a>

<a id="43-在-etcinitdsshen-里顺手启动-native-first"></a>

<a id="5-推荐的-datainitsh"></a>

<a id="6-验证步骤"></a>

<a id="7-风险和回滚"></a>

# 配置自启动：让音箱重启后自己恢复

[文档中心](../README.md) › [准备](../getting-started/bringup.md) → [首次问答](../getting-started/quickstart.md) → [追问](../getting-started/conversation.md) → **自启动**

先确认手动启动后可以报时、回答并恢复待机。重启前记录现有启动入口和恢复方法。

| 机型 | 启动入口 | 重启后先看 |
|---|---|---|
| [LX06](#lx06-自启动) | 按安装版本选用一条启动命令 | `FULL_READY` |
| [S12A](#s12a) | 当前系统的 `rc.local` 调用共享的 `/data/init.sh` | [自启动日志、HOOK 和 IDLE](#4-单独验证整机启动) |

**只操作对应机型。** 若只想结束 LX06 试用，直接[停止临时包](operations.md#lx06-停止)。

## LX06 自启动

使用[快装预览](../getting-started/lx06-quick.md)时，安装器只在已核对的维护脚本中增加语音入口。不要再手动添加启动命令。用 `python3 quick.py status` 检查状态。卸载全部后会还原原有维护脚本。

预览 2 和 3 在后台观察语音就绪标记约 3 分钟，不限制问答时间。异常时保留最近的 `/data/lx06-quick/boot-voice.log` 和 `/data/lx06-quick/boot-maintenance.log`。每个文件只写一行固定版本、设备时间戳和错误码。正常启动不会清除历史错误。预览 1 可用 `python3 quick.py enable-log` 启用，需确认“启用日志”。Windows 将 `python3` 换成 `py -3`。

| 错误码 | 先做什么 |
|---|---|
| `BOOT_MISSING`、`BOOT_MISMATCH`、`INVALID_SELECTION` | 停止重装，核对同批次文件和服务选择。 |
| `VOICE_EXIT`、`NOT_READY` | 保持供电，检查原厂报时和可用空间，再查当前状态。 |
| `MUTED` | 检查现场环境，解除静音后重新查询。 |
| `MAINTENANCE_EXIT` | 维护脚本曾异常返回。检查原有维护通道和备份，不要重写分区。 |

若开机时维护脚本根本没有运行、脚本自行接管退出处理、数据卷不可写或突然断电，日志可能缺失。日志不能证明 SSH 可登录、手机授权有效或音箱能回答。

**[公开持久版](../../device/doubao/PUBLIC.md#设置唯一的开机入口)** 只配置 `sh /data/lx06-voice/boot.sh`。豆包和 Muse 共用这个入口。启用 Muse 后请按[安装说明](../../device/muse/INSTALL.md)查询状态。下文是原紧凑包的维护方式，两套启动命令不能同时配置。

需要已通过语音验收的 LX06、已验证的共享运行时和设备原有的开机维护入口。共享运行时的 `core.tar.xz`、`xzdec` 保留在设备 `/data/lx06-full/`，API 密钥也在该目录。按[构建说明](../../tools/lx06-route/README.md#构建)生成紧凑包。

1. 已有活动包时，用它自己的管理器停止并确认 `RESTORED`。备份旧包和开机入口，已有持久包时一并保留原有的管理器摘要。
2. 将紧凑包上传到音箱的 `/data/lx06-route/`。该目录由 root 拥有，权限为 `0700`。上传构建产物中的 `core.tar.xz`、`install.sha256`、`manager.sh`、`payload.sha256`、`shared.sha256`，保留文件权限。在该目录运行 `sha256sum -c install.sha256`。

   **仅首次创建持久包目录时**，在电脑上沿用[临时部署时的 SSH 变量](../../tools/lx06-route/README.md#临时启动与恢复)和 `OUTPUT`。下面的命令仅在新目录创建成功后上传。目录已存在时先核对运行包与备份，不直接覆盖。

   ```sh
   ssh -p "$SSH_PORT" "$SPEAKER" 'umask 077; mkdir -m 700 /data/lx06-route' &&
     scp -O -p -P "$SSH_PORT" \
       "$OUTPUT/compact-package/core.tar.xz" "$OUTPUT/compact-package/install.sha256" \
       "$OUTPUT/compact-package/manager.sh" "$OUTPUT/compact-package/payload.sha256" \
       "$OUTPUT/compact-package/shared.sha256" "$SPEAKER:/data/lx06-route/" &&
     ssh -p "$SSH_PORT" "$SPEAKER" 'cd /data/lx06-route && sha256sum -c install.sha256'
   ```

   校验失败时，保留原有开机入口，停止后面的操作。

3. 在已有的 LX06 开机维护入口中配置 `sh /data/lx06-route/manager.sh boot`。按现有入口的维护方法更新它固定的管理器摘要。`boot` 会等待原厂语音就绪，并在原入口的管理下持续运行。
4. 重启后检查 `sh /data/lx06-route/manager.sh status` 返回 `FULL_READY`。再验证报时、开放问答、无唤醒词追问和静默回待机。此时也会使用本次启动生成的运行目录。
5. 需要撤回时，使用当前包的管理器停止，恢复备份的包和启动入口，然后重启确认所需服务。若只想保留原厂，停用既有启动入口中的分流包启动项。

开机维护入口是持久部署的前置条件。首次试用按[LX06 上手](../getting-started/quickstart.md#lx06-部署)操作。停止和恢复见[LX06 日常操作](operations.md#lx06-日常操作)。

<a id="s12a"></a>

## 1. 理解启动入口

以下自启动脚本和双系统验证步骤适用于 S12A。

```text
当前 system 的 rc.local
  → 共享 /data/init.sh
  → native_first_client.sh
  → 已安装并启用的 guard / 原生追问 / 首轮判停管理器
```

推荐在两套系统的 `/etc/rc.local` 中只保留通用入口，把可调整逻辑放在持久、可写的 `/data`：

```sh
[ -f "/data/init.sh" ] && sh /data/init.sh >/dev/null 2>&1 &
```

本机 init 的后期阶段执行 `rc.local`，比 SSH 的 `S45sshen` 更适合等待原生语音服务。SSH 与助手使用不同生命周期，不能因为能 SSH 就推断助手已经自启动。

## 2. 先检查，不重复写系统分区

在音箱读取当前入口：

```sh
cat /etc/rc.local
ls -l /data/init.sh /data/native_first_client.sh
```

已有通用入口时，只需检查 `/data` 中的脚本和配置。入口缺失时，先按[双系统维护中的自启动补丁流程](owner-maintenance.md#为已有维护镜像补齐助手自启动)检查镜像基线，从另一套已验证系统写备用分区、读回校验后再切换。不要在这里直接写活动根分区。

rootfs 修改前保持串口可用，保留至少一套可启动系统。仅开关本地判停不需要再次修改 rootfs。

## 3. 部署或检查 init.sh

首次部署且没有自定义 `/data/init.sh` 时，在音箱安装已上传的模板：

```sh
[ -f /data/init.sh ] || cp /data/data_init_native_first.sh /data/init.sh
chmod +x /data/init.sh
```

已有脚本应先备份、比较内容，再决定是否调整。模板 [device/data_init_native_first.sh](../../device/data_init_native_first.sh) 会记录启动日志、保留默认 20 秒启动等待，并避免重复启动。它读取与客户端相同的实际 `CONFIG_FILE`（默认 `/data/native_first.env`），按首问链路选择是否探测自建服务：

| 实际配置 | 开机服务探测 |
|---|---|
| `LLM_PIPELINE=native`、`TTS_ENGINE=device` | 不探测 Mac 服务端，保留原生环境启动等待后启动客户端 |
| `LLM_PIPELINE=native`、`TTS_ENGINE=server` | 探测实际 `TTS_SERVER`；未设置时使用 `SERVER` |
| `LLM_PIPELINE=server` | 探测 `SERVER`，不受独立 TTS 选项影响 |

可选的 Mac 追问 ASR 不阻塞首问启动；使用它时，追问阶段仍需该服务在线。默认 `SERVER_WAIT_SECONDS=5`、每次探测超时 2 秒、失败后间隔 3 秒；它是原有轮询预算，实际总等待还包含探测耗时。`START_WITHOUT_SERVER=1` 表示预算用完仍启动客户端，设为 `0` 则跳过依赖不可达的服务端链路。native + device 路线不受这个服务端等待开关阻挡，但仍需要小米云、LLM 和 TTS 云服务网络。

配置按可信 shell 文件读取，最后生效的赋值与客户端保持一致；不会以临时 `SERVER` 或 `BACKEND` 覆盖配置文件。读取失败时记录 `configuration load failed; client not started` 并退出。自启动日志保留在 `/tmp/native_first_autostart.log`，设备配置中的客户端 `LOG_FILE` 不会把这份日志改到别处。日志只记录依赖类别，不记录服务 URL 或密钥。

先在音箱空闲且客户端未运行时手动检查脚本：

```sh
sh /data/init.sh
tail -n 60 /tmp/native_first_autostart.log /tmp/native_first_client.log
```

这只验证脚本可运行，还没有证明整机启动会调用它。

## 4. 单独验证整机启动

确认已经保存配置与回滚入口，且音箱没有播报或收听时重启：

```sh
sync
reboot
```

重连后不要手动启动客户端，先读取日志：

```sh
sh /data/native_first_client.sh status
tail -n 60 /tmp/native_first_autostart.log /tmp/native_first_client.log
```

预期看到 `autostart begin`、`startup dependency=none/tts/server`（三者之一）、`starting native-first client`、`[HOOK]` 与 `[IDLE]`。native + device 路线还应看到 `skip server probe`。随后验证原生报时和 LLM 首问；启用追问的设备再测试上下文衔接与静默退出。检查日志只证明启动流程，实际问答仍需真人验证。

### 首轮判停的启动与验证范围

已安装判停包时，客户端自动调用管理器。包持久保存在 `/data/native_endpoint/`，校验后展开到 `/tmp`，模型 READY 后才接管新唤醒；无需另加实验脚本。

```sh
sh /data/native_endpoint/manager.sh verify
sh /data/native_endpoint/manager.sh status
sh /data/native_asr.sh status
```

需要同时确认包校验通过、`ENDPOINT_READY`、native_asr `healthy`，以及模型与控制器未重复启动。按 [EP7](../../tests/manual_native_first_cases.md#ep-首轮本地判停)在重启后复验静默和停顿续说。整机 reboot、断电冷启动与全天运行是不同验证项；已有证据统一见[状态页](../status.md)。

## 5. 停用和恢复

仅调整组件时，按[日常操作](operations.md)停止客户端并修改对应开关；完整回滚使用该次安装输出的备份脚本，不能只替换共享 SO。

如果 `/data/init.sh` 本身导致问题，在确认目标备份名尚不存在、音箱空闲时，可停止客户端并临时移走入口：

```sh
sh /data/native_first_client.sh stop
mv /data/init.sh /data/init.sh.disabled
reboot
```

rootfs 通用入口仍在，但找不到 `/data/init.sh` 就不会执行。恢复前检查和修正脚本，再恢复文件名并重新验收。

## 设计依据与历史

原始自启动入口参考 open-xiaoai 的 `/data/init.sh` 方式。没有采用直接编辑二进制 `ai-crontab/crontab.dat`、在只读 rootfs 改 crontab，或把助手塞进过早的 SSH hook；这些方案的实验背景保留在[原始自启动记录](../archive/2026-06-07-pre-doc-reorg/AUTOSTART_INIT_HOOK.md)。

2026-06 的镜像、写入日志和失败条件也在该归档；后来补齐 system1 入口的事实见 [2026-09-06 记录](../history/2026-09-06-boot1-autostart.md)。它们解释设计由来，不替代操作前对当前镜像的检查。
