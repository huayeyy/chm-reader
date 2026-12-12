# -*- coding: utf-8 -*-
"""Parse CHM .hhc (TOC) and .hhk (index keywords), resolve disk paths, and extract sources."""
from __future__ import annotations

import html
import os
import re
from urllib.parse import unquote

TOKEN_RE = re.compile(r"(<UL>|</UL>|<OBJECT\b.*?</OBJECT>)", re.I | re.S)
PARAM_DQ = re.compile(r'<param\s+name\s*=\s*"([^"]*)"\s+value\s*=\s*"([^"]*)"', re.I)
PARAM_SQ = re.compile(r"<param\s+name\s*=\s*'([^']*)'\s+value\s*=\s*'([^']*)'", re.I)
PARAM_UQ = re.compile(r"<param\s+name\s*=\s*(\w+)\s+value\s*=\s*([^\s>]+)", re.I)

GENERIC_TOC = {
    "toc", "index", "contents", "content", "default", "hhc",
    "目录", "索引", "帮助", "help", "home",
}

BANNER_RE = re.compile(r"^[—\-_=*~·\s]{2,}(.*?)[—\-_=*~·\s]{0,}$")
BANNER_PURE_RE = re.compile(r"^[—\-_=*~·\s]+$")


def decode_text_bytes(raw: bytes) -> str:
    """Decode HHC/HHK bytes using declared charset or utf-8 / gb18030."""
    m = re.search(rb'charset\s*=\s*["\']?\s*([\w-]+)', raw[:4000], re.I)
    cands = []
    if m:
        cs = m.group(1).decode("ascii", "ignore").lower()
        if cs in ("gb2312", "gbk", "gb18030"):
            cands.append("gb18030")
        elif cs in ("utf-8", "utf8"):
            cands.append("utf-8")
    for enc in cands + ["utf-8", "gb18030"]:
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("gb18030", errors="replace")


def _extract_params_multi(block: str) -> list[tuple[str, str]]:
    """Extract (key_lower, value) pairs preserving order and repeated keys (e.g., HHK Name)."""
    pairs: list[tuple[int, str, str]] = []
    seen_spans: list[tuple[int, int]] = []
    for rx in (PARAM_DQ, PARAM_SQ, PARAM_UQ):
        for m in rx.finditer(block):
            sp = m.span()
            if any(not (sp[1] <= a or sp[0] >= b) for a, b in seen_spans):
                continue
            seen_spans.append(sp)
            pairs.append((sp[0], m.group(1).lower(), m.group(2)))
    pairs.sort(key=lambda x: x[0])
    return [(k, v) for _, k, v in pairs]


def decode_local_ref(local: str) -> str:
    """Decode HHC/HHK Local value: unquote BEFORE html.unescape."""
    t = (local or "").strip()
    if not t:
        return ""
    if re.match(r"^[a-z]+://", t, re.I) or t.startswith("mailto:"):
        return t
    t = unquote(t)
    t = html.unescape(t)
    return t.replace("\\", "/").lstrip("/")


def find_sidecar(root: str, ext: str) -> str | None:
    """Find largest .hhc or .hhk file near root (depth <= 2)."""
    found = []
    for dp, _dn, fns in os.walk(root):
        rel = os.path.relpath(dp, root)
        if rel != "." and rel.count(os.sep) > 2:
            continue
        for fn in fns:
            if fn.lower().endswith(ext):
                p = os.path.join(dp, fn)
                try:
                    found.append((os.path.getsize(p), p))
                except OSError:
                    pass
    if not found:
        return None
    found.sort(reverse=True)
    return found[0][1]


def parse_hhc(hhc_path: str) -> list[dict]:
    """Parse .hhc into nested list of {name, local, local_raw, children}."""
    if not hhc_path or not os.path.exists(hhc_path):
        return []
    with open(hhc_path, "rb") as f:
        raw = decode_text_bytes(f.read())

    root = {"name": "", "local": "", "local_raw": "", "children": []}
    stack = [root["children"]]
    last: list[dict | None] = [root]

    for m in TOKEN_RE.finditer(raw):
        tok = m.group(1)
        upper = tok.upper()
        if upper == "<UL>":
            kids: list[dict] = []
            if last[-1] is not None:
                last[-1]["children"] = kids
            stack.append(kids)
            last.append(None)
        elif upper == "</UL>":
            if len(stack) > 1:
                stack.pop()
                last.pop()
        else:
            params = dict(_extract_params_multi(tok))
            name = params.get("name", "").strip()
            if not name:
                continue
            raw_loc = params.get("local", "").strip()
            node = {
                "name": html.unescape(name),
                "local": decode_local_ref(raw_loc),
                "local_raw": raw_loc,
                "children": [],
            }
            stack[-1].append(node)
            last[-1] = node
    return root["children"]


def walk_tree(nodes: list[dict], chain: tuple[str, ...] = ()):
    for n in nodes:
        yield n, chain
        yield from walk_tree(n.get("children", []), chain + (n["name"],))


def build_disk_index(root: str) -> tuple[dict[str, str], dict[str, str]]:
    """Return (exact_rel_map, lower_rel_map) for all files under root."""
    real: dict[str, str] = {}
    for dp, _dn, fns in os.walk(root):
        for fn in fns:
            rel = os.path.relpath(os.path.join(dp, fn), root).replace("\\", "/")
            real[rel] = rel
    low = {k.lower(): v for k, v in real.items()}
    return real, low


def resolve_rel_path(
    raw_ref: str, real_map: dict[str, str], low_map: dict[str, str]
) -> tuple[str | None, str]:
    """Resolve a raw HHC/HHK/link reference to (canonical_rel_path, fragment)."""
    raw = (raw_ref or "").strip()
    if not raw or re.match(r"^[a-z]+://", raw, re.I) or raw.startswith(("mailto:", "javascript:")):
        return None, ""
    base, _sep, frag = raw.partition("#")
    frag = unquote(frag).strip()
    if not base:
        return None, frag

    cands = []
    for c in (
        decode_local_ref(base),
        html.unescape(unquote(base)),
        unquote(base),
        base,
    ):
        c2 = (c or "").replace("\\", "/").lstrip("/")
        if c2 and c2 not in cands:
            cands.append(c2)

    for c in cands:
        if c in real_map:
            return real_map[c], frag
        lc = c.lower()
        if lc in low_map:
            return low_map[lc], frag
    return None, frag


def resolve_tree(tree: list[dict], root: str) -> dict:
    """Resolve every node's local reference against actual files on disk."""
    real_map, low_map = build_disk_index(root)
    ok = 0
    missing: list[str] = []
    for n, _chain in walk_tree(tree):
        raw = (n.get("local_raw") or n.get("local") or "").strip()
        if not raw:
            n["local"] = ""
            n["frag"] = ""
            continue
        if re.match(r"^[a-z]+://", raw, re.I) or raw.startswith("mailto:"):
            n["external"] = True
            n["local"] = raw
            n["frag"] = ""
            continue
        hit, frag = resolve_rel_path(raw, real_map, low_map)
        if hit:
            ok += 1
            n["local"] = hit
            n["frag"] = frag
            n.pop("missing", None)
        else:
            n["missing"] = True
            n["local"] = ""
            n["frag"] = ""
            missing.append(n["name"])
    return {"ok": ok, "missing": missing}


def _is_banner_node(node: dict) -> tuple[bool, str]:
    """Check whether a top-level HHC node is a section divider/banner."""
    name = (node.get("name") or "").strip()
    loc = (node.get("local") or "").lower()
    if not node.get("children") and (
        "分隔符" in loc or "separator" in loc or name.startswith(("——", "---", "==="))
    ):
        if BANNER_PURE_RE.match(name):
            return True, ""
        m = BANNER_RE.match(name)
        title = m.group(1).strip("—-_ \t") if m else name
        return True, title
    return False, ""


def extract_sources(tree: list[dict], all_pages: list[str]) -> tuple[list[dict], dict[str, int]]:
    """Assign each top-level HHC branch a unique sourceId and map pages to sourceIds.

    Returns (sources, page_to_source_id).
    """
    sources: list[dict] = []
    page_to_source: dict[str, int] = {}
    current_group = "常规内容"
    raw_entries: list[tuple[int, dict, str]] = []

    for node in tree:
        is_banner, banner_title = _is_banner_node(node)
        if is_banner:
            if banner_title:
                current_group = banner_title
            node["is_banner"] = True
            node["banner_title"] = banner_title
            continue

        sid = len(sources)
        raw_name = node["name"].strip().rstrip("：:")
        src_obj = {
            "id": sid,
            "name": raw_name or node["name"],
            "rawName": node["name"],
            "group": current_group,
            "pages": 0,
        }
        sources.append(src_obj)
        raw_entries.append((sid, node, current_group))

    # Disambiguate duplicate source names using their group banner
    name_counts: dict[str, int] = {}
    for s in sources:
        name_counts[s["name"]] = name_counts.get(s["name"], 0) + 1
    for s in sources:
        if name_counts[s["name"]] > 1:
            s["name"] = f"{s['name']}（{s['group']}）"

    # Collect all linked pages per source to detect primary directory ownership.
    # This prevents shortcut TOC branches (e.g. "Quick Reference") from stealing
    # canonical pages that live inside another book's dedicated directory.
    source_dir_counts: dict[int, dict[str, int]] = {}
    source_total_links: dict[int, int] = {}
    for sid, node, _grp in raw_entries:
        node["source_id"] = sid
        for desc, _chain in walk_tree(node.get("children", [])):
            desc["source_id"] = sid
            loc = desc.get("local") or ""
            if loc and not desc.get("external"):
                top_dir = loc.split("/", 1)[0] if "/" in loc else ""
                source_total_links[sid] = source_total_links.get(sid, 0) + 1
                if top_dir:
                    source_dir_counts.setdefault(sid, {})
                    source_dir_counts[sid][top_dir] = source_dir_counts[sid].get(top_dir, 0) + 1

    # A top_dir is owned by the source with the highest concentration * count in that dir.
    dir_owner_candidates: dict[str, list[tuple[float, int, int]]] = {}
    for sid, dcounts in source_dir_counts.items():
        tot = max(1, source_total_links.get(sid, 1))
        for top_dir, cnt in dcounts.items():
            purity = cnt / tot
            # Concentrated book branch (purity >= 0.5) strongly outranks scattered shortcut branches
            score = (1000.0 if purity >= 0.5 else 0.0) + purity * cnt + cnt * 0.01
            dir_owner_candidates.setdefault(top_dir, []).append((score, cnt, sid))

    primary_dir_owner: dict[str, int] = {}
    for top_dir, cands in dir_owner_candidates.items():
        cands.sort(reverse=True)
        best_score, best_cnt, best_sid = cands[0]
        if best_score >= 1000.0 or best_cnt >= 3:
            primary_dir_owner[top_dir] = best_sid

    # First pass: assign pages belonging to a dedicated book directory to that directory's owner
    for rel in all_pages:
        top_dir = rel.split("/", 1)[0] if "/" in rel else ""
        if top_dir and top_dir in primary_dir_owner:
            page_to_source[rel] = primary_dir_owner[top_dir]

    # Second pass: assign remaining child links in HHC order
    for sid, node, _grp in raw_entries:
        for desc, _chain in walk_tree(node.get("children", [])):
            loc = desc.get("local") or ""
            if loc and not desc.get("external") and loc not in page_to_source:
                page_to_source[loc] = sid

    # Third pass: assign branch root's own local page if unclaimed
    for sid, node, _grp in raw_entries:
        loc = node.get("local") or ""
        if loc and not node.get("external") and loc not in page_to_source:
            page_to_source[loc] = sid

    # Fourth pass: fallback source for any remaining unlinked root pages
    fallback_sid: int | None = None
    for rel in all_pages:
        if rel in page_to_source:
            continue
        if fallback_sid is None:
            fallback_sid = len(sources)
            sources.append(
                {
                    "id": fallback_sid,
                    "name": "未归类页面",
                    "rawName": "未归类页面",
                    "group": "其余内容",
                    "pages": 0,
                }
            )
        page_to_source[rel] = fallback_sid

    for rel in all_pages:
        sid = page_to_source.get(rel)
        if sid is not None:
            sources[sid]["pages"] += 1

    return sources, page_to_source


def parse_hhk(hhk_path: str | None, root: str) -> list[dict]:
    """Parse .hhk keyword index -> list of {kw, rel, frag}."""
    if not hhk_path or not os.path.exists(hhk_path):
        return []
    with open(hhk_path, "rb") as f:
        raw = decode_text_bytes(f.read())

    real_map, low_map = build_disk_index(root)
    entries: list[dict] = []
    seen: set[tuple[str, str, str]] = set()

    for m in re.finditer(r"<OBJECT\b.*?</OBJECT>", raw, re.I | re.S):
        blk = m.group(0)
        if "text/site properties" in blk.lower():
            continue
        params = _extract_params_multi(blk)
        names = [html.unescape(v).strip() for k, v in params if k == "name" and v.strip()]
        locals_ = [v.strip() for k, v in params if k == "local" and v.strip()]
        if not names or not locals_:
            continue
        hit, frag = resolve_rel_path(locals_[0], real_map, low_map)
        if not hit:
            continue

        # Collect both full/short forms (e.g. "艾伯伦\宝藏" -> "宝藏" and full path)
        kws: list[str] = []
        for nm in names:
            if "\\" in nm:
                leaf = nm.split("\\")[-1].strip()
                if leaf:
                    kws.append(leaf)
            else:
                kws.append(nm)
        for kw in kws:
            key = (kw.lower(), hit, frag)
            if key not in seen:
                seen.add(key)
                entries.append({"kw": kw, "rel": hit, "frag": frag})
    return entries


def detect_title(src_path: str, hhc_path: str | None) -> str:
    stem = os.path.splitext(os.path.basename(os.path.abspath(src_path)))[0]
    if hhc_path:
        base = os.path.splitext(os.path.basename(hhc_path))[0].strip()
        if (
            base
            and base.lower() not in GENERIC_TOC
            and not re.fullmatch(r"[A-Za-z0-9._\- ]+", base)
        ):
            return base
    return stem


def detect_home(pages_root: str, tree: list[dict]) -> str:
    common = [
        "index.html", "index.htm", "default.html", "default.htm",
        "main.html", "main.htm", "home.html", "home.htm",
        "写在前面.html", "写在前面.htm", "前言.html", "首页.html", "首页.htm",
        "welcome.html", "welcome.htm", "overview.html", "overview.htm",
    ]
    low = {f.lower(): f for f in os.listdir(pages_root) if os.path.isfile(os.path.join(pages_root, f))}
    for c in common:
        if c in low:
            return low[c]
    for n, _chain in walk_tree(tree):
        loc = (n.get("local") or "").replace("\\", "/").lstrip("/")
        if loc and not n.get("external") and re.search(r"\.(html?|xhtml)$", loc, re.I):
            return loc
    for f in sorted(os.listdir(pages_root)):
        if f.lower().endswith((".htm", ".html")) and os.path.isfile(os.path.join(pages_root, f)):
            return f
    return ""
