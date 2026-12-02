#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""把 docs/技术文档.md 导出为可交付的 PDF（A4、封面、页脚页码）

设计取舍
--------
- **零新增依赖**：Markdown 转换用标准库实现，只支持本文档实际用到的语法
  （标题 / 有序无序列表 / GFM 表格 / 围栏代码块 / 引用 / 分隔线 / 行内加粗与代码与链接）。
  好处是不改 pyproject、不引起 uv.lock 整篇重写；代价是新增更复杂的 Markdown 语法
  （嵌套列表、图片、脚注）不会被解析，会退化成普通段落。
- **渲染器**：优先用本机 Edge / Chrome 的 headless 打印（Windows 自带 Edge，无需装 pandoc/LaTeX）。
- **页码**：Chromium 打印不支持 CSS `@page` 计数器，导出后用 PyMuPDF（项目已有依赖）写页脚。

用法
----
    # 推荐：--frozen 避免 uv 重写 uv.lock（本脚本无新增依赖，用项目现有环境即可）
    uv run --frozen python scripts/export_tech_doc.py
    # 或用后端虚拟环境直跑
    backend\\.venv\\Scripts\\python.exe scripts\\export_tech_doc.py

    uv run --frozen python scripts/export_tech_doc.py --md other.md --out out.pdf
    uv run --frozen python scripts/export_tech_doc.py --html-only   # 只出 HTML，便于排查排版
"""
from __future__ import annotations

import argparse
import datetime
import html
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MD = ROOT / "docs" / "技术文档.md"
DEFAULT_OUT = ROOT / "docs" / "PrivRAG技术文档.pdf"

BROWSER_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
]

CSS = """
@page { size: A4; margin: 18mm 16mm 20mm 16mm; }
* { box-sizing: border-box; }
body {
  font-family: "Microsoft YaHei", "PingFang SC", "Segoe UI", sans-serif;
  font-size: 10.5pt; line-height: 1.75; color: #1f2328; margin: 0;
}
.cover { height: 245mm; display: flex; flex-direction: column; justify-content: center; page-break-after: always; }
.cover .tag { font-size: 10pt; letter-spacing: 2px; color: #6b7280; margin-bottom: 12px; }
.cover h1 { font-size: 26pt; margin: 0 0 6px; letter-spacing: 1px; color: #111827; }
.cover .sub { font-size: 13pt; color: #4b5563; margin-bottom: 36px; }
.cover .rule { width: 64px; height: 3px; background: #2563eb; margin: 0 0 28px; }
.cover table { width: 78%; border-collapse: collapse; font-size: 10pt; }
.cover th, .cover td { border: none; border-bottom: 1px solid #e5e7eb; padding: 8px 4px; text-align: left; }
.cover th { width: 96px; color: #6b7280; font-weight: 400; }
h2 { font-size: 14pt; margin: 22px 0 10px; padding-bottom: 6px; border-bottom: 1.5px solid #dfe3e8; color: #111827; page-break-after: avoid; break-after: avoid; }
h3 { font-size: 12pt; margin: 16px 0 8px; color: #1f2937; page-break-after: avoid; break-after: avoid; }
h4 { font-size: 11pt; margin: 12px 0 6px; color: #374151; page-break-after: avoid; break-after: avoid; }
p { margin: 6px 0; text-align: justify; }
ol, ul { margin: 6px 0 10px; padding-left: 1.7em; }
li { margin: 5px 0; }
strong { color: #111827; }
code {
  font-family: Consolas, "Courier New", monospace; font-size: 9pt;
  background: #f3f4f6; border: 1px solid #e5e7eb; border-radius: 3px;
  padding: 0.5px 4px; color: #b02a37;
  word-break: normal; overflow-wrap: anywhere;
}
pre {
  background: #f8f9fb; border: 1px solid #e3e6ea; border-radius: 6px;
  padding: 10px 12px; margin: 10px 0; page-break-inside: avoid;
}
pre code {
  background: none; border: none; color: #1f2328; padding: 0;
  white-space: pre-wrap; font-size: 9pt; line-height: 1.6;
}
table { width: 100%; border-collapse: collapse; margin: 10px 0 14px; font-size: 9.5pt; page-break-inside: avoid; }
th { background: #f2f4f7; font-weight: 600; text-align: left; }
th, td { border: 1px solid #d0d5dd; padding: 6px 8px; vertical-align: top; }
tr:nth-child(even) td { background: #fafbfc; }
blockquote {
  margin: 10px 0; padding: 8px 12px; background: #f8fafc;
  border-left: 3px solid #94a3b8; color: #475569; font-size: 10pt;
}
blockquote p { margin: 0; }
hr { border: none; border-top: 1px solid #e5e7eb; margin: 18px 0; }
a { color: #2563eb; text-decoration: none; white-space: nowrap; }
"""


# ----------------------------------------------------------------------
# 极简 Markdown → HTML（只覆盖本文档用到的语法）
# ----------------------------------------------------------------------
_CODE_SPAN = re.compile(r"`([^`]+)`")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
_ORDERED = re.compile(r"^\s*\d+\.\s+(.*)$")
_UNORDERED = re.compile(r"^\s*-\s+(.*)$")
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_TABLE_SEP = re.compile(r"^\|[\s:|-]+\|$")


def inline(text: str) -> str:
    """行内语法：`代码` / **加粗** / [文字](链接)"""
    codes: list[str] = []

    def stash(match: re.Match) -> str:
        codes.append(match.group(1))
        return f"\x00{len(codes) - 1}\x00"

    text = _CODE_SPAN.sub(stash, text)
    text = html.escape(text, quote=False)
    text = _BOLD.sub(r"<strong>\1</strong>", text)
    text = _LINK.sub(r'<a href="\2">\1</a>', text)
    for index, code in enumerate(codes):
        text = text.replace(
            f"\x00{index}\x00", f"<code>{html.escape(code, quote=False)}</code>"
        )
    return text


def _table_html(rows: list[str]) -> str:
    def cells(line: str) -> list[str]:
        return [c.strip() for c in line.strip().strip("|").split("|")]

    header = cells(rows[0])
    body = [cells(r) for r in rows[2:]]
    out = ["<table>", "<thead><tr>"]
    out += [f"<th>{inline(c)}</th>" for c in header]
    out += ["</tr></thead>", "<tbody>"]
    for row in body:
        out.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in row) + "</tr>")
    out += ["</tbody>", "</table>"]
    return "\n".join(out)


def markdown_to_html(text: str) -> str:
    lines = text.splitlines()
    out: list[str] = []
    para: list[str] = []
    list_kind: str | None = None

    def flush_para() -> None:
        if para:
            out.append(f"<p>{inline(' '.join(para))}</p>")
            para.clear()

    def close_list() -> None:
        nonlocal list_kind
        if list_kind:
            out.append(f"</{list_kind}>")
            list_kind = None

    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # 围栏代码块
        if stripped.startswith("```"):
            flush_para()
            close_list()
            i += 1
            block: list[str] = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                block.append(lines[i])
                i += 1
            i += 1
            out.append(f"<pre><code>{html.escape(chr(10).join(block), quote=False)}</code></pre>")
            continue

        # GFM 表格：当前行像表头且下一行是分隔行
        if stripped.startswith("|") and i + 1 < len(lines) and _TABLE_SEP.match(lines[i + 1].strip()):
            flush_para()
            close_list()
            rows: list[str] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(lines[i].strip())
                i += 1
            out.append(_table_html(rows))
            continue

        # 标题
        m = _HEADING.match(stripped)
        if m:
            flush_para()
            close_list()
            level = len(m.group(1))
            out.append(f"<h{level}>{inline(m.group(2))}</h{level}>")
            i += 1
            continue

        # 分隔线
        if re.fullmatch(r"-{3,}", stripped):
            flush_para()
            close_list()
            out.append("<hr>")
            i += 1
            continue

        # 引用
        if stripped.startswith(">"):
            flush_para()
            close_list()
            quoted: list[str] = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quoted.append(lines[i].strip().lstrip(">").strip())
                i += 1
            out.append(f"<blockquote><p>{inline(' '.join(quoted))}</p></blockquote>")
            continue

        # 列表
        m_ol = _ORDERED.match(line)
        m_ul = _UNORDERED.match(line)
        if m_ol or m_ul:
            flush_para()
            kind = "ol" if m_ol else "ul"
            if list_kind != kind:
                close_list()
                out.append(f"<{kind}>")
                list_kind = kind
            out.append(f"<li>{inline((m_ol or m_ul).group(1))}</li>")
            i += 1
            continue

        # 空行
        if not stripped:
            flush_para()
            close_list()
            i += 1
            continue

        # 普通段落
        close_list()
        para.append(stripped)
        i += 1

    flush_para()
    close_list()
    return "\n".join(out)


# ----------------------------------------------------------------------
# HTML / PDF
# ----------------------------------------------------------------------
def build_html(md_text: str, title: str = "PrivRAG 技术文档") -> str:
    lines = md_text.splitlines()
    body_md = "\n".join(lines[1:]).lstrip() if lines and lines[0].startswith("# ") else md_text
    today = datetime.date.today().strftime("%Y年%m月%d日")
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>{title}</title><style>{CSS}</style></head>
<body>
<section class="cover">
  <div class="tag">企业私有知识库问答系统</div>
  <h1>{title}</h1>
  <div class="sub">宸甄企业私有知识库问答系统</div>
  <div class="rule"></div>
  <table>
    <tr><th>文档类型</th><td>技术文档（阶段进展 / 创新点说明 / 项目期望 / 容器化部署）</td></tr>
    <tr><th>版本</th><td>v1.0</td></tr>
    <tr><th>生成日期</th><td>{today}</td></tr>
    <tr><th>代码仓库</th><td>github.com/Chyeho/RAGproject（分支 front_dev）</td></tr>
    <tr><th>文档来源</th><td>docs/技术文档.md（由 scripts/export_tech_doc.py 导出）</td></tr>
  </table>
</section>
{markdown_to_html(body_md)}
</body></html>"""


def find_browser() -> str:
    for path in BROWSER_CANDIDATES:
        if Path(path).exists():
            return path
    for name in ("msedge", "chrome", "chromium", "google-chrome"):
        found = shutil.which(name)
        if found:
            return found
    raise RuntimeError(
        "未找到 Edge / Chrome，无法导出 PDF。可手动用浏览器打开生成的 HTML 后打印为 PDF。"
    )


def html_to_pdf(html_path: Path, pdf_path: Path) -> None:
    browser = find_browser()
    with tempfile.TemporaryDirectory(prefix="chromeprofile_") as profile:
        cmd = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            f"--user-data-dir={profile}",
            "--no-pdf-header-footer",
            f"--print-to-pdf={pdf_path}",
            html_path.as_uri(),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if not pdf_path.exists():
        raise RuntimeError(f"PDF 生成失败：{(result.stderr or result.stdout)[-400:]}")


def add_page_numbers(pdf_path: Path) -> int:
    """页脚居中写「第 X 页 / 共 N 页」，封面不编页码。

    Chromium 打印不支持 CSS 分页计数器，只能用 PyMuPDF 后处理；用内置简体字体避免嵌字。
    """
    import pymupdf

    doc = pymupdf.open(pdf_path)
    total = doc.page_count
    for index, page in enumerate(doc, start=1):
        if index == 1:
            continue
        text = f"第 {index} 页 / 共 {total} 页"
        page.insert_text(
            (page.rect.width / 2 - 26, page.rect.height - 24),
            text,
            fontsize=9,
            fontname="china-s",
            color=(0.42, 0.45, 0.5),
        )
    doc.save(pdf_path, incremental=True, encryption=pymupdf.PDF_ENCRYPT_KEEP)
    doc.close()
    return total


def main() -> int:
    parser = argparse.ArgumentParser(description="导出技术文档 PDF")
    parser.add_argument("--md", type=Path, default=DEFAULT_MD, help="Markdown 源文件")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="PDF 输出路径")
    parser.add_argument("--html-only", action="store_true", help="只生成 HTML，不导出 PDF")
    args = parser.parse_args()

    if not args.md.exists():
        print(f"[错误] 找不到 Markdown 文件：{args.md}", file=sys.stderr)
        return 1

    html_text = build_html(args.md.read_text(encoding="utf-8"))

    if args.html_only:
        target = args.out.with_suffix(".html")
        target.write_text(html_text, encoding="utf-8")
        print(f"[完成] HTML 已生成：{target}")
        return 0

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="techdoc_") as tmp:
        html_path = Path(tmp) / "doc.html"
        pdf_path = Path(tmp) / "doc.pdf"
        html_path.write_text(html_text, encoding="utf-8")

        print("[1/3] 渲染 HTML ...")
        print("[2/3] 调用浏览器打印 PDF ...")
        html_to_pdf(html_path, pdf_path)
        print("[3/3] 添加页脚页码 ...")
        pages = add_page_numbers(pdf_path)

        shutil.copyfile(pdf_path, args.out)

    size_kb = args.out.stat().st_size / 1024
    print(f"[完成] {args.out}（{pages} 页，{size_kb:.0f} KB）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
