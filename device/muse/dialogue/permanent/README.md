# LX06 全双工待机管理

这台 LX06 已安装第四版。日常使用无需 Mac 开窗。音箱直连 Muse。若云端实例休眠且设备唤醒被拒绝，需要打开同一账号的 Muse 应用再试。说“小爱同学，打开 Muse”，绿灯亮起并听完双音后再提问。可以在长回答中插话。静默约 15 秒后自动退出。立即结束请按静音键。更多说明见[语音版用法](../README.md)。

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

设备使用 `/data/lx06-maintenance/ssh-start.sh` 启动。第四版安装目录 `/data/lx06-muse-voice-v4` 保留 `boot.before`、`boot.voice`、`voice.sh` 和 `voice.tar.xz`。开机时校验并展开到 `/tmp/lx06-route-package`，等原厂音频就绪后启动。开机处于静音状态时，脚本会等待解除静音。请勿删除原豆包、四键程序或原启用文件。安装包不含配对凭据。

语音待机和四键待机互斥。待机时 Muse 不上传音频，不发送定时保活请求。小爱仍负责原厂唤醒。通话时，播放期间也可能上传环境声音。附近的人可以通过口令使用机主账号并消耗额度。

## 复核和回退

本机维护工具使用已固定主机密钥的连接脚本、原版备份、`backups/lx06-muse-dialogue-offline-20261227/ram-trial/out-native-4/persistent` 和同目录树下的 `voice-install-v4`。请保留这些文件以及生成本次安装包的源码。音箱保留第三版目录 `/data/lx06-muse-voice-v3`，Mac 保留 `voice-install-v3` 归档。第四版的 `rollback` 命令恢复原版豆包和四键待机。

- 运行 `python3 device/muse/dialogue/permanent/test_deploy.py` 可离线验证模拟开机、切换、保护和回退。
- 音箱待机时运行 `python3 device/muse/dialogue/permanent/deploy.py boot-test` 可验证再次调用启动脚本不重复启动服务。该检查不重启音箱，不能替代断电开机实测。
- 仅在需要恢复原版豆包和四键待机时，确认音箱空闲，再运行 `python3 device/muse/dialogue/permanent/deploy.py rollback`。这会短暂重启语音服务，保留账号配对。返回 `JOB` 表示任务已提交。等待约 30 秒后再次运行 `status`，确认有 `ORIGINAL_BOOT`、`FULL_READY`、`STANDBY_RUNNING` 和 `WAITING_FOR_KEYS`。静音时解除静音再复查。

实测结果和限制见[部署及休眠对照](../../../../docs/testing/2026-12-27-lx06-muse-dialogue.md)。
