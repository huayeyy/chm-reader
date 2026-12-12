# -*- coding: utf-8 -*-
"""Build 64-shard inverted index with CJK overlapping bigrams and field masks."""
from __future__ import annotations

import re

CJK_RANGE = r"\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
RE_TOKEN = re.compile(r"([" + CJK_RANGE + r"]+)|([A-Za-z0-9_]+)")

MASK_BODY = 1
MASK_SEC_TITLE = 2
MASK_ALIAS = 4  # page title or HHK keyword

MAX_POSTINGS_PER_TOKEN = 12000


def tokenize(text: str) -> list[str]:
    """Tokenize text into CJK overlapping bigrams and lowercased ASCII words."""
    if not text:
        return []
    out: list[str] = []
    for m in RE_TOKEN.finditer(text):
        cjk, word = m.group(1), m.group(2)
        if cjk:
            if len(cjk) == 1:
                out.append(cjk)
            else:
                out.extend(cjk[i : i + 2] for i in range(len(cjk) - 1))
        else:
            out.append(word.lower())
    return out


def token_shard(tok: str, num_shards: int = 64) -> int:
    """Deterministic FNV-1a 32-bit hash over Unicode code points (must match JS)."""
    h = 2166136261
    for ch in tok:
        h ^= ord(ch)
        h = (h * 16777619) & 0xFFFFFFFF
    return h % num_shards


def build_shards(
    sections: list[dict],
    pages: list[dict],
    hhk_entries: list[dict],
    sources: list[dict],
    num_shards: int = 64,
) -> tuple[list[dict[str, list[int]]], dict]:
    """Build sharded inverted index.

    Returns (shards[0..num_shards-1], stats).
    Each shard maps token -> flat array [sid0, packed0, sid1, packed1, ...],
    where packed = (min(tf, 255) << 3) | fieldMask.
    """
    source_weight = {s["id"]: float(s.get("weight", 1.0)) for s in sources}

    # Map (pid, anchor) and pid -> list of HHK keywords for alias indexing
    hhk_by_page_anc: dict[tuple[int, str], list[str]] = {}
    hhk_by_page: dict[int, list[str]] = {}
    for h in hhk_entries:
        pid = h["pid"]
        anc = h.get("anchor", "")
        if anc:
            hhk_by_page_anc.setdefault((pid, anc), []).append(h["kw"])
        else:
            hhk_by_page.setdefault(pid, []).append(h["kw"])

    # tok -> list of (sid, mask, tf, sw)
    postings: dict[str, list[tuple[int, int, int, float]]] = {}

    for sid, sec in enumerate(sections):
        pid = sec["pid"]
        page = pages[pid]
        sw = source_weight.get(page["sourceId"], 1.0)

        sec_local: dict[str, list[int]] = {}  # tok -> [mask, tf]

        def add_tokens(toks: list[str], mask: int):
            for t in toks:
                rec = sec_local.get(t)
                if rec is None:
                    sec_local[t] = [mask, 1]
                else:
                    rec[0] |= mask
                    if rec[1] < 255:
                        rec[1] += 1

        add_tokens(tokenize(sec["title"]), MASK_SEC_TITLE)
        if sec.get("en"):
            add_tokens(tokenize(sec["en"]), MASK_SEC_TITLE)
        if sec.get("zh") and sec["zh"] != sec["title"]:
            add_tokens(tokenize(sec["zh"]), MASK_SEC_TITLE)

        # Alias tokens: page title on intro/first section, plus matching HHK keywords
        if not sec["anchor"]:
            add_tokens(tokenize(page["title"]), MASK_ALIAS)
            for kw in hhk_by_page.get(pid, ()):
                add_tokens(tokenize(kw), MASK_ALIAS)
        for kw in hhk_by_page_anc.get((pid, sec["anchor"]), ()):
            add_tokens(tokenize(kw), MASK_ALIAS)

        add_tokens(tokenize(sec["text"]), MASK_BODY)

        for tok, (mask, tf) in sec_local.items():
            postings.setdefault(tok, []).append((sid, mask, tf, sw))

    shards: list[dict[str, list[int]]] = [{} for _ in range(num_shards)]
    truncated_tokens = 0
    total_postings = 0

    for tok, plist in postings.items():
        if len(plist) > MAX_POSTINGS_PER_TOKEN:
            truncated_tokens += 1
            plist.sort(key=lambda r: (r[1], r[3], r[2]), reverse=True)
            plist = plist[:MAX_POSTINGS_PER_TOKEN]
            plist.sort(key=lambda r: r[0])

        flat: list[int] = []
        for sid, mask, tf, _sw in plist:
            flat.append(sid)
            flat.append((tf << 3) | mask)
        total_postings += len(plist)
        shards[token_shard(tok, num_shards)][tok] = flat

    stats = {
        "uniqueTokens": len(postings),
        "totalPostings": total_postings,
        "truncatedTokens": truncated_tokens,
    }
    return shards, stats
