# -*- coding: utf-8 -*-
"""Source tier classification and priority preset application."""
from __future__ import annotations

import json
import os
import re

DEFAULT_TIERS = [
    ("core", 2.0, ["核心规则", "玩家手册", "城主指南", "怪物图鉴", "规则书", "core"]),
    ("thirdparty", 0.35, ["第三方", "合作方", "杂项", "ua", "破解奥秘", "儿童", "食谱", "线上发布"]),
    ("module", 0.55, ["模组", "冒险模组", "战役模组"]),
    (
        "setting",
        1.0,
        [
            "战役设定", "设定集", "设定", "艾伯伦", "拉尼卡", "剑湾", "荒洲", "塞洛斯",
            "鸦阁", "斯翠海文", "龙枪", "星界", "位面", "瓦罗", "魔邓肯的众敌", "耀光城", "印记城", "莫提",
        ],
    ),
    ("reference", 1.15, ["速查", "对照", "贤者谏言", "faq", "写在前面", "更新日志"]),
    ("supplement", 1.4, ["规则扩展", "扩展", "补充", "宝库", "坩埚", "万象", "巨献", "指南"]),
]


def classify_source(source: dict) -> tuple[str, float]:
    """Heuristically assign (tier, default_weight) for any TRPG CHM source."""
    text = f"{source.get('group', '')} {source.get('name', '')} {source.get('rawName', '')}".lower()
    for tier, weight, keywords in DEFAULT_TIERS:
        for kw in keywords:
            if kw in text:
                return tier, weight
    return "general", 1.0


def load_preset(preset_path: str | None) -> dict | None:
    if not preset_path or not os.path.isfile(preset_path):
        return None
    with open(preset_path, "r", encoding="utf-8") as f:
        return json.load(f)


def maybe_auto_preset(title: str, sources: list[dict], presets_dir: str) -> dict | None:
    """Auto-detect built-in preset (e.g. dnd5e) if book title/sources match."""
    joined = (title + " " + " ".join(s.get("name", "") for s in sources)).lower()
    if any(k in joined for k in ("5e", "玩家手册", "城主指南", "怪物图鉴")):
        cand = os.path.join(presets_dir, "dnd5e.json")
        return load_preset(cand)
    return None


def _match_rule(source: dict, rule: dict, allow_tier_match: bool = False) -> bool:
    has_pattern = False
    for field in ("name", "group", "rawName"):
        pat = rule.get(f"{field}_regex")
        if pat:
            has_pattern = True
            if re.search(pat, source.get(field, ""), re.I):
                return True
        sub = rule.get(f"{field}_contains")
        if sub:
            has_pattern = True
            if sub.lower() in source.get(field, "").lower():
                return True
    if not has_pattern and allow_tier_match:
        tier_eq = rule.get("match_tier") or rule.get("tier")
        if tier_eq and source.get("tier") == tier_eq:
            return True
    return False


def apply_priority(sources: list[dict], preset: dict | None = None) -> tuple[list[dict], list[dict]]:
    """Assign tier/weight to sources and return (enriched_sources, profiles)."""
    for s in sources:
        tier, weight = classify_source(s)
        s["tier"] = tier
        s["weight"] = weight

    if preset:
        for rule in preset.get("rules", []):
            for s in sources:
                if _match_rule(s, rule, allow_tier_match=False):
                    if "tier" in rule:
                        s["tier"] = rule["tier"]
                    if "weight" in rule:
                        s["weight"] = float(rule["weight"])

    profiles: list[dict] = []
    if preset and preset.get("profiles"):
        for prof in preset["profiles"]:
            weights = {}
            muted = []
            for s in sources:
                w = s["weight"]
                is_muted = False
                for ov in prof.get("overrides", []):
                    if _match_rule(s, ov, allow_tier_match=True):
                        if ov.get("muted"):
                            is_muted = True
                            w = 0.0
                        elif "weight" in ov:
                            w = float(ov["weight"])
                            is_muted = False
                weights[str(s["id"])] = round(w, 2)
                if is_muted:
                    muted.append(s["id"])
            profiles.append(
                {
                    "id": prof["id"],
                    "label": prof["label"],
                    "desc": prof.get("desc", ""),
                    "weights": weights,
                    "muted": muted,
                }
            )
    else:
        profiles.append(
            {
                "id": "default",
                "label": "默认优先级",
                "desc": "按目录结构自动分级",
                "weights": {str(s["id"]): round(s["weight"], 2) for s in sources},
                "muted": [],
            }
        )
        profiles.append(
            {
                "id": "equal",
                "label": "全部均等",
                "desc": "所有分卷权重设为 1.0",
                "weights": {str(s["id"]): 1.0 for s in sources},
                "muted": [],
            }
        )

    return sources, profiles
