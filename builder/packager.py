# -*- coding: utf-8 -*-
"""Package cleaned pages, sharded index, assets, and frontend shell into output directory."""
from __future__ import annotations

import html
import json
import os
import shutil
import zipfile

STYLE_ORDER = ["tokens.css", "layout.css", "content.css"]
JS_ORDER = [
    "namespace.js",
    "state.js",
    "loader.js",
    "search.js",
    "toc.js",
    "renderer.js",
    "tabs.js",
    "search-ui.js",
    "ui.js",
    "main.js",
]


def _encode_toc(nodes: list[dict], path_to_pid: dict[str, int]) -> list:
    """Encode TOC nodes into compact nested arrays: [name, pid, frag, flags, kids]."""
    out = []
    for n in nodes:
        if n.get("is_banner"):
            out.append([n["name"], -1, "", 4, []])
            continue
        flags = 0
        pid = -1
        frag = n.get("frag") or ""
        if n.get("missing"):
            flags |= 1
        elif n.get("external"):
            flags |= 2
            frag = n.get("local") or ""
        else:
            loc = n.get("local") or ""
            pid = path_to_pid.get(loc, -1)
        kids = _encode_toc(n.get("children", []), path_to_pid)
        out.append([n["name"], pid, frag, flags, kids])
    return out


def _read_concat(directory: str, ordered_names: list[str]) -> str:
    parts = []
    for name in ordered_names:
        p = os.path.join(directory, name)
        with open(p, "r", encoding="utf-8") as f:
            parts.append(f"/* === {name} === */\n" + f.read())
    return "\n\n".join(parts)


def _write_sw(out_dir: str, book_title: str):
    sw = """/* chm-reader Service Worker: offline precache + cache-first */
var CACHE_SHELL = 'chm-reader-shell-v2';
var CACHE_DATA = 'chm-reader-data-v2';

self.addEventListener('install', function (e) {
  e.waitUntil(
    caches.open(CACHE_SHELL)
      .then(function (c) { return c.addAll(['./index.html', './app.css', './app.js', './data/meta.js']); })
      .then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener('activate', function (e) {
  e.waitUntil(
    caches.keys().then(function (ks) {
      return Promise.all(ks.map(function (k) {
        if (k !== CACHE_SHELL && k !== CACHE_DATA) return caches.delete(k);
      }));
    }).then(function () { return self.clients.claim(); })
  );
});

self.addEventListener('fetch', function (e) {
  var req = e.request;
  if (req.method !== 'GET') return;
  var url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  e.respondWith(
    caches.match(req).then(function (hit) {
      if (hit) return hit;
      return fetch(req).then(function (res) {
        if (res && res.ok && res.type === 'basic') {
          var copy = res.clone();
          var target = url.pathname.indexOf('/data/') !== -1 || url.pathname.indexOf('/assets/') !== -1
            ? CACHE_DATA : CACHE_SHELL;
          caches.open(target).then(function (c) { c.put(req, copy); }).catch(function () {});
        }
        return res;
      }).catch(function () {
        return caches.match('./index.html');
      });
    })
  );
});
"""
    with open(os.path.join(out_dir, "sw.js"), "w", encoding="utf-8", newline="\n") as f:
        f.write(sw)

    manifest = {
        "name": book_title,
        "short_name": book_title[:16],
        "start_url": "./index.html",
        "display": "standalone",
        "background_color": "#FAF9F6",
        "theme_color": "#A62639",
    }
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)


def _write_launcher_bat(out_dir: str):
    """Write pure-ASCII CRLF batch launcher that prefers Edge/Chrome."""
    bat = (
        "@echo off\r\n"
        "setlocal\r\n"
        "set \"IDX=%~dp0index.html\"\r\n"
        "if exist \"%ProgramFiles(x86)%\\Microsoft\\Edge\\Application\\msedge.exe\" (\r\n"
        "  start \"\" \"%ProgramFiles(x86)%\\Microsoft\\Edge\\Application\\msedge.exe\" \"%IDX%\"\r\n"
        "  exit /b 0\r\n"
        ")\r\n"
        "if exist \"%ProgramFiles%\\Microsoft\\Edge\\Application\\msedge.exe\" (\r\n"
        "  start \"\" \"%ProgramFiles%\\Microsoft\\Edge\\Application\\msedge.exe\" \"%IDX%\"\r\n"
        "  exit /b 0\r\n"
        ")\r\n"
        "start \"\" \"%IDX%\"\r\n"
    )
    with open(os.path.join(out_dir, "打开阅读器.bat"), "wb") as f:
        f.write(bat.encode("ascii"))


def package_reader(
    out_dir: str,
    reader_src_dir: str,
    book_title: str,
    home_pid: int,
    tree: list[dict],
    pages: list[dict],
    sections: list[dict],
    hhk_entries: list[dict],
    sources: list[dict],
    profiles: list[dict],
    shards: list[dict[str, list[int]]],
    assets_root: str,
    asset_map: dict[str, str],
    chunk_target_bytes: int = 280 * 1024,
    make_zip: bool = False,
    log=print,
) -> dict:
    """Write full static dual-protocol reader package into out_dir."""
    if os.path.exists(out_dir):
        shutil.rmtree(out_dir)
    data_p_dir = os.path.join(out_dir, "data", "p")
    data_idx_dir = os.path.join(out_dir, "data", "idx")
    assets_out_dir = os.path.join(out_dir, "assets")
    os.makedirs(data_p_dir, exist_ok=True)
    os.makedirs(data_idx_dir, exist_ok=True)
    os.makedirs(assets_out_dir, exist_ok=True)

    # 1. Pack cleaned pages into ~280KB JSONP chunks
    chunk_id = 0
    cur_chunk: dict[str, str] = {}
    cur_bytes = 0
    precache_files = ["index.html", "app.css", "app.js", "data/meta.js"]

    def flush_page_chunk():
        nonlocal chunk_id, cur_chunk, cur_bytes
        if not cur_chunk:
            return
        fname = f"{chunk_id:03d}.js"
        rel = f"data/p/{fname}"
        payload = json.dumps(cur_chunk, ensure_ascii=False, separators=(",", ":"))
        with open(os.path.join(data_p_dir, fname), "w", encoding="utf-8", newline="\n") as f:
            f.write(f"window.__CHM_P({chunk_id},{payload});")
        precache_files.append(rel)
        chunk_id += 1
        cur_chunk = {}
        cur_bytes = 0

    for pid, p in enumerate(pages):
        html_str = p["html"]
        sz = len(html_str.encode("utf-8"))
        if cur_chunk and cur_bytes + sz > chunk_target_bytes:
            flush_page_chunk()
        p["chunkId"] = chunk_id
        cur_chunk[str(pid)] = html_str
        cur_bytes += sz
    flush_page_chunk()
    page_chunk_count = chunk_id

    # 2. Write 64 index shards
    for sid, shard_dict in enumerate(shards):
        fname = f"{sid:02d}.js"
        payload = json.dumps(shard_dict, ensure_ascii=False, separators=(",", ":"))
        with open(os.path.join(data_idx_dir, fname), "w", encoding="utf-8", newline="\n") as f:
            f.write(f"window.__CHM_IDX({sid},{payload});")
        precache_files.append(f"data/idx/{fname}")

    # 3. Copy deduplicated local assets
    copied_assets: set[str] = set()
    for src_rel, out_rel in asset_map.items():
        if out_rel in copied_assets:
            continue
        copied_assets.add(out_rel)
        src_full = os.path.join(assets_root, src_rel)
        dst_full = os.path.join(out_dir, out_rel)
        os.makedirs(os.path.dirname(dst_full), exist_ok=True)
        shutil.copy2(src_full, dst_full)
        precache_files.append(out_rel)

    # 4. Write data/meta.js
    path_to_pid = {p["rel"]: pid for pid, p in enumerate(pages)}
    compact_pages = [
        [p["chunkId"], p["sourceId"], p["title"], p["group"], p["rel"]]
        for p in pages
    ]
    compact_sections = []
    for s in sections:
        pid = s["pid"]
        ptitle = pages[pid]["title"]
        stitle = "" if (not s["anchor"] and s["title"] == ptitle) else s["title"]
        szh = "" if s.get("zh") == (stitle or ptitle) else (s.get("zh") or "")
        compact_sections.append([
            pid,
            s["anchor"],
            stitle,
            szh,
            s.get("en") or "",
            s["level"],
            max(1, len(s["text"])),
        ])
    compact_hhk = [[h["kw"], h["pid"], h.get("anchor", "")] for h in hhk_entries]
    compact_toc = _encode_toc(tree, path_to_pid)

    meta_obj = {
        "v": 1,
        "book": book_title,
        "home": home_pid,
        "shardCount": len(shards),
        "pageChunkCount": page_chunk_count,
        "sources": sources,
        "profiles": profiles,
        "pages": compact_pages,
        "sections": compact_sections,
        "hhk": compact_hhk,
        "toc": compact_toc,
    }
    meta_json = json.dumps(meta_obj, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(out_dir, "data", "meta.js"), "w", encoding="utf-8", newline="\n") as f:
        f.write(f"window.__CHM_META({meta_json});")

    # 5. Bundle frontend shell
    css_bundle = _read_concat(os.path.join(reader_src_dir, "styles"), STYLE_ORDER)
    with open(os.path.join(out_dir, "app.css"), "w", encoding="utf-8", newline="\n") as f:
        f.write(css_bundle)

    js_bundle = _read_concat(os.path.join(reader_src_dir, "js"), JS_ORDER)
    with open(os.path.join(out_dir, "app.js"), "w", encoding="utf-8", newline="\n") as f:
        f.write(js_bundle)

    with open(os.path.join(reader_src_dir, "index.html"), "r", encoding="utf-8") as f:
        index_tpl = f.read()
    index_html = index_tpl.replace("__BOOK_TITLE__", html.escape(book_title))
    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8", newline="\n") as f:
        f.write(index_html)

    # 6. Write SW, manifest, precache.json, and Windows .bat launcher
    _write_sw(out_dir, book_title)
    with open(os.path.join(out_dir, "precache.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(precache_files, f, ensure_ascii=False, separators=(",", ":"))
    _write_launcher_bat(out_dir)

    zip_path = None
    if make_zip:
        zip_path = out_dir.rstrip("\\/") + ".zip"
        base_name = os.path.basename(os.path.abspath(out_dir))
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for dp, _dn, fns in os.walk(out_dir):
                for fn in fns:
                    full = os.path.join(dp, fn)
                    arc = os.path.join(base_name, os.path.relpath(full, out_dir))
                    zf.write(full, arc)
        log(f"Created zip archive: {zip_path}")

    total_bytes = sum(
        os.path.getsize(os.path.join(dp, fn))
        for dp, _dn, fns in os.walk(out_dir)
        for fn in fns
    )
    return {
        "outDir": out_dir,
        "zipPath": zip_path,
        "pageChunkCount": page_chunk_count,
        "shardCount": len(shards),
        "assetCount": len(copied_assets),
        "metaBytes": os.path.getsize(os.path.join(out_dir, "data", "meta.js")),
        "totalBytes": total_bytes,
    }
