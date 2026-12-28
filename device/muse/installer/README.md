# LX06 多模型语音助手 · 持久安装版 V7

这个预览版把小爱、豆包和 Muse 的语音入口放在同一台音箱上。程序保存在 `/data`。机主接好开机入口后，音箱可在通电后自动启动服务。只想临时体验 DeepSeek 的机主可使用[重启后失效的试用包](../../../docs/getting-started/quickstart.md#lx06-部署)。

安装时无需编译。先在小爱音箱 Pro LX06 上检查余量，再上传选定的 `.run` 文件，在音箱的交互式 SSH 终端里运行。电脑只用来解压、上传和显示终端。安装程序、隐藏输入、蓝牙广播、开机切换和回退都在音箱上运行。首次绑定仍需手机 Muse 确认社区设备。

**验证范围**　新助手尚未在未绑定音箱上完整验证首次安装、手机配对、断电恢复和回退。请勿用已绑定的设备重做首次安装。已按旧方式部署的机主保留[原维护与回退工具](../dialogue/permanent/README.md)。公开版与旧版不混装。

## 机主操作

本目录是打包源码。机主使用维护者提供的 `lx06-multimodel-persistent-v7-preview.zip` 及独立的 `.sha256` 校验文件。**目前没有正式发布的安装包。** 不要把本目录里的单个脚本复制到设备上运行。拿到预览包后请按[随包操作说明](QUICKSTART.txt)完成文件校验、上传和菜单操作。

需要板号 3、固件 1.94.14、boot0、只读根分区、已验证的 root SSH 连接和可恢复的开机机制。运行前请核对主机指纹，备份自己的开机配置。助手只管理[公开持久版](../../doubao/PUBLIC.md)的语音入口，不配置 SSH，不修改启动槽或固件，不自动重启。

| 要完成的操作 | 上传的文件 | 在音箱上操作 |
|---|---|---|
| 先检查容量 | `lx06-memory-check.sh` | 核对摘要后执行 `sh ./lx06-memory-check.sh`，按建议选包 |
| 完整安装 | `lx06-multimodel-persistent-v7.run` | 选 1 检查，再运行一次选 2 |
| 分步安装 | 依次上传 `lx06-base.run`、`lx06-pair.run`、`lx06-voice.run` | 每次只保留一个临时包，选 2 继续 |
| 已装公开版，查状态或维护 | `lx06-manage.run` | 选 1 或 3～7。已回退且保留完整程序时，可选 2 重新启用 |

先按[随包操作说明](QUICKSTART.txt)创建私有目录，上传并校验预检脚本。预检只读取 `MemAvailable`、`/tmp` 和 `/data` 的余量。完整包和分步包按本次构建的实际文件长度向上取整到 4 KiB，另预留 1 MiB 展开控制文件。估算假定 `/tmp` 使用内存，每次只存放一个安装文件。

分步安装时，等上一步退出并显示已自动清理。豆包启动后，执行 `sh ./lx06-memory-check.sh pair` 评估配对包，配对后用 `sh ./lx06-memory-check.sh voice` 评估语音包。读数不明或分步包也放不下时，请暂缓上传。

上传选定文件并核对 SHA-256 后，在音箱上执行以下命令。这里以完整包为例。单独的 `--check` 只校验内部载荷。它不能验证下载来源。

```sh
cd /tmp/lx06-setup
sh ./lx06-multimodel-persistent-v7.run --check
sh ./lx06-multimodel-persistent-v7.run
```

- 直接回车退出当前确认步骤。助手只显示状态和提示，密钥必须在隐藏输入提示后粘贴。勿开启终端录制、按键记录或 shell 调试。运行时不要断电。
- 若网关已关闭，输入 `PAIR` 后保持关闭。网关正在运行时，`PAUSE` 仅授权本次临时暂停。相关门锁远程控制和自动化可能中断。状态不明时拒绝广播。
- 新装需要自己的 DeepSeek、豆包密钥和 Muse SDK 令牌。开机时需用自己的启动机制执行一次 `sh /data/lx06-voice/boot.sh`。验证断电恢复前请先退出助手。恢复供电后重新上传临时文件，选 2 继续。
- 邮件唤醒可选，默认关闭。请先看[授权风险和停用方式](../INSTALL.md#可选的邮件唤醒)。选择 6 会删除设备上的邮件授权，保留身份和配对。应用专用密码还需在 Google 账号中撤销。
- 菜单 1 显示当前余量。菜单 2 在安装、启动豆包、写入令牌、配对和安装语音前复查实际余量。已上传的文件只计算一次。配对需要至少 34,501 KiB 可用内存和 23,001 KiB 的 `/tmp` 余量。预检不能保证后续各步都能通过。
- 菜单 2 运行时约每秒读取一次可用内存。退出时显示采样次数和最低值。短于采样间隔的波动可能遗漏。采样进程的标准输入接到 `/dev/null`，不记录密钥、音频或设备日志。

完整验收步骤见[安装与回退](../INSTALL.md#断电与回退验收)。前文所列的菜单对应原电脑工具的同名操作。

## 安装成功后的清理

使用 `/tmp/lx06-setup/`，目录归 root 所有，权限为 `700`。按原文件名上传，把文件权限设为 `600`。选 2 后，助手会在确认本次安装完成时清理临时文件。

| 本次运行的安装包 | 成功条件 | 自动清理 |
|---|---|---|
| `lx06-base.run` | 本次已启动豆包并确认就绪 | 仅基础包 |
| `lx06-pair.run` | 本次已完成绑定，豆包就绪，米家网关状态与配对前一致 | 仅配对包 |
| `lx06-voice.run` 或完整包 | 已确认语音开机入口和全双工待机 | 当前包和匹配本版的 `lx06-memory-check.sh` |

清理后会显示已删除文件的总大小和当前余量。可用内存还受其他进程影响。需要更改邮件设置或回退时，按[随包操作说明](QUICKSTART.txt)上传并校验 `lx06-manage.run`。

取消、失败、只查状态、已经装好或使用维护包时，助手会保留上传文件。文件被替换、改名、链接到其他位置，或目录及权限无法确认时，助手跳过清理。遇到中断先检查状态，确认后台任务已结束，再处理自己上传的文件。请保留 `/data` 下的程序、账号、授权和回退文件。

## 维护者打包

以下命令只在构建电脑上运行。完成 [Muse 公开构建](../BUILD.md)至全双工和四键程序，保留同一终端的 `WORK`、`INPUTS`、`CARGO_HOME`、`MUSE_SDK_DIR` 和 `MUSE_TEST_PYTHON`。还需要构建使用的 XZ 源码包、BlueZ 和 SDK 检出目录、固定的 Alpine APK 缓存、Git 和系统 C 编译器。无需机主的任何账号或备份。

```sh
export CARGO_NET_OFFLINE=true UV_OFFLINE=1 PIP_NO_INDEX=1
export ZIG_GLOBAL_CACHE_DIR="$WORK/installer-zig"
export ZIG_LOCAL_CACHE_DIR="$WORK/installer-zig-local"
PAIR="$(dirname "$MUSE_SDK_DIR")"
TOOL=device/muse/installer
python3 -IB "$TOOL/release.py" "$INPUTS" "$WORK/doubao" "$WORK/build" "$PAIR" \
    "$HOME/Downloads/xz-5.8.4.tar.gz" "$WORK/preview"
python3 -IB "$TOOL/test_input.py"
python3 -IB "$TOOL/test_installer.py" "$WORK/preview"
(cd "$WORK/preview" && shasum -a 256 -c SHA256SUMS && shasum -a 256 -c lx06-multimodel-persistent-v7-preview.zip.sha256)
```

输出目录必须不存在。只做离线回归时，也可以运行下面的命令，生成预检脚本、五个原始运行文件和校验清单。该目录不包含再分发材料。

```sh
python3 -IB "$TOOL/build.py" "$INPUTS" "$WORK/doubao" "$WORK/build" "$PAIR" "$WORK/raw"
```

打包工具先验证公开豆包基线、启动摘要、配对程序、四键客户端和第七版运行清单。然后复用原安装工具生成的设备命令，编译静态 AArch64 终端输入程序。启动时只展开控制文件，按需读取其余载荷。密钥输入程序要求终端输入和匿名管道输出。测试使用本机伪终端与设备替身，不访问真实音箱、蓝牙或云端账号。

ZIP 含操作说明、校验清单和[组件来源及许可](THIRD-PARTY.md)。当前仅供本地验证。打包脚本不上传文件，不创建 Release。请勿把本地产物、账号、设备日志或授权提交到仓库。
