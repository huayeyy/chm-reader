# -*- coding: utf-8 -*-
"""Clean Word/WinCHM HTML, rewrite links/assets, promote pseudo-headings, and extract sections."""
from __future__ import annotations

import hashlib
import html
import os
import posixpath
import re
from html.parser import HTMLParser
from urllib.parse import quote, unquote

VOID_TAGS = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
})

DROP_SUBTREE_TAGS = frozenset({"script", "style", "head", "xml", "noscript", "object", "iframe"})

ALLOWED_TAGS = frozenset({
    "h1", "h2", "h3", "h4", "h5", "h6",
    "p", "div", "span", "br", "hr",
    "b", "strong", "i", "em", "u", "s", "del", "ins", "sup", "sub", "mark", "small",
    "ul", "ol", "li", "dl", "dt", "dd",
    "table", "thead", "tbody", "tfoot", "tr", "th", "td", "caption", "colgroup", "col",
    "blockquote", "pre", "code", "kbd",
    "a", "img", "details", "summary",
})

UNWRAP_TAGS = frozenset({"font", "center", "body", "html"})
HEADING_TAGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})
BLOCK_TAGS = frozenset({"p", "div", "li", "blockquote", "pre", "dt", "dd", "h1", "h2", "h3", "h4", "h5", "h6"})
AUTO_CLOSE_PEERS = {
    "p": frozenset({"p"}),
    "div": frozenset({"p"}),
    "h1": frozenset({"p"}),
    "h2": frozenset({"p"}),
    "h3": frozenset({"p"}),
    "h4": frozenset({"p"}),
    "h5": frozenset({"p"}),
    "h6": frozenset({"p"}),
    "ul": frozenset({"p"}),
    "ol": frozenset({"p"}),
    "dl": frozenset({"p"}),
    "table": frozenset({"p"}),
    "blockquote": frozenset({"p"}),
    "pre": frozenset({"p"}),
    "hr": frozenset({"p"}),
    "li": frozenset({"li", "p"}),
    "dt": frozenset({"dt", "dd", "p"}),
    "dd": frozenset({"dt", "dd", "p"}),
    "tr": frozenset({"tr", "td", "th", "p"}),
    "td": frozenset({"td", "th", "p"}),
    "th": frozenset({"td", "th", "p"}),
}

RE_COND_COMMENT = re.compile(r"(?is)<!--\[if[^\]]*\]>.*?<!\[endif\]-->|<!\[if[^\]]*\]>|<!\[endif\]>")
RE_CHARSET = re.compile(rb'charset\s*=\s*["\']?\s*([\w-]+)', re.I)
RE_TITLE = re.compile(r"(?is)<title[^>]*>(.*?)</title>")
RE_FONT_SIZE = re.compile(r"font-size\s*:\s*([0-9]+(?:\.[0-9]+)?)\s*(pt|px|em|rem)?", re.I)
RE_COLOR = re.compile(r"(?:^|;)\s*color\s*:\s*([^;]+)", re.I)
RE_BOLD_STYLE = re.compile(r"font-weight\s*:\s*(bold|[6-9]00)", re.I)
RE_WS = re.compile(r"\s+")
RE_SAFE_ID = re.compile(r"[^A-Za-z0-9_\-\u4e00-\u9fff]+")

HEADING_COLORS = frozenset({
    "#800000", "#704cd9", "#c00000", "#900000", "#a00000", "#600000",
    "#000080", "#8b0000", "maroon", "darkred", "purple", "navy", "red",
    "rgb(128,0,0)", "rgb(192,0,0)", "rgb(112,76,217)", "rgb(139,0,0)",
})


def decode_html_bytes(raw: bytes) -> str:
    """Decode CHM HTML bytes; upgrade gb2312/gbk to gb18030."""
    cands = []
    m = RE_CHARSET.search(raw[:4096])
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


class _Node:
    __slots__ = ("tag", "attrs", "children", "text")

    def __init__(self, tag: str | None, attrs: dict[str, str] | None = None, text: str = ""):
        self.tag = tag
        self.attrs = attrs or {}
        self.children: list[_Node] = []
        self.text = text

    def is_text(self) -> bool:
        return self.tag is None


class _TreeBuilder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node("root")
        self.stack: list[_Node] = [self.root]
        self.skip_tag: str | None = None
        self.skip_depth = 0

    def handle_starttag(self, tag: str, attrs):
        tag = tag.lower()
        if ":" in tag:
            # Skip Word XML namespace tags like o:p, w:sdt
            return
        if self.skip_tag is not None:
            if tag == self.skip_tag:
                self.skip_depth += 1
            return
        if tag in DROP_SUBTREE_TAGS:
            self.skip_tag = tag
            self.skip_depth = 1
            return

        # Auto-close malformed HTML4 peers (e.g. unclosed <LI>, <P>, <TD>)
        peers = AUTO_CLOSE_PEERS.get(tag)
        if peers:
            for idx in range(len(self.stack) - 1, 0, -1):
                cur_tag = self.stack[idx].tag
                if cur_tag in peers:
                    del self.stack[idx:]
                    break
                if tag in ("li",) and cur_tag in ("ul", "ol"):
                    break
                if tag in ("tr", "td", "th") and cur_tag == "table":
                    break
                if cur_tag in ("div", "table", "ul", "ol", "dl", "blockquote", "td", "th", "li"):
                    break

        attr_dict = {k.lower(): (v if v is not None else "") for k, v in attrs if k}
        node = _Node(tag, attr_dict)
        self.stack[-1].children.append(node)
        if tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag: str, attrs):
        tag = tag.lower()
        if ":" in tag or self.skip_tag is not None or tag in DROP_SUBTREE_TAGS:
            return
        attr_dict = {k.lower(): (v if v is not None else "") for k, v in attrs if k}
        self.stack[-1].children.append(_Node(tag, attr_dict))

    def handle_endtag(self, tag: str):
        tag = tag.lower()
        if ":" in tag:
            return
        if self.skip_tag is not None:
            if tag == self.skip_tag:
                self.skip_depth -= 1
                if self.skip_depth <= 0:
                    self.skip_tag = None
                    self.skip_depth = 0
            return
        if tag in VOID_TAGS:
            return
        for idx in range(len(self.stack) - 1, 0, -1):
            if self.stack[idx].tag == tag:
                del self.stack[idx:]
                break

    def handle_data(self, data: str):
        if self.skip_tag is not None or not data:
            return
        self.stack[-1].children.append(_Node(None, text=data))


def _find_by_id(node: _Node, target_id: str) -> _Node | None:
    if node.attrs.get("id", "").lower() == target_id:
        return node
    for c in node.children:
        if not c.is_text():
            hit = _find_by_id(c, target_id)
            if hit is not None:
                return hit
    return None


def _node_text(node: _Node) -> str:
    if node.is_text():
        return node.text
    if node.tag == "br":
        return "\n"
    return "".join(_node_text(c) for c in node.children)


def _clean_text(s: str) -> str:
    s = s.replace("\u200b", "").replace("\xa0", " ").replace("\u3000", " ")
    return RE_WS.sub(" ", s).strip()


def _parse_font_pt(style: str, font_size_attr: str) -> float | None:
    if style:
        m = RE_FONT_SIZE.search(style)
        if m:
            val = float(m.group(1))
            unit = (m.group(2) or "px").lower()
            if unit == "pt":
                return val
            if unit == "px":
                return val * 0.75
            if unit in ("em", "rem"):
                return val * 12.0
    if font_size_attr:
        s = font_size_attr.strip()
        if s.isdigit():
            sz_map = {1: 7.5, 2: 10.0, 3: 12.0, 4: 13.5, 5: 18.0, 6: 24.0, 7: 36.0}
            return sz_map.get(int(s))
    return None


def _norm_color(raw: str) -> str:
    return re.sub(r"\s+", "", raw or "").lower()


def _analyze_run_style(node: _Node, inherited: dict) -> list[tuple[str, bool, bool, float | None, bool]]:
    """Return list of (text_piece, is_bold, has_accent_color, font_pt, is_br) inside a node."""
    if node.is_text():
        t = node.text.replace("\u200b", "").replace("\xa0", " ")
        if not t.strip():
            return []
        return [(t, inherited["bold"], inherited["accent"], inherited["pt"], False)]
    if node.tag == "br":
        return [("\n", inherited["bold"], inherited["accent"], inherited["pt"], True)]

    st = node.attrs.get("style", "")
    bold = inherited["bold"] or node.tag in ("b", "strong") or bool(RE_BOLD_STYLE.search(st))
    accent = inherited["accent"]
    col = _norm_color(node.attrs.get("color", ""))
    if not col and st:
        mc = RE_COLOR.search(st)
        if mc:
            col = _norm_color(mc.group(1))
    if col in HEADING_COLORS:
        accent = True
    pt = _parse_font_pt(st, node.attrs.get("size", "") if node.tag == "font" else "")
    if pt is None:
        pt = inherited["pt"]

    cur = {"bold": bold, "accent": accent, "pt": pt}
    out = []
    for c in node.children:
        out.extend(_analyze_run_style(c, cur))
    return out


def _looks_like_heading_text(txt: str, big_font: bool) -> bool:
    t = _clean_text(txt)
    if not t or len(t) < 2 or len(t) > 58:
        return False
    if t[-1] in "。！？；.,;!?":
        return False
    if not big_font and ("：" in t or ":" in t):
        return False
    if re.fullmatch(r"[\d\s\-./+()%]+", t):
        return False
    return True


def _try_promote_pseudo_headings(node: _Node, inside_protected: bool = False):
    """Promote Word/WinCHM styled pseudo-headings to <h3 class='pseudo-h'> before stripping styles."""
    if node.is_text():
        return
    if node.tag in ("table", "li", "blockquote", "pre") or node.tag in HEADING_TAGS:
        inside_protected = True

    new_children: list[_Node] = []
    for c in node.children:
        if c.is_text():
            new_children.append(c)
            continue

        if not inside_protected and c.tag in ("p", "div") and not any(
            not ch.is_text() and ch.tag in ("table", "ul", "ol", "p", "div", "h1", "h2", "h3", "h4", "h5", "h6")
            for ch in c.children
        ):
            runs = _analyze_run_style(c, {"bold": False, "accent": False, "pt": None})
            # Trim leading/trailing <br> runs so <p><strong><br>Title</strong></p> works
            while runs and runs[0][4]:
                runs.pop(0)
            while runs and runs[-1][4]:
                runs.pop()
            text_runs = [r for r in runs if not r[4]]
            if text_runs:
                # Split by first <br> to test standalone vs inline lead-in heading
                first_br = next((idx for idx, r in enumerate(runs) if r[4]), None)
                head_runs = runs[:first_br] if first_br is not None else runs
                tail_runs = runs[first_br + 1:] if first_br is not None else []
                head_text = _clean_text("".join(r[0] for r in head_runs if not r[4]))
                tail_text = _clean_text("".join(r[0] for r in tail_runs if not r[4]))

                # Standalone pseudo-heading (no meaningful tail after <br>)
                if not tail_text and head_runs:
                    hr_text = [r for r in head_runs if not r[4]]
                    all_bold = all(r[1] for r in hr_text)
                    any_accent = any(r[2] for r in hr_text)
                    max_pt = max((r[3] or 0.0) for r in hr_text)
                    min_pt = min((r[3] for r in hr_text if r[3] is not None), default=12.0)
                    big_font = max_pt >= 13.0
                    not_tiny = min_pt >= 10.0
                    if all_bold and not_tiny and (big_font or any_accent) and _looks_like_heading_text(head_text, big_font):
                        h_node = _Node("h3", {"class": "pseudo-h"})
                        if "id" in c.attrs and c.attrs["id"]:
                            h_node.attrs["id"] = c.attrs["id"]
                        h_node.children.append(_Node(None, text=head_text))
                        new_children.append(h_node)
                        continue

                # Inline lead-in pseudo-heading: <p><strong><font color=#800000>Title<br></font></strong>body...</p>
                if tail_text and len(tail_text) >= 12 and head_runs:
                    hr_text = [r for r in head_runs if not r[4]]
                    if hr_text:
                        all_bold = all(r[1] for r in hr_text)
                        any_accent = any(r[2] for r in hr_text)
                        min_pt = min((r[3] for r in hr_text if r[3] is not None), default=12.0)
                        max_pt = max((r[3] or 0.0) for r in hr_text)
                        # Reject stat lines like 8pt bold "护甲等级：12"
                        if all_bold and any_accent and min_pt >= 10.0 and _looks_like_heading_text(head_text, max_pt >= 13.0):
                            # Check that tail does NOT start immediately with the same small accent stat style
                            h_node = _Node("h3", {"class": "pseudo-h"})
                            h_node.children.append(_Node(None, text=head_text))
                            new_children.append(h_node)
                            # Rebuild remainder <p> after first <br>
                            rem_p = _strip_before_first_br(c)
                            if rem_p is not None:
                                new_children.append(rem_p)
                            continue

        _try_promote_pseudo_headings(c, inside_protected)
        new_children.append(c)

    node.children = new_children


def _strip_before_first_br(node: _Node) -> _Node | None:
    """Return a cloned <p> containing only nodes strictly after the first <br>."""
    seen_br = False

    def walk(cur: _Node) -> _Node | None:
        nonlocal seen_br
        if cur.is_text():
            return _Node(None, text=cur.text) if seen_br else None
        if cur.tag == "br":
            if not seen_br:
                seen_br = True
                return None
            return _Node("br")
        clone = _Node(cur.tag, dict(cur.attrs))
        for ch in cur.children:
            res = walk(ch)
            if res is not None:
                clone.children.append(res)
        if not clone.children and seen_br:
            return None
        return clone if (seen_br and clone.children) else None

    out = walk(node)
    if out is None:
        return None
    out.tag = "p"
    out.attrs = {}
    return out


class AssetCollector:
    """Collects and deduplicates local image/media assets referenced by HTML pages."""

    def __init__(self, pages_root: str):
        self.pages_root = pages_root
        self.disk_real: dict[str, str] = {}
        self.disk_low: dict[str, str] = {}
        for dp, _dn, fns in os.walk(pages_root):
            for fn in fns:
                rel = os.path.relpath(os.path.join(dp, fn), pages_root).replace("\\", "/")
                self.disk_real[rel] = rel
                self.disk_low[rel.lower()] = rel
        self.rel_to_out: dict[str, str] = {}
        self.hash_to_out: dict[str, str] = {}

    def register(self, raw_src: str, page_rel: str) -> str | None:
        s = (raw_src or "").strip()
        if not s:
            return None
        if re.match(r"^(https?:|data:)", s, re.I):
            return s
        s_clean = html.unescape(unquote(s)).replace("\\", "/").split("?", 1)[0].split("#", 1)[0]
        base_dir = posixpath.dirname(page_rel.replace("\\", "/"))
        joined = posixpath.normpath(posixpath.join(base_dir, s_clean)).lstrip("/")

        hit = self.disk_real.get(joined) or self.disk_low.get(joined.lower())
        if not hit:
            # Also try raw relative path unquoted once or direct
            joined2 = posixpath.normpath(posixpath.join(base_dir, s.replace("\\", "/"))).lstrip("/")
            hit = self.disk_real.get(joined2) or self.disk_low.get(joined2.lower())
        if not hit:
            return None

        if hit in self.rel_to_out:
            return self.rel_to_out[hit]

        full = os.path.join(self.pages_root, hit)
        try:
            with open(full, "rb") as f:
                digest = hashlib.sha1(f.read()).hexdigest()[:12]
        except OSError:
            return None

        if digest in self.hash_to_out:
            out_rel = self.hash_to_out[digest]
            self.rel_to_out[hit] = out_rel
            return out_rel

        ext = os.path.splitext(hit)[1].lower() or ".bin"
        out_rel = f"assets/{digest}{ext}"
        self.hash_to_out[digest] = out_rel
        self.rel_to_out[hit] = out_rel
        return out_rel


def _resolve_href(
    raw_href: str, page_rel: str, page_lookup: dict[str, int]
) -> tuple[str, int | None, str]:
    """Classify href -> (kind: ext|anchor|internal|dead, target_pid, anchor)."""
    h = (raw_href or "").strip()
    if not h or h.startswith("javascript:"):
        return "dead", None, ""
    if re.match(r"^(https?:|mailto:)", h, re.I):
        return "ext", None, h
    if h.startswith("#"):
        return "anchor", None, unquote(h[1:]).strip()

    path_part, _sep, frag = h.partition("#")
    frag = unquote(frag).strip()
    path_dec = html.unescape(unquote(path_part)).replace("\\", "/").split("?", 1)[0]
    base_dir = posixpath.dirname(page_rel.replace("\\", "/"))

    for cand in (path_dec, path_part.replace("\\", "/")):
        norm = posixpath.normpath(posixpath.join(base_dir, cand)).lstrip("/")
        if norm in page_lookup:
            return "internal", page_lookup[norm], frag
        low = norm.lower()
        if low in page_lookup:
            return "internal", page_lookup[low], frag
    return "dead", None, ""


def _sanitize_tree(
    node: _Node,
    page_rel: str,
    page_lookup: dict[str, int],
    assets: AssetCollector | None,
) -> list[_Node]:
    if node.is_text():
        return [node]

    tag = node.tag
    if tag in DROP_SUBTREE_TAGS:
        return []

    # Drop WinCHM chrome wrappers
    nid = node.attrs.get("id", "").lower()
    if nid in ("winchm_template_top", "winchm_template_navigation", "winchm_template_footer"):
        return []

    cleaned_kids: list[_Node] = []
    for c in node.children:
        cleaned_kids.extend(_sanitize_tree(c, page_rel, page_lookup, assets))

    if tag in UNWRAP_TAGS or tag not in ALLOWED_TAGS:
        return cleaned_kids

    # Handle links
    if tag == "a":
        href = node.attrs.get("href", "")
        if not href:
            # Old <a name="Bookmark"></a> anchor target: keep as <span id="..."> if named
            nm = node.attrs.get("name", "").strip()
            if nm:
                out_a = _Node("span", {"id": nm, "class": "anc-mark"})
                out_a.children = cleaned_kids
                return [out_a]
            return cleaned_kids

        kind, target_pid, frag = _resolve_href(href, page_rel, page_lookup)
        if kind == "ext":
            out_a = _Node("a", {
                "class": "ext-link",
                "href": frag,
                "target": "_blank",
                "rel": "noopener noreferrer",
            })
            out_a.children = cleaned_kids
            return [out_a]
        if kind == "anchor":
            out_a = _Node("a", {
                "class": "anc-link",
                "href": "#" + quote(frag, safe="-_."),
                "data-anc": frag,
            })
            out_a.children = cleaned_kids
            return [out_a]
        if kind == "internal" and target_pid is not None:
            href_hash = f"#p={target_pid}" + (f"&a={quote(frag, safe='')}" if frag else "")
            out_a = _Node("a", {
                "class": "int-link",
                "href": href_hash,
                "data-pid": str(target_pid),
                "data-anc": frag,
            })
            out_a.children = cleaned_kids
            return [out_a]
        span = _Node("span", {"class": "dead-link", "title": "未收录或缺失的内部链接"})
        span.children = cleaned_kids
        return [span]

    # Handle images
    if tag == "img":
        src = node.attrs.get("src", "")
        resolved = assets.register(src, page_rel) if assets else src
        if not resolved:
            alt = _clean_text(node.attrs.get("alt", ""))
            return [_Node(None, text=f"[{alt}]")] if alt else []
        attrs = {"src": resolved, "loading": "lazy"}
        if node.attrs.get("alt"):
            attrs["alt"] = node.attrs["alt"]
        return [_Node("img", attrs)]

    # Drop empty inline spans/formatting wrappers
    if tag in ("span", "b", "strong", "i", "em", "u", "s", "del", "small") and not cleaned_kids:
        if not node.attrs.get("id"):
            return []

    # Preserve minimal clean attributes
    attrs: dict[str, str] = {}
    if node.attrs.get("id"):
        attrs["id"] = node.attrs["id"]
    if tag == "h3" and node.attrs.get("class") == "pseudo-h":
        attrs["class"] = "pseudo-h"
    if tag in ("td", "th"):
        for k in ("colspan", "rowspan"):
            if k in node.attrs and node.attrs[k].isdigit():
                attrs[k] = node.attrs[k]

    # Unwrap plain redundant <span> with no id/class
    if tag == "span" and not attrs:
        return cleaned_kids

    out_node = _Node(tag, attrs)
    out_node.children = cleaned_kids

    if tag == "table":
        wrap = _Node("div", {"class": "table-wrap"})
        wrap.children = [out_node]
        return [wrap]
    return [out_node]


def _serialize(nodes: list[_Node]) -> str:
    parts: list[str] = []

    def emit(n: _Node):
        if n.is_text():
            parts.append(html.escape(n.text, quote=False))
            return
        attr_s = "".join(f' {k}="{html.escape(v, quote=True)}"' for k, v in n.attrs.items())
        if n.tag in VOID_TAGS:
            parts.append(f"<{n.tag}{attr_s}>")
            return
        parts.append(f"<{n.tag}{attr_s}>")
        for c in n.children:
            emit(c)
        parts.append(f"</{n.tag}>")

    for nd in nodes:
        emit(nd)
    out = "".join(parts)
    # Collapse excessive blank whitespace lines
    out = re.sub(r"[ \t\r\n]+", " ", out).strip()
    out = re.sub(r"(<br>\s*){3,}", "<br><br>", out)
    return out


def split_bilingual(title: str) -> tuple[str, str]:
    """Split bilingual rulebook title into (zh_part, en_part)."""
    t = _clean_text(title)
    if not t:
        return "", ""

    # 1) Explicit separator: ｜ | /
    for sep in ("｜", "|", "/"):
        if sep in t:
            left, right = t.split(sep, 1)
            left, right = left.strip(), right.strip()
            if left and right and re.search(r"[A-Za-z]", right) and re.search(r"[\u4e00-\u9fff]", left):
                return left, right

    # 2) Parenthetical English: 火球术（Fireball） or 火球术(Fireball)
    mp = re.match(r"^(.+?)\s*[（(]([A-Za-z0-9\s'\-,:/]+)[）)]\s*$", t)
    if mp and re.search(r"[\u4e00-\u9fff]", mp.group(1)) and re.search(r"[A-Za-z]{2,}", mp.group(2)):
        return mp.group(1).strip(), mp.group(2).strip()

    # 3) Space or direct concatenation: "D20检定 D20 Test", "目盲Blinded", "狒狒Baboon", "獾Badger"
    mc = re.match(r"^([\u4e00-\u9fffA-Za-z0-9·\-：:、（）()《》]*?[\u4e00-\u9fff）)])\s*([A-Za-z][A-Za-z0-9\s'\-,:/()]+)$", t)
    if mc:
        zh, en = mc.group(1).strip(), mc.group(2).strip()
        if len(en) >= 2:
            return zh, en

    # 4) Pure ASCII vs CJK
    if not re.search(r"[\u4e00-\u9fff]", t):
        return "", t
    return t, ""


def _assign_anchors_and_extract_sections(
    nodes: list[_Node], page_title: str
) -> list[dict]:
    """Walk cleaned top-level/nested headings, inject missing ids, and extract sections."""
    used_ids: set[str] = set()
    sec_counter = 0

    def next_id(seed: str) -> str:
        nonlocal sec_counter
        sec_counter += 1
        base = RE_SAFE_ID.sub("-", seed).strip("-")[:32] if seed else ""
        cand = base or f"s-{sec_counter}"
        if cand in used_ids:
            cand = f"s-{sec_counter}"
        used_ids.add(cand)
        return cand

    # Record existing non-heading ids first
    def collect_ids(n: _Node):
        if not n.is_text() and n.tag not in HEADING_TAGS and n.attrs.get("id"):
            used_ids.add(n.attrs["id"])
        for c in n.children:
            collect_ids(c)

    for nd in nodes:
        collect_ids(nd)

    sections: list[dict] = []
    cur_sec = {
        "anchor": "",
        "title": page_title,
        "level": 0,
        "parts": [],
    }

    def flush():
        txt = _clean_text(" ".join(cur_sec["parts"]))
        if txt or cur_sec["anchor"]:
            sections.append(
                {
                    "anchor": cur_sec["anchor"],
                    "title": cur_sec["title"],
                    "level": cur_sec["level"],
                    "text": txt,
                }
            )

    def walk_flow(n: _Node):
        nonlocal cur_sec
        if n.is_text():
            cur_sec["parts"].append(n.text)
            return
        if n.tag in HEADING_TAGS:
            htxt = _clean_text(_node_text(n))
            if htxt:
                flush()
                raw_aid = (n.attrs.get("id") or "").strip()
                if not raw_aid or raw_aid in used_ids:
                    aid = next_id(raw_aid)
                else:
                    aid = raw_aid
                    used_ids.add(aid)
                n.attrs["id"] = aid
                lvl = int(n.tag[1])
                cur_sec = {
                    "anchor": aid,
                    "title": htxt[:120],
                    "level": lvl,
                    "parts": [],
                }
                return
        if n.tag in BLOCK_TAGS or n.tag in ("tr", "br", "hr"):
            cur_sec["parts"].append(" ")
        for c in n.children:
            walk_flow(c)
        if n.tag in BLOCK_TAGS or n.tag in ("tr", "td", "th"):
            cur_sec["parts"].append(" ")

    for nd in nodes:
        walk_flow(nd)
    flush()

    if not sections:
        sections.append({"anchor": "", "title": page_title, "level": 0, "text": ""})
    return sections


def clean_page(
    raw_bytes: bytes,
    page_rel: str,
    fallback_title: str,
    page_lookup: dict[str, int],
    assets: AssetCollector | None = None,
) -> dict:
    """Clean one CHM HTML file into semantic HTML + extracted sections."""
    raw_str = decode_html_bytes(raw_bytes)
    tm = RE_TITLE.search(raw_str)
    doc_title = _clean_text(html.unescape(re.sub(r"<[^>]+>", "", tm.group(1)))) if tm else ""
    title = doc_title or fallback_title or os.path.splitext(os.path.basename(page_rel))[0]

    # Remove Word conditional comments & standard HTML comments
    cleaned_src = RE_COND_COMMENT.sub("", raw_str)
    cleaned_src = re.sub(r"(?s)<!--.*?-->", "", cleaned_src)

    tb = _TreeBuilder()
    tb.feed(cleaned_src)
    tb.close()

    # Focus on WinCHM content container if present
    content_root = _find_by_id(tb.root, "winchm_template_content") or tb.root

    _try_promote_pseudo_headings(content_root, inside_protected=False)
    clean_nodes = _sanitize_tree(content_root, page_rel, page_lookup, assets)
    sections = _assign_anchors_and_extract_sections(clean_nodes, title)
    html_out = _serialize(clean_nodes)

    for sec in sections:
        zh, en = split_bilingual(sec["title"])
        sec["zh"] = zh
        sec["en"] = en

    return {
        "title": title[:140],
        "html": html_out,
        "sections": sections,
        "chars": sum(len(s["text"]) for s in sections),
    }
