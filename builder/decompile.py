# -*- coding: utf-8 -*-
"""CHM decompilation via Windows hh.exe (with 7-Zip optional fallback)."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
import uuid

DOC_EXT = (".htm", ".html", ".xhtml", ".hhc", ".hhk", ".hhp")


def find_hh() -> str | None:
    """Locate Windows hh.exe."""
    cands = [
        os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "hh.exe"),
        r"C:\Windows\hh.exe",
    ]
    for p in cands:
        if os.path.exists(p):
            return p
    return None


def find_7z() -> str | None:
    """Locate 7z.exe if installed (optional fallback)."""
    for cand in (
        shutil.which("7z"),
        r"D:\Tools\7-Zip\7z.exe",
        r"C:\Program Files\7-Zip\7z.exe",
        r"C:\Program Files (x86)\7-Zip\7z.exe",
    ):
        if cand and os.path.exists(cand):
            return cand
    return None


def count_files(root: str) -> int:
    n = 0
    try:
        for _dp, _dn, fns in os.walk(root):
            n += len(fns)
    except OSError:
        pass
    return n


def count_docs(root: str) -> int:
    n = 0
    for _r, _d, fs in os.walk(root):
        for f in fs:
            if f.lower().endswith(DOC_EXT):
                n += 1
    return n


def _space_free_ancestor(path: str) -> str | None:
    p = os.path.abspath(path)
    while " " in p:
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent
    return p


def make_staging_dir(near: str) -> str:
    """Create a space-free temporary directory for hh.exe."""
    cands = []
    anc = _space_free_ancestor(near)
    if anc:
        cands.append(anc)
    tmp = tempfile.gettempdir()
    if tmp and " " not in tmp:
        cands.append(tmp)
    cands.append(os.path.splitdrive(os.path.abspath(near))[0] + os.sep)
    for base in cands:
        try:
            d = os.path.join(base, ".chm_reader_tmp_" + uuid.uuid4().hex[:8])
            os.makedirs(d)
            return d
        except OSError:
            continue
    raise RuntimeError("Cannot find a space-free staging directory")


def _decompile_with_hh(chm_path: str, out_dir: str, log, timeout: int) -> int:
    hh = find_hh()
    if not hh:
        raise RuntimeError("hh.exe not found")

    os.makedirs(out_dir, exist_ok=True)
    real_out = os.path.abspath(out_dir)
    stage = None
    try:
        src = os.path.abspath(chm_path)
        if " " in src:
            stage = make_staging_dir(os.path.dirname(src))
            safe_src = os.path.join(stage, "in.chm")
            try:
                os.symlink(src, safe_src)
                log("Source path contains spaces; using symlink staging for hh.exe.")
            except OSError:
                log("Source path contains spaces; copying CHM to space-free staging...")
                shutil.copy2(src, safe_src)
            src = safe_src

        log(f"Decompiling with hh.exe -> {real_out}")
        proc = subprocess.Popen(
            [hh, "-decompile", ".", src],
            cwd=real_out,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        t0 = time.time()
        tick = t0
        while True:
            try:
                proc.wait(timeout=1.0)
                break
            except subprocess.TimeoutExpired:
                pass
            now = time.time()
            if count_files(real_out) == 0 and now - t0 >= 120:
                proc.kill()
                raise RuntimeError("hh.exe produced 0 files within 120s")
            if now - t0 >= timeout:
                proc.kill()
                raise RuntimeError(f"hh.exe timed out after {timeout}s")
            if now - tick >= 3.0:
                tick = now
                log(f"  ... extracted {count_files(real_out)} files ({now - t0:.0f}s)")

        last, same = -1, 0
        while same < 2:
            time.sleep(0.4)
            cur = count_files(real_out)
            same = same + 1 if cur == last else 0
            last = cur

        if count_docs(real_out) == 0:
            raise RuntimeError("hh.exe extracted 0 HTML/HHC documents")
        return count_files(real_out)
    finally:
        if stage:
            for _ in range(8):
                try:
                    shutil.rmtree(stage)
                    break
                except OSError:
                    time.sleep(0.4)


def _decompile_with_7z(chm_path: str, out_dir: str, log) -> int:
    z7 = find_7z()
    if not z7:
        raise RuntimeError("7z.exe not found")
    os.makedirs(out_dir, exist_ok=True)
    log(f"Decompiling with 7-Zip fallback -> {out_dir}")
    res = subprocess.run(
        [z7, "x", "-y", f"-o{os.path.abspath(out_dir)}", os.path.abspath(chm_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if res.returncode != 0 or count_docs(out_dir) == 0:
        raise RuntimeError(f"7-Zip extraction failed (code={res.returncode})")
    return count_files(out_dir)


def decompile_chm(chm_path: str, out_dir: str, log=print, timeout: int = 3600) -> int:
    """Decompile a .chm file into out_dir using hh.exe, falling back to 7z if needed."""
    if not os.path.isfile(chm_path):
        raise FileNotFoundError(f"CHM file not found: {chm_path}")
    try:
        return _decompile_with_hh(chm_path, out_dir, log, timeout)
    except Exception as hh_err:
        if find_7z():
            log(f"hh.exe failed ({hh_err}); trying 7-Zip fallback...")
            return _decompile_with_7z(chm_path, out_dir, log)
        raise
