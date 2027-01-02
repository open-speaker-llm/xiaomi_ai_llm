# 小爱音箱 Pro（LX06）快速安装

**本地预览 3，尚未发布，待实机验证。** 仅供已有整机恢复准备、可用公钥登录 root、能在普通开机时运行维护脚本的机主测试。需要固件 `1.94.14`、板号 `3`、`boot0` 和只读 `system0`。快装只识别原版维护入口 v1 或配套的 OTA 暂停包装器。其他版本会停止。

**从原厂机到听见第一句回答，目前没有可执行的命令总数。** 原厂机缺少已核验的首次登录和开机维护入口。请在 App 核对固件，请小爱报时，保留原状。单独插线、检查驱动或校验备份都不能开通 SSH。请勿刷机或降级。

| 现在的音箱 | 电脑命令数 |
|---|---|
| 原厂机，没有 SSH | 目前无法完成。只做 Windows USB 检查时为 1 条，可跳过。 |
| 有公钥 SSH，缺少开机维护入口 | 备份原厂启动文件为 1 条。尚不能继续持久安装。 |
| 已有公钥 SSH、指定开机入口和备份 | **2 条**。校验 1 条，安装 1 条，再用语音提问。 |

[USB 检查、备份和原厂还原](lx06-usb.md) · [首次接入及主板照片](https://github.com/open-speaker-llm/xiaomi_ai_llm/blob/main/docs/getting-started/bringup.md#lx06)

## 1　准备电脑和账号

使用自己的设备和可信局域网。改机可能失去保修。写分区或中断供电可能导致音箱无法启动。**快装只改语音程序和现有维护脚本，不写系统分区。** 如已有别的持久版，请用原工具维护。先停止临时试用包，再按原说明重启。

Mac 用终端，Windows 10/11 用 PowerShell。准备 [Python 3.11 或更高版本](https://www.python.org/downloads/) 和 OpenSSH 客户端。Windows 可在“设置”里搜索“可选功能”，添加 [OpenSSH 客户端](https://learn.microsoft.com/zh-cn/windows-server/administration/openssh/openssh_install_firstuse)。已授权登录走 Wi-Fi，无需 USB 驱动。无需下载源码或编译。请保留原有 SSH 配置和已核对的主机指纹。

先用自己的备份核对音箱。已有登录权限时，可另用 `python3 quick.py backup`（Windows 用 `py -3 quick.py backup`）备份当前启动文件。带维护入口的副本会单独保存。它不能用来还原原厂分区。

只申请所选服务的凭据。费用随时可能调整，以控制台为准。开始前请告知在场人员，语音或文字可能上传，其他人也能使用你的额度。

| 编号与服务 | 申请与费用 | 第一句话 |
|---|---|---|
| 1 DeepSeek | [创建 API Key](https://platform.deepseek.com/api_keys)。[Flash 参考价](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)每百万 token 未命中缓存的输入约 1–2 元，输出约 4–8 元。 | “小爱同学，呼叫 DeepSeek，为什么天空是蓝色的？” |
| 5 豆包实时语音 | [火山引擎豆包语音](https://console.volcengine.com/speech/service)开通实时语音并创建 API Key。[参考价](https://docs.volcengine.com/docs/doubao-voice/billing-instructions?lang=zh)每百万非缓存音频输入 token 约 80 元，输出和文本另计。试用资格看控制台。 | “小爱同学，呼叫豆包。”等两声提示后提问。说“退出豆包”结束。 |
| 6 Muse | 在手机所用账号[创建设备专用 SDK 令牌](https://gadgets.muse.ai/settings/sdk-tokens)。旧版曾用个人免费账号完成问答。当前免费额度与地区限制请查自己的账号。[SDK 说明](https://github.com/meta/muse-gadget-sdk) | “小爱同学，打开 Muse。”等问候或双音后提问。 |

## 2　校验并安装

拿到 `lx06-1.94.14-quick-preview.3.zip` 和同名 `.zip.sha256` 后，在下载目录打开终端。解压和切换目录用文件管理器。无需进入音箱终端。

| 电脑 | ① 校验下载文件 | ② 在解压后能看到 quick.py 的目录打开终端并安装 |
|---|---|---|
| Mac | `shasum -a 256 -c lx06-1.94.14-quick-preview.3.zip.sha256` | `python3 quick.py` |
| Windows | `(Get-FileHash .\lx06-1.94.14-quick-preview.3.zip).Hash -eq (Get-Content .\lx06-1.94.14-quick-preview.3.zip.sha256).Split()[0]` | `py -3 quick.py` |

1. 第①条显示 `OK` 或 `True` 才继续。右击 ZIP，全部解压。请勿选 GitHub 的 Source code。
2. 执行第②条。输入音箱 IP 或已有的 SSH 别名。若端口和文件未存入 SSH 配置，可在同一条命令后加 `--port 2222 --identity "登录私钥路径" --known-hosts "主机指纹文件路径"`。请用自己的端口和文件，切勿关闭指纹检查。
3. 看到三项余量后输入编号。只用 Muse 输入 `6`，三项全选输入 `156`。确认音箱空闲、解除静音后输入“安装”。按提示粘贴所选 Key 或令牌，屏幕不回显。清空剪贴板。音箱管理员可以读取凭据。
4. 选了 Muse 时，在手机 Muse 的“设置 → 设备 → 开发者模式”打开“允许社区设备”。断开蓝牙音频。网关开启时，暂停会中断门锁远控和自动化。能接受才输入“暂停”。点“＋”，选终端显示的同名同尾号设备，网络选 `Use current connection`。发现窗口约 10 分钟，手机授权仍有协议时限。完成后关闭“允许社区设备”，检查网关恢复。
5. 看到“安装完成”后，请小爱报时，再试上表中的口令。首次通话时保持安静。异常时按静音键。待音箱空闲后断电再上电，连续验证两轮。

## 3　查询、续装和卸载

以下命令在同一目录运行。Windows 把 `python3` 换成 `py -3`。

- 用 `python3 quick.py status` 查看余量、状态和上次启动错误。历史记录不会在成功启动时清除。首版快装显示“未启用日志”时，可用新版的 `python3 quick.py enable-log` 更新已核对的语音入口。指纹改变、固件不符、网关异常或空间不足时，请停止。不要删除系统文件。
- 用 `python3 quick.py key` 更换一项凭据。已创建身份的 Muse 不能直接换令牌。要新增服务，请先备份，再卸载全部后重新选择。
- 用 `python3 quick.py remove` 选编号或“全部”。卸载 Muse 后还要在手机撤销授权。全卸载后请小爱报时。原有 SSH 保留。

**安装或卸载中断后，保持供电。先查 `status`，再按下表操作。**

| 看到的提示 | 下一步 |
|---|---|
| 等待续装、基础安装中断 | 重跑 `python3 quick.py`。确认“安装”后，程序沿用原选择，先核对并清理放了一半的基础包。只清理可用 `python3 quick.py recover`。 |
| 卸载中断或仍有待清理文件 | 等音箱空闲，运行 `python3 quick.py recover`，输入“恢复”。未完成的卸载会撤销。已经完成的卸载只清理残留。再查状态并试用保留的服务。 |
| 临时目录残留 | 确认安装器已退出、没有通话，再正常重启音箱。无需手动删文件。 |
| Muse 已保存绑定，但未确认手机授权 | 先检查手机授权和米家网关。旧版可能缺少授权记录。已有服务能用时请保留。若要重新配对，在手机移除设备，用 `python3 quick.py remove` 选“全部”。这会清除所选服务的凭据，请先确认可以重新获取。重启后按原选择重装。 |
| 文件冲突或无法确认开机入口 | 保留现有文件，停止操作。请维护者核对原安装。请勿发送密钥、备份或原始日志。 |
| 网络、Key、蓝牙或网关异常 | 按屏幕提示分别检查网络、账号权限与余额、蓝牙音频或米家网关。恢复正常后再续装。 |

还原原厂分区会失去持久登录。该操作只供维护者在 [实机验证清单](../testing/lx06-quick-validation.md) 的条件下单独验证。Windows 可用 `py -3 usb_stock.py detect` 检查驱动，用 `py -3 usb_stock.py verify` 离线核对备份。分区还原仅供有配套工具的 Apple 芯片 Mac 验证。
