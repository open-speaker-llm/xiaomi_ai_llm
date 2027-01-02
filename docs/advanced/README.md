# 进阶与排障

[文档中心](../README.md) › **第四层**

机型首次接入见[第二层](../devices/README.md)，模型配置见[第三层](../models/README.md)。本层按现象与日常维护查阅。

## 按现象排障

- [排障手册](troubleshooting.md)：SSH 连不上、开机自启没起、有文字没声音、追问失败等
- [日志与状态](operations.md)：客户端 / LX06 管理器、停止与恢复
- [断电恢复与自启动](autostart.md)
- [双系统维护](owner-maintenance.md)（S12A OTA / 分区）
- [boot0 SSH 细则](boot0-ssh.md) · [boot1 SSH 细则](boot1-ssh.md)

## 日常运行

- [追问与停顿续说](conversation.md)
- [配置参考](../reference/configuration.md)（参数细节仍以 reference 为单一来源）
- [诊断](../reference/diagnostics.md)

## 原理与参考

- [原生优先对话流程](../concepts/native-first.md)
- [启动与双分区](../concepts/boot-and-partitions.md)
- [术语表](../concepts/glossary.md)
- [硬件](../reference/hardware.md) · [协议](../reference/native-protocol.md) · [服务端](../reference/server.md)

开发验证记录在 `docs/dev/`，用户导航不链入。
