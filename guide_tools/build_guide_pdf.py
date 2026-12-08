"""Build WorkflowTrim_Complete_Guide_Hinglish.pdf from WorkflowTrim_Complete_Guide_Hinglish.md.

Run from the project root (needs Microsoft Edge and PyMuPDF; PyMuPDF lives in the paper tools folder):
  $env:PYTHONPATH='C:\\Users\\HP\\Downloads\\workflowtrim_final\\wt_paper_tools'
  python guide_tools\\build_guide_pdf.py

Steps: Markdown -> HTML (small converter below, no extra dependency) -> Edge headless print-to-PDF (pass 1)
-> read the real page of every heading from the PDF's internal links -> rebuild HTML with page numbers in the
table of contents (pass 2) -> PDF bookmarks and "Page n of N" footers with PyMuPDF.
The Markdown file is the single source of the text.
"""
import html
import os
import re
import subprocess
import sys
import tempfile

import fitz  # PyMuPDF

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
MD = os.path.join(ROOT, "WorkflowTrim_Complete_Guide_Hinglish.md")
PDF = os.path.join(ROOT, "WorkflowTrim_Complete_Guide_Hinglish.pdf")
EDGE = next((p for p in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                         r"C:\Program Files\Microsoft\Edge\Application\msedge.exe") if os.path.exists(p)), None)

CSS = """
@page { size: A4; margin: 17mm 15mm 20mm 15mm; }
body { font-family: 'Segoe UI', Arial, sans-serif; font-size: 10.2pt; line-height: 1.42; color: #1b1b1b; }
h1 { font-size: 19pt; color: #0b3d91; border-bottom: 2px solid #0b3d91; padding-bottom: 3px; margin: 14px 0 10px; }
h2 { font-size: 13.5pt; color: #1f5fbf; margin: 16px 0 6px; }
h3 { font-size: 11.5pt; color: #333; margin: 12px 0 4px; }
p { margin: 5px 0 7px; }
code { font-family: Consolas, 'Courier New', monospace; font-size: 9pt; background: #f1f3f6; padding: 0 2px; border-radius: 2px; word-break: break-word; }
pre { background: #f4f6f8; border: 1px solid #d5dbe3; border-left: 4px solid #0b3d91; padding: 7px 9px; font-size: 8.6pt; white-space: pre-wrap; word-break: break-word; page-break-inside: avoid; }
pre code { background: none; padding: 0; font-size: 8.6pt; }
table { border-collapse: collapse; width: 100%; margin: 7px 0 11px; font-size: 8.7pt; }
th, td { border: 1px solid #b9c2cf; padding: 3px 5px; vertical-align: top; overflow-wrap: break-word; word-break: normal; }
th { background: #e3ebf7; text-align: left; }
tr { page-break-inside: avoid; }
ul, ol { margin: 4px 0 8px 20px; padding-left: 4px; }
li { margin: 2px 0; }
blockquote { border-left: 4px solid #e0a800; background: #fff8e1; margin: 8px 0; padding: 4px 10px; }
a { color: #0b57d0; text-decoration: none; word-break: break-all; }
hr { border: 0; border-top: 1px solid #ccc; }
.pb { page-break-before: always; height: 0; }
.cover { text-align: center; padding-top: 90mm; }
.cover-title { font-size: 46pt; font-weight: 700; color: #0b3d91; letter-spacing: 1px; }
.cover-sub { font-size: 22pt; color: #1f5fbf; margin-top: 6px; }
.cover-line { font-size: 12pt; margin: 18px 30mm 0; color: #444; }
.cover-meta { margin: 38mm auto 0; width: 150mm; text-align: left; font-size: 10.5pt; border-top: 2px solid #0b3d91; padding-top: 8px; line-height: 1.7; }
.toc-title { font-size: 19pt; color: #0b3d91; border-bottom: 2px solid #0b3d91; padding-bottom: 3px; margin-bottom: 10px; font-weight: 700; }
.toc a { display: flex; color: #1b1b1b; padding: 1.5px 0; }
.toc .l1 { font-weight: 700; margin-top: 5px; }
.toc .l2 { margin-left: 16px; font-size: 9.2pt; }
.toc .t { flex: 0 1 auto; }
.toc .d { flex: 1 1 auto; border-bottom: 1px dotted #888; margin: 0 4px 4px; }
.toc .p { flex: 0 0 auto; min-width: 18px; text-align: right; }
svg { max-width: 100%; height: auto; page-break-inside: avoid; }
"""


def slug(text, used):
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:48] or "sec"
    base, n = s, 2
    while s in used:
        s, n = f"{base}-{n}", n + 1
    used.add(s)
    return s


URL = re.compile(r"(?<![\"'=(>\[])\b(https?://[^\s<>\"')\]|]+[^\s<>\"')\].,;:!?|])")


def inline(text):
    codes = []

    def keep(m):
        codes.append(html.escape(m.group(1).replace("\\|", "|"), quote=False))
        return f"\x00{len(codes) - 1}\x00"

    t = re.sub(r"`([^`]+)`", keep, text)
    t = html.escape(t, quote=False)
    t = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', t)
    t = URL.sub(lambda m: f'<a href="{m.group(1)}">{m.group(1)}</a>', t)
    t = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"<i>\1</i>", t)
    t = t.replace("\\|", "|")
    return re.sub(r"\x00(\d+)\x00", lambda m: f"<code>{codes[int(m.group(1))]}</code>", t)


def split_row(line):
    cells, cur, i = [], "", 0
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    in_code = False
    while i < len(s):
        ch = s[i]
        if ch == "`":
            in_code = not in_code
        if ch == "\\" and i + 1 < len(s) and s[i + 1] == "|":
            cur += "\\|"
            i += 2
            continue
        if ch == "|" and not in_code:
            cells.append(cur)
            cur = ""
        else:
            cur += ch
        i += 1
    cells.append(cur)
    return [c.strip() for c in cells]


def convert(md_text, toc_pages=None):
    lines = md_text.split("\n")
    out, heads, used = [], [], set()
    i, para, in_list = 0, [], None

    def flush():
        nonlocal para
        if para:
            out.append("<p>" + inline(" ".join(para)) + "</p>")
            para = []

    def close_list():
        nonlocal in_list
        if in_list:
            out.append(f"</{in_list}>")
            in_list = None

    while i < len(lines):
        ln = lines[i]
        if ln.startswith("```"):
            flush(); close_list()
            j, buf = i + 1, []
            while j < len(lines) and not lines[j].startswith("```"):
                buf.append(lines[j]); j += 1
            out.append("<pre><code>" + html.escape("\n".join(buf), quote=False) + "</code></pre>")
            i = j + 1
            continue
        if ln.startswith("<div") or ln.startswith("<svg"):
            flush(); close_list()
            if ln.startswith("<svg"):
                j, buf = i, []
                while j < len(lines):
                    buf.append(lines[j])
                    if lines[j].startswith("</svg>"):
                        break
                    j += 1
                out.append("\n".join(buf)); i = j + 1
            else:
                j, buf, depth = i, [], 0
                while j < len(lines):
                    buf.append(lines[j])
                    depth += lines[j].count("<div") - lines[j].count("</div>")
                    if depth <= 0:
                        break
                    j += 1
                out.append("\n".join(buf)); i = j + 1
            continue
        if ln.strip() == "[[TOC]]":
            flush(); close_list(); out.append("[[TOC]]"); i += 1; continue
        m = re.match(r"^(#{1,3}) (.+)$", ln)
        if m:
            flush(); close_list()
            level, title = len(m.group(1)), m.group(2).strip()
            hid = slug(re.sub(r"[`*]", "", title), used)
            heads.append((level, title, hid))
            out.append(f'<h{level} id="{hid}">{inline(title)}</h{level}>')
            i += 1
            continue
        if ln.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:|-]+\|?\s*$", lines[i + 1]):
            flush(); close_list()
            head = split_row(ln)
            j, rows = i + 2, []
            while j < len(lines) and lines[j].startswith("|"):
                rows.append(split_row(lines[j])); j += 1
            t = ["<table><thead><tr>" + "".join(f"<th>{inline(c)}</th>" for c in head) + "</tr></thead><tbody>"]
            for r in rows:
                r = (r + [""] * len(head))[:len(head)] if len(r) < len(head) else r
                t.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>")
            t.append("</tbody></table>")
            out.append("".join(t))
            i = j
            continue
        m = re.match(r"^(\s*)([-*]) (.+)$", ln)
        m2 = re.match(r"^(\s*)(\d+)\. (.+)$", ln)
        if m or m2:
            flush()
            kind = "ul" if m else "ol"
            if in_list != kind:
                close_list(); out.append(f"<{kind}>"); in_list = kind
            out.append("<li>" + inline((m or m2).group(3)) + "</li>")
            i += 1
            continue
        if ln.startswith("> "):
            flush(); close_list()
            out.append("<blockquote>" + inline(ln[2:]) + "</blockquote>")
            i += 1
            continue
        if ln.strip() == "---":
            flush(); close_list(); out.append("<hr>"); i += 1; continue
        if not ln.strip():
            flush(); close_list(); i += 1; continue
        para.append(ln.strip())
        i += 1
    flush(); close_list()
    body = "\n".join(out)

    toc = ['<div class="toc"><div class="toc-title">Table of Contents (Vishay-suchi)</div>']
    n = 0
    for level, title, hid in heads:
        if level > 2 or title.startswith("Is guide ko kaise padhein"):
            continue
        pg = "" if not toc_pages else str(toc_pages.get(hid, ""))
        toc.append(f'<a class="l{level}" href="#{hid}"><span class="t">{inline(title)}</span><span class="d"></span><span class="p">{pg}</span></a>')
        n += 1
    toc.append("</div>")
    body = body.replace("[[TOC]]", "\n".join(toc))
    doc = (f'<!DOCTYPE html><html lang="hi-Latn"><head><meta charset="utf-8"><title>WorkflowTrim Complete Guide (Hinglish)</title>'
           f"<style>{CSS}</style></head><body>{body}</body></html>")
    return doc, [(lv, t, h) for lv, t, h in heads if lv <= 2 and not t.startswith("Is guide ko kaise padhein")]


def print_pdf(html_text, pdf_path):
    d = tempfile.mkdtemp(prefix="wt_guide_")
    hp = os.path.join(d, "guide.html")
    with open(hp, "w", encoding="utf-8") as fh:
        fh.write(html_text)
    prof = os.path.join(d, "profile")
    cmd = [EDGE, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--user-data-dir={prof}",
           f"--print-to-pdf={pdf_path}", "file:///" + hp.replace("\\", "/")]
    subprocess.run(cmd, check=True, timeout=300, capture_output=True)
    return d


def page_map(pdf_path, heads):
    """{heading id: 1-based page} from the table-of-contents links Edge writes as named destinations."""
    doc = fitz.open(pdf_path)
    dest = {}
    for p in doc:
        for lk in p.get_links():
            name = lk.get("nameddest")
            if lk.get("kind") in (fitz.LINK_NAMED, fitz.LINK_GOTO) and name and name not in dest:
                dest[name] = lk["page"] + 1
    doc.close()
    return dest

def main():
    if not EDGE:
        sys.exit("Microsoft Edge not found")
    with open(MD, encoding="utf-8") as fh:
        text = fh.read()
    tmp1 = os.path.join(tempfile.gettempdir(), "wt_guide_pass1.pdf")
    html1, heads = convert(text)
    print_pdf(html1, tmp1)
    dests = page_map(tmp1, heads)
    missing = [h for _, _, h in heads if h not in dests]
    if missing:
        sys.exit(f"no destination found for {missing[:3]} ({len(missing)} missing)")
    pages = {h: dests[h] for _, _, h in heads}
    html2, _ = convert(text, pages)
    tmp2 = os.path.join(tempfile.gettempdir(), "wt_guide_pass2.pdf")
    print_pdf(html2, tmp2)
    dests2 = page_map(tmp2, heads)
    pages2 = {h: dests2[h] for _, _, h in heads}
    if pages2 != pages:
        html3, _ = convert(text, pages2)
        print_pdf(html3, tmp2)
        pages = pages2
    doc = fitz.open(tmp2)
    n = len(doc)
    for k, pg in enumerate(doc, 1):
        if k == 1:
            continue
        r = pg.rect
        pg.insert_text((r.width / 2 - 95, r.height - 22), f"WorkflowTrim Complete Guide (Hinglish)  |  Page {k} of {n}",
                       fontsize=8, fontname="helv", color=(0.35, 0.35, 0.35))
    doc.set_toc([[lv, re.sub(r"[`*]", "", t), pages[h]] for lv, t, h in heads])
    doc.set_metadata({"title": "WorkflowTrim Complete Guide (Hinglish)", "author": "", "subject": "WorkflowTrim project audit and guide",
                      "keywords": "WorkflowTrim, GitHub Actions, Hinglish"})
    doc.save(PDF, garbage=3, deflate=True)
    doc.close()
    print(f"wrote {PDF}: {n} pages, {len(heads)} TOC entries")


if __name__ == "__main__":
    main()
