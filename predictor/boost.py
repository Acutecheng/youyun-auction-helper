#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""--boost 模式：在基础预测之上，用 C++ solver 辅助做数量估算与总价估算。

基础模型给出每色的估计数量 n_est 与单位均价 a_est（二者都是从样本学到的统计量，
不一定恰好对应物品表中某个真实组合）。solver 的价值在于它能回答“这个均价/件数
到底能不能由若干件物品凑出来”。因此 boost 做的是“可行性校验”：

  1. 在 n_est 附近取若干候选件数 n（默认 ±2）；
  2. 对每个 n，从 a_est 开始按偏移量由小到大搜索一个“可达均价” a（该均价下 solver
     确实能枚举出组合），搜索范围默认 ±2%；
  3. 结合“件数偏离 n_est 的程度”和“可达均价偏离 a_est 的程度”给候选打分，取最优；
  4. 用 solver 给出的可行组合总价中位数作为该色的建议总价。

输出保留基础模型的结果，同时给出 solver 校验后的建议件数、可达均价、偏移与建议总价。
"""

from __future__ import annotations

import math

from .data import COLORS
from .itemguess import solve_items

BOOST_MODES = ("ROUND", "TRUNC")
DEFAULT_WINDOW = 2          # 候选件数在 n_est 附近 ±window
DEFAULT_MAX_OFFSET = 0.02   # 可达均价搜索范围（相对 a_est 的比例）
DEFAULT_MAX_SOLVER_COUNT = 30


def _sum_windows(avg, n, modes=BOOST_MODES):
    """按取整规则给出总价可能的整数区间（与 C++ solver 同一口径）。"""
    a = int(round(avg))
    out = []
    for mode in modes:
        if mode == "EXACT":
            out.append((a * n, a * n))
        elif mode == "FLOOR" or (mode == "TRUNC" and a > 0):
            out.append((a * n, (a + 1) * n - 1))
        elif mode == "CEIL" or (mode == "TRUNC" and a < 0):
            out.append(((a - 1) * n + 1, a * n))
        elif mode == "ROUND":
            lo = ((2 * a - 1) * n + 1) // 2
            hi = ((2 * a + 1) * n - 1) // 2
            out.append((lo, hi))
        elif mode == "TRUNC":  # avg == 0
            out.append((-n + 1, n - 1))
    return out


def count_is_feasible(prices, avg, n, modes=BOOST_MODES):
    """数论上的必要条件：给定均价与件数 n 是否存在可行组合（不调用 solver）。

    组合和 S 必为 g = gcd(prices) 的倍数；取整规则把 S 限制在某个整数区间内，
    再与 [n*min_price, n*max_price] 求交集。满足该条件不一定有解（组合还需由
    恰好 n 个价格组成），但不满足时一定无解，用来过滤候选、减少 solver 调用。
    """
    if n <= 0 or not prices:
        return False
    g = 0
    for p in prices:
        g = math.gcd(g, p)
    if g == 0:
        return False
    pmin, pmax = min(prices), max(prices)
    for lo, hi in _sum_windows(avg, n, modes):
        lo = max(lo, n * pmin)
        hi = min(hi, n * pmax)
        if lo <= hi and ((lo + g - 1) // g) * g <= hi:
            return True
    return False


def feasible_counts(prices, avg, max_n, modes=BOOST_MODES):
    """1..max_n 内所有满足数论必要条件的件数。"""
    return [n for n in range(1, max_n + 1) if count_is_feasible(prices, avg, n, modes)]


def nearest_achievable_avg(
    items_path,
    color,
    prices,
    n,
    target_avg,
    max_offset,
    modes=BOOST_MODES,
    max_combos=1,
):
    """在 target_avg ± max_offset 内，找 solver 确实能枚举出组合的最近均价。

    返回 dict：{"avg", "offset", "sums", "combos"}；找不到返回 None。
    """
    target = int(round(target_avg))
    limit = int(math.ceil(max(target * max_offset, 0)))
    for d in range(0, limit + 1):
        candidates = [target] if d == 0 else [target - d, target + d]
        for avg in candidates:
            if avg <= 0:
                continue
            if not count_is_feasible(prices, avg, n, modes):
                continue
            try:
                combos, truncated, _ = solve_items(
                    items_path,
                    color,
                    avg,
                    n,
                    may_count_is_min=True,
                    modes=modes,
                    max_combinations=max_combos,
                    max_len=n,
                )
            except Exception:
                continue
            if combos:
                sums = sorted({sum(int(it.price) for it in combo) for combo in combos})
                return {
                    "avg": avg,
                    "offset": abs(avg - target),
                    "sums": sums,
                    "combos": len(combos),
                    "truncated": bool(truncated),
                }
    return None


def boost_analyze(
    est,
    catalog,
    items_path,
    window=DEFAULT_WINDOW,
    max_offset=DEFAULT_MAX_OFFSET,
    modes=BOOST_MODES,
    max_combos=2,
    max_solver_count=DEFAULT_MAX_SOLVER_COUNT,
):
    """对基础估算结果做 solver 辅助分析，返回每色的建议件数/均价/总价与说明。"""
    results = {}
    total_est_value = 0.0
    total_suggested_value = 0.0
    total_suggested_count = 0.0

    for color in COLORS:
        avg = (est.get("unit_price") or {}).get(color)
        est_count = (est.get("count") or {}).get(color, 0.0)
        est_value = (est.get("value") or {}).get(color, 0.0)
        total_est_value += est_value or 0.0

        entry = {
            "color": color,
            "avg": avg,
            "est_count": est_count,
            "est_value": est_value,
            "suggested_count": None,
            "suggested_avg": None,
            "avg_offset": None,
            "avg_offset_pct": None,
            "suggested_value": None,
            "candidates": [],
            "status": "skipped",
            "note": "",
        }

        if not avg or est_count is None:
            entry["note"] = "缺少均价或数量估计"
            results[color] = entry
            continue

        prices = sorted(set((catalog.get(color) or {}).get("prices") or []))
        if not prices:
            entry["note"] = "物品表中没有该颜色"
            results[color] = entry
            continue

        n_est = max(0.0, float(est_count))
        if n_est < 0.5:
            entry.update({
                "status": "zero",
                "suggested_count": 0,
                "suggested_value": 0.0,
                "note": "数量估计≈0，视为无该颜色物品",
            })
            results[color] = entry
            continue

        a_est = float(avg)
        lo_n = max(1, int(math.floor(n_est)) - window)
        hi_n = int(math.ceil(n_est)) + window
        feasible = []
        skipped_large = False

        for n in range(lo_n, hi_n + 1):
            if n > max_solver_count:
                skipped_large = True
                continue
            found = nearest_achievable_avg(
                items_path, color, prices, n, a_est, max_offset, modes, max_combos
            )
            if found is None:
                continue
            count_pen = abs(n - n_est) / max(n_est, 1.0)
            avg_pen = found["offset"] / max(abs(a_est), 1.0)
            # 件数权重更大：solver 验证件数必须靠近模型估计，均价只做小幅校正
            score = count_pen + 0.5 * avg_pen
            found.update({
                "count": n,
                "count_pen": count_pen,
                "avg_pen": avg_pen,
                "score": score,
            })
            feasible.append(found)

        entry["candidates"] = feasible

        if not feasible:
            entry["status"] = "infeasible"
            if skipped_large:
                entry["note"] = (
                    f"候选件数超过 solver 上限 {max_solver_count}，无法校验"
                )
            else:
                entry["note"] = (
                    f"在 ±{max_offset * 100:.1f}% 均价、±{window} 件数范围内"
                    "找不到物品表可凑出的组合"
                )
            results[color] = entry
            continue

        best = min(feasible, key=lambda item: (item["score"], item["count"]))
        entry["suggested_count"] = best["count"]
        entry["suggested_avg"] = best["avg"]
        entry["avg_offset"] = best["offset"]
        entry["avg_offset_pct"] = best["avg_pen"] * 100.0
        entry["suggested_value"] = best["sums"][len(best["sums"]) // 2]
        entry["status"] = "ok"
        entry["note"] = (
            f"件数 {best['count']}、均价 {best['avg']:,}"
            f"（偏移 {best['offset']:,}），solver 枚举到 {best['combos']} 个组合"
        )
        total_suggested_count += best["count"]
        total_suggested_value += entry["suggested_value"]
        results[color] = entry

    return {
        "colors": results,
        "total_est_value": total_est_value,
        "total_suggested_value": total_suggested_value,
        "total_suggested_count": total_suggested_count,
        "window": window,
        "max_offset": max_offset,
        "modes": list(modes),
        "max_combos": max_combos,
        "max_solver_count": max_solver_count,
    }


def format_boost(boost, constraints=None):
    """把 boost_analyze 的结果格式化为可打印字符串（带 ANSI 颜色）。"""
    from .ansi import cyan, grey, yellow

    lines = []
    lines.append(cyan("\n=== Boost 模式：C++ solver 辅助分析（数量/总价校验）==="))
    if constraints is not None:
        parts = []
        if constraints.get("pgr") is not None:
            parts.append(f"pgr={constraints['pgr']}")
        lines.append(grey("当前约束: " + (", ".join(parts) if parts else "无")))

    lines.append(
        grey(
            f"  基础模型总价: {boost['total_est_value']:,.0f}  "
            f"solver 建议总价: {boost['total_suggested_value']:,.0f}  "
            f"solver 建议数量合计: {boost['total_suggested_count']:.1f}"
        )
    )
    lines.append(
        grey(
            f"  搜索范围: 件数 ±{boost['window']}，均价 ±{boost['max_offset'] * 100:.1f}%，"
            f"取整规则 {', '.join(boost['modes'])}"
        )
    )
    lines.append("")

    header = (
        f"{'颜色':<8}{'模型均价':>12}{'数量估计':>10}{'建议件数':>9}"
        f"{'可达均价':>12}{'均价偏移':>12}{'solver总价':>14}{'状态':>8}"
    )
    lines.append(grey(header))
    for color in COLORS:
        entry = boost["colors"].get(color) or {}
        status = entry.get("status", "-")
        offset = entry.get("avg_offset")
        offset_text = f"{offset:,}" if offset is not None else "-"
        sval = entry.get("suggested_value")
        sval_text = f"{sval:,.0f}" if sval is not None else "-"
        savg = entry.get("suggested_avg")
        savg_text = f"{savg:,}" if savg is not None else "-"
        line = (
            f"{color:<8}"
            f"{(entry.get('avg') or 0):>12,.0f}"
            f"{(entry.get('est_count') or 0):>10.2f}"
            f"{str(entry.get('suggested_count', '-')):>9}"
            f"{savg_text:>12}"
            f"{offset_text:>12}"
            f"{sval_text:>14}"
            f"{status:>8}"
        )
        if status == "ok":
            line = cyan(line)
        elif status in ("infeasible", "no_combo"):
            line = yellow(line)
        lines.append(line)

    for color in COLORS:
        entry = boost["colors"].get(color) or {}
        note = entry.get("note")
        if not note:
            continue
        if entry.get("status") == "ok":
            lines.append(grey(f"  {color}: {note}"))
        elif entry.get("status") not in ("zero",):
            lines.append(yellow(f"  {color}: {note}"))
    return "\n".join(lines)
