#!/usr/bin/env python3
"""Build an EPUB 3 from work/blocks.json (standard library only)."""
from __future__ import annotations

import argparse
import html
import os
import re
import shutil
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from _common import load_json, save_json

CSS = r"""
@charset "UTF-8";
html, body { margin: 0; padding: 0; }
body { line-height: 1.8; font-family: "Noto Serif CJK TC", "Source Han Serif TC", "Songti TC", "SimSun", serif; padding: 0 4%; }
h1, h2, h3 { line-height: 1.35; text-align: left; page-break-after: avoid; }
h1 { font-size: 1.65em; margin: 1.1em 0 1em; }
h2 { font-size: 1.35em; margin: 1.2em 0 .7em; }
h3 { font-size: 1.12em; margin: 1em 0 .5em; }
p { margin: .35em 0; text-align: justify; text-indent: 2em; orphans: 2; widows: 2; }
blockquote { margin: .8em 1.4em; }
blockquote p { text-indent: 0; margin: .3em 0; }
figure.page-plate { margin: 1em 0; text-align: center; page-break-inside: avoid; }
figure.page-plate img { max-width: 100%; height: auto; }
figcaption { font-size: .8em; opacity: .72; margin-top: .3em; }
.cover { text-align: center; margin: 0; padding: 0; }
.cover img { max-width: 100%; max-height: 100vh; }
.footnotes { margin-top: 1.5em; font-size: .86em; line-height: 1.55; }
hr.footnote-rule { border: 0; border-top: 1px solid currentColor; width: 30%; margin: 1.2em 0 .6em; opacity: .6; }
aside.footnote { margin: .4em 0; }
aside.footnote p { text-indent: 0; margin: .25em 0; }
.fn-num { font-weight: bold; margin-right: .35em; }
nav ol { list-style: none; padding-left: 1.2em; }
nav > ol { padding-left: 1.1em; }
nav li { margin: .3em 0; }
nav a { text-decoration: none; }
"""


def esc(s):
    return html.escape(str(s), quote=True)


def css_id(s):
    return re.sub(r"[^A-Za-z0-9_-]", "-", str(s))


def render_block(b, docid, seen_pages, page_order):
    typ = b.get("type")
    if typ == "plate":
        p = int(b["page"])
        anchor = ""
        if p not in seen_pages:
            seen_pages.add(p)
            page_order.append(p)
            anchor = f'<span epub:type="pagebreak" role="doc-pagebreak" id="pg-{p}" aria-label="{p}"></span>\n'
        fn = css_id(f"plate-{docid}-{p}")
        alt = esc(b.get("alt") or f"原書第 {p} 頁掃描圖")
        return anchor + f'<figure class="page-plate" id="{fn}"><img src="../images/page_{p:04d}.jpg" alt="{alt}" loading="lazy"/><figcaption>{esc(b.get("caption") or f"原書第 {p} 頁")}</figcaption></figure>\n'
    if typ in ("h1", "h2", "h3"):
        tag = typ
        ident = css_id(b.get("id") or f"{docid}-{typ}-{abs(hash(b.get('text','')))%100000}")
        return f'<{tag} id="{ident}">{esc(b.get("text", ""))}</{tag}>\n'
    if typ in ("p", "quote"):
        p = b.get("page")
        anchor = ""
        if p is not None and int(p) not in seen_pages:
            i = int(p)
            seen_pages.add(i)
            page_order.append(i)
            anchor = f'<span epub:type="pagebreak" role="doc-pagebreak" id="pg-{i}" aria-label="{i}"></span>\n'
        tag = "blockquote" if typ == "quote" else "p"
        cls = ' class="quote"' if typ == "quote" else ""
        return anchor + f'<{tag}{cls}>{esc(b.get("text", ""))}</{tag}>\n'
    if typ == "notes":
        out = ['<div class="footnotes">\n<hr class="footnote-rule"/>\n']
        for i, it in enumerate(b.get("items", [])):
            txt = it.get("text", "") if isinstance(it, dict) else str(it)
            m = re.match(r"^\s*(\d{1,3})[.、．]\s*(.*)$", txt)
            num, body = (m.group(1), m.group(2)) if m else ("", txt)
            pref = f'<span class="fn-num">{esc(num)}</span> ' if num else ""
            out.append(f'<aside class="footnote" epub:type="footnote" id="fn-{docid}-{i}"><p>{pref}{esc(body)}</p></aside>\n')
        out.append("</div>\n")
        return "".join(out)
    return ""


def xhtml_doc(title, body):
    return ('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n'
            '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="zh-Hant" lang="zh-Hant">\n'
            f'<head><meta charset="utf-8"/><title>{esc(title)}</title>'
            '<link rel="stylesheet" type="text/css" href="../styles/book.css"/></head>\n'
            f'<body>{body}</body></html>\n')


def make_nav(title, items, page_order, docs, uid, landmarks=None):
    lis = []
    for it in items:
        href = it["href"]
        if "#" in href:
            a, frag = href.split("#", 1)
            href = f"text/{a}.xhtml#{frag}"
        else:
            href = f"text/{href}.xhtml"
        lis.append(f'<li><a href="{esc(href)}">{esc(it["title"])}</a></li>\n')
    page_lis = []
    for p in sorted(set(page_order)):
        # find which doc emitted pg-N
        hit = None
        for d in docs:
            # page anchors are emitted only for blocks present in the document
            for b in d.get("blocks", []):
                if b.get("type") == "plate" and int(b.get("page", -1)) == p:
                    hit = d["id"]; break
                if b.get("type") in ("p", "quote") and int(b.get("page", -1)) == p:
                    hit = d["id"]; break
            if hit: break
        if hit:
            page_lis.append(f'<li><a href="text/{hit}.xhtml#pg-{p}">{p}</a></li>\n')
    lm = ""
    if landmarks:
        lm = '<nav epub:type="landmarks" id="landmarks" hidden="hidden"><h1>導覽</h1><ol>' + "".join(landmarks) + "</ol></nav>\n"
    return ('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n'
            '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="zh-Hant" lang="zh-Hant">\n'
            f'<head><meta charset="utf-8"/><title>目錄</title><link rel="stylesheet" type="text/css" href="styles/book.css"/></head>\n'
            '<body><nav epub:type="toc" id="toc"><h1>目錄</h1><ol>\n' + "".join(lis) + '</ol></nav>\n'
            '<nav epub:type="page-list" id="page-list" hidden="hidden"><h1>原書頁碼</h1><ol>' + "".join(page_lis) + '</ol></nav>\n'
            + lm + '</body></html>\n')


def make_ncx(title, items, uid):
    pts = []
    for i, it in enumerate(items, 1):
        href = it["href"]
        if "#" in href:
            a, frag = href.split("#", 1)
            src = f"text/{a}.xhtml#{frag}"
        else:
            src = f"text/{href}.xhtml"
        pts.append(f'<navPoint id="np-{i}" playOrder="{i}"><navLabel><text>{esc(it["title"])}</text></navLabel><content src="{esc(src)}"/></navPoint>\n')
    return ('<?xml version="1.0" encoding="utf-8"?>\n'
            f'<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1" xml:lang="zh-Hant">'
            f'<head><meta name="dtb:uid" content="{esc(uid)}"/><meta name="dtb:depth" content="1"/>'
            '<meta name="dtb:totalPageCount" content="0"/><meta name="dtb:maxPageNumber" content="0"/></head>'
            f'<docTitle><text>{esc(title)}</text></docTitle><navMap>' + "".join(pts) + '</navMap></ncx>\n')


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    work = Path(args.work).resolve()
    out = Path(args.out).resolve()
    b = load_json(work / "blocks.json")
    title = b.get("title") or "Untitled"
    author = b.get("author") or ""
    lang = b.get("language") or "zh-Hant"
    uid = b.get("identifier") or "urn:uuid:" + str(uuid.uuid5(uuid.NAMESPACE_URL, "pdf-to-epub:" + str(b.get("source_sha256", title))))
    if not re.match(r"^(urn:|https?://)", uid):
        uid = "urn:isbn:" + re.sub(r"[^0-9Xx]", "", uid)
    docs = b.get("docs", [])
    if not docs:
        raise SystemExit("blocks.json has no documents. Run rebuild.py first.")

    staging = work / "epub_build"
    if staging.exists():
        shutil.rmtree(staging)
    oebps = staging / "OEBPS"
    for sub in ("text", "styles", "images"):
        (oebps / sub).mkdir(parents=True, exist_ok=True)
    (staging / "META-INF").mkdir(exist_ok=True)
    (oebps / "styles" / "book.css").write_text(CSS, encoding="utf-8")

    # Copy images used by plates plus the cover image (page 1 render).
    used_pages = set()
    for d in docs:
        for blk in d.get("blocks", []):
            if blk.get("type") == "plate":
                used_pages.add(int(blk["page"]))
    for p in sorted(used_pages):
        src = work / "pages" / f"page_{p:04d}.jpg"
        if not src.exists():
            raise SystemExit(f"missing plate image: {src}")
        shutil.copyfile(src, oebps / "images" / f"page_{p:04d}.jpg")
    cover_src = work / "pages" / "page_0001.jpg"
    has_cover = cover_src.exists()
    if has_cover:
        shutil.copyfile(cover_src, oebps / "images" / "cover.jpg")

    xhtml_files = []
    if has_cover:
        cover_body = (f'<section class="cover" epub:type="cover"><img src="../images/cover.jpg" alt="{esc(title)} 封面"/>'
                      f'<p style="display:none">{esc(title)}</p></section>')
        (oebps / "text" / "cover.xhtml").write_text(xhtml_doc(title + " — 封面", cover_body), encoding="utf-8")
        xhtml_files.append("text/cover.xhtml")

    page_order = []
    seen_pages = set()
    for d in docs:
        body = [f'<section class="chapter" id="doc-{css_id(d["id"])}">\n']
        for blk in d.get("blocks", []):
            body.append(render_block(blk, d["id"], seen_pages, page_order))
        body.append("</section>\n")
        fn = f'text/{d["file"]}'
        (oebps / fn).write_text(xhtml_doc(d.get("title") or title, "".join(body)), encoding="utf-8")
        xhtml_files.append(fn)
        d["_file"] = fn

    items = b.get("toc") or []
    # Filter TOC links to existing document files
    known = {d["id"] for d in docs}
    items = [it for it in items if it.get("href", "").split("#", 1)[0] in known]
    nav = make_nav(title, items, page_order, docs, uid)
    (oebps / "nav.xhtml").write_text(nav, encoding="utf-8")
    (oebps / "toc.ncx").write_text(make_ncx(title, items, uid), encoding="utf-8")

    manifest = []
    manifest.append('<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>')
    manifest.append('<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>')
    manifest.append('<item id="css" href="styles/book.css" media-type="text/css"/>')
    if has_cover:
        manifest.append('<item id="cover-image" href="images/cover.jpg" media-type="image/jpeg" properties="cover-image"/>')
    for i, f in enumerate(xhtml_files, 1):
        manifest.append(f'<item id="doc{i}" href="{esc(f)}" media-type="application/xhtml+xml"/>')
    for p in sorted(used_pages):
        manifest.append(f'<item id="img-{p}" href="images/page_{p:04d}.jpg" media-type="image/jpeg"/>')
    spine = []
    if has_cover:
        spine.append('<itemref idref="doc1"/>')
    # doc1 is cover if has_cover, remaining docs follow
    start = 2 if has_cover else 1
    for i in range(start, len(xhtml_files) + 1):
        spine.append(f'<itemref idref="doc{i}"/>')
    spine.append('<itemref idref="nav" linear="no"/>')
    creators = f'<dc:creator id="creator">{esc(author)}</dc:creator>' if author else ""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    opf = ('<?xml version="1.0" encoding="utf-8"?>\n'
           '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid" xml:lang="zh-Hant">'
           f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
           f'<dc:identifier id="bookid">{esc(uid)}</dc:identifier><dc:title>{esc(title)}</dc:title>{creators}'
           f'<dc:language>{esc(lang)}</dc:language>'
           f'<dc:source>{esc(b.get("source_pdf", ""))}</dc:source>'
           f'<meta property="dcterms:modified">{now}</meta>'
           '<meta property="schema:accessMode" content="textual"/><meta property="schema:accessMode" content="visual"/>'
           '<meta property="schema:accessibilityFeature" content="structuralNavigation"/>'
           '<meta property="schema:accessibilityFeature" content="tableOfContents"/>'
           '<meta property="rendition:layout">reflowable</meta>'
           '</metadata><manifest>' + "".join(manifest) + '</manifest>'
           '<spine toc="ncx">' + "".join(spine) + '</spine></package>\n')
    (oebps / "content.opf").write_text(opf, encoding="utf-8")
    (staging / "META-INF" / "container.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>\n',
        encoding="utf-8")

    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    with zipfile.ZipFile(tmp, "w") as z:
        zi = zipfile.ZipInfo("mimetype")
        zi.compress_type = zipfile.ZIP_STORED
        z.writestr(zi, "application/epub+zip")
        for root, dirs, files in os.walk(staging):
            dirs.sort(); files.sort()
            for fn in files:
                p = Path(root) / fn
                rel = p.relative_to(staging).as_posix()
                if rel == "mimetype":
                    continue
                z.write(p, rel, compress_type=zipfile.ZIP_DEFLATED)
    os.replace(tmp, out)
    save_json(work / "build_report.json", {"out": str(out), "cover": has_cover, "docs": len(docs),
                                           "page_anchors": len(page_order), "plates": sorted(used_pages)})
    print(f"WROTE {out} size={out.stat().st_size} docs={len(docs)} pages={len(page_order)} plates={len(used_pages)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
