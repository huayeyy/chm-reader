# -*- coding: utf-8 -*-
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from build import build_book


class TestPipeline(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="chm_pipe_test_")
        self.pages = os.path.join(self.tmp, "pages")
        self.out = os.path.join(self.tmp, "out")
        os.makedirs(os.path.join(self.pages, "核心"), exist_ok=True)
        os.makedirs(os.path.join(self.pages, "第三方"), exist_ok=True)
        os.makedirs(os.path.join(self.pages, "pic"), exist_ok=True)

        # Dummy 1x1 PNG
        with open(os.path.join(self.pages, "pic", "dot.png"), "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde")

        with open(os.path.join(self.pages, "分隔符.htm"), "w", encoding="utf-8") as f:
            f.write("<html><body><hr></body></html>")
        with open(os.path.join(self.pages, "核心", "法术 列表.html"), "w", encoding="utf-8") as f:
            f.write(
                '<html><head><title>法术</title></head><body>'
                '<h4 id="Fireball">火球术｜Fireball</h4>'
                '<p>造成8d6火焰伤害。<img src="../pic/dot.png" alt="dot"></p>'
                '</body></html>'
            )
        with open(os.path.join(self.pages, "第三方", "关于第三方.htm"), "w", encoding="utf-8") as f:
            f.write("<html><body><p>第三方说明</p></body></html>")
        with open(os.path.join(self.pages, "第三方", "火球扩展.htm"), "w", encoding="utf-8") as f:
            f.write("<html><body><h3>火球术变体</h3><p>来自第三方扩展。</p></body></html>")

        hhc = """<!DOCTYPE HTML PUBLIC "-//IETF//DTD HTML//EN"><HTML><BODY><UL>
        <LI><OBJECT type="text/sitemap"><param name="Name" value="——核心规则——"><param name="Local" value="分隔符.htm"></OBJECT>
        <LI><OBJECT type="text/sitemap"><param name="Name" value="玩家手册2024"></OBJECT>
        <UL>
          <LI><OBJECT type="text/sitemap"><param name="Name" value="法术列表"><param name="Local" value="%E6%A0%B8%E5%BF%83/%E6%B3%95%E6%9C%AF%20%E5%88%97%E8%A1%A8.html"></OBJECT>
        </UL>
        <LI><OBJECT type="text/sitemap"><param name="Name" value="——规则扩展——"><param name="Local" value="分隔符.htm"></OBJECT>
        <LI><OBJECT type="text/sitemap"><param name="Name" value="合作方资源："><param name="Local" value="第三方/关于第三方.htm"></OBJECT>
        <UL>
          <LI><OBJECT type="text/sitemap"><param name="Name" value="扩展火球"><param name="Local" value="第三方/火球扩展.htm"></OBJECT>
        </UL>
        <LI><OBJECT type="text/sitemap"><param name="Name" value="——其余杂项——"><param name="Local" value="分隔符.htm"></OBJECT>
        <LI><OBJECT type="text/sitemap"><param name="Name" value="合作方资源："><param name="Local" value="第三方/关于第三方.htm"></OBJECT>
        </UL></BODY></HTML>"""
        with open(os.path.join(self.pages, "测试规则书.hhc"), "w", encoding="gb18030") as f:
            f.write(hhc)

        hhk = """<!DOCTYPE HTML PUBLIC "-//IETF//DTD HTML//EN"><HTML><BODY><UL>
        <LI><OBJECT type="text/sitemap">
          <param name="Name" value="核心\\火球别名">
          <param name="Local" value="%E6%A0%B8%E5%BF%83/%E6%B3%95%E6%9C%AF%20%E5%88%97%E8%A1%A8.html#Fireball">
        </OBJECT>
        </UL></BODY></HTML>"""
        with open(os.path.join(self.pages, "测试规则书.hhk"), "w", encoding="gb18030") as f:
            f.write(hhk)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_end_to_end_dir_build(self):
        stats = build_book(self.pages, out_dir=self.out, is_dir=True, make_zip=True, log=lambda *_a: None)
        self.assertGreaterEqual(stats["pages"], 4)
        self.assertTrue(os.path.isfile(os.path.join(self.out, "index.html")))
        self.assertTrue(os.path.isfile(os.path.join(self.out, "app.css")))
        self.assertTrue(os.path.isfile(os.path.join(self.out, "app.js")))
        self.assertTrue(os.path.isfile(os.path.join(self.out, "data", "meta.js")))
        self.assertTrue(os.path.isfile(os.path.join(self.out, "data", "p", "000.js")))
        self.assertTrue(os.path.isfile(os.path.join(self.out, "data", "idx", "00.js")))
        self.assertTrue(os.path.isfile(os.path.join(self.out, "sw.js")))
        self.assertTrue(os.path.isfile(os.path.join(self.out, "manifest.json")))

        # Check .bat is pure ASCII with CRLF
        with open(os.path.join(self.out, "打开阅读器.bat"), "rb") as f:
            bat_bytes = f.read()
        bat_bytes.decode("ascii")
        self.assertIn(b"\r\n", bat_bytes)

        # Parse meta.js payload and verify duplicate source disambiguation + HHK
        with open(os.path.join(self.out, "data", "meta.js"), "r", encoding="utf-8") as f:
            meta_raw = f.read()
        self.assertTrue(meta_raw.startswith("window.__CHM_META("))
        meta = json.loads(meta_raw[len("window.__CHM_META("):-2])
        src_names = [s["name"] for s in meta["sources"]]
        self.assertEqual(len(src_names), len(set(src_names)))
        self.assertIn("火球别名", [h[0] for h in meta["hhk"]])

        # Verify asset copied and zip created
        self.assertEqual(stats["assetCount"], 1)
        self.assertTrue(os.path.isfile(stats["zipPath"]))
        with zipfile.ZipFile(stats["zipPath"], "r") as zf:
            self.assertTrue(any(n.endswith("index.html") for n in zf.namelist()))

        # Verify refactored JS modules bundled in app.js & new Direction B HTML shell
        with open(os.path.join(self.out, "app.js"), "r", encoding="utf-8") as f:
            app_js = f.read()
        for mod in ("tabs.js", "search-ui.js", "ui.js", "main.js"):
            self.assertIn(f"/* === {mod} === */", app_js)

        with open(os.path.join(self.out, "index.html"), "r", encoding="utf-8") as f:
            idx_html = f.read()
        for elem_id in ("searchModeChip", "aaPopover", "bookmarksDrawer", "mobileDock"):
            self.assertIn(elem_id, idx_html)

    def test_gui_module_and_bat_launcher(self):
        import builder.gui as gui_mod
        self.assertTrue(callable(gui_mod.run_gui))
        bat_path = os.path.join(ROOT, "CHM打包工具.bat")
        self.assertTrue(os.path.isfile(bat_path))
        with open(bat_path, "rb") as f:
            bat_bytes = f.read()
        bat_bytes.decode("ascii")
        self.assertIn(b"\r\n", bat_bytes)
        self.assertIn(b"build.py", bat_bytes)


if __name__ == "__main__":
    unittest.main()
