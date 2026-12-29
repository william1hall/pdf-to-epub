#!/usr/bin/env python3
"""Rebuild readable paragraphs/headings/notes from per-page line boxes.

This is deliberately heuristic. It writes blocks.json, review.json/review.md and
never pretends the OCR is a proofread book. Review the generated files before build.
"""
from __future__ import annotations

import argparse
import difflib
import json
import math
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

from _common import add_runtime, load_json, read_manifest, save_json

add_runtime()  # cv2/numpy are used by the optional footnote-rule detector

W = 1182.0
HEADER_FRAC = 0.115
CAPTION_RE = re.compile(r"^\s*(圖|图|表|Table|Figure|Fig\.?|Chart|Map|Plate)\s*[0-9A-Z一二三四五六七八九十]+")
NUM_START_RE = re.compile(r"^\s*(\d{1,3})(?:[.、．]\s*|\s+|$)")


def norm(s: str) -> str:
    s = re.sub(r"\s+", "", (s or ""))
    return re.sub(r"[：:，,。.、；;（）()「」『』“”\"'‘’—\-]", "", s).lower()


def title_ratio(a: str, b: str) -> float:
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return 0.0
    return difflib.SequenceMatcher(None, na, nb).ratio()


def join_pair(a: str, b: str) -> str:
    a = a.rstrip()
    b = b.lstrip()
    if not a:
        return b
    if not b:
        return a
    # Word hyphen at a line break: "inter-\nnational" -> "international"
    if a.endswith("-") and len(a) > 1 and a[-2].isalpha() and b[:1].islower() and not a.endswith("--"):
        return a[:-1] + b
    x, y = a[-1], b[0]
    if x.isascii() and y.isascii():
        # English-like text: a line break between words (including after punctuation)
        # becomes a space; CJK line breaks stay tight.
        if x.isalnum() or x in ".,;:!?)]}'\"”’":
            if y.isalnum() or y in "([{'\"“‘":
                return a + " " + b
    return a + b


def load_page(work: Path, n: int, route: str, subdir: str = "ocr"):
    data = load_json(work / subdir / f"page_{n:04d}.json")
    w = float(data.get("width") or W)
    h = float(data.get("height") or (W * 1536.0 / W))
    items = []
    for it in data.get("items", []):
        x0, y0, x1, y1 = it["bbox"]
        # Consistently drop running headers. Keep them in review only if suspicious later.
        if y1 <= h * HEADER_FRAC:
            continue
        items.append({"text": str(it.get("text", "")).strip(), "score": float(it.get("score", 1) or 0),
                      "x0": float(x0), "y0": float(y0), "x1": float(x1), "y1": float(y1),
                      "h": float(y1 - y0), "size": float(it.get("size", 0) or 0)})
    items = [i for i in items if i["text"]]
    items.sort(key=lambda it: (round(it["y0"], 1), round(it["x0"], 1)))
    return items, w, h


def find_footnote_rule(work: Path, n: int, h: int) -> float | None:
    """Find the short horizontal rule near the bottom of a scanned page."""
    imgp = work / "pages" / f"page_{n:04d}.jpg"
    if not imgp.exists():
        return None
    try:
        import cv2
        import numpy as np
    except Exception:
        return None
    gray = cv2.imread(str(imgp), cv2.IMREAD_GRAYSCALE)
    if gray is None:
        return None
    hh, ww = gray.shape
    mask = gray < 185
    start = int(hh * 0.45)
    candidates = []
    for y in range(start, int(hh * 0.985)):
        row = mask[y]
        d = np.diff(np.pad(row.astype(np.int8), (1, 1)))
        starts = np.where(d == 1)[0]
        ends = np.where(d == -1)[0]
        if len(starts) == 0:
            continue
        lens = ends - starts
        j = int(np.argmax(lens))
        length = int(lens[j])
        sx = int(starts[j])
        if 0.18 * ww <= length <= 0.48 * ww and sx < 0.36 * ww and sx + length < 0.72 * ww:
            candidates.append((y, length, sx))
    if not candidates:
        return None
    # Merge adjacent rows and pick the first sustained horizontal rule.
    groups = []
    cur = [candidates[0]]
    for c in candidates[1:]:
        if c[0] - cur[-1][0] <= 3:
            cur.append(c)
        else:
            groups.append(cur)
            cur = [c]
    groups.append(cur)
    for g in groups:
        if len(g) >= 1:
            return float(sum(c[0] for c in g) / len(g))
    return None


def group_notes(foot: list[dict]) -> list[str]:
    """Group footnote lines heuristically; imperfect but keeps all text."""
    if not foot:
        return []
    groups, cur = [], []
    for it in sorted(foot, key=lambda x: (x["y0"], x["x0"])):
        t = it["text"].strip()
        is_start = bool(NUM_START_RE.match(t)) or bool(re.fullmatch(r"[0-9]{1,3}", t))
        if is_start and cur:
            groups.append(cur)
            cur = []
        cur.append(it)
    if cur:
        groups.append(cur)
    out = []
    for g in groups:
        seen = set()
        txt = ""
        for it in g:
            k = (round(it["x0"]), round(it["y0"]))
            if k in seen:
                continue
            seen.add(k)
            txt = join_pair(txt, it["text"])
        if txt.strip():
            out.append(txt.strip())
    return out


def base_left(items):
    xs = [round(i["x0"] / 2) * 2 for i in items if i["text"]]
    if not xs:
        return W * 0.15
    c = Counter(xs).most_common(5)
    # A real text baseline usually occurs many times. Prefer the leftmost frequent value.
    mx = max(v for _, v in c)
    return float(min(x for x, v in c if v >= max(2, mx * 0.55)))


def is_indented(it, left, delta):
    return it["x0"] > left + delta


def rebuild(work: Path, explicit_plates: set[int] | None = None, plate_policy: str = "auto"):
    m = read_manifest(work)
    route = m["route"]
    pages_sel = sorted(set(m.get("prepared_pages") or range(1, m["pages"] + 1)))
    if not pages_sel:
        raise SystemExit("No prepared pages in manifest.")
    page_data = {}
    all_items = {}
    stats = []
    for n in pages_sel:
        p = work / "ocr" / f"page_{n:04d}.json"
        if not p.exists():
            stats.append({"page": n, "missing": True})
            continue
        try:
            items, w, h = load_page(work, n, route)
        except FileNotFoundError:
            stats.append({"page": n, "missing": True})
            continue
        source = "ocr"
        alt_path = work / "ocr_retry" / f"page_{n:04d}.json"
        alt_chars = None
        if route == "scan" and alt_path.exists():
            try:
                ri, rw, rh = load_page(work, n, route, "ocr_retry")
                alt_chars = sum(len(x["text"]) for x in ri)
                pchars = sum(len(x["text"]) for x in items)
                # A retry is accepted only if it recovers clearly more text.
                if alt_chars > pchars + max(8, int(pchars * 0.02)):
                    items, w, h, source = ri, rw, rh, "ocr_retry"
            except Exception:
                pass
        all_items[n] = items
        page_data[n] = {"w": w, "h": h, "ocr_source": source}
        chars = sum(len(it["text"]) for it in items)
        reasons = []
        img_count = (m.get("page_count_images") or [0] * m["pages"])[n - 1] if n <= len(m.get("page_count_images") or []) else 0
        # Low text on a text-layer PDF is usually a title/blank page, not a plate.
        if chars <= 280 and n not in (1,) and (route == "scan" or img_count > 0):
            reasons.append("low_text")
        if len(items) >= 48:
            reasons.append("many_ocr_boxes")
        if any(CAPTION_RE.match(it["text"]) and len(it["text"]) < 140 for it in items):
            reasons.append("caption_like_line")
        stats.append({"page": n, "chars": chars, "items": len(items), "reasons": reasons,
                      "ocr_source": source, "retry_chars": alt_chars})
    stats_by_page = {s["page"]: s for s in stats}
    missing_pages = [s["page"] for s in stats if s.get("missing")]

    # Plate candidates for the human checkpoint. The user/agent opts in via --plates or book.json.
    auto_candidates = sorted(s["page"] for s in stats if s.get("reasons"))

    cfg_path = work / "book.json"
    cfg = load_json(cfg_path) if cfg_path.exists() else {}
    if explicit_plates is not None:
        plates = set(int(x) for x in explicit_plates)
    elif "plates" in cfg:
        plates = set(int(x) for x in cfg["plates"])
    else:
        plates = set(int(x) for x in auto_candidates)
    plates = {p for p in plates if p in stats_by_page and not stats_by_page[p].get("missing")}

    outline = [e for e in m.get("outline", []) if 1 <= int(e[2]) <= m["pages"] and str(e[1]).strip()]
    outline = [{"level": int(e[0]), "title": str(e[1]).strip(), "page": int(e[2])} for e in outline]
    minlevel = min([e["level"] for e in outline], default=1)
    top = [e for e in outline if e["level"] == minlevel]
    top.sort(key=lambda e: (e["page"], outline.index(e)))
    docs = []
    if top:
        if top[0]["page"] > 1:
            docs.append({"title": "卷首", "start": 1, "end": top[0]["page"] - 1, "children": []})
        for i, e in enumerate(top):
            end = top[i + 1]["page"] - 1 if i + 1 < len(top) else max(pages_sel)
            docs.append({"title": e["title"], "start": e["page"], "end": end, "children": []})
        for e in outline:
            if e["level"] == minlevel:
                continue
            for d in docs:
                if d["start"] <= e["page"] <= d["end"]:
                    d["children"].append(e)
                    break
    else:
        title = (m.get("metadata") or {}).get("title") or Path(m["source_pdf"]).stem
        docs = [{"title": title, "start": min(pages_sel), "end": max(pages_sel), "children": []}]
    # Restrict docs to actually prepared pages
    sel = set(pages_sel)
    out_docs = []
    all_toc = []
    for di, d in enumerate(docs):
        doc_id = f"sec{di + 1:03d}"
        page_set = [p for p in range(d["start"], d["end"] + 1) if p in sel]
        if not page_set:
            continue
        # ---- heading matching for this doc ----
        heading_items = {}  # (page, index) -> (level,title,id)
        hcounter = 0
        child_matches = []
        top_title = d["title"]
        # top-level title: first plausible matching line in first page(s); always emit h1 at doc start.
        matched_top = None
        for p in page_set[:2]:
            its = all_items.get(p, [])
            best = max(its, key=lambda it: title_ratio(it["text"], top_title), default=None)
            if best is not None and title_ratio(best["text"], top_title) >= 0.62:
                matched_top = (p, id(best), best)
                # identity by index rather than Python id (stable only within this run, but fine here)
                for ii, cand in enumerate(its):
                    if cand is best:
                        matched_top = (p, ii)
                        break
                break
        if matched_top:
            heading_items[matched_top] = ("h1", top_title, doc_id)
        for child in d["children"]:
            cp = child["page"]
            if cp not in sel:
                continue
            its = all_items.get(cp, [])
            besti = None
            bestr = 0.0
            for ii, cand in enumerate(its):
                r = title_ratio(cand["text"], child["title"])
                if r > bestr:
                    bestr, besti = r, ii
            level = "h2" if child["level"] <= minlevel + 1 else "h3"
            if besti is not None and bestr >= 0.58 and (cp, besti) not in heading_items:
                hcounter += 1
                heading_items[(cp, besti)] = (level, child["title"], f"{doc_id}-h{hcounter}")
                child_matches.append({"page": cp, "title": child["title"], "ratio": round(bestr, 3), "matched": True})
            else:
                child_matches.append({"page": cp, "title": child["title"], "ratio": round(bestr, 3), "matched": False})

        # ---- working items for this doc (plates excluded) ----
        blocks = []
        top_id = doc_id
        blocks.append({"type": "h1", "text": top_title, "id": top_id, "level": 1})
        toc = [{"level": 1, "title": top_title, "href": doc_id}]
        notes_all = []
        # global baseline left for this document from non-heading items
        work_items = {}
        for p in page_set:
            if p in plates:
                continue
            work_items[p] = list(enumerate(all_items.get(p, [])))
        flat_for_left = []
        for p, its in work_items.items():
            for ii, it in its:
                if (p, ii) in heading_items:
                    continue
                flat_for_left.append(it)
        left = base_left(flat_for_left) if flat_for_left else W * 0.15
        hs = [it["h"] for it in flat_for_left if it["h"] > 0]
        med_h = statistics.median(hs) if hs else 28.0
        indent_delta = max(18.0, min(36.0, med_h * 0.95))
        uses_indents = any(is_indented(it, left, indent_delta) for it in flat_for_left)
        heading_lookup = {}
        for (hp, hi), hv in heading_items.items():
            if hp not in all_items:
                continue
            it = all_items[hp][hi]
            heading_lookup[(hp, round(it["y0"], 2), round(it["x0"], 2))] = hv
        ydiffs = []
        for p in page_set:
            if p in plates:
                continue
            ys = sorted(it["y0"] for it in all_items.get(p, [])
                        if (p, round(it["y0"], 2), round(it["x0"], 2)) not in heading_lookup)
            for a, b in zip(ys, ys[1:]):
                if 0 < b - a < med_h * 4:
                    ydiffs.append(b - a)
        med_gap = statistics.median(ydiffs) if ydiffs else med_h * 1.45
        gap_threshold = min(max(med_h * 1.45, med_gap * 1.32), med_h * 2.0)

        # footnotes per page
        foot_by_page = {}
        body_by_page = {}
        for p, its in work_items.items():
            items0 = [it for ii, it in its]
            rule = find_footnote_rule(work, p, int(page_data[p]["h"])) if route == "scan" and p not in plates else None
            if rule is not None:
                body = [it for it in items0 if it["y0"] < rule - 1.0]
                foot = [it for it in items0 if it["y0"] >= rule - 1.0]
                if foot:
                    foot_by_page[p] = group_notes(foot)
            else:
                body = items0
            body_by_page[p] = list(enumerate(body))
            if p not in foot_by_page:
                foot_by_page[p] = []
            # NOTE: body index here corresponds to the filtered list; heading match keys
            # are based on all_items index. We will use text+y to re-identify headings below.
        # h1/h2 items were identified by all_items index; geometry lookup survives footnote filtering.

        paras = blocks
        cur = None
        prev = None
        last_page = None

        def flush():
            nonlocal cur, paras
            if cur and cur["text"].strip():
                style = "quote" if (len(cur["items"]) >= 2 and all(is_indented(it, left, indent_delta) for it in cur["items"][1:])) else "normal"
                paras.append({"type": "quote" if style == "quote" else "p", "text": cur["text"].strip(),
                              "page": cur["page"], "endpage": cur["lastpage"]})
            cur = None

        for p in page_set:
            if p in plates:
                flush()
                blocks.append({"type": "plate", "page": p,
                               "caption": f"原書第 {p} 頁（掃描）",
                               "alt": f"原書第 {p} 頁掃描圖，包含圖表、表格或插圖"})
                prev = None
                last_page = p
                continue
            body = body_by_page.get(p, [])
            # median consecutive y0 distance is estimated from the whole document later;
            # use the previous body line and a conservative dynamic gap rule here.
            for ii, it in body:
                hk = (p, round(it["y0"], 2), round(it["x0"], 2))
                if hk in heading_lookup:
                    flush()
                    lev, title, hid = heading_lookup[hk]
                    if lev != "h1":  # top h1 already emitted once at doc start
                        blocks.append({"type": lev, "text": title, "id": hid, "level": int(lev[1])})
                        toc.append({"level": int(lev[1]), "title": title, "href": f"{doc_id}#{hid}"})
                    prev = None
                    continue
                ind = is_indented(it, left, indent_delta)
                newpara = cur is None
                if cur is not None and last_page == p and prev is not None:
                    gap = it["y0"] - prev["y0"]
                    newpara = newpara or ind or gap > gap_threshold
                elif cur is not None and last_page is not None:
                    # Page break: indented start means a new paragraph; otherwise continuation.
                    # If the document has no indentation convention at all, fall back to a
                    # sentence-end check only for page boundaries.
                    ends_sentence = bool(re.search(r"[.!?。！？…][\"'”’」』）)\]]*\s*$", cur["text"]))
                    newpara = newpara or ind or ((not uses_indents) and ends_sentence)
                if newpara:
                    flush()
                    cur = {"text": it["text"], "items": [it], "page": p, "lastpage": p}
                else:
                    cur["text"] = join_pair(cur["text"], it["text"])
                    cur["items"].append(it)
                    cur["lastpage"] = p
                prev = it
                last_page = p
            # footer notes after the page body; append to document-end notes
            if foot_by_page.get(p):
                for note in foot_by_page[p]:
                    notes_all.append({"text": note, "page": p})
        flush()
        if notes_all:
            blocks.append({"type": "notes", "items": notes_all})
        # Remove duplicate h1 if OCR top heading appears to have slipped through with no match? none.
        # TOC child entries whose heading was not matched (report only; leave warning).
        out_docs.append({"title": top_title, "id": doc_id, "file": f"{doc_id}.xhtml",
                         "start": page_set[0], "end": page_set[-1], "blocks": blocks,
                         "toc": toc, "unmatched_heading_entries": [x for x in child_matches if not x["matched"]]})
        all_toc.extend(toc)

    result = {
        "title": cfg.get("title") or (m.get("metadata") or {}).get("title") or Path(m["source_pdf"]).stem,
        "author": cfg.get("author") or (m.get("metadata") or {}).get("author") or "",
        "language": cfg.get("language") or "zh-Hant",
        "identifier": cfg.get("identifier") or "",
        "description": cfg.get("description") or "",
        "source_pdf": m["source_pdf"], "source_sha256": m["sha256"],
        "route": route, "plates": sorted(plates), "docs": out_docs, "toc": all_toc,
        "note": "Heuristic layout reconstruction. OCR is not proofread; see review.json.",
    }
    save_json(work / "blocks.json", result)

    low = []
    for p in pages_sel:
        for it in all_items.get(p, []):
            if it["score"] < 0.88:
                low.append({"page": p, "score": round(it["score"], 3), "text": it["text"][:180],
                            "bbox": [round(it["x0"], 1), round(it["y0"], 1), round(it["x1"], 1), round(it["y1"], 1)]})
    review = {"source": m["source_pdf"], "sha256": m["sha256"], "route": route,
              "pages_prepared": len(pages_sel), "pages_missing": missing_pages,
              "page_stats": stats, "plate_candidates": auto_candidates,
              "plates_selected": sorted(plates), "low_confidence_lines": low,
              "unmatched_outline_entries": [x for d in out_docs for x in d["unmatched_heading_entries"]],
              "note": "plate_candidates 是自动候选；低置信度行和未匹配目录项必须复核后才能交付。"}
    save_json(work / "review.json", review)

    md = []
    md.append("# PDF → EPUB 复核报告\n")
    md.append(f"- 源文件：`{m['source_pdf']}`\n- 路线：**{route}**；已处理页数：{len(pages_sel)}\n")
    if missing_pages:
        md.append(f"- 缺 OCR 的页面：{missing_pages}\n")
    md.append("\n## 图表/表格页候选（请确认）\n\n")
    cc = [s for s in stats if s.get("reasons")]
    md.append("| PDF 页 | 字符数 | OCR 行框 | 触发原因 | 当前是否整页影像 |\n|---:|---:|---:|---|---|\n")
    for s in cc[:300]:
        md.append(f"| {s['page']} | {s['chars']} | {s['items']} | {', '.join(s['reasons'])} | {'是' if s['page'] in plates else '否'} |\n")
    md.append("\n完整候选和每页统计见 `review.json`。\n")
    md.append("\n## 低置信度行（必须抽查）\n\n")
    if not low:
        md.append("无低于 0.88 的行；这不表示 OCR 没有错字。\n")
    else:
        md.append("| PDF 页 | 分数 | 文本 |\n|---:|---:|---|\n")
        for x in low[:200]:
            md.append(f"| {x['page']} | {x['score']} | {x['text'].replace('|','／')} |\n")
    md.append("\n## 未匹配到 OCR 行的目录项\n\n")
    un = review["unmatched_outline_entries"]
    if not un:
        md.append("无。\n")
    else:
        for x in un:
            md.append(f"- 第 {x['page']} 页：{x['title']}（最佳相似度 {x['ratio']}）\n")
    md.append("\n> 结构检查通过 ≠ OCR 校对完成。请查看关键页及低置信度行，必要时使用 `book.json` 中的覆盖字段后重建。\n")
    (work / "review.md").write_text("".join(md), encoding="utf-8")

    print(json.dumps({"docs": len(out_docs), "blocks": sum(len(d["blocks"]) for d in out_docs),
                      "plate_candidates": len(auto_candidates), "plates_selected": len(plates),
                      "low_confidence": len(low), "missing_pages": len(missing_pages),
                      "unmatched_outline": len(un)}, ensure_ascii=False))
    print(f"Review: {work / 'review.md'}")
    return result, review


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--plates", help="comma separated PDF page numbers to keep as full-page images")
    ap.add_argument("--plate-policy", choices=["auto", "none"], default="auto")
    args = ap.parse_args()
    plates = None
    if args.plates:
        plates = {int(x) for x in args.plates.split(",") if x.strip()}
    elif args.plate_policy == "none":
        plates = set()
    rebuild(Path(args.work).resolve(), explicit_plates=plates)
    return 0


if __name__ == "__main__":
    sys.exit(main())
