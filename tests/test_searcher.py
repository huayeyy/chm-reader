# -*- coding: utf-8 -*-
"""Unit and integration tests for PF external search (extractor, SQLite FTS5, CLI, HTTP API)."""
from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import urlopen

from searcher.db import PFSearchEngine, build_pf_index, format_disambiguated_labels, format_plain_text
from searcher.pf_extractor import extract_pf_entries, split_pf_title
from searcher.server import create_server


SAMPLE_ITEM_PAGE = """
<div class="table-wrap"><table><tbody>
  <tr><td><p>挥发蒸馏丸VOLATILE VAPORIZER-1环</p></td><td><p>2,200</p></td><td><p>UE</p></td></tr>
  <tr><td><p>挥发蒸馏丸VOLATILE VAPORIZER-2环</p></td><td><p>3,000</p></td><td><p>UE</p></td></tr>
</tbody></table></div>
<p><b>挥发蒸馏丸VOLATILE VAPORIZER<br></b>灵氲：微弱变化系 施法者等级：4<br>价格：1环-2200gp 2环-3000gp 3环-3800gp 重量：-<br>配套的石灰绿药丸不能食用，不过可以将药水化为蒸汽，以供多人使用。<br>制造条件：制造奇物、炼金反刍alchemical allocation（APG）<br>制造成本：1环-1100gp 2环-1500gp 3环-1900gp<br><br>
<b>凶猛战纹颜料WAR PAINT OF THE TERRIBLE VISAGE<br></b>灵氲：微弱死灵系 施法者等级：1<br>价格：100gp 重量：-<br>这一套潮湿、油腻的纹彩足够画满脸部。</p>
"""

SAMPLE_PLAIN_ITEM_PAGE = """
<p>盔甲特殊附魔：<br><br>嗜血 BLOODTHIRSTY<br>价格：+2；灵氲：中等附魔系<br>施法者等级：7级；重量：-<br>嗜血铠甲在造成伤害后提升AC加值。<br>制造成本：+2加值<br><br>无处藏身护符 Amulet of inescapable location<br>灵氲：中等防护系，施法者等级10<br>装备位置：颈部，重量1/2磅<br>这枚护符会暴露穿戴者的行踪。</p>
"""

SAMPLE_SPELL_PAGE = """
<p><b><span id="spell-fireball" class="anc-mark"></span>火球术 (Fireball)</b></p>
<div class="table-wrap"><table><tbody><tr><td>
  <p><b>学派</b> 塑能系 [火]</p>
  <p><b>环位</b> 术士/法师 3</p>
  <p><b>施法时间</b> 标准动作</p>
</td></tr></tbody></table></div>
<p>火球术会造成一团带着低鸣的火焰爆炸，造成每CL 1d6点火焰伤害。</p>
<p><b><span id="spell-flame-arrow" class="anc-mark"></span>火焰箭 (Flame Arrow)</b></p>
<div class="table-wrap"><table><tbody><tr><td>
  <p><b>学派</b> 变化系 [火]</p>
  <p><b>环位</b> 术士/法师 3</p>
</td></tr></tbody></table></div>
<p>将箭矢变为燃烧的火焰箭。</p>
"""

SAMPLE_FEAT_PAGE = """
<p><b><span id="feat-power-attack" class="anc-mark"></span>猛力攻击（Power Attack）〔战斗〕</b></p>
<p>先决条件：力量13，BAB +1。</p>
<p>专长效果：承受命中减值以换取近战伤害加值。</p>
"""


SAMPLE_ITEM_FOLLOWED_BY_DRUG_AND_SECTION = """
<p><b>【PFS】末日荒原之烛 (Candle of Abaddon)</b><br>
灵氲：强烈死灵系[邪恶]；施法者等级：13级<br>
栏位：无；价格：9,000GP；重量：1磅<br>
描述：<br>
由一种淡色乳绿的蜡制成了一群尖叫灵魂形状。<br>
制造条件：制造奇物，亵渎术<br>
制造成本：4,500GP<br><br>
<b>邪魔之种 (Deamon Seed)</b><br>
类型：摄入或吸入毒品<br>
成瘾性：高级 (major)，强韧DC 20<br>
价格：1,000 GP<br>
效果：1小时，对豁免和技能检定+1d4点亵渎加值。<br>
伤害：15%几率持续1小时目盲。<br>
虽然大多常被邪魔所使用，但这种被称为邪魔之种的魔法毒品已经在跨位面的一个集市被发现了。</p>
<p><b>小型人偶（Poppet, Small）</b><br>
灵氲：微弱变化系；施法者等级：1<br>
价格：220gp；重量：5磅<br>
这是一只小型构装人偶。<br>
制造成本：110gp<br>
<b>人偶变体（Poppet Variants）</b><br>
以下是一些可选变体规则。</p>
"""


class TestPFExtractor(unittest.TestCase):
    def test_split_pf_title_variants(self):
        self.assertEqual(split_pf_title("挥发蒸馏丸VOLATILE VAPORIZER"), ("挥发蒸馏丸", "VOLATILE VAPORIZER"))
        self.assertEqual(split_pf_title("火球术 (Fireball)"), ("火球术", "Fireball"))
        self.assertEqual(
            split_pf_title("【PFS】熵与秩之戒（Ring of Entropy and Order）"),
            ("熵与秩之戒", "Ring of Entropy and Order"),
        )
        self.assertEqual(split_pf_title("猛力攻击（Power Attack）〔战斗〕"), ("猛力攻击", "Power Attack"))
        self.assertEqual(
            split_pf_title("次级次元袋（Bag of Holding, Minor）出自再探经典宝藏pg.8"),
            ("次级次元袋", "Bag of Holding, Minor"),
        )

    def test_extract_items_skips_summary_table(self):
        entries = extract_pf_entries(
            pid=672,
            html_str=SAMPLE_ITEM_PAGE,
            page_title="无位置",
            page_group="按书目 / 核心书籍（Core Books） / PZO1123 极限装备 / 奇物",
            source_name="按书目",
        )
        items = [e for e in entries if e["type"] == "item"]
        self.assertEqual(len(items), 2)
        v = items[0]
        self.assertEqual(v["name_zh"], "挥发蒸馏丸")
        self.assertEqual(v["name_en"], "VOLATILE VAPORIZER")
        self.assertIn("灵氲：微弱变化系 施法者等级：4", v["body"])
        self.assertIn("配套的石灰绿药丸不能食用", v["body"])
        self.assertNotIn("凶猛战纹颜料", v["body"])

    def test_extract_plain_text_items(self):
        entries = extract_pf_entries(
            pid=847,
            html_str=SAMPLE_PLAIN_ITEM_PAGE,
            page_title="盔甲特殊附魔",
            page_group="按书目 / 玩者手册 / 魔法物品",
            source_name="按书目",
        )
        items = [e for e in entries if e["type"] == "item"]
        self.assertEqual([i["name_zh"] for i in items], ["嗜血", "无处藏身护符"])

    def test_post_craft_boundary_and_drug_extraction(self):
        entries = extract_pf_entries(
            pid=545,
            html_str=SAMPLE_ITEM_FOLLOWED_BY_DRUG_AND_SECTION,
            page_title="新物品",
            page_group="按书目 / 核心书籍（Core Books） / 位面冒险 / 新物品",
            source_name="按书目",
        )
        items = [e for e in entries if e["type"] == "item"]
        self.assertEqual([i["name_zh"] for i in items], ["末日荒原之烛", "邪魔之种", "小型人偶"])
        self.assertNotIn("邪魔之种", items[0]["body"])
        self.assertTrue(items[0]["body"].endswith("制造成本：4,500GP"))
        self.assertIn("类型：摄入或吸入毒品", items[1]["body"])
        self.assertNotIn("小型人偶", items[1]["body"])
        self.assertNotIn("人偶变体", items[2]["body"])
        self.assertTrue(items[2]["body"].endswith("制造成本：110gp"))

    def test_extract_spells_and_feats(self):
        sp_entries = extract_pf_entries(
            pid=49,
            html_str=SAMPLE_SPELL_PAGE,
            page_title="CRB",
            page_group="按书目 / 核心书籍（Core Books） / 法术",
            source_name="按书目",
            hhk_by_anchor={"spell-fireball": ["火球术", "Fireball", "CRB", "page_49.html"]},
        )
        spells = [e for e in sp_entries if e["type"] == "spell"]
        self.assertEqual([s["name_zh"] for s in spells], ["火球术", "火焰箭"])
        self.assertIn("学派 塑能系 [火]", spells[0]["body"])
        self.assertNotIn("火焰箭", spells[0]["body"])
        self.assertEqual(spells[0]["aliases"], [])  # CRB / page_49.html noise filtered out

        ft_entries = extract_pf_entries(
            pid=99,
            html_str=SAMPLE_FEAT_PAGE,
            page_title="战斗专长",
            page_group="按书目 / 核心书籍（Core Books） / 专长",
            source_name="按书目",
        )
        feats = [e for e in ft_entries if e["type"] == "feat"]
        self.assertEqual(len(feats), 1)
        self.assertEqual(feats[0]["name_zh"], "猛力攻击")
        self.assertEqual(feats[0]["name_en"], "Power Attack")


class TestPFSearchAndHTTP(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.reader_dir = os.path.join(self.tmp.name, "mock_pf_reader")
        os.makedirs(os.path.join(self.reader_dir, "data", "p"), exist_ok=True)
        meta = {
            "v": 1,
            "book": "Mock Pathfinder",
            "home": 0,
            "shardCount": 1,
            "pageChunkCount": 1,
            "sources": [{"id": 0, "name": "按书目", "tier": "core", "weight": 2.0}],
            "profiles": [],
            "pages": [
                [0, 0, "无位置", "按书目 / 核心书籍（Core Books） / 极限装备 / 奇物", "p0.html"],
                [0, 0, "CRB", "按书目 / 核心书籍（Core Books） / 法术", "p1.html"],
                [0, 0, "战斗专长", "按书目 / 核心书籍（Core Books） / 专长", "p2.html"],
                [0, 0, "挥发蒸馏丸速查表", "按类别 / 速查", "p3.html"],
            ],
            "sections": [],
            "hhk": [["火球术", 1, "spell-fireball"]],
            "toc": [],
        }
        with open(os.path.join(self.reader_dir, "data", "meta.js"), "w", encoding="utf-8") as f:
            f.write(f"window.__CHM_META({json.dumps(meta, ensure_ascii=False)});")

        chunk0 = {
            "0": SAMPLE_ITEM_PAGE,
            "1": SAMPLE_SPELL_PAGE,
            "2": SAMPLE_FEAT_PAGE,
            "3": "<p>挥发蒸馏丸是一份速查表条目，不含详情。</p>",
        }
        with open(os.path.join(self.reader_dir, "data", "p", "000.js"), "w", encoding="utf-8") as f:
            f.write(f"window.__CHM_P(0,{json.dumps(chunk0, ensure_ascii=False)});")

        self.db_path = os.path.join(self.tmp.name, "pf.db")
        build_pf_index(self.reader_dir, self.db_path, log=lambda *a, **k: None)
        self.engine = PFSearchEngine(self.db_path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_item_detail_outranks_index_page(self):
        hits = self.engine.search("挥发蒸馏丸", entry_type="auto", limit=3)
        self.assertGreaterEqual(len(hits), 1)
        self.assertEqual(hits[0]["type"], "item")
        self.assertEqual(hits[0]["name_zh"], "挥发蒸馏丸")
        txt = format_plain_text("挥发蒸馏丸", hits, limit=1)
        self.assertTrue(txt.startswith("挥发蒸馏丸VOLATILE VAPORIZER\n灵氲：微弱变化系 施法者等级：4"))

    def test_english_and_body_search(self):
        h_en = self.engine.search("volatile vaporizer", limit=1)
        self.assertEqual(h_en[0]["name_zh"], "挥发蒸馏丸")
        h_body = self.engine.search("药水化为蒸汽", limit=1)
        self.assertEqual(h_body[0]["name_zh"], "挥发蒸馏丸")
        h_sp = self.engine.search("fireball", limit=1)
        self.assertEqual(h_sp[0]["type"], "spell")
        self.assertEqual(h_sp[0]["name_zh"], "火球术")

    def test_type_filter(self):
        only_spells = self.engine.search("火", entry_type="spell", limit=5)
        self.assertTrue(all(h["type"] == "spell" for h in only_spells))
        only_feats = self.engine.search("猛力攻击", entry_type="feat", limit=5)
        self.assertEqual(len(only_feats), 1)
        self.assertEqual(only_feats[0]["name_zh"], "猛力攻击")

    def test_smart_anti_spam_and_dynamic_disambiguation(self):
        # Ambiguous query "火" hits both 火球术 and 火焰箭 (no exact match) -> compact list, not full wall of text
        hits_ambig = self.engine.search("火", entry_type="spell", limit=10)
        txt_ambig = format_plain_text("火", hits_ambig, limit=1, mode="smart")
        self.assertIn("查到 2 个相关词条", txt_ambig)
        self.assertIn("[法术] 火球术", txt_ambig)
        self.assertIn("[法术] 火焰箭", txt_ambig)
        # Non-colliding names stay clean without parens
        self.assertNotIn("Fireball", txt_ambig)

        # Forced detail mode still expands top hit
        txt_detail = format_plain_text("火", hits_ambig, limit=1, mode="detail")
        self.assertIn("学派 ", txt_detail)
        self.assertNotIn("查到 2 个相关词条", txt_detail)

        # Exact match "火球术" expands detail directly even if other hits exist
        hits_exact = self.engine.search("火球术", entry_type="auto", limit=10)
        txt_exact = format_plain_text("火球术", hits_exact, limit=1, mode="smart")
        self.assertTrue(txt_exact.startswith("火球术 (Fireball)"))

        # Dynamic disambiguation: distinct English names vs same English name across two books
        mock_items = [
            {"type_label": "物品", "name_zh": "独特道具", "name_en": "Unique", "title": "独特道具", "page_group": "PZO1123 极限装备（UE）", "page_title": "奇物"},
            {"type_label": "法术", "name_zh": "同名法术", "name_en": "Alpha Spell", "title": "同名法术", "page_group": "PZO1110 核心规则书（CRB）", "page_title": "CRB"},
            {"type_label": "法术", "name_zh": "同名法术", "name_en": "Beta Spell", "title": "同名法术", "page_group": "PZO1117 极限魔法（UM）", "page_title": "UM"},
            {"type_label": "物品", "name_zh": "炼金油膏", "name_en": "Alchemical Grease", "title": "炼金油膏", "page_group": "按书目 / PZO1123 极限装备（Ultimate Equipment）", "page_title": "炼金"},
            {"type_label": "物品", "name_zh": "炼金油膏", "name_en": "Alchemical Grease", "title": "炼金油膏", "page_group": "按书目 / PZO9410 冒险者的军械库（AA）", "page_title": "装备"},
        ]
        labels = format_disambiguated_labels(mock_items)
        self.assertEqual(labels[0], "[物品] 独特道具")
        self.assertEqual(labels[1], "[法术] 同名法术（Alpha Spell）")
        self.assertEqual(labels[2], "[法术] 同名法术（Beta Spell）")
        self.assertEqual(labels[3], "[物品] 炼金油膏（极限装备）")
        self.assertEqual(labels[4], "[物品] 炼金油膏（冒险者的军械库）")

    def test_http_api_endpoints(self):
        srv = create_server(self.db_path, host="127.0.0.1", port=0)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            # Plain text default
            with urlopen(f"http://127.0.0.1:{port}/search?q={quote('挥发蒸馏丸')}") as resp:
                self.assertEqual(resp.status, 200)
                self.assertIn("text/plain", resp.headers["Content-Type"])
                body = resp.read().decode("utf-8")
                self.assertIn("挥发蒸馏丸VOLATILE VAPORIZER", body)
                self.assertIn("灵氲：微弱变化系 施法者等级：4", body)

            # JSON format
            with urlopen(f"http://127.0.0.1:{port}/search?q={quote('火球术')}&format=json") as resp:
                data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(data["count"], 1)
                self.assertEqual(data["results"][0]["type"], "spell")
                self.assertEqual(data["results"][0]["name_zh"], "火球术")

            # Health endpoint
            with urlopen(f"http://127.0.0.1:{port}/health") as resp:
                h = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(h["status"], "ok")
                self.assertEqual(h["counts"]["item"], 2)

            # Missing q -> 400
            with self.assertRaises(HTTPError) as ctx:
                urlopen(f"http://127.0.0.1:{port}/search")
            self.assertEqual(ctx.exception.code, 400)
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
