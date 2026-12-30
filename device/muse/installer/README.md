# 在 LX06 上安装 Muse

持久安装版 V8 修订 4 · 预览包，仅做过离线测试。**已装旧版请用[原版维护包](../INSTALL.md#已有安装)，不要覆盖。**

**还不能登录音箱？** 先看[首次登录](HELP.md#首次登录)。[SSH 工具](https://github.com/open-speaker-llm/xiaomi_ai_llm/tree/main/tools/lx06-ssh-setup)只能验证已有授权，不能开启原厂 SSH。

以下步骤适用于已备份、有开机启动入口的 LX06（固件 `1.94.14`、板号 `3`、`boot0`、只读根分区）。

## 1　电脑上运行自动预检

1. [核对并解压](HELP.md#检查安装包) `lx06-multimodel-persistent-v8-preview.zip`，在解压目录打开终端。
2. 把 `lx06-test` 换成音箱 IP 或 [SSH 别名](HELP.md#设置-ssh-别名)，首次连接先核对主机指纹。
3. 第一条命令返回 `0` 后再执行第二条。

```sh
ssh root@lx06-test 'id -u'
ssh -T -o StrictHostKeyChecking=yes root@lx06-test 'sh -s' < lx06-memory-check.sh
```

## 2　电脑上传文件并登录音箱

预检优先选 `/tmp`。仅当建议上传到 `/tmp/lx06-setup/` 时执行以下命令，其他情况看[预检结果](HELP.md#预检结果)。

```sh
ssh root@lx06-test 'mkdir -m 700 /tmp/lx06-setup'
scp -O lx06-multimodel-persistent-v8.run root@lx06-test:/tmp/lx06-setup/
ssh root@lx06-test
```

## 3　音箱上启动安装助手

确认摘要与电脑上 `SHA256SUMS` 中同名文件一致后，再执行最后一行。

```sh
cd /tmp/lx06-setup
chmod 600 lx06-multimodel-persistent-v8.run
sha256sum lx06-multimodel-persistent-v8.run
sh ./lx06-multimodel-persistent-v8.run
```

## 4　选择服务

1. **主菜单选 `2` → 服务列表输入 `6`** 只装 Muse，输入 `56` 同时装豆包和 Muse。
2. 确认 `BASE` 后按提示操作，只装 Muse 会跳过其他模型的 API Key。
3. 输入 `START`，等到 `READY` 提示时按回车退出。
4. 设置开机后执行 `sh /data/lx06-voice/boot.sh`，按[开机与续装](HELP.md#开机与续装)验证。
5. `/tmp` 断电后会清空，续装时在电脑原解压目录重新预检，按提示重传同批安装包并核对摘要。
6. 选 `1` 确认基础服务已就绪，再运行助手选 `2`，输入 `READY` 继续。

## 5　用手机绑定 Muse

1. 用手机同一账号[创建 SDK 令牌](https://gadgets.muse.ai/settings/sdk-tokens)，在音箱终端确认 `SDK` 后粘贴一次。
2. 在手机 Muse 的「设置 → 设备 → 开发者模式」开启「允许社区设备」。
3. 网关已关闭时输入 `PAIR`，网关运行时仅在能短暂中断门锁远控和自动化时输入 `PAUSE`。
4. 看到 `PAIR_WINDOW` 后，在 Muse 设备页点「＋」，只选同名同尾号的设备，网络选 `Use current connection`。
5. 确认 `PAIR_SAVED` 和[网关恢复原状](HELP.md#配对异常)后关闭「允许社区设备」，再在音箱终端输入 `INSTALL`。

## 6　开始对话

看到 `VOICE_STANDBY_READY` 后，告知在场人员通话会上传声音。

说 **“小爱同学，打开 Muse”**，听完问候或双音再提问，异常时按静音键。

[其他模型](HELP.md#模型选择) · [修改密钥](HELP.md#安装后修改密钥) · [可选邮件唤醒](HELP.md#维护菜单) · [安装清理](HELP.md#安装成功后的清理) · [构建](../BUILD.md#维护者打包)
