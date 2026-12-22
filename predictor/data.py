#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数据层：读取 JSONC 样本、物品表，并把原始记录整理成统一的样本结构。

本模块只负责“读入与规范化”，不做统计建模。
"""

from __future__ import annotations

import json
from pathlib import Path

COLORS = ["green", "blue", "purple", "golden", "red"]
PGR_COLORS = ["purple", "golden", "red"]
COLOR_ALIASES = {
    "green": "green",
    "blue": "blue",
    "purple": "purple",
    "golden": "golden",
    "gold": "golden",
    "red": "red",
}

# 数据来源的默认基础权重：OCR 采集的数据容易有识别错误，默认降权。
# 样本可以在原始 JSON 中通过 "source": "ocr" 或 "weight": 0.3 显式指定。
DEFAULT_SOURCE_WEIGHTS = {
    "manual": 1.0,
    "ocr": 0.5,
}


def load_jsonc(path: str):
    """读取 JSONC：支持 // 行注释和 /* */ 块注释，字符串内注释符号不受影响。"""
    text = Path(path).read_text(encoding="utf-8")
    out = []
    i = 0
    n = len(text)
    in_str = False
    escape = False

    while i < n:
        ch = text[i]

        if in_str:
            out.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            i += 1
            continue

        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
            continue

        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
            continue

        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
            continue

        out.append(ch)
        i += 1

    return json.loads("".join(out))


def price_value(price):
    """把 price 字段转为总价值；None 表示未知。"""
    if price is None:
        return None
    if isinstance(price, list):
        return sum(price)
    if isinstance(price, (int, float)):
        return price
    return None


def _price_list(price):
    """price 字段转成明细分价格列表；标量/未知返回空列表。"""
    if isinstance(price, list):
        return list(price)
    return []


def load_catalog(path: str):
    """读取 Items.json 中的物品列表。"""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return raw.get("items", [])


def build_catalog_stats(items):
    """把物品列表整理为按颜色分组的统计。

    返回结构：
        {color: {"prices": [...], "count": n, "mean": .., "median": ..,
                 "min": .., "max": ..}}
    """
    import statistics

    grouped = {color: [] for color in COLORS}
    for item in items or []:
        color = item.get("color")
        price = item.get("price")
        if color in grouped and price is not None:
            grouped[color].append(price)

    stats = {}
    for color, prices in grouped.items():
        if prices:
            stats[color] = {
                "prices": sorted(prices),
                "count": len(prices),
                "mean": statistics.mean(prices),
                "median": statistics.median(prices),
                "min": min(prices),
                "max": max(prices),
            }
        else:
            stats[color] = {
                "prices": [],
                "count": 0,
                "mean": None,
                "median": None,
                "min": None,
                "max": None,
            }
    return stats


def build_samples(raw_data, source_weights=None):
    """把 examples.jsonc 的原始数据整理为样本列表。

    新增字段：
        prices: 每个颜色显式列出的单价明细（没有则为空列表）。
        weight: 样本基础权重（原始数据的 weight/confidence 乘以来源权重）。
        source: 数据来源，默认 manual。
    """
    source_weights = source_weights if source_weights is not None else DEFAULT_SOURCE_WEIGHTS
    samples = []

    for index, raw in enumerate(raw_data.get("examples", [])):
        counts = {}
        values = {}
        prices = {}

        for color in COLORS:
            obj = raw.get(color, {}) or {}
            cnt = obj.get("count")
            price = obj.get("price")

            counts[color] = cnt
            values[color] = price_value(price)
            prices[color] = _price_list(price)

        total_obj = raw.get("total") or {}
        total_price = price_value(total_obj.get("price"))
        total_count = total_obj.get("count")

        pgr = raw.get("pgr")
        if pgr is None and all(counts.get(c) is not None for c in PGR_COLORS):
            pgr = sum(counts[c] for c in PGR_COLORS)

        source = raw.get("source", "manual")
        raw_weight = raw.get("weight", raw.get("confidence", 1.0))
        if raw_weight is None:
            raw_weight = 1.0
        try:
            raw_weight = float(raw_weight)
        except (TypeError, ValueError):
            raw_weight = 1.0
        base_weight = max(0.0, raw_weight) * float(source_weights.get(source, 1.0))

        samples.append({
            "index": index,
            "counts": counts,
            "values": values,
            "prices": prices,
            "pgr": pgr,
            "total_price": total_price,
            "total_count": total_count,
            "source": source,
            "weight": base_weight,
        })

    return samples
