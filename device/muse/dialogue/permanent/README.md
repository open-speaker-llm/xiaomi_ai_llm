# LX06 全双工待机管理

这台 LX06 已安装第七版。日常使用无需 Mac 开窗。说“小爱同学，打开 Muse”。配好邮件唤醒后，音箱可以尝试唤醒休眠中的 Muse。橙色跑马灯亮起时请等待。等绿灯亮起并听完 Muse 的问候或双音后再提问。可以在长回答中插话。静默约 15 秒后自动退出。立即结束请按静音键。更多说明见[语音版用法](../README.md)。

## 本机状态

在这台 Mac 的项目根目录运行以下命令。只看状态不会请求云端、收音或重启服务。

```sh
python3 device/muse/dialogue/permanent/deploy.py status
```

| 输出 | 含义 |
|---|---|
| `VOICE_AUTO_ENABLED` | 开机入口与本次安装一致。 |
| `VOICE_STANDBY_READY` | 本地语音服务和 Muse 入口已就绪。云端实例仍可能休眠。 |
| `STANDBY_STOPPED` | 旧四键程序已停止。保留原启用文件供回退时使用。 |
| `MUSE_IDLE_NO_LEASE` | 当前没有 Muse 通话进程、收音授权或待处理的语音请求。 |
| `MAIL_NOT_SET` | 尚未保存发信授权。见[配置一次](../README.md#配置一次)。 |
| `MAIL_PRIVATE_OK` | 配置文件存在且仅 root 可读写。状态检查不登录 Gmail，不能确定授权是否过期或已撤销。 |
| `MAIL_FILE_UNSAFE` | 文件类型、权限或大小异常。先核对文件，切勿把内容粘贴到聊天里。 |

设备使用 `/data/lx06-maintenance/ssh-start.sh` 启动。第七版安装目录 `/data/lx06-muse-voice-v7` 保留 `boot.before`、`boot.voice`、`voice.sh` 和 `voice.tar.xz`。开机时校验并展开到 `/tmp/lx06-route-package`，等原厂音频就绪后启动。开机处于静音状态时，脚本会等待解除静音。请勿删除原豆包、四键程序或原启用文件。安装包不含配对凭据、邮箱地址或授权码。

语音待机和四键待机互斥。待机时 Muse 不上传音频，不发送定时保活请求。小爱仍负责原厂唤醒。通话时，播放期间也可能上传环境声音。附近的人可以通过口令使用机主账号并消耗额度。

## 复核和回退

本机维护工具使用已固定主机密钥的连接脚本、原版备份、`backups/lx06-muse-dialogue-offline-20261227/ram-trial/out-native-7/persistent` 和同目录树下的 `voice-install-v7`。请保留这些文件以及生成本次安装包的源码。音箱保留第四版目录 `/data/lx06-muse-voice-v4`。Mac 保留第三至第六版的安装归档和第四至第六版的部署源码副本。用第七版替换第六版时，先将已校验的第四版设为开机恢复入口。第六版继续运行到切换时。第七版通过待机检查后，安装工具才更新开机入口。升级中若启动失败，管理器尝试恢复原运行版本。`rollback` 命令恢复原版豆包和四键待机。

- 运行 `python3 device/muse/dialogue/permanent/test_deploy.py` 可离线验证模拟开机、切换、保护和回退。
- 音箱待机时运行 `python3 device/muse/dialogue/permanent/deploy.py boot-test` 可验证再次调用启动脚本不重复启动服务。该检查不重启音箱，不能替代断电开机实测。
- 仅在需要恢复原版豆包和四键待机时，确认音箱空闲，再运行 `python3 device/muse/dialogue/permanent/deploy.py rollback`。这会短暂重启语音服务，保留账号配对。返回 `JOB` 表示任务已提交。等待约 30 秒后再次运行 `status`，确认有 `ORIGINAL_BOOT`、`FULL_READY`、`STANDBY_RUNNING` 和 `WAITING_FOR_KEYS`。静音时解除静音再复查。

日常状态检查核对当前只读根分区、型号、ROM 和程序摘要。启动检查保留 35,000 KiB 的可用内存要求。升级时只在语音服务停止后释放可重建的运行文件，并合并两版内容相同的内存副本。第四版和第七版安装包保留在闪存中。

如果最近 5 分钟内核记录了 `fw_env` 申请连续内存失败，热升级工具会在语音服务停止、音箱空闲时同步写入，释放干净的文件缓存并整理内存。管理器仍会核对板号和启动分区。日常待机和通话不执行这一步。

仅在启动失败后，旧版运行目录已经放回、服务处于 `RESTORED`、开机入口仍指向第四版、切换目录保留旧启用标记时，才可用 `resume-upgrade`。若新包的内存副本已清理，工具先核对旧运行文件和清单，再从已校验的闪存包重新解压。正常待机时不执行此操作。

早期实测结果和限制见[部署及休眠对照](../../../../docs/testing/2026-12-27-lx06-muse-dialogue.md)。
