#!/usr/bin/env python3
"""Build static FAQ pages, FAQPage JSON-LD and llms-full.txt from docs/faq*.md."""

import argparse
import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
GH = "https://github.com/open-speaker-llm/xiaomi_ai_llm/blob/main/"
SITE = "https://open-speaker-llm.github.io/xiaomi_ai_llm/"

NAV_ZH = """
  <header class="top">
    <div class="wrap">
      <p class="brand"><a href="./">小爱音箱 × DeepSeek · 豆包</a></p>
      <nav aria-label="主导航">
        <a href="./">首页</a>
        <a href="models.html">机型</a>
        <a href="install.html">安装</a>
        <a href="faq.html" aria-current="page">常见问题</a>
        <a href="./#find">查文档</a>
        <a href="en/">English</a>
        <a class="repo" href="https://github.com/open-speaker-llm/xiaomi_ai_llm">GitHub ↗</a>
      </nav>
    </div>
  </header>
"""

NAV_EN = """
  <header class="top">
    <div class="wrap">
      <p class="brand"><a href="./">XiaoAI × DeepSeek · Doubao</a></p>
      <nav aria-label="Main">
        <a href="./">Home</a>
        <a href="../models.html">Models</a>
        <a href="../install.html">Setup</a>
        <a href="faq.html" aria-current="page">FAQ</a>
        <a href="./#find">Find a guide</a>
        <a href="../">中文</a>
        <a class="repo" href="https://github.com/open-speaker-llm/xiaomi_ai_llm">GitHub ↗</a>
      </nav>
    </div>
  </header>
"""


def rewrite_link(url: str, english: bool) -> str:
    if url.startswith(("#", "http://", "https://")):
        return url
    if url in ("faq_en.md", "faq.md"):
        return "en/faq.html" if url == "faq_en.md" else ("../faq.html" if english else "faq.html")
    if url.startswith("../"):
        return GH + url[3:]
    return GH + "docs/" + url


def inline(text: str, english: bool) -> str:
    parts = []
    pattern = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))")
    pos = 0
    for match in pattern.finditer(text):
        parts.append(html.escape(text[pos:match.start()]))
        token = match.group(0)
        if token.startswith("**"):
            parts.append("<strong>" + html.escape(token[2:-2]) + "</strong>")
        elif token.startswith("`"):
            parts.append("<code>" + html.escape(token[1:-1]) + "</code>")
        else:
            label, url = re.match(r"\[([^\]]+)\]\(([^)]+)\)", token).groups()
            parts.append(
                '<a href="' + html.escape(rewrite_link(url, english), quote=True) + '">'
                + inline(label, english)
                + "</a>"
            )
        pos = match.end()
    parts.append(html.escape(text[pos:]))
    return "".join(parts)


def plain_inline(text: str) -> str:
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = text.replace("**", "").replace("`", "")
    return re.sub(r"\s+", " ", text).strip()


def blocks_to_html(body: str, english: bool) -> str:
    lines = body.strip("\n").split("\n")
    html_parts = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append(lines[i])
                i += 1
            cells = [
                [cell.strip() for cell in row.strip("|").split("|")]
                for row in rows
                if not re.match(r"^\|\s*-+", row)
            ]
            out = ["<table>"]
            for index, row in enumerate(cells):
                tag = "th" if index == 0 else "td"
                out.append(
                    "<tr>"
                    + "".join(f"<{tag}>{inline(cell, english)}</{tag}>" for cell in row)
                    + "</tr>"
                )
            out.append("</table>")
            html_parts.append("".join(out))
            continue
        if line.startswith("- "):
            items = []
            while i < len(lines) and lines[i].startswith("- "):
                items.append("<li>" + inline(lines[i][2:], english) + "</li>")
                i += 1
            html_parts.append("<ul>" + "".join(items) + "</ul>")
            continue
        para = [line]
        i += 1
        while i < len(lines) and lines[i].strip() and not lines[i].startswith(("- ", "|")):
            para.append(lines[i])
            i += 1
        html_parts.append("<p>" + inline(" ".join(para), english) + "</p>")
    return "\n".join(html_parts)


def plain_blocks(body: str) -> str:
    lines = []
    for raw in body.strip().split("\n"):
        if not raw.strip() or re.match(r"^\|\s*-+", raw):
            continue
        if raw.startswith("|"):
            cells = [cell.strip() for cell in raw.strip("|").split("|")]
            lines.append(" | ".join(plain_inline(cell) for cell in cells))
        elif raw.startswith("- "):
            lines.append(plain_inline(raw[2:]))
        else:
            lines.append(plain_inline(raw))
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def parse(path: Path):
    text = path.read_text(encoding="utf-8")
    headings = list(re.finditer(r'(?m)^<a id="([a-z0-9-]+)"></a>\n+## (.+)$', text))
    if not headings or len(headings) != len(re.findall(r"(?m)^## ", text)):
        raise SystemExit(f"{path}: each question needs a stable anchor before its heading")
    intro = re.sub(r"^# .+\n+", "", text[:headings[0].start()]).strip()
    parsed = {}
    for index, heading in enumerate(headings):
        qid, title = heading.groups()
        if qid in parsed:
            raise SystemExit(f"{path}: duplicate FAQ anchor {qid}")
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        parsed[qid] = (title.strip(), text[heading.end():end].strip())
    return intro, parsed


def page(english: bool, intro: str, sections) -> str:
    if english:
        title = "Xiaomi XiaoAI speaker LLM FAQ for S12A and LX06"
        description = (
            "FAQ for S12A (MDZ-25-DA) and LX06: tested model, soldering, "
            "offline use, an always-on computer, native XiaoAI, switching LLMs, web search, "
            "follow-up exit phrases, cost, and the MIT license."
        )
        keywords = "Xiaomi XiaoAI speaker LLM,DeepSeek,MDZ-25-DA,S12A,LX06,FAQ"
        canonical = SITE + "en/faq.html"
        lang = "en"
        content_language = "en"
        og_locale = "en_US"
        css = "../site.css"
        nav = NAV_EN
        h1 = "FAQ"
        footer = "MIT for this repo's own code. Not an official Xiaomi project."
        hreflang = f"""
  <link rel="canonical" href="{canonical}">
  <link rel="alternate" hreflang="en" href="{canonical}">
  <link rel="alternate" hreflang="zh-CN" href="{SITE}faq.html">
  <link rel="alternate" hreflang="x-default" href="{SITE}">"""
    else:
        title = "小爱音箱接入 DeepSeek 常见问题（S12A 与 LX06）"
        description = (
            "小爱音箱接入 DeepSeek 的常见问题：支持型号 S12A 与 LX06、要不要焊接、"
            "是否离线、要不要电脑常驻、原生功能、切换大模型、联网搜索、免唤醒追问怎么结束、费用和 MIT 许可证。"
        )
        keywords = "小爱音箱,小爱音箱接入DeepSeek,常见问题,MDZ-25-DA,S12A,LX06,大模型,免唤醒"
        canonical = SITE + "faq.html"
        lang = "zh-CN"
        content_language = "zh-CN"
        og_locale = "zh_CN"
        css = "site.css"
        nav = NAV_ZH
        h1 = "常见问题"
        footer = "自有代码 MIT。不是小米或小爱的官方项目。拆机和写分区有变砖和失去保修的风险。"
        hreflang = f"""
  <link rel="canonical" href="{canonical}">
  <link rel="alternate" hreflang="zh-CN" href="{canonical}">
  <link rel="alternate" hreflang="en" href="{SITE}en/faq.html">
  <link rel="alternate" hreflang="x-default" href="{SITE}">"""

    articles = []
    entities = []
    for qid, (qtitle, body) in sections.items():
        articles.append(
            f'<article class="qa" id="{qid}">\n<h2>{html.escape(qtitle)}</h2>\n'
            f'<div class="a">\n{blocks_to_html(body, english)}\n</div>\n</article>'
        )
        entities.append(
            {
                "@type": "Question",
                "name": qtitle,
                "acceptedAnswer": {"@type": "Answer", "text": plain_blocks(body)},
            }
        )

    graph = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "SoftwareSourceCode",
                "@id": SITE + "#software",
                "name": "xiaomi_ai_llm",
                "codeRepository": "https://github.com/open-speaker-llm/xiaomi_ai_llm",
                "url": SITE,
                "license": "https://opensource.org/licenses/MIT",
                "author": {"@type": "Organization", "name": "open-speaker-llm"},
            },
            {
                "@type": "FAQPage",
                "@id": canonical + "#faq",
                "url": canonical,
                "isPartOf": {"@id": SITE + "#software"},
                "inLanguage": lang,
                "mainEntity": entities,
            },
        ],
    }
    ld = json.dumps(graph, ensure_ascii=False, indent=2).replace("<", r"\u003c")
    intro_html = blocks_to_html(intro, english)
    return f"""<!DOCTYPE html>
<html lang="{lang}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta http-equiv="Content-Language" content="{content_language}">
  <meta name="applicable-device" content="pc,mobile">
  <title>{html.escape(title)}</title>
  <meta name="description" content="{html.escape(description)}">
  <meta name="keywords" content="{html.escape(keywords)}">
  <meta name="robots" content="index,follow">{hreflang}
  <meta property="og:type" content="article">
  <meta property="og:locale" content="{og_locale}">
  <meta property="og:title" content="{html.escape(title)}">
  <meta property="og:description" content="{html.escape(description)}">
  <meta property="og:url" content="{canonical}">
  <meta property="og:image" content="{SITE}assets/bilibili-lx06.jpg">
  <link rel="stylesheet" href="{css}?v=20261213">
  <script type="application/ld+json">
{ld}
  </script>
</head>
<body>
{nav}
  <main class="wrap">
    <h1>{h1}</h1>
    <div class="faq-intro">{intro_html}</div>
    {''.join(articles)}
    <footer><p>{footer}</p></footer>
  </main>
</body>
</html>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check generated files without writing")
    args = parser.parse_args()
    zh_intro, zh_sections = parse(DOCS / "faq.md")
    en_intro, en_sections = parse(DOCS / "faq_en.md")
    if zh_sections.keys() != en_sections.keys():
        raise SystemExit("Chinese and English FAQ anchors must match")
    full_text = (
        "# xiaomi_ai_llm — full text for language models\n\n"
        f"Short form: {SITE}llms.txt\n"
        "The two FAQ sources follow. Relative links use the original Markdown file as their base.\n"
    )
    for name in ("faq.md", "faq_en.md"):
        source = (DOCS / name).read_text(encoding="utf-8")
        full_text += f"\n----- docs/{name} -----\n\n{source}"
    pages = {
        "faq.html": page(False, zh_intro, zh_sections),
        "en/faq.html": page(True, en_intro, en_sections),
        "llms-full.txt": full_text,
    }
    for name, text in pages.items():
        path = DOCS / name
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                raise SystemExit(f"{path} is stale. Run python3 tools/build_pages_faq.py")
        else:
            path.write_text(text, encoding="utf-8")
    print("checked" if args.check else "wrote", ", ".join(pages))


if __name__ == "__main__":
    main()
