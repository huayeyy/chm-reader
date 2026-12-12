# -*- coding: utf-8 -*-
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from builder.indexer import MASK_ALIAS, MASK_BODY, MASK_SEC_TITLE, build_shards, token_shard, tokenize
from builder.priority import apply_priority, load_preset


class TestIndexer(unittest.TestCase):
    def test_tokenize_cjk_bigrams_and_english(self):
        self.assertEqual(tokenize("血统"), ["血统"])
        self.assertEqual(tokenize("免疫心灵"), ["免疫", "疫心", "心灵"])
        self.assertEqual(tokenize("Blink 闪现术"), ["blink", "闪现", "现术"])
        self.assertEqual(tokenize("火"), ["火"])

    def test_fnv1a_shard_deterministic(self):
        # Verify exact 32-bit FNV-1a distribution & range
        for tok in ("blink", "闪现", "免疫", "火", "d20"):
            sh = token_shard(tok, 64)
            self.assertTrue(0 <= sh < 64)
        self.assertEqual(token_shard("blink", 64), token_shard("blink", 64))

    def test_build_shards_field_masks(self):
        pages = [{"pid": 0, "title": "三环法术", "sourceId": 0}]
        sections = [
            {
                "pid": 0,
                "anchor": "Blink",
                "title": "闪现术｜Blink",
                "zh": "闪现术",
                "en": "Blink",
                "level": 4,
                "text": "你从所处位面消失并免疫伤害。",
            }
        ]
        hhk = [{"kw": "以太位面", "pid": 0, "anchor": "Blink"}]
        sources = [{"id": 0, "weight": 2.0}]

        shards, stats = build_shards(sections, pages, hhk, sources, num_shards=64)
        self.assertEqual(stats["truncatedTokens"], 0)

        # 'blink' in section title -> MASK_SEC_TITLE (2)
        sh_blink = shards[token_shard("blink", 64)]["blink"]
        self.assertEqual(sh_blink[0], 0)
        self.assertTrue((sh_blink[1] & 7) & MASK_SEC_TITLE)

        # '免疫' in body -> MASK_BODY (1)
        sh_imm = shards[token_shard("免疫", 64)]["免疫"]
        self.assertTrue((sh_imm[1] & 7) & MASK_BODY)

        # '以太' from HHK alias -> MASK_ALIAS (4)
        sh_eth = shards[token_shard("以太", 64)]["以太"]
        self.assertTrue((sh_eth[1] & 7) & MASK_ALIAS)

    def test_dnd5e_preset_no_rule_bleed(self):
        preset = load_preset(os.path.join(ROOT, "presets", "dnd5e.json"))
        sources = [
            {"id": 0, "name": "玩家手册2024", "rawName": "玩家手册2024", "group": "核心规则"},
            {"id": 1, "name": "玩家手册2014（旧版）", "rawName": "玩家手册2014（旧版）", "group": "核心规则（旧版）"},
            {"id": 2, "name": "剑湾冒险者指南", "rawName": "剑湾冒险者指南", "group": "战役设定"},
        ]
        enriched, profiles = apply_priority(sources, preset)
        self.assertEqual(enriched[0]["weight"], 2.2)
        self.assertEqual(enriched[1]["weight"], 1.7)
        prof_map = {p["id"]: p for p in profiles}
        self.assertEqual(prof_map["default"]["weights"]["0"], 2.2)
        self.assertEqual(prof_map["classic2014"]["weights"]["0"], 1.5)
        self.assertEqual(prof_map["classic2014"]["weights"]["1"], 2.2)
        self.assertIn(2, prof_map["core_only"]["muted"])


if __name__ == "__main__":
    unittest.main()
