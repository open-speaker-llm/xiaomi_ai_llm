# LX06 的 USB 检查、备份与原厂还原

**非官方预览，待实机验证。** 仅适用于自己的或经授权的 LX06。固件 `1.94.14`，板号 `3`，从 `boot0` 启动，根分区为 `system0`。其他机型、固件和启动槽请停止。不要把 S12A 的串口步骤用在 LX06 上。

**原厂音箱没有 SSH 时，请先保留原状。** 通过 USB 识别设备不能取得登录权限。未找到该型号公开的厂商 SSH 开通流程、独立救援镜像或已验证的 Windows 刷写工具。可通过[小米产品页的客服入口](https://www.mi.com/aispeaker-pro?product_id=10745)确认适用的官方维护途径。不能正常开机时可[申请小米售后](https://www.mi.com/service/salesupport)。不要使用其他机主的镜像、主机密钥或电脑备份。

## 先选择要做的事

以下命令均在已核对、解压的快装预览 3 目录中执行。每次只执行所需的那一条。Windows 使用 PowerShell，Mac 使用终端。只做局域网安装时无需接 USB。

| 用途 | Windows | Apple 芯片 Mac |
|---|---|---|
| 查看 USB 枚举和驱动状态 | `py -3 usb_stock.py detect` | 备份前自动检查 |
| 核对电脑上的原厂备份或还原读回文件 | `py -3 usb_stock.py verify` | `python3 usb_stock.py verify` |
| 通过已授权的 SSH 备份当前启动文件 | `py -3 quick.py backup` | `python3 quick.py backup` |
| 从音箱读取原厂备份 | 暂不可用 | `python3 usb_stock.py backup` |
| 写回原厂备份并核对 | 暂不可用 | `python3 usb_stock.py restore` |

## Windows 检查数据线和驱动

仅在已经具备维护条件时拆机。断电后辨认[主板上的 Micro-USB 插座](https://github.com/open-speaker-llm/xiaomi_ai_llm/blob/main/docs/getting-started/bringup.md#lx06)。使用能传输数据的线。

1. 在 Windows 10 或 11 执行表中的 `detect`。看到“准备就绪”后先接数据线，最后接音箱电源。程序最多监听约 60 秒。它调用系统自带的[设备枚举接口](https://learn.microsoft.com/en-us/windows/win32/api/cfgmgr32/nf-cfgmgr32-cm_get_device_id_listw)和[设备状态接口](https://learn.microsoft.com/en-us/windows/win32/api/cfgmgr32/nf-cfgmgr32-cm_get_devnode_status)。无需安装 Python 扩展。它不打开 USB 数据通道，不保存实例路径。
2. 按提示检查。未发现时，先等音箱启动完毕，正常断电并断开 USB，等至少 10 秒。换一根已知可传数据的线，优先直连电脑。重新开始监听后再上电。只在没有提交写入时重试。短暂枚举可能漏检。
3. 显示[代码 28](https://learn.microsoft.com/zh-cn/windows-hardware/drivers/install/cm-prob-failed-install)时，先在设备管理器确认该设备有驱动问题。Windows 11 打开“设置 → Windows 更新 → 高级选项 → 可选更新”。仅选择与设备匹配的[驱动程序更新](https://support.microsoft.com/zh-cn/windows/hardware/drivers/automatically-get-recommended-and-updated-hardware-drivers)。没有对应项时向小米查询签名驱动。其他驱动已正常运行时请保留。不要关闭签名验证或强制更换 USB 控制器驱动。
4. [WinUSB 自动加载](https://learn.microsoft.com/zh-cn/windows-hardware/drivers/usbcon/automatic-installation-of-winusb)需要匹配的兼容信息。即使显示 WinUSB 正在运行，也只代表识别到共用该标识的一类接口。不能证明型号、固件、读写协议或 SSH 可用。Windows 不执行分区读写。当前读取和还原程序依赖 macOS 可执行文件与两份动态库。缺少对应 Windows 后端时，请用具备下述条件的 Mac 或联系售后。

还可能看到[代码 10](https://learn.microsoft.com/en-us/windows-hardware/drivers/install/cm-prob-failed-start)（启动失败）、[代码 22](https://learn.microsoft.com/en-us/windows-hardware/drivers/install/cm-prob-disabled)（设备被禁用）或[代码 52](https://learn.microsoft.com/en-us/windows-hardware/drivers/install/cm-prob-unsigned-driver)（无法验证签名）。在设备管理器对照该设备的状态。检查时设备消失，请检查数据线后再运行 `detect`。

## 备份与核对

分区操作只供具备独立恢复条件的维护者验证。Apple 芯片 Mac 需要另备匹配版本的 `update`、`libusb.dylib` 和 `libusb-0.1.4.dylib`。目录为 `~/LX06-private/usb/`。程序核对三项 SHA-256。目前没有确认可供普通机主配齐这三个固定版本的下载渠道。缺少文件或校验不符时停止。

1. **完整备份。** 原厂系统仍完好时，在 Mac 上执行 `python3 usb_stock.py backup`。看到“监听已就绪”再接线并上电。程序核对原厂文件系统。电脑的 `~/LX06-private/usb-…/` 保存 `boot0.bin`（6 MiB）、`system0.bin`（40 MiB）和 `stock-record.json`。另在 `~/LX06-private/records/` 保存一份独立登记。两处一起离线保管，切勿上传。
2. **启动文件双备份。** 已有授权时执行表中的 `quick.py backup`。原厂文件分别存为电脑上的 `~/LX06-private/rc.local.original` 和音箱上的 `/data/lx06-stock/rc.local`。已识别的维护版本在这两个目录中另存为 `rc.local.maintenance`。程序核对三份内容，不覆盖冲突文件。此命令不写系统分区，不能替代完整备份。
3. **离线复核。** 在 Mac 或 Windows 执行表中的 `verify`。输入完整备份目录中 `system0.bin` 的路径。还原后可改选这次读回目录中的 `after.bin`。两者都需要同目录的 `boot0.bin` 和备份记录。离线核对只能检查这组文件，无法确认接着的是哪台音箱。无来源记录的旧版副本只能比对旧摘要，不能用于写入。

**先确认设备来源。** 新版还原核对本机登记、整份备份和 USB 设备身份。原厂系统文件须符合支持的固件版本。分区尾部按这台音箱的原始记录核对。身份缺失、为常见占位值或前后变化时会停止。不同音箱的 USB 身份能否稳定区分仍待实机验证。没有验证前请勿写入。切勿自行修改记录或借用别人的备份。

## 原厂还原与故障处理

**写入错误或断电可能导致无法开机。** 先全卸载语音服务并核对原厂报时。还原会移除系统分区中的维护改动，可能失去 SSH，不会清除用户数据。保持供电稳定，确认只连接一台测试设备。

在具备恢复条件的 Mac 上执行 **`python3 usb_stock.py restore`**。输入本机原始 `system0.bin` 的完整路径。确认风险后输入“还原原厂”。按终端提示连接。程序核对完整备份和电脑登记，检查设备和启动分区，完整预读系统分区。再次核对设备身份和启动分区。预读结果与本机备份逐字节一致时写入 0 次。否则最多写入 1 次，立即完整读回 41,943,040 字节，逐字节核对并复查启动分区。

成功时终端显示写入次数和字节数。电脑本次私有目录的 `stock-check.txt` 记录写前、写后及启动分区摘要。请勿公开该目录。写入结果不确定时保持供电，不要重复写入或重启。仅在核对成功后正常冷启动并听取报时。

**独立 Micro-USB 临时启动仍未打通。** 既有内存启动实验仍要挂载可用的 `system0`。其恢复材料含设备私有文件，无法作为通用救援包。直接回写依赖原有引导程序、可用的 USB 通道和完整预读。引导程序损坏、介质短读或无法枚举时，请停止并联系售后。
