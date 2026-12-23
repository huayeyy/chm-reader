# -*- coding: utf-8 -*-
"""SQLite + FTS5 (CJK bigram) index builder and priority-ranked search engine for PF rulebook."""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import sqlite3
import tempfile
import time
from typing import Any

from searcher.pf_extractor import extract_pf_entries

CJK_RANGE = r"\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
RE_TOKEN = re.compile(r"([" + CJK_RANGE + r"]+)|([A-Za-z0-9_]+)")
RE_NORM_STRIP = re.compile(r"[\s\-_—–·•.,:;!?()（）\[\]【】'\"’“”/\\|｜]+")
RE_INDEX_PAGE = re.compile(r"(?:列表|速查|总表|出处|索引|目录|合集|一览|对照)")

TYPE_LABELS = {
    "spell": "法术",
    "item": "物品",
    "feat": "专长",
    "page": "规则",
}

TYPE_WEIGHTS_AUTO = {
    "spell": 2.25,
    "item": 2.25,
    "feat": 1.25,
    "page": 0.65,
}

TYPE_WEIGHTS_ALL = {
    "spell": 1.1,
    "item": 1.1,
    "feat": 1.05,
    "page": 1.0,
}

HTML_EXT = (".htm", ".html", ".xhtml")


def normalize_key(text: str) -> str:
    """Normalize Chinese/English names for exact/prefix/substring matching."""
    if not text:
        return ""
    return RE_NORM_STRIP.sub("", text.lower())


def tokenize_fts(text: str) -> str:
    """Convert text to space-separated CJK overlapping bigrams + lowercased ASCII tokens for FTS5."""
    if not text:
        return ""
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
    return " ".join(out)


def _init_schema(con: sqlite3.Connection):
    con.executescript(
        """
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=NORMAL;

        CREATE TABLE meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            type TEXT NOT NULL,
            title TEXT NOT NULL,
            name_zh TEXT NOT NULL,
            name_en TEXT NOT NULL,
            aliases TEXT NOT NULL,
            title_norm TEXT NOT NULL,
            zh_norm TEXT NOT NULL,
            en_norm TEXT NOT NULL,
            aliases_norm TEXT NOT NULL,
            body TEXT NOT NULL,
            pid INTEGER NOT NULL,
            anchor TEXT NOT NULL,
            page_title TEXT NOT NULL,
            page_group TEXT NOT NULL,
            source TEXT NOT NULL,
            is_index_page INTEGER NOT NULL DEFAULT 0
        );

        CREATE INDEX idx_entries_type ON entries(type);
        CREATE INDEX idx_entries_zh ON entries(zh_norm);
        CREATE INDEX idx_entries_en ON entries(en_norm);
        CREATE INDEX idx_entries_title ON entries(title_norm);

        CREATE VIRTUAL TABLE fts_entries USING fts5(
            title_tok,
            body_tok,
            content='',
            tokenize='unicode61'
        );
        """
    )


def _iter_pages_from_reader_dir(reader_dir: str):
    """Yield (book_title, page_dict, hhk_by_anchor) from an already built chm-reader output folder."""
    meta_path = os.path.join(reader_dir, "data", "meta.js")
    if not os.path.isfile(meta_path):
        raise FileNotFoundError(f"meta.js not found under reader dir: {reader_dir}")
    with open(meta_path, "r", encoding="utf-8") as f:
        raw = f.read()
    meta = json.loads(raw[raw.index("(") + 1 : raw.rindex(")")])

    book_title = meta.get("book", os.path.basename(reader_dir))
    sources_map = {s["id"]: s.get("name", "") for s in meta.get("sources", [])}

    hhk_by_pid_anc: dict[int, dict[str, list[str]]] = {}
    for kw, pid, anc in meta.get("hhk", []):
        if anc:
            hhk_by_pid_anc.setdefault(pid, {}).setdefault(anc, []).append(kw)

    chunk_cache: dict[int, dict[str, str]] = {}

    def load_chunk(cid: int) -> dict[str, str]:
        if cid not in chunk_cache:
            # Keep memory small
            if len(chunk_cache) > 8:
                chunk_cache.clear()
            cpath = os.path.join(reader_dir, "data", "p", f"{cid:03d}.js")
            with open(cpath, "r", encoding="utf-8") as f:
                craw = f.read()
            chunk_cache[cid] = json.loads(craw[craw.index(",") + 1 : craw.rindex(")")])
        return chunk_cache[cid]

    pages = meta.get("pages", [])
    for pid, row in enumerate(pages):
        cid, sid, ptitle, pgroup, prel = row
        html_str = load_chunk(cid).get(str(pid), "")
        yield (
            book_title,
            {
                "pid": pid,
                "title": ptitle,
                "group": pgroup,
                "rel": prel,
                "source": sources_map.get(sid, ""),
                "html": html_str,
            },
            hhk_by_pid_anc.get(pid, {}),
        )


def _iter_pages_from_chm_or_dir(source_path: str, log=print):
    """Yield (book_title, page_dict, hhk_by_anchor) directly from a .chm file or unpacked HTML dir."""
    from builder.cleaner import clean_page
    from builder.decompile import decompile_chm
    from builder.toc import (
        detect_title,
        extract_sources,
        find_sidecar,
        parse_hhc,
        parse_hhk,
        resolve_tree,
        walk_tree,
    )

    src_abs = os.path.abspath(source_path)
    temp_stage = None
    if os.path.isdir(src_abs):
        pages_root = src_abs
    else:
        temp_stage = tempfile.mkdtemp(prefix="pf_search_decompile_")
        pages_root = temp_stage
        decompile_chm(src_abs, pages_root, log=log)

    try:
        hhc_path = find_sidecar(pages_root, ".hhc")
        hhk_path = find_sidecar(pages_root, ".hhk")
        book_title = detect_title(src_abs, hhc_path)

        tree = parse_hhc(hhc_path) if hhc_path else []
        resolve_tree(tree, pages_root)

        all_rels: list[str] = []
        for dp, _dn, fns in os.walk(pages_root):
            for fn in fns:
                if fn.lower().endswith(HTML_EXT):
                    rel = os.path.relpath(os.path.join(dp, fn), pages_root).replace("\\", "/")
                    all_rels.append(rel)
        all_rels.sort()

        toc_meta: dict[str, tuple[str, str]] = {}
        for node, chain in walk_tree(tree):
            loc = (node.get("local") or "").strip()
            if loc and not node.get("external") and loc not in toc_meta:
                toc_meta[loc] = (node["name"], " / ".join(chain) if chain else "顶层")

        sources, page_to_source = extract_sources(tree, all_rels)
        sources_map = {s["id"]: s.get("name", "") for s in sources}
        page_lookup: dict[str, int] = {}
        for pid, rel in enumerate(all_rels):
            page_lookup[rel] = pid
            page_lookup[rel.lower()] = pid

        raw_hhk = parse_hhk(hhk_path, pages_root)
        hhk_by_pid_anc: dict[int, dict[str, list[str]]] = {}
        for h in raw_hhk:
            pid = page_lookup.get(h["rel"])
            anc = h.get("frag", "")
            if pid is not None and anc:
                hhk_by_pid_anc.setdefault(pid, {}).setdefault(anc, []).append(h["kw"])

        for pid, rel in enumerate(all_rels):
            full = os.path.join(pages_root, rel)
            with open(full, "rb") as f:
                raw = f.read()
            toc_name, toc_group = toc_meta.get(rel, ("", ""))
            fallback_title = toc_name or os.path.splitext(os.path.basename(rel))[0]
            cleaned = clean_page(raw, rel, fallback_title, page_lookup, assets=None)
            group = toc_group or (" / ".join(rel.split("/")[:-1]) or "顶层")
            yield (
                book_title,
                {
                    "pid": pid,
                    "title": cleaned["title"],
                    "group": group,
                    "rel": rel,
                    "source": sources_map.get(page_to_source[rel], ""),
                    "html": cleaned["html"],
                },
                hhk_by_pid_anc.get(pid, {}),
            )
    finally:
        if temp_stage and os.path.isdir(temp_stage):
            shutil.rmtree(temp_stage, ignore_errors=True)


def build_pf_index(source_path: str, db_path: str, log=print) -> dict[str, Any]:
    """Build SQLite FTS5 search database from a built reader dir, unpacked HTML dir, or .chm file."""
    t0 = time.perf_counter()
    src_abs = os.path.abspath(source_path)
    db_abs = os.path.abspath(db_path)
    os.makedirs(os.path.dirname(db_abs), exist_ok=True)

    is_reader_dir = os.path.isdir(src_abs) and os.path.isfile(os.path.join(src_abs, "data", "meta.js"))
    log(f"Indexing Pathfinder source ({'reader dir' if is_reader_dir else 'CHM/HTML'}): {src_abs}")

    tmp_db = db_abs + ".tmp"
    if os.path.exists(tmp_db):
        os.remove(tmp_db)

    con = sqlite3.connect(tmp_db)
    _init_schema(con)

    counts = {"spell": 0, "item": 0, "feat": 0, "page": 0}
    book_title = ""
    page_count = 0

    try:
        iterator = (
            _iter_pages_from_reader_dir(src_abs)
            if is_reader_dir
            else _iter_pages_from_chm_or_dir(src_abs, log=log)
        )
        cur = con.cursor()
        for btitle, page, hhk_anc in iterator:
            book_title = btitle
            page_count += 1
            entries = extract_pf_entries(
                pid=page["pid"],
                html_str=page["html"],
                page_title=page["title"],
                page_group=page["group"],
                source_name=page["source"],
                hhk_by_anchor=hhk_anc,
            )
            for e in entries:
                etype = e["type"]
                counts[etype] = counts.get(etype, 0) + 1
                aliases_str = "|".join(e["aliases"])
                aliases_norm = "|".join(normalize_key(a) for a in e["aliases"] if normalize_key(a))
                is_idx = 1 if (etype == "page" and RE_INDEX_PAGE.search(e["page_title"] + " " + e["page_group"])) else 0

                cur.execute(
                    """
                    INSERT INTO entries (
                        type, title, name_zh, name_en, aliases,
                        title_norm, zh_norm, en_norm, aliases_norm,
                        body, pid, anchor, page_title, page_group, source, is_index_page
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        etype,
                        e["title"],
                        e["name_zh"],
                        e["name_en"],
                        aliases_str,
                        normalize_key(e["title"]),
                        normalize_key(e["name_zh"]),
                        normalize_key(e["name_en"]),
                        aliases_norm,
                        e["body"],
                        e["pid"],
                        e["anchor"],
                        e["page_title"],
                        e["page_group"],
                        e["source"],
                        is_idx,
                    ),
                )
                eid = cur.lastrowid
                title_fts_src = " ".join(x for x in (e["title"], e["name_zh"], e["name_en"], aliases_str) if x)
                cur.execute(
                    "INSERT INTO fts_entries (rowid, title_tok, body_tok) VALUES (?, ?, ?)",
                    (eid, tokenize_fts(title_fts_src), tokenize_fts(e["body"])),
                )

        meta_rows = {
            "book": book_title,
            "source_path": src_abs,
            "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "pages": str(page_count),
            "counts": json.dumps(counts, ensure_ascii=False),
        }
        for k, v in meta_rows.items():
            cur.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (k, v))

        con.commit()
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        con.close()

    # Clean up WAL sidecars from tmp_db before replacing target
    for ext in ("-wal", "-shm"):
        if os.path.exists(tmp_db + ext):
            os.remove(tmp_db + ext)
    if os.path.exists(db_abs):
        os.remove(db_abs)
    for ext in ("-wal", "-shm"):
        if os.path.exists(db_abs + ext):
            os.remove(db_abs + ext)
    os.replace(tmp_db, db_abs)

    elapsed = time.perf_counter() - t0
    db_size = os.path.getsize(db_abs)
    log(
        f"Index built in {elapsed:.1f}s -> {db_abs} ({db_size / 1024 / 1024:.1f} MB) | "
        f"spells={counts['spell']} items={counts['item']} feats={counts['feat']} pages={counts['page']}"
    )
    return {
        "dbPath": db_abs,
        "book": book_title,
        "pages": page_count,
        "counts": counts,
        "bytes": db_size,
        "elapsed": elapsed,
    }


def _score_title_match(row: sqlite3.Row, q_norm: str, q_terms_norm: list[str]) -> tuple[float, str]:
    """Compute title/alias match score and match label."""
    zh = row["zh_norm"]
    en = row["en_norm"]
    ti = row["title_norm"]
    aliases = [a for a in row["aliases_norm"].split("|") if a]

    # Exact match
    if q_norm and (zh == q_norm or en == q_norm or ti == q_norm):
        return 240.0, "精确匹配"
    if q_norm and q_norm in aliases:
        return 225.0, "别名精确"

    # Prefix match
    best_prefix = 0.0
    for cand in (zh, en, ti):
        if cand and q_norm and cand.startswith(q_norm):
            extra = max(0, len(cand) - len(q_norm))
            sc = 165.0 - min(42.0, extra * 1.6)
            if sc > best_prefix:
                best_prefix = sc
    for al in aliases:
        if q_norm and al.startswith(q_norm):
            extra = max(0, len(al) - len(q_norm))
            sc = 152.0 - min(40.0, extra * 1.6)
            if sc > best_prefix:
                best_prefix = sc
    if best_prefix > 0:
        return best_prefix, "前缀匹配"

    # Substring / multi-term match in title/aliases
    best_sub = 0.0
    cands = [c for c in (zh, en, ti) if c] + aliases
    for cand in cands:
        if q_norm and q_norm in cand:
            extra = max(0, len(cand) - len(q_norm))
            sc = 108.0 - min(36.0, extra * 0.9)
            if sc > best_sub:
                best_sub = sc
        elif len(q_terms_norm) > 1 and all(t in cand for t in q_terms_norm):
            extra = max(0, len(cand) - sum(len(t) for t in q_terms_norm))
            sc = 96.0 - min(32.0, extra * 0.8)
            if sc > best_sub:
                best_sub = sc
    if best_sub > 0:
        return best_sub, "标题命中"

    return 0.0, ""


def _source_tie_multiplier(page_group: str) -> float:
    if "PZO1110" in page_group or "核心规则书" in page_group:
        return 1.09
    if "神话冒险" in page_group:
        return 1.01
    if "核心书籍" in page_group:
        return 1.06
    if page_group.startswith("按类别"):
        return 0.90
    if "官方论坛" in page_group:
        return 0.88
    return 1.0


def _build_fts_query(query: str, mode: str = "and") -> str:
    toks = tokenize_fts(query).split()
    if not toks:
        return ""
    # Deduplicate preserving order
    uniq: list[str] = []
    seen: set[str] = set()
    for t in toks:
        if t not in seen:
            seen.add(t)
            uniq.append(t)
    quoted = [f'"{t}"' for t in uniq[:24]]
    return (" AND " if mode == "and" else " OR ").join(quoted)


def _short_group(page_group: str, page_title: str) -> str:
    parts = [p.strip() for p in page_group.split("/") if p.strip()]
    # Drop top "按书目" / "核心书籍（Core Books）" boilerplate for compact display
    cleaned = []
    for p in parts:
        if p in ("按书目", "按类别", "核心书籍（Core Books）", "战役设定（Campaign Setting）", "玩者手册（Player Companion）"):
            continue
        cleaned.append(re.sub(r"^PZO\d+\s+", "", p))
    if page_title and (not cleaned or cleaned[-1] != page_title):
        cleaned.append(page_title)
    return " / ".join(cleaned[-3:]) if cleaned else page_title


class PFSearchEngine:
    """Thread-safe read-only search wrapper over the SQLite PF index."""

    def __init__(self, db_path: str):
        self.db_path = os.path.abspath(db_path)
        if not os.path.isfile(self.db_path):
            raise FileNotFoundError(f"Search DB not found: {self.db_path}")

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True, timeout=5.0)
        con.row_factory = sqlite3.Row
        return con

    def stats(self) -> dict[str, Any]:
        con = self._connect()
        try:
            rows = dict(con.execute("SELECT key, value FROM meta").fetchall())
            return {
                "book": rows.get("book", ""),
                "built_at": rows.get("built_at", ""),
                "pages": int(rows.get("pages", "0")),
                "counts": json.loads(rows.get("counts", "{}")),
                "db_path": self.db_path,
            }
        finally:
            con.close()

    def search(
        self,
        query: str,
        entry_type: str = "auto",
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        q_raw = (query or "").strip()
        if not q_raw:
            return []

        q_norm = normalize_key(q_raw)
        q_low = q_raw.lower()
        q_terms_norm = [normalize_key(t) for t in re.split(r"\s+", q_raw) if normalize_key(t)]

        # Parse requested type filter
        type_mode = (entry_type or "auto").strip().lower()
        allowed_types: set[str] | None = None
        if type_mode not in ("auto", "all"):
            allowed_types = {t.strip() for t in type_mode.split(",") if t.strip() in TYPE_LABELS}
            if not allowed_types:
                allowed_types = None

        weights = TYPE_WEIGHTS_ALL if type_mode == "all" else TYPE_WEIGHTS_AUTO

        con = self._connect()
        try:
            # Channel 1: Direct title / name / alias candidates
            cand_scores: dict[int, dict[str, Any]] = {}
            rows_by_id: dict[int, sqlite3.Row] = {}

            type_clause = ""
            type_params: list[Any] = []
            if allowed_types:
                placeholders = ",".join("?" for _ in allowed_types)
                type_clause = f" AND type IN ({placeholders})"
                type_params = sorted(allowed_types)

            if q_norm:
                like_pat = f"%{q_norm}%"
                sql = (
                    "SELECT * FROM entries WHERE ("
                    "zh_norm LIKE ? OR en_norm LIKE ? OR title_norm LIKE ? OR aliases_norm LIKE ?"
                    ")" + type_clause + " LIMIT 200"
                )
                params: list[Any] = [like_pat, like_pat, like_pat, like_pat] + type_params
                for r in con.execute(sql, params):
                    eid = r["id"]
                    rows_by_id[eid] = r
                    tscore, mtype = _score_title_match(r, q_norm, q_terms_norm)
                    if tscore > 0:
                        cand_scores[eid] = {"title_score": tscore, "fts_score": 0.0, "match_type": mtype}

                # Multi-term title check when separated by spaces (e.g., "火球 延迟")
                if len(q_terms_norm) > 1:
                    conds = " AND ".join(
                        "(zh_norm LIKE ? OR en_norm LIKE ? OR title_norm LIKE ? OR aliases_norm LIKE ?)"
                        for _ in q_terms_norm
                    )
                    mparams: list[Any] = []
                    for t in q_terms_norm:
                        p = f"%{t}%"
                        mparams.extend([p, p, p, p])
                    mparams.extend(type_params)
                    msql = f"SELECT * FROM entries WHERE {conds}{type_clause} LIMIT 120"
                    for r in con.execute(msql, mparams):
                        eid = r["id"]
                        rows_by_id[eid] = r
                        tscore, mtype = _score_title_match(r, q_norm, q_terms_norm)
                        if tscore > 0 and (eid not in cand_scores or tscore > cand_scores[eid]["title_score"]):
                            cand_scores[eid] = {"title_score": tscore, "fts_score": 0.0, "match_type": mtype}

            # Channel 2: FTS5 full-text search (CJK bigrams + ASCII tokens)
            fts_q = _build_fts_query(q_raw, mode="and")
            fts_hits: list[tuple[int, float]] = []
            if fts_q:
                fsql = (
                    "SELECT e.id, bm25(fts_entries, 8.0, 1.0) AS rnk "
                    "FROM fts_entries JOIN entries e ON e.id = fts_entries.rowid "
                    "WHERE fts_entries MATCH ?" + type_clause + " ORDER BY rnk LIMIT 120"
                )
                fts_hits = [(r[0], float(r[1])) for r in con.execute(fsql, [fts_q] + type_params)]

                # Soft OR fallback only if neither title nor FTS-AND found anything
                if not fts_hits and not cand_scores:
                    fts_or = _build_fts_query(q_raw, mode="or")
                    if fts_or and fts_or != fts_q:
                        fts_hits = [(r[0], float(r[1])) for r in con.execute(fsql, [fts_or] + type_params)]

            missing_ids = [eid for eid, _ in fts_hits if eid not in rows_by_id]
            if missing_ids:
                ph = ",".join("?" for _ in missing_ids)
                for r in con.execute(f"SELECT * FROM entries WHERE id IN ({ph})", missing_ids):
                    rows_by_id[r["id"]] = r

            for eid, bm in fts_hits:
                # SQLite bm25 is negative (more negative = better match)
                mag = max(0.0, -bm)
                fts_sc = 12.0 + 38.0 * (1.0 - math.exp(-mag / 10.0))
                rec = cand_scores.get(eid)
                if rec is None:
                    cand_scores[eid] = {"title_score": 0.0, "fts_score": fts_sc, "match_type": "正文命中"}
                else:
                    rec["fts_score"] = max(rec["fts_score"], fts_sc)

            # Final weighted ranking
            ranked: list[dict[str, Any]] = []
            for eid, sc in cand_scores.items():
                r = rows_by_id.get(eid)
                if r is None:
                    continue
                etype = r["type"]
                t_sc = sc["title_score"]
                f_sc = sc["fts_score"]
                if t_sc > 0:
                    base = t_sc + f_sc * 0.30
                else:
                    base = f_sc
                    if q_low in r["body"].lower():
                        base += 18.0

                mult = weights.get(etype, 1.0)
                if etype == "page" and r["is_index_page"]:
                    mult *= 0.45
                mult *= _source_tie_multiplier(r["page_group"])

                final_score = round(base * mult, 3)
                ranked.append(
                    {
                        "id": eid,
                        "type": etype,
                        "type_label": TYPE_LABELS.get(etype, etype),
                        "title": r["title"],
                        "name_zh": r["name_zh"],
                        "name_en": r["name_en"],
                        "aliases": [a for a in r["aliases"].split("|") if a],
                        "body": r["body"],
                        "pid": r["pid"],
                        "anchor": r["anchor"],
                        "page_title": r["page_title"],
                        "page_group": r["page_group"],
                        "source": _short_group(r["page_group"], r["page_title"]),
                        "match_type": sc["match_type"],
                        "score": final_score,
                    }
                )

            ranked.sort(key=lambda x: (-x["score"], x["pid"], x["id"]))

            # Deduplicate near-identical entries
            deduped: list[dict[str, Any]] = []
            seen_sig: set[tuple[str, str, str]] = set()
            for item in ranked:
                sig = (item["type"], normalize_key(item["name_zh"] or item["title"]), item["body"][:120])
                if sig in seen_sig:
                    continue
                seen_sig.add(sig)
                deduped.append(item)
                if len(deduped) >= max(1, limit):
                    break
            return deduped
        finally:
            con.close()


def _short_book(page_group: str, page_title: str) -> str:
    """Extract a concise book name (e.g. '极限装备', '核心规则书') for dynamic disambiguation."""
    parts = [p.strip() for p in page_group.split("/") if p.strip()]
    for p in parts:
        if re.match(r"^PZO\d+\s+", p):
            cleaned = re.sub(r"^PZO\d+\s+", "", p)
            # Strip trailing English parenthetical: "极限装备（Ultimate Equipment）" -> "极限装备"
            cleaned = re.sub(r"\s*[（(][A-Za-z0-9'\-’,\s:/&.+]+[）)]\s*$", "", cleaned).strip()
            if cleaned:
                return cleaned
    for p in parts:
        if p in ("按书目", "按类别", "核心书籍（Core Books）", "战役设定（Campaign Setting）", "玩者手册（Player Companion）", "其他（Misc）"):
            continue
        cleaned = re.sub(r"\s*[（(][A-Za-z0-9'\-’,\s:/&.+]+[）)]\s*$", "", p).strip()
        if cleaned:
            return cleaned
    return page_title or "未知来源"


def format_disambiguated_labels(
    items: list[dict[str, Any]],
    *,
    context_items: list[dict[str, Any]] | None = None,
) -> list[str]:
    """Build compact '[类型] 名称' labels, adding English name or book only when names collide."""
    pool = (context_items or []) + items
    base_counts: dict[str, int] = {}
    base_en_set: dict[str, set[str]] = {}
    base_en_counts: dict[tuple[str, str], int] = {}
    base_book_counts: dict[tuple[str, str], int] = {}

    for h in pool:
        base = h.get("name_zh") or h.get("title") or ""
        bk = normalize_key(base)
        ek = normalize_key(h.get("name_en") or "")
        book = _short_book(h.get("page_group", ""), h.get("page_title", ""))
        base_counts[bk] = base_counts.get(bk, 0) + 1
        base_en_set.setdefault(bk, set()).add(ek)
        base_en_counts[(bk, ek)] = base_en_counts.get((bk, ek), 0) + 1
        base_book_counts[(bk, book)] = base_book_counts.get((bk, book), 0) + 1

    labels: list[str] = []
    for h in items:
        base = h.get("name_zh") or h.get("title") or ""
        bk = normalize_key(base)
        en = (h.get("name_en") or "").strip()
        ek = normalize_key(en)
        book = _short_book(h.get("page_group", ""), h.get("page_title", ""))
        prefix = f"[{h['type_label']}] "

        if base_counts.get(bk, 0) <= 1:
            labels.append(f"{prefix}{base}")
            continue

        # Collision: prefer English name if it actually differentiates colliding entries
        distinct_ens = {x for x in base_en_set.get(bk, set()) if x}
        if en and len(distinct_ens) > 1 and base_en_counts.get((bk, ek), 0) == 1:
            labels.append(f"{prefix}{base}（{en}）")
            continue

        # Otherwise disambiguate with concise book name (and page_title if still colliding)
        if base_book_counts.get((bk, book), 0) > 1 and h.get("page_title") and h["page_title"] != book:
            labels.append(f"{prefix}{base}（{book}/{h['page_title']}）")
        elif en and len(distinct_ens) > 1:
            labels.append(f"{prefix}{base}（{en}，{book}）")
        else:
            labels.append(f"{prefix}{base}（{book}）")
    return labels


def _is_exact_hit(h: dict[str, Any]) -> bool:
    return h.get("match_type") in ("精确匹配", "别名精确")


def _select_candidate_pool(hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep title-matched candidates when available, dropping noisy body-only page hits."""
    title_hits = [h for h in hits if h.get("match_type") != "正文命中"]
    if title_hits:
        return title_hits
    # Body-only search: drop generic page fallback if structured entries already matched
    structured = [h for h in hits if h.get("type") != "page"]
    return structured if structured else hits


def format_plain_text(
    query: str,
    hits: list[dict[str, Any]],
    *,
    limit: int = 1,
    mode: str = "smart",
    show_meta: bool = False,
    show_candidates: bool = False,
    list_mode: bool = False,
    max_chars: int = 0,
    max_list_items: int = 15,
) -> str:
    """Format search results into clean plain text suitable for CLI, bots, and HTTP API.

    Modes:
      - smart (default): expand detail when exact/unique/dominant match; otherwise output a
        compact dynamically-disambiguated candidate list to avoid chat spam.
      - detail: always expand full detail for top `limit` hits.
      - list: always output a compact dynamically-disambiguated list.
    """
    if not hits:
        return f"未找到与「{query}」相关的内容。"

    eff_mode = "list" if list_mode else (mode or "smart").strip().lower()
    if eff_mode not in ("smart", "detail", "list"):
        eff_mode = "smart"

    if eff_mode == "list":
        pool = _select_candidate_pool(hits)
        shown = pool[:limit]
        labels = format_disambiguated_labels(shown)
        lines = []
        for idx, (lbl, h) in enumerate(zip(labels, shown), 1):
            if show_meta:
                lines.append(f"{idx}. {lbl} ({h['source']})")
            else:
                lines.append(f"{idx}. {lbl}")
        return "\n".join(lines)

    if eff_mode == "smart" and limit == 1:
        pool = _select_candidate_pool(hits)
        top = pool[0]

        # Decide whether to expand detail directly or return an anti-spam candidate list
        should_expand = False
        if len(pool) == 1:
            should_expand = True
        elif _is_exact_hit(top):
            should_expand = True
        elif top.get("match_type") == "正文命中":
            # Body-only search (e.g. searching by effect description): expand if top clearly leads
            second = pool[1]
            if top["score"] >= second["score"] * 1.4 or (second["type"] == "page" and second["pid"] == top["pid"]):
                should_expand = True

        if not should_expand:
            shown = pool[:max_list_items]
            labels = format_disambiguated_labels(shown)
            total_note = f"{len(pool)}+" if len(pool) >= max_list_items else str(len(pool))
            lines = [f"查到 {total_note} 个相关词条（请输入更精确的名称查看详情）："]
            for idx, (lbl, h) in enumerate(zip(labels, shown), 1):
                if show_meta:
                    lines.append(f"{idx}. {lbl} ({h['source']})")
                else:
                    lines.append(f"{idx}. {lbl}")
            return "\n".join(lines)

        # Expand top hit detail; append compact dynamically-disambiguated related items if other strong title hits exist
        body = top["body"]
        if max_chars > 0 and len(body) > max_chars:
            body = body[:max_chars].rstrip() + "……（下略）"
        if show_meta:
            body = f"{body}\n[{top['type_label']} | 来源：{top['source']}]"

        other_title_hits = [h for h in pool[1:] if h.get("match_type") != "正文命中"]
        if other_title_hits and (show_candidates or _is_exact_hit(top)):
            others = other_title_hits[:5]
            other_labels = format_disambiguated_labels(others, context_items=[top])
            body += "\n\n其他相关：" + "、".join(other_labels)
        return body

    # Explicit detail mode (or limit > 1)
    shown = hits[:limit]
    blocks: list[str] = []
    for h in shown:
        body = h["body"]
        if max_chars > 0 and len(body) > max_chars:
            body = body[:max_chars].rstrip() + "……（下略）"
        if show_meta:
            body = f"{body}\n[{h['type_label']} | 来源：{h['source']}]"
        blocks.append(body)

    out = "\n\n---\n\n".join(blocks)
    if show_candidates and len(hits) > len(shown):
        others = [h for h in hits[len(shown) :] if h.get("match_type") != "正文命中"][:5]
        if others:
            other_labels = format_disambiguated_labels(others, context_items=shown)
            out += "\n\n其他相关：" + "、".join(other_labels)
    return out
