# AGENTS.md — 文档与站点维护约定

给 Codex、Cursor 或其他 AI 助手改本仓库文档时遵守。实现代码时仍以对应目录 README 为准。

## 1. 首页只回答三件事

`README.md` / `README_en.md` 首屏只写：

1. **能做什么**（产品卖点：Pro 呼叫豆包全双工随时插话；初代与 Pro 直连 DeepSeek、免中转电脑、保留小爱家控）
2. **我的音箱从哪开始**（链到「支持的音箱」）
3. **看哪个视频**（首屏演示位 + 视频系列表）

首屏**不要**写内部构建代号（如 `duplex10`）、持久版运行环境、试用包不含豆包等门槛；这些放到「支持的音箱」或对应上手页。

## 2. 禁止同类项目引流

- README / 站点首页可以用一两句说明本项目特点（直接跑在音箱上、免中转、保留原生唤醒与家控）。
- **禁止**再加「对比四个开源项目」类表格、导航入口，或把读者导向 XiaoGPT、MiGPT、Open-XiaoAI 等同类项目。
- **可以**在文末「相关项目 / Acknowledgements」致谢实际参考过的项目（`open-xiaoai`、`duhow/xiaoai-patch`、`open-lx01`、`xiaoai-crack` 等），措辞写清是参考/致谢。

## 3. 单一事实来源与全局核对

视频 BV 号、时长、支持机型变更时，必须全局搜索旧值并同步：

- `README.md`、`README_en.md`
- `docs/index.html`、`docs/en/index.html`、`docs/install.html`、`docs/models.html`
- `docs/llms.txt`（以及由 FAQ 生成的 `llms-full.txt` / FAQ HTML）
- 视频系列表按 **06 → 01** 排列

不要写没有实测来源的数字（时长、激活数、测试数量）。

## 4. 新功能 PR 的同步清单

同一 PR 内更新（缺一项不要提文档完成）：

- [ ] 中英文 README
- [ ] `docs/README.md` 上手入口
- [ ] 对应上手页 / 部署页
- [ ] `docs/faq.md` 与 `docs/faq_en.md`（再生成站点 FAQ）
- [ ] 站点相关 HTML
- [ ] `docs/llms.txt`

## 5. 分层

| 读者 | 放哪里 |
|---|---|
| 机主上手、日常使用、FAQ | `docs/` |
| 组件构建、ABI、底层说明 | `device/` 或 `tools/` |
| 实测记录、实验日志 | `docs/testing/` 或 `docs/history/` |

不要把面向机主的使用说明只写在代码目录里；代码目录可留构建细节，并链回 `docs/` 上手页。

## 6. 链接与锚点

- 改标题时**保留旧锚点**（`<a id="...">`），避免外链与书签断裂。
- 移动文件时在原路径留跳转说明。
- 不要伪造不存在的本地图片路径；没有封面时用文本链接或已验证素材。

## 7. 提交前检查

在仓库根目录运行：

```sh
python3 tools/build_pages_faq.py --check
node --check docs/find.js
```

若改了 `docs/faq.md` / `docs/faq_en.md`，先运行 `python3 tools/build_pages_faq.py` 再 `--check`。

更细的站点验收见 [TESTING.md](TESTING.md)「验证文档和网站」一节。文档规则补充见 [docs/README.md](docs/README.md) 文末维护约定。
