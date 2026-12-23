# -*- coding: utf-8 -*-
"""Extract structured Pathfinder entries (spells, magic/mundane items, feats, pages) from cleaned HTML."""
from __future__ import annotations

from dataclasses import dataclass, field
from html.parser import HTMLParser
import re
from typing import Iterable

RE_WS = re.compile(r"[ \t\r\n\u00a0\u3000]+")
RE_CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
RE_ASCII_WORD = re.compile(r"[A-Za-z]")

# Leading tags like 【PFS】, [PFS], * etc., and trailing category/source tags like 〔战斗〕, 出自...
RE_TAG_PREFIX = re.compile(r"^(?:【[^】]{1,16}】|\[[^\]]{1,16}\]|\*+)\s*")
RE_TAG_SUFFIX = re.compile(
    r"(?:\s*(?:〔[^〕]{1,20}〕|［[^］]{1,20}］|\[[^\]]{1,20}\]|出自\s*.+|来源\s*[：:].+))+$"
)
RE_PAREN_EN = re.compile(r"^(.*?)\s*[（(]\s*([A-Za-z][A-Za-z0-9'\-’,\s:/&.+]+?)\s*[）)]\s*(?:[（(][^）)]{1,24}[）)])?$")
RE_CONCAT_EN = re.compile(
    r"^([\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff][^A-Za-z]*?)\s*([A-Za-z][A-Za-z0-9'\-’,\s:/&.+]{2,})(?:\s*[（(][^）)]{1,24}[）)])?$"
)

# Lines that are clearly stat fields / metadata / banners, NOT entry titles
RE_STAT_LABEL_START = re.compile(
    r"^(?:"
    r"灵[氲光气晕]|灵气|施法者等级|CL\b|cl\b|价格|市场价|市价|价值|费用|加值|重量|"
    r"装备位置|栏位|位置|槽位|制造条件|制造需求|制造要求|制造成本|制造花费|花费|需求|成本|造价|"
    r"学派|派系|环位|等级|领域|施法时间|成分|距离|范围|目标|效果|区域|持续时间|豁免|法术抗力|"
    r"先决条件|前提条件|专长效果|通常|普通|特殊|备注|说明|描述|简介|背景|破坏|毁灭|摧毁|"
    r"出自|来源|出处|译者|参考|表\s*[：:]|表格\s*[：:]|—{2,}|-{3,}"
    r")",
    re.I,
)

RE_SOURCE_NOTE = re.compile(r"^(?:出自|来源|出处|译者|参考|https?://|※|注[：:])", re.I)

# Spell stat signatures
RE_SPELL_SCHOOL = re.compile(r"^(?:学派|派系)\s*(?:[：:]|\s+\S)")
RE_SPELL_FIELD = re.compile(
    r"^(?:学派|派系|环位|等级|施法时间|成分|距离|范围|目标|效果|区域|持续时间|豁免|法术抗力)\s*(?:[：:]|\s+\S)"
)

# Item stat signatures (can appear at start of line or multiple on one line separated by spaces / ； / ，)
RE_ITEM_LINE_START = re.compile(
    r"^(?:灵[氲光气晕]|灵气|施法者等级|CL|cl|装备位置|栏位|位置|槽位|价格|市场价|市价|价值|费用|加值|重量|造价|制造DC|炼金DC)\s*(?:[：:]|\s+\S|\d|\+|-|—|–)"
)
RE_ITEM_AURA = re.compile(r"(?:^|[\s；;，,])(?:灵[氲光气晕]|灵气)\s*(?:[：:]|\s+(?:微弱|昏暗|中等|强烈|压倒性|无|不定|变化|塑能|咒法|防护|幻术|死灵|附魔|预言|通用))")
RE_ITEM_CL = re.compile(r"(?:^|[\s；;，,])(?:施法者等级|CL|cl)\s*(?:[：:]\s*\S|\s*\d)")
RE_ITEM_SLOT = re.compile(r"(?:^|[\s；;，,])(?:装备位置|栏位|位置|槽位)\s*(?:[：:]|\s+\S)")
RE_ITEM_PRICE = re.compile(r"(?:^|[\s；;，,])(?:价格|市场价|市价|价值|费用|加值)\s*(?:[：:]\s*\S|\s*(?:[\d+—\-–]|无|特殊))")
RE_ITEM_WEIGHT = re.compile(r"(?:^|[\s；;，,])重量\s*(?:[：:]|\s*(?:[\d—\-–]|无|极轻|可忽略))")
RE_ITEM_CRAFT_REQ = re.compile(r"^(?:制造条件|制造需求|制造要求|需求)\s*[：:\s]")
RE_ITEM_CRAFT_COST = re.compile(r"^(?:制造成本|制造花费|花费|成本|正常物品)\s*[：:\s]")
RE_ITEM_CRAFT_ANY = re.compile(r"^(?:制造条件|制造需求|制造要求|制造成本|制造花费|花费|需求|成本|正常物品|破坏|摧毁|毁灭)\s*[：:\s]")
RE_TRAILING_META_BREAK = re.compile(r"^(?:https?://|译注|边栏|引用|表\s*[：:]|表格\s*[：:]|—{3,}|-{3,})", re.I)

# Drug / Poison item stat signatures (e.g. "类型：摄入或吸入毒品", "成瘾性：...", "价格：...", "效果：...")
RE_DRUG_TYPE_LINE = re.compile(r"^类型\s*[：:]\s*\S")
RE_DRUG_FIELD = re.compile(
    r"^(?:类型|成瘾性|价格|豁免|起效|发作|频率|效果|主要效果|次要效果|伤害|治愈|解毒|制造DC|制作DC)\s*[：:]"
)
# Mythic spell signature ("来源：超越之障（UC）")
RE_MYTHIC_SPELL_SRC = re.compile(r"^来源\s*[：:]\s*\S+.*[（(][A-Za-z0-9\s]{2,10}[）)]")

# Generic section banner titles that should not themselves be treated as an item
GENERIC_BANNERS = frozenset({
    "奇物", "魔法物品", "戒指", "权杖", "法杖", "魔杖", "药水", "卷轴", "神器",
    "武器", "防具", "护甲", "盾牌", "特殊材料", "炼金物品", "冒险装备",
    "法术", "专长", "附魔", "武器附魔", "防具附魔", "诅咒物品", "智能物品",
})

# Noise HHK keywords (page names, book abbreviations, filenames)
RE_NOISE_ALIAS = re.compile(
    r"(?:\.html?$|^page_\d+$|^[A-Z]{2,5}(?:[-_].+)?$|^PZO\d+)",
    re.I,
)

BLOCK_TAGS = frozenset({
    "p", "div", "li", "blockquote", "pre", "dt", "dd",
    "h1", "h2", "h3", "h4", "h5", "h6", "section", "article",
})
HEADING_LEVELS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}


def _norm_ws(s: str) -> str:
    return RE_WS.sub(" ", s.replace("\u200b", "")).strip()


@dataclass
class Line:
    text: str
    all_bold: bool = False
    starts_bold: bool = False
    heading_level: int = 0
    anchors: list[str] = field(default_factory=list)
    in_table: bool = False
    table_cols: int = 0
    is_hr: bool = False
    is_blank: bool = False


class _LineExtractor(HTMLParser):
    """Convert cleaned HTML into a clean stream of logical Lines with bold/anchor/table metadata."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines: list[Line] = []
        self._buf: list[tuple[str, bool]] = []  # (text, is_bold)
        self._anchors: list[str] = []
        self._bold_depth = 0
        self._heading_level = 0
        self._table_depth = 0
        # Table buffering so we know exact column count before emitting rows
        self._table_rows: list[list[tuple[list[tuple[str, bool]], list[str]]]] = []
        self._cur_row: list[tuple[list[tuple[str, bool]], list[str]]] | None = None
        self._cur_cell_buf: list[tuple[str, bool]] | None = None
        self._cur_cell_anc: list[str] | None = None
        self._in_cell = False

    def _flush_buf(self):
        if not self._buf and not self._anchors:
            return
        raw_parts = []
        non_ws_total = 0
        non_ws_bold = 0
        first_non_ws_bold = False
        seen_non_ws = False
        for txt, is_b in self._buf:
            raw_parts.append(txt)
            stripped = RE_WS.sub("", txt.replace("\u200b", ""))
            if stripped:
                if not seen_non_ws:
                    seen_non_ws = True
                    first_non_ws_bold = is_b
                non_ws_total += len(stripped)
                if is_b:
                    non_ws_bold += len(stripped)
        text = _norm_ws("".join(raw_parts))
        ancs = self._anchors[:]
        self._buf.clear()
        self._anchors.clear()
        if not text:
            if ancs:
                # Attach dangling anchor to next line
                self._anchors.extend(ancs)
            return
        all_bold = bool(self._heading_level) or (non_ws_total > 0 and non_ws_bold == non_ws_total)
        starts_bold = all_bold or (first_non_ws_bold and non_ws_bold >= 2)
        self.lines.append(
            Line(
                text=text,
                all_bold=all_bold,
                starts_bold=starts_bold,
                heading_level=self._heading_level,
                anchors=ancs,
                in_table=False,
                table_cols=0,
            )
        )

    def _flush_table(self):
        if not self._table_rows:
            return
        max_cols = max((len(r) for r in self._table_rows), default=0)
        if max_cols <= 1:
            # 1-column box (e.g. CRB spell stat block): emit each internal line cleanly
            for row in self._table_rows:
                for cell_buf, cell_anc in row:
                    # Split cell_buf on explicit "\n" breaks inserted for <p>/<br>
                    sub_buf: list[tuple[str, bool]] = []
                    cur_anc = cell_anc[:]
                    for txt, is_b in cell_buf:
                        if txt == "\n":
                            self._emit_table_line(sub_buf, cur_anc, max_cols)
                            sub_buf = []
                            cur_anc = []
                        else:
                            sub_buf.append((txt, is_b))
                    self._emit_table_line(sub_buf, cur_anc, max_cols)
        else:
            # Multi-column table: one line per row joined by " | "
            for row in self._table_rows:
                cells_txt = []
                row_ancs: list[str] = []
                for cell_buf, cell_anc in row:
                    row_ancs.extend(cell_anc)
                    t = _norm_ws("".join(" " if x == "\n" else x for x, _ in cell_buf))
                    cells_txt.append(t)
                # Drop completely empty rows
                if any(cells_txt):
                    row_text = " | ".join(cells_txt).strip(" |")
                    self.lines.append(
                        Line(
                            text=row_text,
                            all_bold=False,
                            starts_bold=False,
                            heading_level=0,
                            anchors=row_ancs,
                            in_table=True,
                            table_cols=max_cols,
                        )
                    )
        self._table_rows.clear()

    def _emit_table_line(self, buf: list[tuple[str, bool]], ancs: list[str], max_cols: int):
        if not buf and not ancs:
            return
        text = _norm_ws("".join(t for t, _ in buf))
        if not text:
            return
        non_ws_total = sum(len(RE_WS.sub("", t)) for t, _ in buf)
        non_ws_bold = sum(len(RE_WS.sub("", t)) for t, b in buf if b)
        all_bold = non_ws_total > 0 and non_ws_bold == non_ws_total
        self.lines.append(
            Line(
                text=text,
                all_bold=all_bold,
                starts_bold=all_bold,
                heading_level=0,
                anchors=ancs,
                in_table=True,
                table_cols=max_cols,
            )
        )

    def handle_starttag(self, tag: str, attrs):
        tag = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs if k}
        aid = attr_map.get("id", "").strip()

        if tag == "table":
            if self._table_depth == 0:
                self._flush_buf()
                self._table_rows = []
            self._table_depth += 1
            return

        if self._table_depth > 0:
            if aid and self._cur_cell_anc is not None:
                self._cur_cell_anc.append(aid)
            if tag == "tr":
                self._cur_row = []
                self._table_rows.append(self._cur_row)
            elif tag in ("td", "th"):
                self._cur_cell_buf = []
                self._cur_cell_anc = []
                if aid:
                    self._cur_cell_anc.append(aid)
                self._in_cell = True
                if self._cur_row is None:
                    self._cur_row = []
                    self._table_rows.append(self._cur_row)
                self._cur_row.append((self._cur_cell_buf, self._cur_cell_anc))
            elif tag in ("b", "strong"):
                self._bold_depth += 1
            elif tag in ("br", "p", "div", "li") and self._in_cell and self._cur_cell_buf is not None:
                if self._cur_cell_buf and self._cur_cell_buf[-1][0] != "\n":
                    self._cur_cell_buf.append(("\n", False))
            return

        if tag in BLOCK_TAGS:
            self._flush_buf()
            if tag in HEADING_LEVELS:
                self._heading_level = HEADING_LEVELS[tag]
            if aid:
                self._anchors.append(aid)
            return

        if aid:
            self._anchors.append(aid)

        if tag in ("b", "strong"):
            self._bold_depth += 1
        elif tag == "br":
            self._flush_buf()
        elif tag == "hr":
            self._flush_buf()
            self.lines.append(Line(text="", is_hr=True))

    def handle_startendtag(self, tag: str, attrs):
        tag = tag.lower()
        if self._table_depth > 0:
            if tag == "br" and self._in_cell and self._cur_cell_buf is not None:
                self._cur_cell_buf.append(("\n", False))
            return
        if tag == "br":
            self._flush_buf()
        elif tag == "hr":
            self._flush_buf()
            self.lines.append(Line(text="", is_hr=True))

    def handle_endtag(self, tag: str):
        tag = tag.lower()
        if tag == "table":
            if self._table_depth > 0:
                self._table_depth -= 1
                if self._table_depth == 0:
                    self._in_cell = False
                    self._cur_cell_buf = None
                    self._cur_cell_anc = None
                    self._cur_row = None
                    self._flush_table()
            return

        if self._table_depth > 0:
            if tag in ("b", "strong") and self._bold_depth > 0:
                self._bold_depth -= 1
            elif tag in ("td", "th"):
                self._in_cell = False
                self._cur_cell_buf = None
                self._cur_cell_anc = None
            elif tag in ("p", "div", "li") and self._in_cell and self._cur_cell_buf is not None:
                if self._cur_cell_buf and self._cur_cell_buf[-1][0] != "\n":
                    self._cur_cell_buf.append(("\n", False))
            return

        if tag in ("b", "strong") and self._bold_depth > 0:
            self._bold_depth -= 1
        elif tag in BLOCK_TAGS:
            self._flush_buf()
            if tag in HEADING_LEVELS:
                self._heading_level = 0

    def handle_data(self, data: str):
        if not data:
            return
        if self._table_depth > 0:
            if self._in_cell and self._cur_cell_buf is not None:
                self._cur_cell_buf.append((data, self._bold_depth > 0))
            return
        self._buf.append((data, self._bold_depth > 0))

    def finalize(self) -> list[Line]:
        if self._table_depth > 0:
            self._flush_table()
        self._flush_buf()
        return self.lines


def html_to_lines(html_str: str) -> list[Line]:
    p = _LineExtractor()
    p.feed(html_str)
    p.close()
    return p.finalize()


def split_pf_title(raw_title: str) -> tuple[str, str]:
    """Split a PF entry title into (name_zh, name_en), preserving clean display title separately."""
    t = _norm_ws(raw_title)
    if not t:
        return "", ""
    t_clean = RE_TAG_PREFIX.sub("", t).strip()
    t_clean = RE_TAG_SUFFIX.sub("", t_clean).strip()
    if not t_clean:
        t_clean = t

    # Format 1: 中文名 (English Name) or 中文名（English Name）
    m = RE_PAREN_EN.match(t_clean)
    if m and RE_CJK.search(m.group(1)):
        zh = m.group(1).strip(" ：:-—–/｜|")
        en = m.group(2).strip(" ：:-—–/｜|")
        return zh, en

    # Format 2: explicit separator ｜ | /
    for sep in ("｜", "|", "/"):
        if sep in t_clean:
            parts = [p.strip() for p in t_clean.split(sep, 1)]
            if len(parts) == 2 and parts[0] and parts[1]:
                if RE_CJK.search(parts[0]) and RE_ASCII_WORD.search(parts[1]) and not RE_CJK.search(parts[1]):
                    return parts[0], parts[1]

    # Format 3: 挥发蒸馏丸VOLATILE VAPORIZER or 空中飞人之杖Aerialist's Rod or 阿斯莫迪斯五芒章 Barbed Pentacle of Asmodeus（阿斯莫迪斯）
    m2 = RE_CONCAT_EN.match(t_clean)
    if m2:
        zh = m2.group(1).strip(" ：:-—–")
        en = m2.group(2).strip(" ：:-—–")
        if zh and en:
            return zh, en

    # Pure Chinese or pure English
    if RE_CJK.search(t_clean):
        return t_clean, ""
    return "", t_clean


def _is_candidate_title(line: Line, allow_plain: bool = False) -> bool:
    if line.is_hr or not line.text:
        return False
    if line.in_table and line.table_cols >= 2:
        return False
    t = line.text
    if len(t) < 2 or len(t) > (85 if allow_plain else 100):
        return False
    if t[-1] in "。！？；;":
        return False
    if allow_plain and t[-1] in ".,，":
        return False
    if t.startswith(("http://", "https://", "www.")):
        return False
    if RE_STAT_LABEL_START.match(t):
        return False
    if line.heading_level > 0 or line.all_bold or line.starts_bold:
        return True
    if any(a.startswith(("spell-", "feat-")) for a in line.anchors):
        return True
    return allow_plain


def _next_content_lines(lines: list[Line], start: int, count: int = 8) -> list[tuple[int, Line]]:
    out: list[tuple[int, Line]] = []
    i = start
    while i < len(lines) and len(out) < count:
        ln = lines[i]
        if not ln.is_hr and ln.text:
            out.append((i, ln))
        i += 1
    return out


def _detect_spell_start(lines: list[Line], idx: int, is_spell_page: bool) -> str | None:
    """Return anchor (possibly '') if lines[idx] starts a spell entry, else None."""
    ln = lines[idx]
    spell_anc = next((a for a in ln.anchors if a.startswith("spell-")), None)
    if not _is_candidate_title(ln) and not spell_anc:
        return None
    if ln.in_table and ln.table_cols >= 2:
        return None

    look = _next_content_lines(lines, idx + 1, 8)
    if not look:
        return None

    # Allow 1 optional source/note line before stat lines
    check = look
    if check and RE_SOURCE_NOTE.match(check[0][1].text):
        check = check[1:]
    if not check:
        return None

    first_txt = check[0][1].text
    spell_field_hits = sum(1 for _, l in check[:7] if RE_SPELL_FIELD.match(l.text))

    if spell_anc:
        if spell_field_hits >= 2 or (is_spell_page and spell_field_hits >= 1):
            return spell_anc
        # Some pages use spell-* anchor on a spell with slightly different stat line
        if is_spell_page and len(ln.text) <= 80 and not RE_STAT_LABEL_START.match(ln.text):
            return spell_anc
        return None

    # Without spell-* anchor: require strict 学派 line + at least 2 spell stat fields
    if RE_SPELL_SCHOOL.match(first_txt) and spell_field_hits >= 2:
        return ""
    # Mythic spell variant on spell pages: Title followed directly by "来源：原法术名（CRB/UC/...）"
    if is_spell_page and RE_MYTHIC_SPELL_SRC.match(look[0][1].text):
        return ""
    return None


def _detect_item_start(lines: list[Line], idx: int) -> bool:
    ln = lines[idx]
    is_styled_title = _is_candidate_title(ln, allow_plain=False)
    if not is_styled_title and not _is_candidate_title(ln, allow_plain=True):
        return False
    # Reject generic section headers
    zh, _en = split_pf_title(ln.text)
    if zh in GENERIC_BANNERS or ln.text in GENERIC_BANNERS:
        return False

    look = _next_content_lines(lines, idx + 1, 6)
    if not look:
        return False

    # Allow at most 1 optional source/note line (e.g., "出自《恶棍志》pg.32")
    check = look
    if check and RE_SOURCE_NOTE.match(check[0][1].text):
        check = check[1:]
    if not check:
        return False

    # The very first stat line MUST start with an item stat field
    first_ln = check[0][1]
    if first_ln.in_table and first_ln.table_cols >= 2:
        return False
    if not RE_ITEM_LINE_START.match(first_ln.text):
        return False

    # Scan up to 4 contiguous non-table stat lines
    fields: set[str] = set()
    for _, cln in check[:4]:
        if cln.in_table and cln.table_cols >= 2:
            break
        txt = cln.text
        if RE_ITEM_AURA.search(txt):
            fields.add("aura")
        if RE_ITEM_CL.search(txt):
            fields.add("cl")
        if RE_ITEM_SLOT.search(txt):
            fields.add("slot")
        if RE_ITEM_PRICE.search(txt):
            fields.add("price")
        if RE_ITEM_WEIGHT.search(txt):
            fields.add("weight")

    if "aura" in fields and (fields & {"cl", "price", "slot", "weight"}):
        return True
    if "cl" in fields and (fields & {"price", "slot", "weight"}):
        return True
    if is_styled_title and "price" in fields and ("weight" in fields or "slot" in fields):
        return True
    return False


def _detect_drug_or_poison_start(lines: list[Line], idx: int) -> bool:
    """Detect PF drugs and poisons (类型 + 成瘾性/豁免/起效/频率/效果/伤害/治愈/价格)."""
    ln = lines[idx]
    is_styled = _is_candidate_title(ln, allow_plain=False)
    if not is_styled and not _is_candidate_title(ln, allow_plain=True):
        return False
    zh, _en = split_pf_title(ln.text)
    if zh in GENERIC_BANNERS or ln.text in GENERIC_BANNERS:
        return False

    look = _next_content_lines(lines, idx + 1, 7)
    if not look:
        return False
    if look[0][1].in_table and look[0][1].table_cols >= 2:
        return False
    if not RE_DRUG_TYPE_LINE.match(look[0][1].text):
        return False

    field_names: set[str] = set()
    for _, cln in look[1:7]:
        if cln.in_table and cln.table_cols >= 2:
            break
        m = RE_DRUG_FIELD.match(cln.text)
        if m:
            field_names.add(m.group(0).rstrip("：:"))
    # Require at least 2 drug/poison stat lines in addition to 类型
    return len(field_names) >= 2


def _detect_feat_start(lines: list[Line], idx: int) -> str | None:
    ln = lines[idx]
    if ln.in_table and ln.table_cols >= 2:
        return None
    feat_anc = next((a for a in ln.anchors if a.startswith("feat-")), None)
    if not feat_anc:
        return None
    if not ln.text or len(ln.text) > 100:
        return None
    return feat_anc


def _looks_like_new_section_heading(ln: Line) -> bool:
    t = ln.text
    if not t:
        return False
    if RE_TRAILING_META_BREAK.match(t):
        return True
    if ln.heading_level > 0:
        return True
    if ln.all_bold and len(t) <= 60 and not RE_ITEM_CRAFT_ANY.match(t) and t[-1] not in "。！？.":
        return True
    # Plain-text bilingual title like "邪魔之种 (Deamon Seed)" or "狂舞 [战斗专长] Dervish Dance"
    if len(t) <= 75 and not RE_STAT_LABEL_START.match(t) and t[-1] not in "。！？；;.":
        zh, en = split_pf_title(t)
        if zh and en and len(zh) <= 24:
            return True
    return False


def _trim_entry_lines(seg: list[Line], entry_type: str) -> list[Line]:
    """Trim trailing headers, dividers, or post-entry sections/tables from an entry slice."""
    end = len(seg)
    seen_body = False
    seen_craft_req = False
    seen_craft_cost = False
    for i in range(1, len(seg)):
        ln = seg[i]
        if i >= 2 and ln.heading_level in (1, 2):
            end = i
            break
        if entry_type == "item":
            txt = ln.text
            is_craft_cost = bool(RE_ITEM_CRAFT_COST.match(txt))
            is_craft_req = bool(RE_ITEM_CRAFT_REQ.match(txt))
            is_craft_any = bool(RE_ITEM_CRAFT_ANY.match(txt))

            if seen_body and seen_craft_cost:
                # After body + 制造成本/花费, only keep immediately adjacent craft lines (e.g. 制造条件)
                if not is_craft_any:
                    end = i
                    break
            elif seen_body and seen_craft_req and not is_craft_any:
                # After body + 制造条件 without 制造成本, break on table/URL/new heading/bilingual title
                if (ln.in_table and ln.table_cols >= 2) or _looks_like_new_section_heading(ln):
                    end = i
                    break

            if is_craft_cost:
                seen_craft_cost = True
            elif is_craft_req:
                seen_craft_req = True
            elif (
                not ln.is_hr
                and txt
                and not RE_ITEM_LINE_START.match(txt)
                and not RE_SOURCE_NOTE.match(txt)
                and not re.match(r"^(?:描述|说明|简介|—+描述—+)\s*[：:]?$", txt)
            ):
                seen_body = True
        elif entry_type == "spell":
            # Stop spell if a standalone multi-column summary table starts with "表：..." after body
            if i >= 5 and RE_TRAILING_META_BREAK.match(ln.text) and ln.text.startswith(("http://", "https://")):
                end = i
                break

    trimmed = seg[:end]
    # Trim trailing blank / hr lines and standalone bold banner lines right before next entry
    while trimmed and (trimmed[-1].is_hr or not trimmed[-1].text):
        trimmed.pop()
    while (
        len(trimmed) >= 3
        and (trimmed[-1].all_bold or trimmed[-1].heading_level > 0)
        and not RE_STAT_LABEL_START.match(trimmed[-1].text)
        and len(trimmed[-1].text) <= 45
        and trimmed[-1].text[-1] not in "。！？."
    ):
        # Likely a category banner for the *next* entry (e.g. "法杖 (Staves)")
        trimmed.pop()
        while trimmed and (trimmed[-1].is_hr or not trimmed[-1].text):
            trimmed.pop()
    return trimmed


def _format_entry_text(seg: list[Line]) -> str:
    """Format an entry's lines into clean readable plain text."""
    out: list[str] = []
    for ln in seg:
        if ln.is_hr:
            continue
        if ln.text:
            out.append(ln.text)
    return "\n".join(out)


def _format_page_text(lines: list[Line], max_chars: int = 8000) -> str:
    out: list[str] = []
    total = 0
    for ln in lines:
        if ln.is_hr or not ln.text:
            continue
        if total + len(ln.text) > max_chars:
            out.append("…（页面较长，完整内容请查看阅读器）")
            break
        out.append(ln.text)
        total += len(ln.text) + 1
    return "\n".join(out)


def filter_hhk_aliases(
    raw_aliases: Iterable[str],
    page_title: str,
    title: str,
    name_zh: str,
    name_en: str,
) -> list[str]:
    """Keep genuine alternate names from HHK while stripping book/page noise."""
    seen = {
        x.lower()
        for x in (title, name_zh, name_en, page_title)
        if x
    }
    out: list[str] = []
    for kw in raw_aliases:
        k = _norm_ws(kw)
        if not k or len(k) < 2:
            continue
        low = k.lower()
        if low in seen:
            continue
        if RE_NOISE_ALIAS.match(k):
            continue
        # Skip book/source labels like "APG-进阶玩家手册"
        if re.match(r"^[A-Z]{2,5}[-—]", k):
            continue
        seen.add(low)
        out.append(k)
    return out


def extract_pf_entries(
    pid: int,
    html_str: str,
    page_title: str,
    page_group: str,
    source_name: str,
    hhk_by_anchor: dict[str, list[str]] | None = None,
) -> list[dict]:
    """Extract all structured entries (spell, item, feat) plus page fallback from one PF page."""
    lines = html_to_lines(html_str)
    hhk_by_anchor = hhk_by_anchor or {}
    is_spell_page = ("法术" in page_group) or ("法术" in page_title) or ("神话冒险" in page_title)

    # Pass 1: find all structured entry start positions
    starts: list[tuple[int, str, str]] = []  # (line_idx, entry_type, anchor)
    i = 0
    while i < len(lines):
        sp_anc = _detect_spell_start(lines, i, is_spell_page)
        if sp_anc is not None:
            starts.append((i, "spell", sp_anc))
            i += 1
            continue
        if _detect_item_start(lines, i) or _detect_drug_or_poison_start(lines, i):
            anc = lines[i].anchors[0] if lines[i].anchors else ""
            starts.append((i, "item", anc))
            i += 1
            continue
        ft_anc = _detect_feat_start(lines, i)
        if ft_anc is not None:
            starts.append((i, "feat", ft_anc))
            i += 1
            continue
        i += 1

    entries: list[dict] = []
    for k, (st_idx, etype, anc) in enumerate(starts):
        next_idx = starts[k + 1][0] if k + 1 < len(starts) else len(lines)
        seg = _trim_entry_lines(lines[st_idx:next_idx], etype)
        if not seg:
            continue
        raw_title = seg[0].text
        name_zh, name_en = split_pf_title(raw_title)
        body_text = _format_entry_text(seg)
        # Require at least title + some detail
        if len(body_text) < len(raw_title) + 6:
            continue
        raw_aliases = hhk_by_anchor.get(anc, []) if anc else []
        aliases = filter_hhk_aliases(raw_aliases, page_title, raw_title, name_zh, name_en)
        entries.append(
            {
                "type": etype,
                "title": raw_title,
                "name_zh": name_zh,
                "name_en": name_en,
                "aliases": aliases,
                "body": body_text,
                "pid": pid,
                "anchor": anc,
                "page_title": page_title,
                "page_group": page_group,
                "source": source_name,
            }
        )

    # Always add a page-level fallback entry (so non-spell/item rules are still searchable)
    page_body = _format_page_text(lines)
    if page_body:
        p_zh, p_en = split_pf_title(page_title)
        entries.append(
            {
                "type": "page",
                "title": page_title,
                "name_zh": p_zh,
                "name_en": p_en,
                "aliases": [],
                "body": page_body,
                "pid": pid,
                "anchor": "",
                "page_title": page_title,
                "page_group": page_group,
                "source": source_name,
            }
        )

    return entries
