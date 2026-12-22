#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统计建模与估算层。

核心思路：
1. 数据清洗：用对数空间的中位数绝对偏差（MAD）识别伪造/异常样本，
   并按来源（manual/ocr）、未知价格比例、明细长度不一致等给予降权。
2. pgr 核加权：以 log(pgr) 距离做高斯核加权，让高 pgr 与低 pgr 的样本
   互不污染；核带宽越大，邻近样本范围越宽。
3. 蓝（gb）与 pgr 的制衡：blue 数量用同一核加权局部均值估计，
   pgr 升高时邻近样本的 blue 自然下降。
4. 单位均价：优先使用样本明细价格（经物品表校验），其次物品表均值，
   蓝色无明细时由 total 反推中位数。
5. 条件估算：在估计结果上施加 pgr、各色数量范围、各色均价约束，
   并给出区间、有效样本量（ESS）与可信度。
"""

from __future__ import annotations

import math
import statistics

from .data import COLORS, PGR_COLORS

DEFAULT_KERNEL_BW = 0.4
OUTLIER_Z = 3.5


# ---------------------------------------------------------------------------
# 数学工具
# ---------------------------------------------------------------------------

def _wmean(values, weights):
    total = sum(weights)
    if total <= 0:
        return 0.0
    return sum(v * w for v, w in zip(values, weights)) / total


def _wmedian(values, weights):
    """加权中位数：按值排序后取累计权重达到一半处的值。

    相对加权均值，中位数对个别极端样本（如高价红色物品）更稳健，
    留一法回测中数量 MAE 与总价 MAPE 均有改善。
    """
    pairs = sorted(zip(values, weights), key=lambda x: x[0])
    total = sum(w for _, w in pairs)
    if total <= 0:
        return 0.0
    acc = 0.0
    for value, weight in pairs:
        acc += weight
        if acc >= 0.5 * total:
            return value
    return pairs[-1][0]


def _wstd(values, weights, mean=None):
    total = sum(weights)
    if total <= 0:
        return 0.0
    if mean is None:
        mean = _wmean(values, weights)
    var = sum(w * (v - mean) ** 2 for v, w in zip(values, weights)) / total
    return math.sqrt(max(var, 0.0))


def _wquantile(values, weights, q):
    pairs = sorted(zip(values, weights), key=lambda x: x[0])
    total = sum(w for _, w in pairs)
    if total <= 0:
        return None
    acc = 0.0
    for v, w in pairs:
        acc += w
        if acc >= q * total:
            return v
    return pairs[-1][0]


def _log_mad_z(values):
    logs = [math.log(v) for v in values if v is not None and v > 0]
    if len(logs) < 3:
        return None
    center = statistics.median(logs)
    mad = statistics.median([abs(x - center) for x in logs])
    if mad <= 1e-12:
        return None
    return center, mad


def _outlier_z(values):
    """返回与 values 等长的稳健 z 值列表；无法判断时返回 None。"""
    stats = _log_mad_z(values)
    if stats is None:
        return None
    center, mad = stats
    out = []
    for v in values:
        if v is None or v <= 0:
            out.append(None)
        else:
            out.append(0.6745 * (math.log(v) - center) / mad)
    return out


def new_constraints():
    return {
        "pgr": None,
        "counts": {color: (None, None) for color in COLORS},
        "avgs": {color: None for color in COLORS},
    }


# ---------------------------------------------------------------------------
# 格式化与解析（CLI 复用）
# ---------------------------------------------------------------------------

def fmt_num(x, digits=2):
    if x is None:
        return "-"
    if isinstance(x, float):
        return f"{x:,.{digits}f}"
    return f"{x:,}"


def fmt_money(x):
    if x is None:
        return "-"
    return f"{x:,.0f}"


def fmt_weight(x):
    if x is None:
        return "-"
    return f"{x * 100:.1f}%"


def fmt_range(low, high):
    if low is None and high is None:
        return "-"
    if low is not None and high is not None:
        if low == high:
            return f"= {low}"
        return f"[{low}, {high}]"
    if low is not None:
        return f">= {low}"
    return f"<= {high}"


def parse_number(text):
    text = text.replace(",", "").strip()
    value = float(text)
    if value.is_integer():
        return int(value)
    return value


def make_range(op, value):
    if op == "<":
        return None, value - 1
    if op == "<=":
        return None, value
    if op == ">":
        return value + 1, None
    if op == ">=":
        return value, None
    if op == "=":
        return value, value
    raise ValueError(f"不支持的操作符: {op}")


def merge_ranges(old_low, old_high, new_low, new_high):
    lows = [x for x in (old_low, new_low) if x is not None]
    highs = [x for x in (old_high, new_high) if x is not None]
    low = max(lows) if lows else None
    high = min(highs) if highs else None
    return low, high


# ---------------------------------------------------------------------------
# 样本清洗与降权
# ---------------------------------------------------------------------------

def _catalog_set(catalog):
    if not catalog:
        return {}
    return {
        color: set((catalog.get(color) or {}).get("prices") or [])
        for color in COLORS
    }


def _catalog_mean(catalog, color):
    if not catalog:
        return None
    return (catalog.get(color) or {}).get("mean")


def classify_samples(samples, catalog=None):
    """给每个样本打分并降权。

    返回 (observations, excluded)：
      observations: 可用的样本副本，带 weight 字段（已综合降权）。
      excluded: 被剔除的样本摘要，用于解释。
    """
    catalog_set = _catalog_set(catalog)

    pgr_z = _outlier_z([s.get("pgr") for s in samples])

    total_count_values = []
    for s in samples:
        counts = s.get("counts") or {}
        total = None
        if all(counts.get(c) is not None for c in COLORS):
            total = sum(counts[c] for c in COLORS)
        total_count_values.append(total)
    total_z = _outlier_z(total_count_values)

    observations = []
    excluded = []

    for position, sample in enumerate(samples):
        index = sample.get("index", position)
        weight = float(sample.get("weight", 1.0) or 0.0)
        issues = []

        if weight <= 0:
            issues.append("权重为 0")
            excluded.append({"index": index, "pgr": sample.get("pgr"), "reason": "权重为 0"})
            continue

        z = pgr_z[position] if pgr_z else None
        if z is not None and abs(z) > OUTLIER_Z:
            issues.append(f"pgr 离群 (z={z:.2f})")
        zt = total_z[position] if total_z else None
        if zt is not None and abs(zt) > OUTLIER_Z:
            issues.append(f"总数离群 (z={zt:.2f})")

        if issues:
            excluded.append({
                "index": index,
                "pgr": sample.get("pgr"),
                "reason": "；".join(issues),
            })
            continue

        # 软降权：未知价格比例、明细长度不一致。两者只惩罚到 0.5 下限。
        penalty = 1.0
        prices = sample.get("prices") or {}
        counts = sample.get("counts") or {}
        for color in COLORS:
            listed = prices.get(color) or []
            cset = catalog_set.get(color) or set()
            if listed and cset:
                unknown = sum(1 for p in listed if p not in cset)
                if unknown:
                    penalty *= 1.0 - 0.5 * unknown / len(listed)
            cnt = counts.get(color)
            if listed and cnt is not None and len(listed) != cnt:
                penalty *= 0.8
        weight = max(weight * penalty, 0.05)

        obs = dict(sample)
        obs["weight"] = weight
        obs["penalty"] = penalty
        observations.append(obs)

    return observations, excluded


# ---------------------------------------------------------------------------
# 建模
# ---------------------------------------------------------------------------

def _estimate_unit_prices(observations, catalog):
    """返回 (unit_price, unit_price_source)。"""
    catalog_set = _catalog_set(catalog)
    unit_price = {}
    source = {}

    for color in COLORS:
        if color == "blue":
            candidates = []
            for s in observations:
                total_price = s.get("total_price")
                blue_count = (s.get("counts") or {}).get("blue")
                if total_price is None or not blue_count:
                    continue
                values = s.get("values") or {}
                purple = values.get("purple")
                golden = values.get("golden")
                red = values.get("red")
                if purple is None or golden is None or red is None:
                    continue
                known = purple + golden + red + (values.get("green") or 0)
                remain = total_price - known
                if remain > 0:
                    candidates.append(remain / blue_count)

            if len(candidates) >= 3:
                unit_price[color] = statistics.median(candidates)
                source[color] = "total 反推中位数"
            elif _catalog_mean(catalog, color) is not None:
                unit_price[color] = _catalog_mean(catalog, color)
                source[color] = "物品表均值"
            else:
                per_sample = []
                for s in observations:
                    cnt = (s.get("counts") or {}).get(color)
                    if cnt and (s.get("values") or {}).get(color) is not None:
                        per_sample.append(s["values"][color] / cnt)
                if per_sample:
                    unit_price[color] = statistics.median(per_sample)
                    source[color] = "显式中位数"
                else:
                    unit_price[color] = 0.0
                    source[color] = "缺失/默认0"
            continue

        pool = []
        for s in observations:
            for price in (s.get("prices") or {}).get(color) or []:
                if catalog_set.get(color):
                    if price in catalog_set[color]:
                        pool.append(price)
                else:
                    pool.append(price)

        if pool:
            unit_price[color] = statistics.mean(pool)
            source[color] = "样本明细均值"
        elif _catalog_mean(catalog, color) is not None:
            unit_price[color] = _catalog_mean(catalog, color)
            source[color] = "物品表均值"
        else:
            per_sample = []
            for s in observations:
                cnt = (s.get("counts") or {}).get(color)
                val = (s.get("values") or {}).get(color)
                if cnt and val is not None:
                    per_sample.append(val / cnt)
            if per_sample:
                unit_price[color] = statistics.median(per_sample)
                source[color] = "显式中位数"
            else:
                unit_price[color] = 0.0
                source[color] = "缺失/默认0"

    return unit_price, source


def learn_model(samples, catalog=None, kernel_bw=DEFAULT_KERNEL_BW):
    """从样本学习权重模型。

    model 中保留清洗后的观测（obs），供核加权局部估计使用。
    """
    observations, excluded = classify_samples(samples, catalog)

    weights = [o["weight"] for o in observations]

    count_mean = {}
    count_std = {}
    count_ratio = {}
    for color in COLORS:
        vals = []
        ws = []
        for o in observations:
            cnt = (o.get("counts") or {}).get(color)
            if cnt is not None:
                vals.append(cnt)
                ws.append(o["weight"])
        count_mean[color] = _wmean(vals, ws) if vals else 0.0
        count_std[color] = _wstd(vals, ws, count_mean[color]) if vals else 0.0

    for color in PGR_COLORS:
        vals = []
        ws = []
        for o in observations:
            cnt = (o.get("counts") or {}).get(color)
            pgr = o.get("pgr")
            if cnt is not None and pgr:
                vals.append(cnt / pgr)
                ws.append(o["weight"])
        count_ratio[color] = _wmean(vals, ws) if vals else 0.0

    pgr_base = sum(count_ratio[c] for c in PGR_COLORS)
    pgr_ratio = {}
    for c in PGR_COLORS:
        pgr_ratio[c] = count_ratio[c] / pgr_base if pgr_base > 0 else 0.0

    unit_price, price_source = _estimate_unit_prices(observations, catalog)

    value_mean = {}
    total_value_mean = 0.0
    for color in COLORS:
        value_mean[color] = count_mean[color] * unit_price[color]
        total_value_mean += value_mean[color]
    value_weight = {}
    for color in COLORS:
        value_weight[color] = (
            value_mean[color] / total_value_mean if total_value_mean > 0 else 0.0
        )

    total_prices = [
        o["total_price"] for o in observations if o.get("total_price") is not None
    ]
    total_counts = [
        o["total_count"] for o in observations if o.get("total_count") is not None
    ]

    model = {
        "kernel_bw": kernel_bw,
        "catalog": catalog or {},
        "obs": observations,
        "excluded": excluded,
        "count_mean": count_mean,
        "count_std": count_std,
        "count_ratio": count_ratio,
        "pgr_ratio": pgr_ratio,
        "unit_price": unit_price,
        "unit_price_source": price_source,
        "value_mean": value_mean,
        "value_weight": value_weight,
        "total_price_mean": (
            sum(total_prices) / len(total_prices) if total_prices else None
        ),
        "total_price_median": statistics.median(total_prices) if total_prices else None,
        "total_count_mean": (
            sum(total_counts) / len(total_counts) if total_counts else sum(count_mean.values())
        ),
    }
    return model


# ---------------------------------------------------------------------------
# 核加权局部统计
# ---------------------------------------------------------------------------

def pgr_kernel(target_pgr, sample_pgr, bw):
    """log(pgr) 空间的高斯核，值域 (0, 1]。"""
    if not target_pgr or not sample_pgr or target_pgr <= 0 or sample_pgr <= 0:
        return 0.0
    diff = math.log(target_pgr) - math.log(sample_pgr)
    return math.exp(-0.5 * (diff / bw) ** 2)


def _local_weights(model, target_pgr):
    """返回 (weighted, fell_back)；target_pgr 为 None 时用全局基础权重。"""
    obs_list = model.get("obs") or []
    bw = model.get("kernel_bw", DEFAULT_KERNEL_BW)
    if target_pgr is None:
        return [(o, float(o["weight"])) for o in obs_list], False
    weighted = []
    for o in obs_list:
        w = float(o["weight"]) * pgr_kernel(target_pgr, o.get("pgr"), bw)
        weighted.append((o, w))
    if sum(w for _, w in weighted) <= 1e-12:
        # 目标 pgr 周围没有可用样本时回退全局，避免除零。
        return [(o, float(o["weight"])) for o in obs_list], True
    return weighted, False


def _effective_sample_size(weights):
    total = sum(weights)
    if total <= 0:
        return 0.0
    squares = sum(w * w for w in weights)
    return total * total / squares if squares > 0 else 0.0


def _weighted_values(weighted, getter):
    vals = []
    ws = []
    for o, w in weighted:
        if w <= 0:
            continue
        value = getter(o)
        if value is None:
            continue
        vals.append(value)
        ws.append(w)
    return vals, ws


# ---------------------------------------------------------------------------
# 估算
# ---------------------------------------------------------------------------

def allocate_with_bounds(total, colors, weights, bounds):
    """
    按权重比例把 total 分配给 colors，同时尽量满足每个颜色的数量范围。
    bounds[color] = (low, high)，None 表示无界。
    返回 (分配字典, 是否可行)。
    """
    def get_bounds(c):
        lo, hi = bounds.get(c, (None, None))
        lo = 0.0 if lo is None else float(lo)
        hi = float("inf") if hi is None else float(hi)
        return lo, hi

    def clamp(c, v):
        lo, hi = get_bounds(c)
        return min(max(v, lo), hi)

    wsum = sum(weights.get(c, 0.0) for c in colors)
    if wsum <= 0:
        weights = {c: 1.0 for c in colors}
        wsum = float(len(colors))

    x = {c: total * weights.get(c, 0.0) / wsum for c in colors}
    x = {c: clamp(c, x[c]) for c in colors}

    for _ in range(200):
        diff = total - sum(x.values())

        if abs(diff) < 1e-7:
            break

        if diff > 0:
            eligible = [c for c in colors if x[c] < get_bounds(c)[1] - 1e-9]
            if not eligible:
                break
            wsum = sum(max(weights.get(c, 0.0), 1e-9) for c in eligible)
            for c in eligible:
                add = diff * max(weights.get(c, 0.0), 1e-9) / wsum
                x[c] = clamp(c, x[c] + add)
        else:
            eligible = [c for c in colors if x[c] > get_bounds(c)[0] + 1e-9]
            if not eligible:
                break
            wsum = sum(max(weights.get(c, 0.0), 1e-9) for c in eligible)
            for c in eligible:
                sub = (-diff) * max(weights.get(c, 0.0), 1e-9) / wsum
                x[c] = clamp(c, x[c] - sub)

    feasible = abs(total - sum(x.values())) < 1e-5
    return x, feasible


def _clamp_to_bounds(value, bounds):
    lo, hi = bounds
    if lo is not None and value < lo:
        value = float(lo)
    if hi is not None and value > hi:
        value = float(hi)
    return max(0.0, value)


def estimate_from_model(model, constraints):
    """根据模型与用户约束估算各色数量、价值及综合结果。"""
    pgr_target = constraints.get("pgr")
    weighted, fell_back = _local_weights(model, pgr_target)
    weights = [w for _, w in weighted]
    ess = _effective_sample_size(weights)

    est_count = {}
    count_std = {}
    missing_color = {}

    if pgr_target is not None:
        # 紫/金/红：用核加权比例（中位数）× 目标 pgr
        ratio_est = {}
        ratio_std = {}
        for color in PGR_COLORS:
            vals, ws = _weighted_values(
                weighted, lambda o, c=color: (
                    (o["counts"][c] / o["pgr"]) if o.get("pgr") else None
                )
            )
            if vals:
                ratio_est[color] = _wmedian(vals, ws)
                ratio_std[color] = _wstd(vals, ws, _wmean(vals, ws))
            else:
                ratio_est[color] = model["count_ratio"].get(color, 0.0)
                ratio_std[color] = 0.0
            est_count[color] = ratio_est[color] * float(pgr_target)
            count_std[color] = ratio_std[color] * float(pgr_target)

        # 蓝/绿：同一 pgr 邻近样本的局部数量中位数（蓝随 pgr 升高而减少）
        for color in ["blue", "green"]:
            vals, ws = _weighted_values(
                weighted, lambda o, c=color: (o.get("counts") or {}).get(c)
            )
            if vals:
                est_count[color] = _wmedian(vals, ws)
                count_std[color] = _wstd(vals, ws, _wmean(vals, ws))
            else:
                est_count[color] = model["count_mean"].get(color, 0.0)
                count_std[color] = model["count_std"].get(color, 0.0)
                missing_color[color] = True

        pgr_bounds = {
            c: constraints["counts"][c] for c in PGR_COLORS
        }
        alloc, feasible = allocate_with_bounds(
            float(pgr_target),
            PGR_COLORS,
            {c: max(ratio_est[c], 1e-9) for c in PGR_COLORS},
            pgr_bounds,
        )
        est_count.update(alloc)
        pgr_message = None
        if not feasible:
            pgr_message = (
                f"注意: 当前颜色数量范围与 pgr={float(pgr_target):g} 不能完全同时满足，"
                f"已给出最接近的分配。"
            )
    else:
        for color in COLORS:
            vals, ws = _weighted_values(
                weighted, lambda o, c=color: (o.get("counts") or {}).get(c)
            )
            if vals:
                est_count[color] = _wmedian(vals, ws)
                count_std[color] = _wstd(vals, ws, _wmean(vals, ws))
            else:
                est_count[color] = model["count_mean"].get(color, 0.0)
                count_std[color] = model["count_std"].get(color, 0.0)
        feasible = True
        pgr_message = None

    # 数量范围约束（未指定 pgr 时逐色截断；指定 pgr 时紫/金/红已在分配中处理）
    for color in COLORS:
        lo, hi = constraints["counts"][color]
        if pgr_target is not None and color in PGR_COLORS:
            continue
        est_count[color] = _clamp_to_bounds(est_count[color], (lo, hi))

    # 单位均价：模型均价可被用户 avg 覆盖
    unit_price = dict(model["unit_price"])
    price_source = dict(model["unit_price_source"])
    for color in COLORS:
        target = constraints["avgs"][color]
        if target is not None:
            unit_price[color] = float(target)
            price_source[color] = "用户指定"

    est_value = {}
    total_value = 0.0
    total_count = 0.0
    total_std = 0.0
    for color in COLORS:
        val = est_count[color] * unit_price[color]
        est_value[color] = val
        total_value += val
        total_count += est_count[color]
        total_std += (count_std.get(color, 0.0) * unit_price[color]) ** 2

    value_weight = {}
    for color in COLORS:
        value_weight[color] = est_value[color] / total_value if total_value > 0 else 0.0

    # total.price 的局部参考（同样按 pgr 核加权）
    total_prices, tp_weights = _weighted_values(
        weighted, lambda o: o.get("total_price")
    )
    total_price_ref = _wmean(total_prices, tp_weights) if total_prices else None
    total_price_ref_std = _wstd(total_prices, tp_weights) if total_prices else None
    total_price_ref_median = (
        _wquantile(total_prices, tp_weights, 0.5) if total_prices else None
    )

    if ess >= 10:
        confidence = "高"
    elif ess >= 4:
        confidence = "中"
    else:
        confidence = "低"

    return {
        "count": est_count,
        "count_std": count_std,
        "count_range": {
            c: (
                max(0.0, est_count[c] - count_std.get(c, 0.0)),
                est_count[c] + count_std.get(c, 0.0),
            )
            for c in COLORS
        },
        "unit_price": unit_price,
        "price_source": price_source,
        "value": est_value,
        "value_weight": value_weight,
        "total_count": total_count,
        "total_value": total_value,
        "total_value_std": math.sqrt(total_std) if total_std > 0 else 0.0,
        "feasible": feasible,
        "pgr_message": pgr_message,
        "pgr": pgr_target,
        "effective_n": ess,
        "confidence": confidence,
        "fell_back": fell_back,
        "total_price_ref": total_price_ref,
        "total_price_ref_std": total_price_ref_std,
        "total_price_ref_median": total_price_ref_median,
        "total_price_ref_n": len(total_prices),
    }


# ---------------------------------------------------------------------------
# 可解释性
# ---------------------------------------------------------------------------

def explain_estimate(model, constraints, est):
    """生成解释行列表：用了哪些条件、哪些邻近样本、ESS、依据。"""
    rows = []
    if est.get("fell_back"):
        rows.append("目标 pgr 附近没有可用样本，已回退为全局权重。")
    rows.append(
        f"样本权重：清洗后有效样本 {len(model.get('obs') or [])} 条，"
        f"剔除 {len(model.get('excluded') or [])} 条；"
        f"本次约束下有效样本量 ESS≈{est.get('effective_n', 0):.1f}（可信度：{est.get('confidence', '-')}）。"
    )
    if constraints.get("pgr") is not None:
        rows.append(
            f"条件：pgr={constraints['pgr']}；pgr 越高，邻近样本的 blue 数量越少，"
            f"紫/金/红按邻近样本的占比分配。"
        )
        ratios = model.get("pgr_ratio") or {}
        rows.append(
            "全局 pgr 构成参考：purple={:.1%}, golden={:.1%}, red={:.1%}".format(
                ratios.get("purple", 0.0),
                ratios.get("golden", 0.0),
                ratios.get("red", 0.0),
            )
        )
    else:
        rows.append("未指定 pgr：使用全部清洗后样本的加权均值。")

    if model.get("excluded"):
        details = "；".join(
            f"样本 #{e['index']} (pgr={e['pgr']}): {e['reason']}"
            for e in model["excluded"]
        )
        rows.append(f"已剔除异常样本：{details}")

    weighted = _local_weights(model, constraints.get("pgr"))[0]
    nearby = sorted(
        ((o, w) for o, w in weighted if w > 1e-6),
        key=lambda x: x[1],
        reverse=True,
    )[:5]
    if nearby:
        parts = []
        for o, w in nearby:
            counts = o.get("counts") or {}
            parts.append(
                f"#{o.get('index')} pgr={o.get('pgr')} "
                f"blue={counts.get('blue')} purple={counts.get('purple')} "
                f"golden={counts.get('golden')} red={counts.get('red')} w={w:.3f}"
            )
        rows.append("邻近权重最高的样本：" + " | ".join(parts))

    price_parts = []
    for color in COLORS:
        src = est.get("price_source", {}).get(color, "-")
        price_parts.append(f"{color} 单位均价={est['unit_price'].get(color, 0):,.0f}（{src}）")
    rows.append("单位均价依据：" + "；".join(price_parts))
    return rows
