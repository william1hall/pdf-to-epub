#!/usr/bin/env python3
"""Structural EPUB 3 checks (does not replace EPUBCheck)."""
from __future__ import annotations

import argparse
import posixpath
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

NS = {"x": "http://www.w3.org/1999/xhtml", "opf": "http://www.idpf.org/2007/opf",
      "c": "urn:oasis:names:tc:opendocument:xmlns:container", "ncx": "http://www.daisy.org/z3986/2005/ncx/"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("epub")
    args = ap.parse_args()
    path = Path(args.epub)
    errors, warnings = [], []
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        if not names or names[0] != "mimetype":
            errors.append("mimetype is not the first ZIP entry")
        info = z.getinfo("mimetype") if "mimetype" in names else None
        if info is not None and info.compress_type != zipfile.ZIP_STORED:
            errors.append("mimetype is not stored uncompressed")
        if "mimetype" in names and z.read("mimetype") != b"application/epub+zip":
            errors.append("bad mimetype content")
        bad = z.testzip()
        if bad:
            errors.append("ZIP CRC failure: " + bad)
        cont = ET.fromstring(z.read("META-INF/container.xml"))
        rf = cont.find(".//c:rootfile", NS)
        if rf is None:
            errors.append("container has no rootfile")
            opf_path = None
        else:
            opf_path = rf.attrib.get("full-path")
        docs, id_sets = {}, {}
        if opf_path:
            opf = ET.fromstring(z.read(opf_path))
            base = posixpath.dirname(opf_path)
            manifest = {}
            for item in opf.findall(".//opf:manifest/opf:item", NS):
                mid, href = item.attrib["id"], item.attrib["href"]
                full = posixpath.normpath(posixpath.join(base, href))
                manifest[mid] = full
                if full not in names:
                    errors.append(f"manifest missing file: {href}")
            for idref in [x.attrib.get("idref") for x in opf.findall(".//opf:spine/opf:itemref", NS)]:
                if idref not in manifest:
                    errors.append(f"spine itemref missing: {idref}")
            uid = opf.find(".//{http://purl.org/dc/elements/1.1/}identifier")
            title = opf.find(".//{http://purl.org/dc/elements/1.1/}title")
            if uid is None or not (uid.text or "").strip():
                errors.append("missing dc:identifier")
            if title is None or not (title.text or "").strip():
                errors.append("missing dc:title")
        for name in names:
            if name.endswith(".xhtml") or name.endswith(".ncx"):
                try:
                    root = ET.fromstring(z.read(name))
                except Exception as e:
                    errors.append(f"XML parse fail {name}: {e}")
                    continue
                if name.endswith(".xhtml"):
                    ids = [el.attrib["id"] for el in root.iter() if "id" in el.attrib]
                    dups = {x for x in ids if ids.count(x) > 1}
                    if dups:
                        errors.append(f"duplicate ids in {name}: {sorted(dups)[:5]}")
                    id_sets[name] = set(ids)
                    for img in root.findall(".//x:img", NS):
                        if not (img.attrib.get("alt") or "").strip():
                            errors.append(f"img without alt in {name}")
        # resolve links
        for name, ids in id_sets.items():
            root = ET.fromstring(z.read(name))
            for a in root.findall(".//x:a", NS):
                href = a.attrib.get("href", "")
                if not href or href.startswith(("http:", "https:", "mailto:")):
                    continue
                p, _, frag = href.partition("#")
                target = posixpath.normpath(posixpath.join(posixpath.dirname(name), p)) if p else name
                if target not in names:
                    errors.append(f"broken link in {name}: {href}")
                elif frag and target in id_sets and frag not in id_sets[target]:
                    errors.append(f"broken anchor in {name}: {href}")
            for it in root.findall(".//x:img", NS):
                src = it.attrib.get("src", "")
                target = posixpath.normpath(posixpath.join(posixpath.dirname(name), src))
                if target not in names:
                    errors.append(f"missing img in {name}: {src}")
        # ncx targets
        for name in names:
            if name.endswith(".ncx"):
                root = ET.fromstring(z.read(name))
                for c in root.findall(".//ncx:content", NS):
                    src = c.attrib.get("src", "")
                    p, _, frag = src.partition("#")
                    target = posixpath.normpath(posixpath.join(posixpath.dirname(name), p))
                    if target not in names:
                        errors.append(f"NCX target missing in {name}: {src}")
                    elif frag and target in id_sets and frag not in id_sets[target]:
                        errors.append(f"NCX anchor missing: {src}")
    print("ZIP:", "OK", "entries:", len(names))
    if warnings:
        for w in warnings:
            print("WARN:", w)
    if errors:
        for e in errors[:60]:
            print("ERROR:", e)
        print(f"RESULT: FAIL ({len(errors)} errors)")
        return 1
    print(f"RESULT: PASS — {len(id_sets)} XHTML docs, all local links and images resolved.")
    print("NOTE: structural validation only; OCR accuracy and official EPUBCheck are separate gates.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
