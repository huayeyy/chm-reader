# -*- coding: utf-8 -*-
"""Zero-dependency Tkinter GUI for CHM / unpacked folder packaging."""
from __future__ import annotations

import os
import queue
import subprocess
import threading
import webbrowser


def _find_edge() -> str | None:
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    local = os.environ.get("LocalAppData", "")
    for cand in (
        os.path.join(pf86, r"Microsoft\Edge\Application\msedge.exe"),
        os.path.join(pf, r"Microsoft\Edge\Application\msedge.exe"),
        os.path.join(local, r"Microsoft\Edge\Application\msedge.exe") if local else "",
    ):
        if cand and os.path.exists(cand):
            return cand
    return None


def open_reader_html(html_path: str):
    """Open generated index.html in Edge or system default browser."""
    abs_path = os.path.abspath(html_path)
    edge = _find_edge()
    if edge:
        subprocess.Popen([edge, abs_path])
        return
    if hasattr(os, "startfile"):
        os.startfile(abs_path)
    else:
        webbrowser.open("file:///" + abs_path.replace("\\", "/"))


def _list_presets(presets_dir: str) -> list[tuple[str, str]]:
    """Return list of (display_label, path) for presets/*.json."""
    items: list[tuple[str, str]] = []
    if not os.path.isdir(presets_dir):
        return items
    for fn in sorted(os.listdir(presets_dir)):
        if fn.lower().endswith(".json"):
            items.append((fn, os.path.join(presets_dir, fn)))
    return items


def run_gui(
    build_fn,
    root_dir: str,
    initial_source: str | None = None,
    auto_start: bool = False,
):
    """Launch desktop packaging GUI using Python's built-in tkinter."""
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    root = tk.Tk()
    root.title("CHM 现代阅读器打包工具")
    root.geometry("760x560")
    root.minsize(660, 470)

    presets_dir = os.path.join(root_dir, "presets")
    preset_items = _list_presets(presets_dir)
    preset_choices = ["自动匹配预设", "不使用预设"] + [f"presets/{name}" for name, _p in preset_items]
    preset_map = {f"presets/{name}": path for name, path in preset_items}

    src_var = tk.StringVar(value=initial_source or "")
    out_var = tk.StringVar(value="")
    title_var = tk.StringVar(value="")
    preset_var = tk.StringVar(value="自动匹配预设")
    zip_var = tk.BooleanVar(value=False)
    open_var = tk.BooleanVar(value=True)

    def default_outdir(src_path: str) -> str:
        clean = os.path.abspath(src_path.rstrip("\\/"))
        if os.path.isdir(clean):
            stem = os.path.basename(clean) or "book"
        else:
            stem = os.path.splitext(os.path.basename(clean))[0] or "book"
        return os.path.join(root_dir, "out", f"{stem}_reader")

    if initial_source:
        out_var.set(default_outdir(initial_source))

    top = ttk.Frame(root)
    top.pack(fill="x", padx=14, pady=(12, 6))

    ttk.Label(top, text="源文件/目录").grid(row=0, column=0, sticky="w", pady=4)
    ttk.Entry(top, textvariable=src_var).grid(row=0, column=1, sticky="ew", padx=6, pady=4)

    src_btns = ttk.Frame(top)
    src_btns.grid(row=0, column=2, sticky="e", pady=4)

    def pick_chm():
        p = filedialog.askopenfilename(
            title="选择 .chm 文件",
            filetypes=[("CHM 帮助文件", "*.chm"), ("所有文件", "*.*")],
        )
        if p:
            src_var.set(p)
            out_var.set(default_outdir(p))

    def pick_dir():
        p = filedialog.askdirectory(title="选择已解包网页目录（含 .hhc/.html）")
        if p:
            src_var.set(p)
            out_var.set(default_outdir(p))

    ttk.Button(src_btns, text="选 CHM…", command=pick_chm).pack(side="left", padx=(0, 4))
    ttk.Button(src_btns, text="选目录…", command=pick_dir).pack(side="left")

    ttk.Label(top, text="输出目录").grid(row=1, column=0, sticky="w", pady=4)
    ttk.Entry(top, textvariable=out_var).grid(row=1, column=1, sticky="ew", padx=6, pady=4)

    def pick_out():
        p = filedialog.askdirectory(title="选择输出目录")
        if p:
            out_var.set(p)

    ttk.Button(top, text="浏览…", command=pick_out).grid(row=1, column=2, sticky="ew", pady=4)

    ttk.Label(top, text="书名（可选）").grid(row=2, column=0, sticky="w", pady=4)
    ttk.Entry(top, textvariable=title_var).grid(row=2, column=1, sticky="ew", padx=6, pady=4)
    ttk.Label(top, text="留空自动识别", foreground="#6b7280").grid(row=2, column=2, sticky="w", pady=4)

    ttk.Label(top, text="优先级预设").grid(row=3, column=0, sticky="w", pady=4)
    preset_combo = ttk.Combobox(top, textvariable=preset_var, values=preset_choices, state="readonly")
    preset_combo.grid(row=3, column=1, sticky="ew", padx=6, pady=4)

    def pick_custom_preset():
        p = filedialog.askopenfilename(
            title="选择自定义优先级预设 JSON",
            initialdir=presets_dir if os.path.isdir(presets_dir) else root_dir,
            filetypes=[("JSON 预设", "*.json"), ("所有文件", "*.*")],
        )
        if p:
            preset_map[p] = p
            vals = list(preset_combo["values"])
            if p not in vals:
                vals.append(p)
                preset_combo["values"] = vals
            preset_var.set(p)

    ttk.Button(top, text="自定义 JSON…", command=pick_custom_preset).grid(row=3, column=2, sticky="ew", pady=4)
    top.columnconfigure(1, weight=1)

    opts_row = ttk.Frame(root)
    opts_row.pack(fill="x", padx=14, pady=(2, 6))
    ttk.Checkbutton(opts_row, text="同时生成 .zip 分发压缩包", variable=zip_var).pack(side="left")
    ttk.Checkbutton(opts_row, text="完成后自动打开阅读器", variable=open_var).pack(side="left", padx=18)

    bar = ttk.Progressbar(root, mode="indeterminate")
    bar.pack(fill="x", padx=14, pady=(4, 0))

    log_wrap = ttk.Frame(root)
    log_wrap.pack(fill="both", expand=True, padx=14, pady=8)
    log_txt = tk.Text(
        log_wrap,
        height=13,
        wrap="word",
        font=("Consolas", 9),
        bg="#faf9f6",
        relief="flat",
        highlightthickness=1,
        highlightbackground="#d6d0c4",
    )
    sb = ttk.Scrollbar(log_wrap, command=log_txt.yview)
    log_txt.configure(yscrollcommand=sb.set)
    log_txt.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")
    log_txt.tag_configure("ok", foreground="#157347")
    log_txt.tag_configure("err", foreground="#a62639")

    btns = ttk.Frame(root)
    btns.pack(fill="x", padx=14, pady=(0, 12))

    state: dict = {"running": False, "out_dir": None, "html": None}
    q: queue.Queue = queue.Queue()

    def log(msg):
        q.put(("log", str(msg)))

    def drain():
        try:
            while True:
                kind, val = q.get_nowait()
                if kind == "log":
                    log_txt.insert("end", val + "\n")
                    log_txt.see("end")
                elif kind == "done":
                    state["running"] = False
                    state["out_dir"] = val["outDir"]
                    state["html"] = os.path.join(val["outDir"], "index.html")
                    bar.stop()
                    btn_run.configure(state="normal", text="开始打包")
                    btn_open.configure(state="normal")
                    btn_open_dir.configure(state="normal")
                    log_txt.insert("end", f"\n[完成] 产物目录：{val['outDir']}\n", "ok")
                    log_txt.see("end")
                elif kind == "fail":
                    state["running"] = False
                    bar.stop()
                    btn_run.configure(state="normal", text="开始打包")
                    log_txt.insert("end", f"\n[失败] {val}\n", "err")
                    log_txt.see("end")
                    messagebox.showerror("打包失败", str(val))
        except queue.Empty:
            pass
        root.after(100, drain)

    def start():
        if state["running"]:
            return
        src = src_var.get().strip().strip('"')
        if not src:
            messagebox.showwarning("提示", "请先选择 .chm 文件或已解包目录。")
            return
        if not os.path.exists(src):
            messagebox.showwarning("提示", f"路径不存在：\n{src}")
            return
        out = out_var.get().strip().strip('"') or default_outdir(src)
        out_var.set(out)

        if os.path.isdir(out) and os.listdir(out):
            if not messagebox.askyesno("覆盖确认", f"输出目录非空，将被清空重建：\n{out}\n\n是否继续？"):
                return

        sel_preset = preset_var.get()
        if sel_preset == "不使用预设":
            # Signal explicit empty/no preset? build_book uses None for auto-preset;
            # pass a sentinel or check below. Let's handle cleanly:
            chosen_preset = "__NONE__"
        elif sel_preset == "自动匹配预设":
            chosen_preset = None
        else:
            chosen_preset = preset_map.get(sel_preset, sel_preset)

        is_dir = os.path.isdir(src)
        custom_title = title_var.get().strip() or None
        want_zip = bool(zip_var.get())
        want_open = bool(open_var.get())

        state["running"] = True
        log_txt.delete("1.0", "end")
        btn_run.configure(state="disabled", text="打包中…")
        btn_open.configure(state="disabled")
        btn_open_dir.configure(state="disabled")
        bar.start(12)

        def work():
            try:
                kwargs = dict(
                    source_path=src,
                    out_dir=out,
                    title=custom_title,
                    is_dir=is_dir,
                    make_zip=want_zip,
                    log=log,
                )
                if chosen_preset == "__NONE__":
                    kwargs["preset_path"] = None
                    kwargs["auto_preset"] = False
                else:
                    kwargs["preset_path"] = chosen_preset
                res = build_fn(**kwargs)
                q.put(("done", res))
                if want_open:
                    try:
                        open_reader_html(os.path.join(res["outDir"], "index.html"))
                    except Exception as oe:
                        log(f"自动打开浏览器失败：{oe}")
            except Exception as exc:
                q.put(("fail", str(exc)))

        threading.Thread(target=work, daemon=True).start()

    def do_open():
        if state["html"] and os.path.isfile(state["html"]):
            open_reader_html(state["html"])

    def do_open_dir():
        if state["out_dir"] and os.path.isdir(state["out_dir"]):
            if hasattr(os, "startfile"):
                os.startfile(state["out_dir"])

    btn_run = ttk.Button(btns, text="开始打包", command=start)
    btn_run.pack(side="left")
    btn_open = ttk.Button(btns, text="打开阅读器", command=do_open, state="disabled")
    btn_open.pack(side="left", padx=8)
    btn_open_dir = ttk.Button(btns, text="打开输出目录", command=do_open_dir, state="disabled")
    btn_open_dir.pack(side="left")
    ttk.Label(btns, text="提示：也可直接把 .chm 拖到 CHM打包工具.bat 上", foreground="#6b7280").pack(side="right")

    if initial_source:
        log_txt.insert("end", f"已载入源路径：{initial_source}\n")
    if auto_start and initial_source:
        root.after(250, start)

    drain()
    root.mainloop()
