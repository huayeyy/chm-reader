# -*- coding: utf-8 -*-
"""CLI entry point: build a modern dual-protocol web reader from a CHM or unpacked folder."""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from builder.cleaner import AssetCollector, clean_page
from builder.decompile import decompile_chm
from builder.indexer import build_shards
from builder.packager import package_reader
from builder.priority import apply_priority, load_preset, maybe_auto_preset
from builder.toc import (
    detect_home,
    detect_title,
    extract_sources,
    find_sidecar,
    parse_hhc,
    parse_hhk,
    resolve_tree,
    walk_tree,
)

HTML_EXT = (".htm", ".html", ".xhtml")


def _human(n: float) -> str:
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {u}" if u != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} TB"


def _collect_html_files(pages_root: str) -> list[str]:
    rels: list[str] = []
    for dp, _dn, fns in os.walk(pages_root):
        for fn in fns:
            if fn.lower().endswith(HTML_EXT):
                rel = os.path.relpath(os.path.join(dp, fn), pages_root).replace("\\", "/")
                rels.append(rel)
    rels.sort()
    return rels


def build_book(
    source_path: str,
    out_dir: str | None = None,
    title: str | None = None,
    preset_path: str | None = None,
    auto_preset: bool = True,
    is_dir: bool = False,
    num_shards: int = 64,
    make_zip: bool = False,
    log=print,
) -> dict:
    t0 = time.perf_counter()
    source_abs = os.path.abspath(source_path)
    if is_dir or os.path.isdir(source_abs):
        if not os.path.isdir(source_abs):
            raise FileNotFoundError(f"Unpacked directory not found: {source_abs}")
        pages_root = source_abs
        temp_stage = None
    else:
        temp_stage = tempfile.mkdtemp(prefix="chm_decompile_")
        pages_root = temp_stage
        decompile_chm(source_abs, pages_root, log=log)

    try:
        hhc_path = find_sidecar(pages_root, ".hhc")
        hhk_path = find_sidecar(pages_root, ".hhk")
        book_title = title or detect_title(source_abs, hhc_path)

        if not out_dir:
            stem = os.path.splitext(os.path.basename(source_abs))[0]
            out_dir = os.path.join(HERE, "out", f"{stem}_reader")
        out_abs = os.path.abspath(out_dir)

        log(f"Book title: {book_title}")
        tree = parse_hhc(hhc_path) if hhc_path else []
        res_info = resolve_tree(tree, pages_root)
        log(f"TOC parsed: {res_info['ok']} linked, {len(res_info['missing'])} missing")

        all_rels = _collect_html_files(pages_root)
        if not all_rels:
            raise RuntimeError(f"No HTML pages found under {pages_root}")

        # Build TOC metadata per page (first TOC occurrence wins)
        toc_meta: dict[str, tuple[str, str]] = {}
        for node, chain in walk_tree(tree):
            loc = (node.get("local") or "").strip()
            if loc and not node.get("external") and loc not in toc_meta:
                toc_meta[loc] = (node["name"], " / ".join(chain) if chain else "顶层")

        sources, page_to_source = extract_sources(tree, all_rels)
        presets_dir = os.path.join(HERE, "presets")
        if preset_path:
            preset = load_preset(preset_path)
        elif auto_preset:
            preset = maybe_auto_preset(book_title, sources, presets_dir)
        else:
            preset = None
        if preset:
            log(f"Applying priority preset: {preset.get('name', preset_path)}")
        sources, profiles = apply_priority(sources, preset)

        page_lookup: dict[str, int] = {}
        for pid, rel in enumerate(all_rels):
            page_lookup[rel] = pid
            page_lookup[rel.lower()] = pid

        assets = AssetCollector(pages_root)
        pages: list[dict] = []
        sections: list[dict] = []
        raw_html_bytes = 0
        clean_html_bytes = 0

        log(f"Cleaning {len(all_rels)} HTML pages and extracting sections...")
        for pid, rel in enumerate(all_rels):
            full = os.path.join(pages_root, rel)
            with open(full, "rb") as f:
                raw = f.read()
            raw_html_bytes += len(raw)

            toc_name, toc_group = toc_meta.get(rel, ("", ""))
            fallback_title = toc_name or os.path.splitext(os.path.basename(rel))[0]
            cleaned = clean_page(raw, rel, fallback_title, page_lookup, assets)
            clean_html_bytes += len(cleaned["html"].encode("utf-8"))

            group = toc_group or (" / ".join(rel.split("/")[:-1]) or "顶层")
            pages.append(
                {
                    "pid": pid,
                    "rel": rel,
                    "title": cleaned["title"],
                    "group": group,
                    "sourceId": page_to_source[rel],
                    "html": cleaned["html"],
                    "chars": cleaned["chars"],
                    "chunkId": 0,
                }
            )
            for s in cleaned["sections"]:
                sections.append(
                    {
                        "pid": pid,
                        "anchor": s["anchor"],
                        "title": s["title"],
                        "zh": s["zh"],
                        "en": s["en"],
                        "level": s["level"],
                        "text": s["text"],
                    }
                )

        # Parse HHK and map to pid + matching section anchor if present
        raw_hhk = parse_hhk(hhk_path, pages_root)
        hhk_entries: list[dict] = []
        for h in raw_hhk:
            pid = page_lookup.get(h["rel"])
            if pid is not None:
                hhk_entries.append({"kw": h["kw"], "pid": pid, "anchor": h.get("frag", "")})

        home_rel = detect_home(pages_root, tree)
        home_pid = page_lookup.get(home_rel, 0)

        log(f"Building {num_shards}-shard inverted index across {len(sections)} sections...")
        shards, idx_stats = build_shards(sections, pages, hhk_entries, sources, num_shards=num_shards)

        reader_src = os.path.join(HERE, "reader")
        pkg_stats = package_reader(
            out_dir=out_abs,
            reader_src_dir=reader_src,
            book_title=book_title,
            home_pid=home_pid,
            tree=tree,
            pages=pages,
            sections=sections,
            hhk_entries=hhk_entries,
            sources=sources,
            profiles=profiles,
            shards=shards,
            assets_root=pages_root,
            asset_map=assets.rel_to_out,
            make_zip=make_zip,
            log=log,
        )

        elapsed = time.perf_counter() - t0
        shrink = (1.0 - clean_html_bytes / max(1, raw_html_bytes)) * 100.0
        log(
            f"Done in {elapsed:.1f}s | Pages: {len(pages)} | Sections: {len(sections)} | "
            f"HTML: {_human(raw_html_bytes)} -> {_human(clean_html_bytes)} (-{shrink:.1f}%) | "
            f"Meta: {_human(pkg_stats['metaBytes'])} | Total output: {_human(pkg_stats['totalBytes'])}"
        )
        return {
            **pkg_stats,
            **idx_stats,
            "pages": len(pages),
            "sections": len(sections),
            "rawHtmlBytes": raw_html_bytes,
            "cleanHtmlBytes": clean_html_bytes,
            "elapsed": elapsed,
        }
    finally:
        if temp_stage and os.path.isdir(temp_stage):
            shutil.rmtree(temp_stage, ignore_errors=True)


def _hide_console_if_owned():
    """Hide console window only when launched standalone (e.g. double-click / drag-drop)."""
    try:
        import ctypes
        k = ctypes.windll.kernel32
        hwnd = k.GetConsoleWindow()
        if not hwnd:
            return
        arr = (ctypes.c_uint * 8)()
        if k.GetConsoleProcessList(arr, 8) <= 1:
            ctypes.windll.user32.ShowWindow(hwnd, 0)
    except Exception:
        pass


def main():
    ap = argparse.ArgumentParser(description="Build modern web reader from CHM or unpacked HTML dir.")
    ap.add_argument("source", nargs="?", help="Path to .chm file or unpacked pages directory (omit to open GUI)")
    ap.add_argument("-o", "--out", help="Output directory")
    ap.add_argument("-t", "--title", help="Override book title")
    ap.add_argument("--preset", help="Priority preset JSON path")
    ap.add_argument("--dir", action="store_true", help="Treat source as unpacked HTML directory")
    ap.add_argument("--shards", type=int, default=64, help="Number of inverted index shards (default 64)")
    ap.add_argument("--zip", action="store_true", help="Also emit <out>.zip archive for sharing")
    ap.add_argument("--gui", action="store_true", help="Launch graphical packager")
    ap.add_argument("--auto-start", action="store_true", help="Auto-start packaging in GUI mode")
    args = ap.parse_args()

    if args.gui or not args.source:
        from builder.gui import run_gui
        _hide_console_if_owned()
        run_gui(
            build_fn=build_book,
            root_dir=HERE,
            initial_source=args.source,
            auto_start=bool(args.auto_start and args.source),
        )
        return

    build_book(
        source_path=args.source,
        out_dir=args.out,
        title=args.title,
        preset_path=args.preset,
        is_dir=args.dir,
        num_shards=args.shards,
        make_zip=args.zip,
    )


if __name__ == "__main__":
    main()
