# LX06 快速安装预览版

快装工具和原项目使用 MIT 许可，见 LICENSE。快装包沿用下列 V8 组件和许可。机主只需使用 README.txt 中的电脑端命令。安装器自动发送 tasks.tar 和所选服务需要的归档。不要手动执行 source 目录中的旧版安装或配对说明。

蓝牙组件改动了等待手机发现设备的时间，见 source/stage/probe.c 和 source/pairing/session.sh。在 source 目录内用 Zig 0.16.0 执行 sh stage/build-quick.sh 可重建 radio。上游来源和许可证见下文。随附的开源测试向量只供构建和互通测试。USB 维护依赖的 update、libusb 动态库和机主的备份均需另备。它们不在此包内。

两套豆包程序和 Muse 语音程序由快装构建脚本重新编译。独立运行包中的旧中转默认地址改成本机回环地址。快装不会连接开发者电脑。构建步骤见项目 tools/lx06-quickstart/README.md。以下是复用的 V8 修订 4 组件和构建材料。
