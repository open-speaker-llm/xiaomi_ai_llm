# 小爱音箱 Pro · LX06 免编译试用

适用于 LX06、固件 `1.94.14`、板号 `3`、`boot0`、只读根分区 `/dev/mtdblock4`。只在自有或授权设备上使用。请先确认能通过 SSH 以 root 登录、有恢复途径，且小爱能正常报时。助手不会开通 SSH、刷写固件或修改启动项。

固件为 `1.94.13` 时请保留原版本，按[只读比对说明](https://github.com/open-speaker-llm/xiaomi_ai_llm/blob/main/docs/getting-started/bringup.md#lx06-compare)反馈结果。此 ZIP 不支持该版本。无需为试用升级固件。

## 第一次使用

1. 在 macOS 或 Linux 电脑上核对 ZIP 的 SHA-256 与发布者提供的值一致。完整解压，在含有 `install.sh` 的目录打开终端。需要 Bash、OpenSSH、awk 以及 shasum 或 sha256sum。
2. 运行 `bash install.sh check`。输入音箱的 IP 地址或已有 SSH 别名。端口可回车沿用 SSH 配置。首次连接请核对主机指纹。检查时会比对八个原厂语音文件，不上传安装包。
3. 检查通过后，运行 `bash install.sh`。按提示输入连接信息和自己的 DeepSeek API 密钥。输入不显示。助手沿用已有密钥，不覆盖。请勿把密钥放在命令行、截图或问题反馈中。
4. 等待 `FULL_READY`。说“小爱同学，现在几点了？”确认小爱报时。报时结束后说“小爱同学，用一句话介绍杭州西湖。”听到提示音后，确认绿灯亮起并播报回答。

本包支持直连 DeepSeek、提示音和免唤醒追问。自动联网搜索关闭。安装会短暂重启原厂语音服务。试用包不随音箱重启而自启动。日常问答需要联网。语音识别使用小米服务，模型问答和语音合成分别使用 DeepSeek 和微软在线服务。模型调用可能产生费用。

## 结束试用

在同一目录运行以下命令。每条命令都会询问音箱地址和端口。

| 电脑命令 | 作用 |
|---|---|
| `bash install.sh verify` | 仅校验解压出的安装文件，不联网 |
| `bash install.sh check` | 连接音箱并只读检查，不上传试用包 |
| `bash install.sh status` | 检查当前试用包是否就绪 |
| `bash install.sh stop` | 停止试用，确认小爱还能报时 |
| `bash install.sh clean` | 停止后移除本次试用包和本次新建且未变更的密钥 |

试用包位于 `/tmp/lx06-route-package`，运行目录位于 `/tmp/lx06-full`。密钥保存在 `/data/lx06-full/api_key`。**如需清除本次新建的密钥，先 stop 再 clean，然后再重启。** 重启会清空临时目录，包括密钥归属记录，已保存的密钥仍会保留。助手不会删除归属不明的密钥。清理后运行日志和已停止的临时运行目录可保留到下次重启。

收到设备不匹配提示时停止安装。遇到旧包或服务冲突时请用原包查看状态，切勿覆盖。看到 `START_REQUESTED` 只表示启动请求已受理。等待超时请使用 status 并查看[排障说明](https://github.com/open-speaker-llm/xiaomi_ai_llm/blob/main/docs/runbooks/troubleshooting.md#lx06-排障)。

## 对应源码

`source/device/ettsc` 含语音合成客户端、依赖锁、补丁和许可。使用 Rust 1.96.0、cargo-zigbuild 0.22.3、Zig 0.16.0。在该目录执行以下命令。统一编译路径可避免在程序中写入个人目录。

```sh
rustup target add aarch64-unknown-linux-musl
unset CARGO_ENCODED_RUSTFLAGS
export RUSTFLAGS="--remap-path-prefix=${CARGO_HOME:-$HOME/.cargo}=/build/lx06-public/.cargo"
cargo zigbuild --locked --release --target aarch64-unknown-linux-musl
```

依赖许可见 `licenses/`。XZ Utils 源码包内含 COPYING 和 0BSD 等许可。在 `source` 目录运行 `sh build_xz_decoder.sh xz-5.8.4.tar.gz decoder` 可重建解码器。详见[项目构建说明](https://github.com/open-speaker-llm/xiaomi_ai_llm/blob/main/tools/lx06-route/README.md)。
