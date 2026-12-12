# -*- coding: utf-8 -*-
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from builder.cleaner import clean_page, decode_html_bytes, split_bilingual


class TestCleaner(unittest.TestCase):
    def test_decode_gb2312_upgraded_to_gb18030(self):
        raw = b'<meta charset="gb2312"><p>' + "镕喆测试".encode("gb18030") + b"</p>"
        txt = decode_html_bytes(raw)
        self.assertIn("镕喆测试", txt)

    def test_split_bilingual(self):
        self.assertEqual(split_bilingual("活化死尸｜Animate Dead"), ("活化死尸", "Animate Dead"))
        self.assertEqual(split_bilingual("D20检定 D20 Test"), ("D20检定", "D20 Test"))
        self.assertEqual(split_bilingual("目盲Blinded"), ("目盲", "Blinded"))
        self.assertEqual(split_bilingual("獾Badger"), ("獾", "Badger"))
        self.assertEqual(split_bilingual("火球术（Fireball）"), ("火球术", "Fireball"))
        self.assertEqual(split_bilingual("Fireball"), ("", "Fireball"))

    def test_pseudo_heading_and_stat_block_exclusion(self):
        html_src = """
        <html><head><title>CR0</title></head><body>
        <P class=15><B><SPAN style="FONT-SIZE: 22pt; COLOR: rgb(192,0,0)">狒狒</SPAN></B><B><SPAN style="FONT-SIZE: 22pt; COLOR: rgb(192,0,0)">Baboon</SPAN></B></P>
        <P><B><SPAN style="FONT-SIZE: 8pt; COLOR: rgb(128,0,0)">护甲等级：</SPAN></B><B><SPAN style="FONT-SIZE: 8pt; COLOR: rgb(128,0,0)">12<BR>生命值：3（1d6）</SPAN></B></P>
        <P><STRONG><FONT color=#800000 size=4><BR>耳聋Deafened</FONT></STRONG></P>
        <UL><LI><DIV>耳聋的生物不能听音。</DIV></LI></UL>
        <P><STRONG><FONT color=#800000>D20检定 D20 Test<br></FONT></STRONG>D20检定包含游戏中最重要的三类D20掷骰。</P>
        </body></html>
        """.encode("utf-8")
        res = clean_page(html_src, "怪物/CR0.html", "CR0", {})
        titles = [s["title"] for s in res["sections"]]
        self.assertIn("狒狒Baboon", titles)
        self.assertIn("耳聋Deafened", titles)
        self.assertIn("D20检定 D20 Test", titles)
        self.assertFalse(any("护甲等级" in t for t in titles))
        self.assertIn('<h3 class="pseudo-h"', res["html"])
        self.assertIn("D20检定包含游戏中最重要的三类D20掷骰", res["html"])

    def test_winchm_and_links_and_table_wrap(self):
        html_src = """
        <html><body>
        <div id="winchm_template_top">NAV HEADER</div>
        <div id="winchm_template_content">
          <h4 id="Blink">闪现术｜Blink</h4>
          <p>见<a href="../状态.html#Blind">目盲</a>或<a href="missing.htm">不存在</a>或<a href="https://example.com">官网</a></p>
          <table bgcolor="#eee"><tr><td>1</td></tr></table>
        </div>
        <div id="winchm_template_footer">COPYRIGHT</div>
        </body></html>
        """.encode("utf-8")
        lookup = {"玩家手册/状态.html": 5, "玩家手册/状态.html".lower(): 5}
        res = clean_page(html_src, "玩家手册/魔法/3环.html", "3环", lookup)
        self.assertNotIn("NAV HEADER", res["html"])
        self.assertNotIn("COPYRIGHT", res["html"])
        self.assertIn('class="int-link"', res["html"])
        self.assertIn('data-pid="5"', res["html"])
        self.assertIn('data-anc="Blind"', res["html"])
        self.assertIn('class="dead-link"', res["html"])
        self.assertIn('class="ext-link"', res["html"])
        self.assertIn('<div class="table-wrap"><table>', res["html"])
        self.assertEqual(res["sections"][0]["zh"], "闪现术")
        self.assertEqual(res["sections"][0]["en"], "Blink")


if __name__ == "__main__":
    unittest.main()
