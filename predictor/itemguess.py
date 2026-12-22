#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""物品组合猜测：结合 Items.json 的物品价格与“均价 / 数量估计”反推可能的组合。

思路：
1. 均价除以数量得到件单价。输入的均价可能来自“总价 / 数量”的**四舍五入**或
   **截断**结果，因此给定数量 n 时，可能的总价落在
       [n*avg - n/2, n*avg + n)
   区间内（同时覆盖四舍五入与截断两种来源）。
2. 当均价的小数形态暗示分母（如 2293333 ≈ 6880000/3），说明数量应为
   某个数 n 的倍数：寻找最小 n 使 round(avg*n) 接近 100 的整数倍（误差不超过
   四舍五入所能产生的 n/2）。若估计数量不是该倍数的整数倍，则把估计值
   “拉”到最近的倍数（如 1.9 → 3）。
3. 在目标总价区间内，从该颜色的物品价格表中搜索可重复组合（multiset），
   按与目标总价的接近程度返回；区间内没有精确组合时，逐步放宽到近似区间，
   并标明实际偏差。
"""

from __future__ import annotations

import math

from .data import COLORS

# 价格总和通常为整百（且多数为整千）；用于检测“循环小数”式均价的整除暗示。
NICE_UNIT = 100


def price_pool(catalog, color):
    """返回某颜色的物品单价列表（去重、升序）。"""
    if not catalog:
        return []
    prices = (catalog.get(color) or {}).get("prices") or []
    return sorted(set(prices))


def count_divisibility_hint(avg, max_probe=12, unit=NICE_UNIT):
    """检测均价隐含的“数量必须是 n 的倍数”的暗示。

    只有*非整百*的均价才可能来自“总价 / n”的四舍五入或截断，
    这时寻找最小 n（2..max_probe）使 avg*n 在四舍五入误差（n/2）内接近
    unit 的整数倍。找不到时返回 (1, None)。

    例：avg = 2293333 → n=3 时 3*avg ≈ 6880000（整百），故数量应为 3 的倍数。
    """
    if not avg or avg <= 0:
        return 1, None
    truncated = round(avg)
    if abs(avg - truncated) < 1e-6 and truncated % unit == 0:
        # 均价本身已是整百/整千：无法据此推断倍数
        return 1, None
    for n in range(2, max_probe + 1):
        scaled = avg * n
        nearest_round = round(scaled)
        rem = abs(nearest_round - round(nearest_round / unit) * unit)
        if rem <= n / 2 + 1e-9:
            return n, (
                f"均价 {avg:,.0f} × {n} ≈ {nearest_round:,.0f}（整{unit}），"
                f"提示数量可能为 {n} 的倍数"
            )
    return 1, None


def candidate_counts(avg, est_count=None, divisibility=1, max_count=12):
    """返回候选数量：优先按整除暗示取倍数，再按与估计值接近排序。"""
    if avg is None or avg <= 0:
        return []
    if divisibility > 1:
        pool = [n for n in range(divisibility, max_count + 1, divisibility)]
    else:
        pool = list(range(1, max_count + 1))
    if est_count is not None:
        pool.sort(key=lambda n: (abs(n - est_count), n))
    else:
        pool.sort()
    return pool


def sum_window(avg, count):
    """给定均价与数量，返回可能的总价整数区间 [lo, hi]（含端点）。

    覆盖两种显示方式：
      - 四舍五入：S/n ∈ [avg-0.5, avg+0.5) → S ∈ [n*avg - n/2, n*avg + n/2)
      - 截断：    S/n ∈ [avg, avg+1)        → S ∈ [n*avg, n*avg + n)
    合并为 [n*avg - n/2, n*avg + n)。
    """
    base = avg * count
    lo = math.ceil(base - count / 2 - 1e-9)
    hi = math.ceil(base + count - 1e-9) - 1
    return int(lo), int(max(lo, hi))


def find_combinations(prices, count, lo, hi, limit=50):
    """在 prices（升序去重）中找 count 件（可重复）总价落在 [lo, hi] 的组合。"""
    prices = sorted(prices)
    if count <= 0 or not prices:
        return []
    results = []
    smallest = prices[0]
    largest = prices[-1]

    def rec(start, remaining, chosen, total):
        if len(results) >= limit:
            return
        if remaining == 0:
            if lo <= total <= hi:
                results.append(tuple(chosen))
            return
        if total + remaining * smallest > hi or total + remaining * largest < lo:
            return
        for i in range(start, len(prices)):
            price = prices[i]
            new_total = total + price
            if new_total + (remaining - 1) * price > hi:
                break
            if new_total + (remaining - 1) * largest < lo:
                continue
            rec(i, remaining - 1, chosen + [price], new_total)
            if len(results) >= limit:
                return

    rec(0, count, [], 0)
    target = (lo + hi) / 2
    results.sort(key=lambda combo: (abs(sum(combo) - target), combo))
    return results


def _combo_entry(combo, target_sum, given_avg):
    total = sum(combo)
    n = len(combo)
    exact_avg = total / n if n else 0.0
    matches = None
    if given_avg is not None:
        matches = (
            math.isclose(round(exact_avg), given_avg)
            or math.isclose(math.floor(exact_avg), given_avg)
        )
    return {
        "items": list(combo),
        "sum": total,
        "avg": exact_avg,
        "rounded_avg": round(exact_avg),
        "floor_avg": math.floor(exact_avg),
        "deviation": (
            abs(total - target_sum) / target_sum * 100.0 if target_sum else None
        ),
        "matches_given_avg": matches,
    }


def guess_items(
    catalog,
    color,
    avg=None,
    est_count=None,
    count=None,
    total=None,
    max_count=12,
    limit=5,
    relaxed_levels=(0.0, 0.02, 0.05, 0.1, 0.2, 0.35),
    candidate_count_limit=4,
):
    """根据均价/估计数量（或总价）猜测可能的物品数量、总价与组合。

    参数：
        catalog: build_catalog_stats 的结果
        color: green/blue/purple/golden/red
        avg: 单位均价（可带小数，表示已四舍五入或截断的显示值）
        est_count: 模型/分析给出的数量估计（可为小数）
        count: 明确数量（给出时只在该数量下搜索）
        total: 明确总价（给出时目标区间就是 [total, total]，不需要均价）
        max_count: 未给定数量时搜索的最大件数
        limit: 每个数量下最多返回的组合数
        relaxed_levels: 精确窗口无解时逐级放宽的相对容差
    """
    if color not in COLORS:
        raise ValueError(f"未知颜色: {color}")
    prices = price_pool(catalog, color)

    if count is not None:
        divisibility, hint = 1, None
        counts = [int(count)]
    elif avg is not None:
        divisibility, hint = count_divisibility_hint(avg)
        counts = candidate_counts(avg, est_count, divisibility, max_count)
    else:
        divisibility, hint = 1, None
        counts = (
            candidate_counts(total, est_count, 1, max_count)
            if total is not None
            else []
        )

    candidates = []
    for n in counts[: max(candidate_count_limit, 1) if est_count is not None else candidate_count_limit]:
        if avg is not None:
            lo, hi = sum_window(avg, n)
            target_sum = avg * n
        elif total is not None:
            lo = hi = int(total)
            target_sum = float(total)
        else:
            break

        combos = find_combinations(prices, n, lo, hi, limit=limit)
        tolerance_used = 0.0
        approximate = False
        if not combos and target_sum:
            for tol in relaxed_levels[1:]:
                span = abs(target_sum) * tol
                combos = find_combinations(
                    prices, n, int(target_sum - span), int(target_sum + span), limit=limit
                )
                if combos:
                    tolerance_used = tol
                    approximate = True
                    break

        if not combos:
            continue

        entry_combos = [
            _combo_entry(combo, target_sum, avg if avg is not None else None)
            for combo in combos
        ]

        candidates.append({
            "count": n,
            "avg": avg,
            "target_sum": target_sum,
            "sum_window": (lo, hi),
            "sum": entry_combos[0]["sum"],
            "approximate": approximate,
            "tolerance_used": tolerance_used,
            "combos": entry_combos,
            "count_deviation": (
                abs(n - est_count) / est_count * 100.0
                if est_count not in (None, 0)
                else None
            ),
        })

    return {
        "color": color,
        "avg": avg,
        "est_count": est_count,
        "count": count,
        "total": total,
        "divisibility": divisibility,
        "hint": hint,
        "candidates": candidates,
    }


def format_guess(result):
    """把 guess_items 的结果格式化为可打印字符串（带 ANSI 颜色）。"""
    from .ansi import cyan, grey, yellow

    color = result["color"]
    lines = []
    lines.append(cyan(f"物品组合猜测 ({color}):"))
    if result.get("avg") is not None:
        lines.append(grey(f"  均价: {result['avg']:,.4f}".rstrip("0").rstrip(".")))
    if result.get("est_count") is not None:
        lines.append(grey(f"  数量分析值: {result['est_count']:g}"))
    if result.get("total") is not None:
        lines.append(grey(f"  指定总价: {result['total']:,.0f}"))

    if result.get("hint"):
        lines.append(yellow("  " + result["hint"]))
    elif result.get("divisibility", 1) == 1 and result.get("avg") is not None:
        lines.append(grey("  均价未见明显的整除暗示（可能是整百/整千，无法缩小数量倍数）"))

    if not result["candidates"]:
        lines.append(yellow("  在 Item 价格表中找不到匹配的组合。"))
        return "\n".join(lines)

    for cand in result["candidates"]:
        approx = "（近似匹配，容差 {:.0%}）".format(cand["tolerance_used"]) if cand["approximate"] else ""
        dev_text = ""
        if cand.get("count_deviation") is not None:
            dev_text = f"，数量偏差 {cand['count_deviation']:.1f}%"
        lines.append(
            cyan(
                f"  候选数量 n={cand['count']}{dev_text}，"
                f"目标总价≈{cand['target_sum']:,.0f}{approx}"
            )
        )
        for combo in cand["combos"]:
            items_text = ", ".join(f"{p:,}" for p in combo["items"])
            dev = combo["deviation"]
            dev_text = f" 偏差 {dev:+.1f}%" if dev is not None else ""
            mark = " ✓" if dev is not None and dev < 0.5 else ""
            lines.append(
                f"      [{items_text}]  合计 {combo['sum']:,}"
                f"  均价 {combo['avg']:,.1f}{dev_text}{mark}"
            )
    return "\n".join(lines)
