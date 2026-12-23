# -*- coding: utf-8 -*-
"""CLI & HTTP API entry point for Pathfinder external search (prioritizing spell/item details)."""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from searcher.db import PFSearchEngine, build_pf_index, format_plain_text
from searcher.server import run_server

DEFAULT_DB = os.path.join(HERE, "out", "pf_search.db")
DEFAULT_PF_READER = os.path.join(HERE, "out", "Pathfinder.v3.1.0.SC_reader")


def _configure_stdio():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8")
            except Exception:
                pass


def cmd_index(args):
    src = args.source
    if not src:
        if os.path.isdir(DEFAULT_PF_READER):
            src = DEFAULT_PF_READER
        else:
            raise SystemExit("请指定规则书路径（.chm 文件或已构建的 *_reader 目录）。")
    build_pf_index(src, args.db)


def cmd_query(args):
    engine = PFSearchEngine(args.db)
    q = " ".join(args.query).strip()
    if not q:
        raise SystemExit("请输入查询词。")
    mode = "list" if args.list else ("detail" if args.detail else "smart")
    fetch_n = max(args.limit + 5, 20) if (mode == "smart" or args.candidates) else args.limit
    hits = engine.search(q, entry_type=args.type, limit=fetch_n)
    if args.json:
        print(
            json.dumps(
                {"query": q, "type": args.type, "count": min(len(hits), args.limit), "results": hits[: args.limit]},
                ensure_ascii=False,
                indent=2,
            )
        )
        return
    print(
        format_plain_text(
            q,
            hits,
            limit=args.limit,
            mode=mode,
            show_meta=args.meta,
            show_candidates=args.candidates,
            list_mode=args.list,
            max_chars=args.max_chars,
        )
    )


def cmd_serve(args):
    run_server(args.db, host=args.host, port=args.port)


def cmd_stats(args):
    engine = PFSearchEngine(args.db)
    print(json.dumps(engine.stats(), ensure_ascii=False, indent=2))


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="PF 规则书外部搜索工具（CLI + HTTP API），优先返回法术/物品详情。",
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_idx = sub.add_parser("index", help="构建或重建 PF 词条搜索数据库")
    p_idx.add_argument(
        "source",
        nargs="?",
        help="Pathfinder .chm 路径、解包目录，或已构建的 *_reader 目录（默认 out/Pathfinder.v3.1.0.SC_reader）",
    )
    p_idx.add_argument("-o", "--db", default=DEFAULT_DB, help=f"输出 SQLite 数据库路径（默认 {DEFAULT_DB}）")
    p_idx.set_defaults(func=cmd_index)

    p_q = sub.add_parser("query", aliases=["q", "search"], help="命令行搜索，默认输出最佳命中纯文本")
    p_q.add_argument("query", nargs="+", help="搜索词（支持中文、英文或正文关键词）")
    p_q.add_argument("--db", default=DEFAULT_DB, help="SQLite 数据库路径")
    p_q.add_argument(
        "-t",
        "--type",
        default="auto",
        help="检索模式：auto（默认优先法术/物品）| spell | item | feat | page | all",
    )
    p_q.add_argument("-n", "--limit", type=int, default=1, help="返回条数（默认 1）")
    p_q.add_argument("--detail", action="store_true", help="强制展开第 1 条详情（跳过多候选防刷屏列表）")
    p_q.add_argument("--list", action="store_true", help="仅列出候选标题（重名时自动消歧）")
    p_q.add_argument("--meta", action="store_true", help="附加类型与出处信息")
    p_q.add_argument("--candidates", action="store_true", help="附加其他相关候选")
    p_q.add_argument("--max-chars", type=int, default=0, help="单条最大字符数（0=不截断）")
    p_q.add_argument("--json", action="store_true", help="以 JSON 格式输出")
    p_q.set_defaults(func=cmd_query)

    p_srv = sub.add_parser("serve", help="启动 HTTP 搜索 API 服务")
    p_srv.add_argument("--db", default=DEFAULT_DB, help="SQLite 数据库路径")
    p_srv.add_argument("--host", default="127.0.0.1", help="监听地址（默认 127.0.0.1，局域网可用 0.0.0.0）")
    p_srv.add_argument("--port", type=int, default=8765, help="监听端口（默认 8765）")
    p_srv.set_defaults(func=cmd_serve)

    p_st = sub.add_parser("stats", help="查看当前索引库统计")
    p_st.add_argument("--db", default=DEFAULT_DB, help="SQLite 数据库路径")
    p_st.set_defaults(func=cmd_stats)

    return ap


def main():
    _configure_stdio()
    # Shortcut: allow `python search.py 挥发蒸馏丸` without typing `query`
    known_cmds = {"index", "query", "q", "search", "serve", "stats", "-h", "--help"}
    argv = sys.argv[1:]
    if argv and argv[0] not in known_cmds and not argv[0].startswith("-"):
        argv = ["query"] + argv
    ap = build_parser()
    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
