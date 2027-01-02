// Both landing pages share these shortcuts. Queries stay in this tab.
(() => {
  const en = document.documentElement.lang === "en";
  const base = "https://github.com/open-speaker-llm/xiaomi_ai_llm/blob/main/";
  // File, Chinese title, English title, additional search terms.
  const topics = [
    ["docs/runbooks/operations.md#s12a", "S12A · 状态和日志", "S12A · Status and logs", "IDLE HOOK native_first_client.log 启动 进程"],
    ["docs/runbooks/operations.md#lx06-日常操作", "LX06 · 状态和日志", "LX06 · Status and logs", "manager.sh FULL_READY client.log final_to_post_ms 临时包 持久包 延迟"],
    ["docs/reference/configuration.md#选择模型后端", "S12A · 换模型和密钥", "S12A · Models and API keys", "切换 DeepSeek GLM Kimi MiniMax BACKEND DEEPSEEK_API_KEY LLM_API_BASE LLM_API_KEY LLM_MODEL native_first.env"],
    ["docs/runbooks/troubleshooting.md#lx06-排障", "LX06 · 无法启动、出声或追问", "LX06 · Startup, audio or follow-up errors", "FULL_READY START_REQUESTED MemAvailable LX06-ROUTE-RECEIVED LX06-ROUTE-POST LX06-FOLLOWUP 没声音 无声 没反应 启动后没反应 不接管 无法接管 续听 排障 no sound no response"],
    ["docs/runbooks/troubleshooting.md#9-tts-路线排障", "S12A · 有文字却没声音", "S12A · No sound after a reply", "TTS 无声 不出声 播放 403 EdgeTTS ettsc Dirac tts_test bypass"],
    ["docs/getting-started/conversation.md", "S12A / LX06 · 开启追问", "S12A / LX06 · Enable follow-ups", "免唤醒 连续对话 native_live 续听 FOLLOWUP_TIMEOUT boot1 VAD 首轮 停顿 说不完 截断"],
    ["docs/reference/hardware.md", "S12A / LX06 · 型号和固件", "S12A / LX06 · Hardware and firmware", "ROM board 板号 MDZ-25-DA 1.54.8 1.76.54 1.94.14 boot0 boot1 mtdblock"],
    ["docs/getting-started/bringup.md#s12a", "S12A · 串口与 SSH", "S12A · UART and SSH", "拆机 接线 CH340 USB-TTL SH1.0 JST failsafe 线材"],
    ["docs/getting-started/quickstart.md#s12a-部署", "S12A · 第一次安装", "S12A · First install", "部署 上传 scp /data 密钥 native_first.env 快速上手 客户端"],
    ["docs/getting-started/lx06-quick.md", "LX06 · 三模型快装预览（未发布）", "LX06 · Quick installer preview (unpublished)", "Mac Windows Muse DeepSeek 豆包 蓝牙 配对 手机授权 续装 卸载 重启 中断 恢复 recover status 快速安装 quick.py"],
    ["docs/getting-started/lx06-usb.md", "LX06 · Windows USB 检查和备份还原", "LX06 · Windows USB checks and stock backups", "WinUSB Windows USB 驱动 枚举 检查 备份 还原 system0 usb_stock.py detect verify"],
    ["docs/getting-started/bringup.md#lx06", "LX06 · 原厂机首次接入", "LX06 · Stock speaker setup", "小爱音箱 Pro 拆机 主板 Micro-USB 照片 root SSH 首次登录"],
    ["docs/getting-started/bringup.md#lx06-compare", "LX06 · 1.94.13 只读比对", "LX06 · 1.94.13 read-only comparison", "固件 兼容性 USB SSH lx06-compare.sh 反馈"],
    [en ? "docs/faq_en.md#lx06-trial" : "docs/faq.md#lx06-trial", "LX06 · 已有 SSH 还需要四份材料吗？", "LX06 · Do I need the four build files?", "四份已验证的构建材料 四份材料 构建临时包 verified-result.json target-probe.log"],
    ["device/doubao/README.md", "LX06 · 豆包实时语音", "LX06 · Doubao Realtime Voice", "打开豆包 呼叫豆包 全双工 连续对话 插话 打断 退出豆包 绿灯 双音 duplex10 Doubao voice interrupt"],
    ["device/doubao/DEPLOY.md", "LX06 · 豆包部署和密钥", "LX06 · Doubao setup and key", "豆包语音 安装 持久版 运行时 API Key voice.key duplex10"],
    ["tools/lx06-route/README.md#构建", "LX06 · 开发者构建", "LX06 · Developer build", "ABI 材料 输入 verified-result.json target-probe.log ettsc xzdec Zig --native-followup --voice-cues"],
    ["docs/getting-started/quickstart.md#lx06-部署", "LX06 · 免编译试用包与首次问答", "LX06 · Trial and voice checks", "1.94.14 下载 预编译 安装包 Releases install.sh 临时包 部署 安装 SSH 报时 西湖 追问 FULL_READY 提示音"],
    ["docs/reference/configuration.md#lx06-分流包", "LX06 · 密钥和包配置", "LX06 · Key and settings", "DeepSeek API_KEY 直连 模型 联网搜索 提示音 追问 full.env"],
    ["docs/runbooks/operations.md#lx06-停止", "LX06 · 停止并恢复原厂", "LX06 · Stop and restore", "RESTORED manager.sh 停用 临时包 恢复"],
    ["docs/runbooks/operations.md#客户端", "S12A · 启动、停止和重启", "S12A · Start, stop or restart", "native_first_client.sh init.sh 关闭 停用"],
    ["docs/runbooks/autostart.md#lx06-自启动", "LX06 · 持久部署与自启动", "LX06 · Install at boot", "开机 重启 紧凑包 共享运行时 shared-runtime autostart"],
    ["docs/runbooks/autostart.md#s12a", "S12A · 开机自启动", "S12A · Autostart", "rc.local /data/init.sh 断电 恢复 native_first_autostart.log"],
    ["docs/reference/diagnostics.md#在音箱上运行", "S12A · 只读诊断", "S12A · Read-only diagnostics", "speaker_doctor.sh DOCTOR_SUMMARY UNKNOWN FAIL PASS WARN 退出码 排障"],
    ["docs/reference/configuration.md#再选文字怎样变成声音", "S12A · 语音合成和音色", "S12A · Change voice or TTS", "TTS_ENGINE TTS_SERVER DEVICE_TTS_VOICE TTS_FALLBACK_NATIVE 云健 换声音 电脑 ettsc"],
    ["docs/reference/configuration.md#转-llm-提示音", "S12A · 提示音与音量", "S12A · Adjust chimes", "LLM_ROUTE_BEEP LLM_END_BEEP 增益 咚咚 绿灯 接管 结束音"],
    ["docs/reference/configuration.md#联网搜索", "S12A · 开关联网搜索", "S12A · Web search settings", "DeepSeek 新闻 关闭 查询 搜索中 LLM_WEB_SEARCH LLM_WEB_FILLER LLM_WEB_FALLBACK auto 垫话"],
    ["docs/reference/native-web-search.md#回答来源和失败", "S12A · 搜索失败与来源", "S12A · Search errors and sources", "联网 新闻 401 402 403 429 余额不足 密钥 无法联网 WEB Search Fetch"],
    ["docs/reference/configuration.md#会话与可选组件", "S12A · 结束对话、换话题与历史", "S12A · Exit, reset and history", "追问 退下 上下文 FOLLOWUP_EXIT_ENABLED FOLLOWUP_RESET_ENABLED LLM_HISTORY_TURNS LLM_SYSTEM_PROMPT"],
    ["docs/reference/server.md#准备与启动", "S12A · 启动电脑语音服务", "S12A · Run a TTS server", "tts-only ffmpeg Mac NAS FastAPI TTS_SERVER server 电脑常驻"],
    ["docs/reference/diagnostics.md#m03-分段计时", "S12A · 定位回答延迟", "S12A · Trace latency", "LATENCY 慢 首声 分段 计时 M03 timing"],
    ["docs/runbooks/troubleshooting.md#ssh-连接被拒绝或启动分区改变", "S12A · SSH 失联", "S12A · SSH connection refused", "登录 连接失败 进不去 拒绝 boot0 boot1 OTA 分区"],
    ["docs/runbooks/troubleshooting.md#2-启动后没反应", "S12A · 启动后没反应", "S12A · No response after startup", "开机 无反应 IDLE HOOK 没有反应 无法启动 没启动"],
    ["docs/runbooks/operations.md#boot1-首轮本地判停", "S12A · 首轮判停状态", "S12A · Check speech endpoint detection", "boot1 native_endpoint ENDPOINT_READY NATIVE_ENDPOINT_ENABLED VAD Silero 停顿 截断"],
    ["docs/runbooks/troubleshooting.md#8-追问失败或续听时响起欸", "S12A · 不能追问或多了一声“欸”", "S12A · Follow-up failures", "免唤醒 续听 识别 boot1 native_asr healthy native_live"],
    ["docs/runbooks/troubleshooting.md#5-原生不支持时听到还在学习中", "S12A · 小爱先说“还在学习中”", "S12A · Native failure before handoff", "guard 拦截 漏音 失败提示 误判 fallback"],
    ["docs/runbooks/troubleshooting.md#7-llm-音量忽大忽小", "S12A · 回答忽大忽小", "S12A · Volume changes", "音量 声音 音效 LLM_MASTER_VOLUME 过大 过小"],
    ["docs/concepts/native-first.md#4-识别之后交给谁回答", "S12A / LX06 · 谁来回答", "S12A / LX06 · Routing rules", "分流 原生优先 原理 接管 家电 开灯 时间 DeepSeek"],
    [en ? "docs/faq_en.md#compare" : "docs/faq.md#compare", "本项目特点：直连音箱、免中转", "Project traits: on-speaker, no relay", "直接跑在音箱 免中转 免 Docker 原生唤醒 家控 项目特点 区别 native-first"],
    ["docs/reference/s12-model-comparison.md", "S12 与 S12A 差异", "S12 vs S12A differences", "S12 黑板 1.74.18 型号对比 社区实测"],
    [en ? "docs/faq_en.md#always-on" : "docs/faq.md#always-on", "S12A / LX06 · 不用常开电脑", "S12A / LX06 · Turn off the computer", "直连 关机 电脑能关 中转 NAS TTS_ENGINE device server always on relay"],
    ["docs/history/2026-09-09-parallel-wake-reference.md#验证", "S12A · 播报中开灯实测", "S12A · Lights during playback", "boot1 新闻 开灯 边播边开灯 家控 并行唤醒 AEC 回声消除"],
    ["docs/concepts/glossary.md", "术语表", "Glossary", "ASR TTS VAD KWS PCM AIVS boot0 boot1 SSH 是什么"],
    ["docs/status.md#双系统能力对照", "S12A / LX06 · 实测能力", "S12A / LX06 · Tested features", "支持 范围 固件 状态 验收 对比 真机"],
    ["docs/testing/README.md", "按主题查测试记录", "Test records by topic", "S12A LX06 回归 测试 验收 证据"],
    ["docs/runbooks/troubleshooting.md#反馈问题", "报告问题前的检查清单", "Issue checklist", "issue 反馈 日志 脱敏"]
  ];
  const input = document.getElementById("query");
  const more = document.getElementById("more");
  const results = document.getElementById("results");
  const count = document.getElementById("count");
  const normalize = value => value.normalize("NFKC").toLowerCase().replace(/[\s._-]/g, "");
  const entries = topics.map(([path, zh, english, words]) => {
    const item = document.createElement("li");
    const link = document.createElement("a");
    link.href = base + path;
    link.textContent = en ? english : zh;
    item.append(link);
    return { item, text: normalize([zh, english, words].join(" ")) };
  });
  const initialCount = 6;
  let expanded = false;
  function filter() {
    // Chinese queries often put the model right next to the symptom, e.g. "LX06追问".
    const query = input.value.normalize("NFKC").replace(/(s12a|lx06)/gi, " $1 ");
    const terms = query.split(/\s+/).map(normalize).filter(Boolean);
    const hits = entries.filter(entry => terms.every(term => entry.text.includes(term)));
    const all = expanded || terms.length > 0;
    results.replaceChildren(...hits.slice(0, all ? hits.length : initialCount).map(hit => hit.item));
    more.hidden = terms.length > 0;
    more.setAttribute("aria-expanded", String(expanded));
    more.textContent = expanded ? (en ? "Show fewer" : "收起") : (en ? "Show all topics" : "展开全部主题");
    count.textContent = !terms.length ? "" : hits.length
      ? (en ? hits.length + " found" : hits.length + " 项")
      : (en ? "No matches. Try fewer words or browse all guides." : "没有匹配项。请缩短关键词，或查看完整目录。");
  }
  input.addEventListener("input", filter);
  more.addEventListener("click", () => {
    expanded = !expanded;
    filter();
    if (expanded) results.querySelectorAll("a")[initialCount]?.focus();
    else input.focus();
  });
  document.getElementById("filter").hidden = false;
  filter();
})();
