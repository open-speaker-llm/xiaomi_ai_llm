# LX06 多模型语音助手 V8 修订 4 纯语音版的组成

持久安装版预览包供机主在自己的设备上验证。预检脚本可通过 SSH 标准输入运行，只上传建议的 `.run`。对应源码、依赖清单与许可随 ZIP 留在电脑上。各上游文件保留自己的许可。项目的 MIT 许可见 `LICENSE`。

- [项目源码及安装助手](https://github.com/open-speaker-llm/xiaomi_ai_llm/tree/codex/lx06-muse-mail-wake/device/muse/installer)提供构建命令和适用范围。安装脚本、终端输入助手和配对接收器源码在 `source/installer/`。接收器使用 Zig 0.16.0 标准库和 musl，随包许可见 `licenses/zig/LICENSE` 和 `licenses/musl/COPYRIGHT`。
- 按需分流的源码和离线测试见 `source/route/`。可选豆包程序的装载逻辑见 `source/permanent/models.sh`。预览包包含所有选项的安装材料。安装助手按所选服务写入运行文件。
- 蓝牙服务使用 [BlueZ](https://github.com/bluez/bluez/tree/fc302ab6774cbf2ad20bd7a020bb0eff353863de) 和 [Muse Gadget SDK](https://github.com/meta/muse-gadget-sdk/tree/e09d853cb949c707c443a98f8463cd83226885dc)。所用 BlueZ 源文件含 GPL-2.0-or-later 和 LGPL-2.1-or-later 声明。SDK 使用 Apache-2.0。参见 `source/bluez/`、`source/sdk/`、`source/pairing/` 和 `source/stage/`。对应上游测试向量仅供重建，不包含机主身份和授权。配对程序从音箱的蓝牙获取手机确认。
- 按[构建指南](https://github.com/open-speaker-llm/xiaomi_ai_llm/blob/codex/lx06-muse-mail-wake/device/muse/BUILD.md)重建蓝牙组件。使用固定提交的 Git 检出、Python 3.12.13、Zig 0.16.0、Rust 1.96.0 和 cargo-zigbuild 0.22.3。蓝牙程序由 C 编写。Rust 配对进程实现 SDK 社区设备协议，使用 ring 和 rustls。固定 CA 证书来自 certifi 2026.11.20。Python、SDK 测试模块及夹具仅供构建机使用。
- 语音合成使用修改过的 Edge TTS 组件。见 `source/device/ettsc/NOTICE.edge-tts.md`、该目录内的源码、构建材料及 LGPL 和 GPL 全文。解码器由随附的 XZ Utils 5.8.4 源码构建，使用 `source/build_xz_decoder.sh`。完整公开运行环境的构建步骤见[公开持久版](https://github.com/open-speaker-llm/xiaomi_ai_llm/blob/codex/lx06-muse-mail-wake/device/doubao/PUBLIC.md)。
- Rust 运行依赖清单见 `licenses/crates.txt`、`licenses/doubao.txt`、`licenses/muse.txt` 和 `licenses/muse-pair.txt`。对应许可按依赖名称和版本存放。
- 预览包仍需在未绑定的 LX06 上用同一份安装包完成新绑定、通话、断电恢复和自动清理的全程验证。公开发行前请复核各组件和提示音的再分发条件。
