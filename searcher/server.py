# -*- coding: utf-8 -*-
"""Lightweight multi-threaded HTTP API server (standard library only) for PF rulebook search."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from urllib.parse import parse_qs, urlparse

from searcher.db import PFSearchEngine, format_plain_text


def _parse_int(params: dict[str, list[str]], key: str, default: int, lo: int, hi: int) -> int:
    raw = params.get(key, [None])[0]
    if raw is None or raw == "":
        return default
    try:
        v = int(raw)
    except ValueError:
        return default
    return max(lo, min(hi, v))


def _parse_bool(params: dict[str, list[str]], key: str, default: bool = False) -> bool:
    raw = params.get(key, [None])[0]
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def make_handler(engine: PFSearchEngine):
    class SearchHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _send(self, code: int, content_type: str, body_bytes: bytes):
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body_bytes)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body_bytes)

        def _send_text(self, code: int, text: str):
            self._send(code, "text/plain; charset=utf-8", text.encode("utf-8"))

        def _send_json(self, code: int, obj: dict):
            data = json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")
            self._send(code, "application/json; charset=utf-8", data)

        def do_OPTIONS(self):
            self._send(204, "text/plain; charset=utf-8", b"")

        def do_GET(self):
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            params = parse_qs(parsed.query, keep_blank_values=False)

            if path == "/":
                usage = (
                    "PF 规则书外部搜索 API\n"
                    "用法：GET /search?q=挥发蒸馏丸\n"
                    "参数：\n"
                    "  q          查询词（必填）\n"
                    "  type       auto（默认：优先法术/物品）| spell | item | feat | page | all\n"
                    "  limit      返回条数（默认 1，最大 20）\n"
                    "  format     text（默认纯文本）| json\n"
                    "  mode       smart（默认：精确/唯一直接展开，多候选防刷屏列表）| detail（强制展开）| list（仅列表）\n"
                    "  meta       1=附加类型与出处\n"
                    "  candidates 1=附加其他相关候选\n"
                    "  max_chars  单条最大字符数（0=不截断）\n"
                    "状态：GET /health\n"
                )
                self._send_text(200, usage)
                return

            if path in ("/health", "/api/health"):
                st = engine.stats()
                fmt = (params.get("format", ["json"])[0] or "json").lower()
                if fmt == "text":
                    c = st["counts"]
                    self._send_text(
                        200,
                        f"OK | {st['book']} | 法术:{c.get('spell',0)} 物品:{c.get('item',0)} 专长:{c.get('feat',0)} 页面:{c.get('page',0)}",
                    )
                else:
                    self._send_json(200, {"status": "ok", **st})
                return

            if path in ("/search", "/api/search", "/q"):
                q = (params.get("q", [""])[0] or "").strip()
                if not q:
                    fmt = (params.get("format", ["text"])[0] or "text").lower()
                    if fmt == "json":
                        self._send_json(400, {"error": "missing required parameter: q"})
                    else:
                        self._send_text(400, "缺少必填参数 q，示例：/search?q=挥发蒸馏丸")
                    return

                entry_type = (params.get("type", ["auto"])[0] or "auto").strip()
                limit = _parse_int(params, "limit", default=1, lo=1, hi=20)
                fmt = (params.get("format", ["text"])[0] or "text").lower()
                mode = (params.get("mode", ["smart"])[0] or "smart").lower()
                show_meta = _parse_bool(params, "meta", default=False)
                show_candidates = _parse_bool(params, "candidates", default=False)
                max_chars = _parse_int(params, "max_chars", default=0, lo=0, hi=50000)

                fetch_n = max(limit + 5, 20) if (mode == "smart" or show_candidates) else limit
                hits = engine.search(q, entry_type=entry_type, limit=fetch_n)

                if fmt == "json":
                    self._send_json(
                        200,
                        {
                            "query": q,
                            "type": entry_type,
                            "count": min(len(hits), limit),
                            "results": hits[:limit],
                        },
                    )
                    return

                text = format_plain_text(
                    q,
                    hits,
                    limit=limit,
                    mode=mode,
                    show_meta=show_meta,
                    show_candidates=show_candidates,
                    list_mode=(mode == "list"),
                    max_chars=max_chars,
                )
                self._send_text(200, text)
                return

            self._send_text(404, "Not Found. Try GET /search?q=挥发蒸馏丸")

        def log_message(self, format, *args):
            # Clean concise request log
            print(f"[HTTP] {self.address_string()} - {format % args}")

    return SearchHandler


def create_server(db_path: str, host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    engine = PFSearchEngine(db_path)
    return ThreadingHTTPServer((host, port), make_handler(engine))


def run_server(db_path: str, host: str = "127.0.0.1", port: int = 8765):
    srv = create_server(db_path, host=host, port=port)
    print(f"PF Search API listening on http://{host}:{port}/search?q=挥发蒸馏丸")
    print(f"DB: {db_path}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server...")
    finally:
        srv.server_close()
