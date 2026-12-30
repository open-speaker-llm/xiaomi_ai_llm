# 构建和校验 LX06 豆包稳定版

`duplex10` 对应的源码位于 `device/doubao/`。[固定清单](releases/duplex10.sha256) 包含 7 项 SHA-256。[使用说明](README.md) · [部署条件](DEPLOY.md) · [验证记录](VALIDATION.md)

在 Mac 仓库根目录执行命令。下文的本地测试和构建不会打开麦克风、调用豆包、读取语音密钥或安装到音箱。首次下载 Rust 依赖可能需要联网。已有依赖缓存时可设置 `CARGO_NET_OFFLINE=true`。

## 源码结构

| 文件 | 作用 |
| --- | --- |
| [build.sh](build.sh)、[route/prepare.py](route/prepare.py) | 导出匹配的 LX06 代码，在独立目录加入两条口令，构建并校验程序 |
| [route/invocation.h](route/invocation.h)、[route/dispatch.sh](route/dispatch.sh) | 只接受完整启动口令，核对物理唤醒、事件时效、静音和文件权限 |
| [lx06_adapter.c](lx06_adapter.c)、[lx06_duplex.h](lx06_duplex.h) | 从原厂处理后的音频中取第一路。只在匹配本次唤醒且有有效收音授权时转发 |
| [src/lx06.rs](src/lx06.rs)、[src/entry.rs](src/entry.rs)、[route/duplex_led.sh](route/duplex_led.sh) | 管理本地音频连接、收音授权、双音和灯环交接 |
| [src/main.rs](src/main.rs)、[src/protocol.rs](src/protocol.rs) | 读取独立密钥，建立 TLS 和 WebSocket 连接，解析语音事件、用量和退出口令 |
| [src/duplex.rs](src/duplex.rs) | 并行收音和播放，处理插话、旧回复、沉默超时和关闭确认 |
| [src/exit_watch.rs](src/exit_watch.rs) | 跟踪当前语句的退出口令、安静帧和一次性判停请求 |

`lx06-duplex` 是当前设备入口。全双工使用模型版本 `1.2.6.1`，默认音色为 `zh_female_vv_jupiter_bigtts`。客户端支持通过进程环境变量 `DOUBAO_VOICE` 选择音色。输入为 16 kHz、单声道、16 位小端 PCM。每两块 10 毫秒输入组成一个 640 字节的上行帧。回复为 24 kHz 的 `pcm_s16le`。

## 公开版与旧版的启动时序

`--public` 和 `--public-muse` 都构建 V8 修订 2 的豆包客户端。接到豆包的 `session.created` 后先写入 `pending`。原厂音频转发器会拒绝此时的转发请求。两声提示音全部写完、播放器正常退出、静音和唤醒归属复核通过后，才签发可转发音频的授权。超时或出错就释放连接。灯环程序不参与收音判定。

灯环程序复用 DeepSeek 的思考灯交接规则。首次查询只有思考灯 2 时，从 `route.pending` 读取豆包会话编号，复查分流进程、最新原厂事件、唤醒标记、有效通话和静音状态。仅在复查时仍只有灯效 2 才请求关闭一次。灯光接口只接收灯效编号，核对与关灯之间仍有极短的时间差。保留原厂的 `Dialog.Finish`。无论请求成功与否，均须连续两次确认灯环空闲才绘制。收尾灯 11 再次出现时先让出灯环。交接后重新检查会话和 `duplex.play`。正在播放就显示跑马灯，仍在听就亮常绿灯。没有独立定时任务在回答途中补亮常绿灯。

`--stable` 和 `--voice-route` 用于复现旧版，构建脚本只在这两种模式下启用旧时序。[原灯环脚本](releases/duplex10-led.sh)也供 Muse 生成原有灯环程序。Muse 的提示和收音规则保持不变。

## 全双工和退出规则

1. 原厂助手识别到完整启动口令后，分流脚本核对本次物理唤醒、事件时效和静音状态。豆包确认会话建立后，音箱才允许转发本次唤醒的音频。
2. 等待和播放期间共用一个 WebSocket 会话。收到新语句的说话起点时，客户端停止旧播放、清空待播数据，等到匹配新语句的回复头才接收音频。
3. 最终识别命中完整退出口令时直接结束。近音口令还需匹配当前语句。最终结果未到时，完整口令至少稳定 1.1 秒、连续安静至少 0.8 秒且未播放，才允许备用退出。仅有开头或部分口令时，客户端最多请求服务端判停一次。
4. 较长的结束请求可由同轮告别确认。即使用户的转写没命中口令，当前回复的首次完整文字明确告别，也可结束会话。否定、引用和翻译等场景受保护。普通客套话还需同时检测到结束请求。
5. 主动告别时先停止上行，再等当前告别语播完。等待首段音频最长 1.2 秒，告别阶段最长 5 秒。若已播完则直接关闭。客户端先释放本地收音和播放，再请求关闭会话，等待服务端确认的时限为 750 毫秒。

## 准备分流源码

在仓库根目录执行下方命令。`--check`、`--stable` 和 `--voice-route` 默认使用当前源码目录。完整的源码 ZIP 和浅克隆都可以使用，无需获取其他分支。请保留整个项目的目录结构。

构建脚本按[分流源码清单](releases/duplex10-route.sha256)逐项核对文件内容，只把通过校验的文件复制到临时目录。脚本只修改临时副本。出现 `LX06 route input mismatch` 时，先核对文件与清单是否来自同一版本。维护分流代码后，需重新验证适配器、测试和稳定版产物。

如需复验历史离线备份，可设置 `DOUBAO_ROUTE_ARCHIVE` 指向原始 `route-base.tar` 的绝对路径。脚本在解包前要求归档的 SHA-256 为 `d47cb3679fb8745fa46a54c60fc5b7ce726b577b299195bbd0554e0415663758`。执行 `unset DOUBAO_ROUTE_ARCHIVE` 恢复默认行为。

仅旧版 RAM 构建（传入两个路径且未指定模式）使用已发布的 `lx06-1.94.14-trial.1` 提交。缺少该版本时，在 Git 仓库中执行 `git fetch origin tag lx06-1.94.14-trial.1`。

## 本地回归测试

需要 `rustup`、Rust、C 编译器、Python 3 和上述分流源码。测试不依赖私有构建输入。第一条命令覆盖 Rust 单元测试、编解码、C 音频转发、分流和灯环模拟。通过时输出 `LX06_DOUBAO_CHECK_OK`。单独的长句回环测试耗时约 29 秒。

```sh
sh device/doubao/build.sh --check
export PATH="$(dirname "$(rustup which cargo)"):$HOME/.cargo/bin:$PATH"
cargo test --manifest-path device/doubao/Cargo.toml --locked fourteen_seconds -- --ignored --nocapture
```

请保留 `fourteen_seconds` 过滤条件。另有两项标为 `ignored` 的联网测试，会向豆包发送指定音频并消耗额度。

## 重建稳定版

新装请按[公开持久版](PUBLIC.md)构建。下文的 `--stable` 用于复现已有设备的旧包，只适用于保留了原验证材料和共享文件的维护者。

实测环境为 Apple Silicon、Rust 1.96.0、Zig 0.16.0、cargo-zigbuild 0.22.3 和 Python 3.14.4。交叉编译需要 Rust 目标 `aarch64-unknown-linux-musl`。`Cargo.lock` 固定 Rust 依赖。其他工具链的输出可能不同。

此外需要与目标设备匹配的构建材料。下表列出 `INPUTS` 下的相对路径。仓库不分发设备诊断记录或共享运行文件。缺少这些输入时，仍可完成上面的本地测试。

| 相对路径 | 用途 |
| --- | --- |
| `diagnostics-v1/verified-result.json`、`diagnostics-v1/target-probe.log` | 固件 ABI 验证结果与对应证据 |
| `ettsc-aarch64-v1/ettsc` | DeepSeek 分流使用的语音合成程序 |
| `decoder-minimal-v2/xzdec` | 已验证的解压程序 |
| `package-v27/core.tar.xz`、`package-v27/xzdec` | 与音箱 `/data/lx06-full/` 匹配的共享文件 |

用实际输入目录替换示例中的 `INPUTS`。输出目录必须尚未创建。脚本不会上传或安装文件。

```sh
(
  set -eu
  INPUTS="$HOME/lx06-build-inputs"
  mkdir -p dist
  out=dist/doubao-local-duplex10
  sh device/doubao/build.sh "$INPUTS" "$out" --stable
  cd "$out"
  shasum -a 256 -c SHA256SUMS
)
```

`--stable` 会把本次生成的清单与 [duplex10 固定清单](releases/duplex10.sha256) 逐字节比较。只有完全一致才输出 `LX06_DOUBAO_STABLE_OK duplex10`。随后应看到 7 项 `OK`。开发其他版本可用 `--voice-route` 生成独立安装包，该选项不要求与稳定版相同。

`persistent/` 中包含 `core.tar.xz`、`doubao-voice`、`manager.sh`、`install.sha256`、`payload.sha256` 和 `shared.sha256`。外层的 `adapter.sha256` 记录音频适配库的摘要。核对具体版本时请同时检查 `doubao-voice` 和 `install.sha256`。不同版本可能共用同一份 `payload.sha256`。

开机入口校验管理器，管理器提供客户端校验值，分流脚本在启动前核对客户端。设备还需共享运行文件、独立密钥和设备专用开机入口。覆盖单个程序会破坏这组校验关系。请按[部署与密钥](DEPLOY.md)逐项核对。

## 可选的联网验证

仅使用已获准上传的合成语音。此测试不启用麦克风，会消耗语音额度，并在测试目录写入回复文件。准备私有目录 `dist/doubao-duplex-synthetic/` 及三个 16 kHz、单声道、16 位小端 PCM 裸音频文件。

1. `long.pcm` 请求慢慢数到五十。
2. `cut.pcm` 打断并要求只回答“香蕉”。
3. `quit.pcm` 说“退出豆包”。验证较长请求时，可替换为“麻烦现在退出豆包，谢谢”。

测试会在联网前拒绝不足一帧、奇数字节或全零的音频。测试通过需要收到前两次回复，且结束原因为 `exit`。仅等待静默超时会导致测试失败。使用较长请求时，核对日志中是否有 `DOUBAO_EXIT_CONFIRM request=true farewell=true`。

验证豆包主动告别时，用另一份合成的 `quit.pcm`，例如“我要结束这段聊天了，你可以退下了”。在下面的测试子进程中设置 `export DOUBAO_EXPECT_FAREWELL=1`。此时测试要求停止上行、播放第三段告别语，并以 `exit` 结束。若云端改写后直接命中口令，测试会因未经过主动告别路径而失败。默认测试仍只期望两段回复。

将豆包语音 API Key 单独保存在 `$HOME/.config/doubao/voice.key`。文件仅含一行密钥，归当前用户所有，权限为 600。避免把密钥放入命令参数、Git 或测试日志。

```sh
(
  umask 077
  export PATH="$(dirname "$(rustup which cargo)"):$HOME/.cargo/bin:$PATH"
  export DOUBAO_SYNTH_DIR="$PWD/dist/doubao-duplex-synthetic"
  export DOUBAO_KEY_FILE="$HOME/.config/doubao/voice.key"
  cargo test --manifest-path device/doubao/Cargo.toml --locked synthetic_duplex -- --ignored --nocapture
)
```
