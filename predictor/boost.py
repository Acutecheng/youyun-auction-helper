#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""--boost 模式：仅对用户手动指定 avg 的颜色，用 C++ solver 辅助数量/总价估算。

基础模型给出每色的估计数量 n_est 与单位均价 a_est（a_est 可能来自样本统计，也可能
来自用户手动指定的 avg）。solver 只在“均价/件数能由物品表凑出来”时有意义，因此
boost 只对**用户手动指定了 avg 的颜色**做可行性校验，其余颜色直接跳过并回退到基础
模型值：

  1. 在 n_est 附近取若干候选件数 n（默认 ±2）；
  2. 对每个 n，从用户给定的 avg 开始按偏移量由小到大搜索一个“可达均价” a（该均价下
     solver 确实能枚举出组合），搜索范围默认 ±2%；
  3. 若有候选能**精确**命中给定均价（偏移 0，即某种取整规则下成立），只在这些候选中
     选件数最接近 n_est 的；只有全部候选都不精确命中时才退回到“件数偏移 + 0.5×均价
     偏移”打分（避免为了凑一个近似的均价而选错件数）；
  4. 用 solver 给出的可行组合总价中位数作为该色的建议总价。

另外，pgr 约束下若 solver 已确定紫/金/红中部分颜色的数量，会把**剩余 pgr** 在其余
未确定的 pgr 颜色之间按基础模型估计数量的比例重新分配（已确定两者时剩余一者直接
确定）。

输出保留基础模型的结果，同时给出 solver 校验后的建议件数、可达均价、偏移与建议总价。
"""

from __future__ import annotations

import math

from .data import COLORS, PGR_COLORS
from .itemguess import solve_items
from .model import allocate_with_bounds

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
    constraints=None,
    window=DEFAULT_WINDOW,
    max_offset=DEFAULT_MAX_OFFSET,
    modes=BOOST_MODES,
    max_combos=2,
    max_solver_count=DEFAULT_MAX_SOLVER_COUNT,
):
    """对基础估算结果做 solver 辅助分析，返回每色的建议件数/均价/总价与说明。

    只对**用户手动指定了 avg** 的颜色调用 solver：
      - 传入 constraints 时以 ``constraints["avgs"][color] is not None`` 为准；
      - 未传 constraints 时以 ``est["price_source"][color] == "用户指定"`` 为准。
    其余颜色标记为 skipped，不做任何 solver 计算，表格回退到基础模型值。
    """
    results = {}
    total_est_value = 0.0
    total_suggested_value = 0.0
    total_suggested_count = 0.0
    analyzed = []

    for color in COLORS:
        avg = (est.get("unit_price") or {}).get(color)
        est_count = (est.get("count") or {}).get(color, 0.0)
        est_value = (est.get("value") or {}).get(color, 0.0)
        total_est_value += est_value or 0.0

        if constraints is not None:
            manual_avg = (constraints.get("avgs") or {}).get(color) is not None
        else:
            manual_avg = (est.get("price_source") or {}).get(color) == "用户指定"

        entry = {
            "color": color,
            "avg": avg,
            "est_count": est_count,
            "est_value": est_value,
            "manual_avg": bool(manual_avg),
            "suggested_count": None,
            "suggested_avg": None,
            "avg_offset": None,
            "avg_offset_pct": None,
            "suggested_value": None,
            "candidates": [],
            "candidate_counts": [],
            "status": "skipped",
            "note": "",
        }

        if not manual_avg:
            entry["note"] = "未手动指定均价，跳过 solver 分析"
            results[color] = entry
            continue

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

        # 优先精确命中给定均价（offset==0，即某取整规则下 sum/n 正好等于 avg）；
        # 只有全部候选都是近似命中时，才用“件数偏移 + 0.5×均价偏移”打分。
        exact = [item for item in feasible if item["offset"] == 0]
        if exact:
            best = min(
                exact,
                key=lambda item: (abs(item["count"] - n_est), item["count"]),
            )
        else:
            best = min(feasible, key=lambda item: (item["score"], item["count"]))
        entry["suggested_count"] = best["count"]
        entry["suggested_avg"] = best["avg"]
        entry["avg_offset"] = best["offset"]
        entry["avg_offset_pct"] = best["avg_pen"] * 100.0
        entry["exact"] = bool(best["offset"] == 0)
        entry["suggested_value"] = best["sums"][len(best["sums"]) // 2]
        entry["status"] = "ok"
        entry["note"] = (
            f"件数 {best['count']}、均价 {best['avg']:,}"
            f"（偏移 {best['offset']:,}），solver 枚举到 {best['combos']} 个组合"
        )
        total_suggested_count += best["count"]
        total_suggested_value += entry["suggested_value"]
        results[color] = entry

    # pgr 约束下：solver 已确定的紫/金/红数量会占用 pgr，剩余 pgr 在未确定的
    # pgr 颜色之间按基础模型估计数量比例重新分配；若只剩一个未确定颜色，则它
    # 直接取得剩余值。
    pgr_target = None
    if constraints is not None and constraints.get("pgr") is not None:
        pgr_target = float(constraints["pgr"])

    pgr_redistribution = {}
    if pgr_target is not None:
        determined = {}
        undetermined = []
        for color in PGR_COLORS:
            entry = results.get(color) or {}
            if entry.get("status") == "ok" and entry.get("suggested_count") is not None:
                determined[color] = float(entry["suggested_count"])
            else:
                undetermined.append(color)

        remaining = pgr_target - sum(determined.values())
        if undetermined and remaining >= 0:
            weights = {}
            for color in undetermined:
                weight = float((est.get("count") or {}).get(color, 0.0) or 0.0)
                weights[color] = max(weight, 1e-9)
            bounds = {}
            for color in undetermined:
                if constraints is not None:
                    bounds[color] = (constraints.get("counts") or {}).get(
                        color, (None, None)
                    )
                else:
                    bounds[color] = (None, None)
            alloc, _feasible = allocate_with_bounds(
                remaining, undetermined, weights, bounds
            )
            for color in undetermined:
                entry = results.get(color) or {}
                alloc_count = float(alloc.get(color, 0.0))
                base_avg = (est.get("unit_price") or {}).get(color)
                alloc_value = (
                    alloc_count * float(base_avg) if base_avg is not None else None
                )
                entry["reallocated_count"] = alloc_count
                entry["reallocated_value"] = alloc_value
                pgr_redistribution[color] = {
                    "count": alloc_count,
                    "value": alloc_value,
                    "remaining": remaining,
                }
                if entry.get("note"):
                    entry["note"] += f"；pgr 再分配 {alloc_count:.2f}"
                else:
                    entry["note"] = f"pgr 再分配 {alloc_count:.2f}"
                results[color] = entry

    return {
        "colors": results,
        "total_est_value": total_est_value,
        "total_suggested_value": total_suggested_value,
        "total_suggested_count": total_suggested_count,
        "pgr_target": pgr_target,
        "pgr_redistribution": pgr_redistribution,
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
            f"已分析颜色建议总价: {boost['total_suggested_value']:,.0f}  "
            f"已分析颜色建议数量合计: {boost['total_suggested_count']:.1f}"
        )
    )
    analyzed = [
        color for color in COLORS
        if (boost["colors"].get(color) or {}).get("manual_avg")
    ]
    lines.append(
        grey(
            "  solver 分析颜色: "
            + (", ".join(analyzed) if analyzed else "无（仅手动指定 avg 的颜色才分析）")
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
            f"{str(entry.get('suggested_count') if entry.get('suggested_count') is not None else '-'):>9}"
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
        if entry.get("status") == "skipped":
            lines.append(grey(f"  {color}: {note}"))
        elif entry.get("status") == "ok":
            lines.append(grey(f"  {color}: {note}"))
        elif entry.get("status") not in ("zero",):
            lines.append(yellow(f"  {color}: {note}"))

    redistribution = boost.get("pgr_redistribution") or {}
    if redistribution:
        lines.append(
            grey(
                f"\n  pgr={boost.get('pgr_target'):g} 再分配"
                "（solver 已确定颜色后，剩余 pgr 按基础模型估计数量比例分给未确定颜色）:"
            )
        )
        for color in PGR_COLORS:
            if color not in redistribution:
                continue
            info = redistribution[color]
            value = info.get("value")
            value_text = f"，按基础模型均价计总价 {value:,.0f}" if value is not None else ""
            lines.append(
                cyan(
                    f"    {color}: {info['count']:.2f}{value_text}"
                    f"（剩余 pgr {info['remaining']:g}）"
                )
            )
    return "\n".join(lines)


def build_boost_table(boost, est):
    """把 solver 辅助分析结果整理成与基础估算表同构的表格数据。

    优先级：
      1. status=ok（用户手动指定了 avg 且 solver 找到可行解）→ 用 solver 建议的
         件数/可达均价/总价，均价来源标为“solver 校验”；
      2. 有 pgr 再分配结果（未手动指定 avg 的 pgr 颜色，其数量由剩余 pgr 按比例
         重新分配得到）→ 用再分配后的件数与按基础模型均价计算的总价，来源标为
         “pgr 再分配”；
      3. 其余颜色（未指定 avg 的 skipped、zero、infeasible）→ 回退基础模型值。
    """
    rows = []
    total_count = 0.0
    total_value = 0.0
    for color in COLORS:
        entry = boost["colors"].get(color) or {}
        ok = entry.get("status") == "ok"
        if ok:
            count = float(entry["suggested_count"])
            avg = entry.get("suggested_avg")
            value = float(entry["suggested_value"])
            source = "solver 校验"
            cands = entry.get("candidates") or []
            if cands:
                count_range = (
                    min(c["count"] for c in cands),
                    max(c["count"] for c in cands),
                )
            else:
                count_range = (None, None)
        elif entry.get("reallocated_count") is not None:
            count = float(entry["reallocated_count"])
            avg = (est.get("unit_price") or {}).get(color)
            value = float(entry.get("reallocated_value") or 0.0)
            source = "pgr 再分配"
            count_range = (count, count)
        else:
            count = float((est.get("count") or {}).get(color, 0.0) or 0.0)
            avg = (est.get("unit_price") or {}).get(color)
            value = float((est.get("value") or {}).get(color, 0.0) or 0.0)
            source = (est.get("price_source") or {}).get(color, "-")
            count_range = (est.get("count_range") or {}).get(color, (None, None))
        rows.append({
            "color": color,
            "count": count,
            "count_range": count_range,
            "unit_price": avg,
            "price_source": source,
            "value": value,
            "status": entry.get("status", "-"),
        })
        total_count += count
        total_value += value

    for row in rows:
        row["value_weight"] = (row["value"] / total_value) if total_value else 0.0

    return {
        "rows": rows,
        "total_count": total_count,
        "total_value": total_value,
        "total_unit_price": (total_value / total_count) if total_count else None,
    }


def format_boost_table(boost, est):
    """打印“solver 辅助分析后的估算结果”表格（与基础估算表同列）。"""
    from .ansi import cyan, grey
    from .model import fmt_money, fmt_num, fmt_weight

    table = build_boost_table(boost, est)
    lines = []
    lines.append(cyan("\n=== Solver 辅助分析后的估算结果 ==="))
    lines.append(
        grey(
            "（手动指定 avg 的颜色用 solver 建议值；其余 pgr 颜色按剩余 pgr 再分配；"
            "其他回退基础模型）"
        )
    )

    header = (
        f"{'颜色':<8}"
        f"{'估计数量':>10}"
        f"{'数量区间':>16}"
        f"{'单位均价':>14}"
        f"{'均价来源':>14}"
        f"{'估计总价':>16}"
        f"{'价值权重':>10}"
    )
    lines.append(grey("\n" + header))
    lines.append(grey("-" * len(header)))

    for row in table["rows"]:
        low, high = row["count_range"]
        lines.append(
            f"{row['color']:<8}"
            f"{fmt_num(row['count']):>10}"
            f"{fmt_num(low) + '~' + fmt_num(high):>16}"
            f"{fmt_money(row['unit_price']):>14}"
            f"{row['price_source']:>14}"
            f"{fmt_money(row['value']):>16}"
            f"{fmt_weight(row['value_weight']):>10}"
        )

    lines.append(grey("-" * len(header)))
    lines.append(
        cyan(
            f"{'total':<8}"
            f"{fmt_num(table['total_count']):>10}"
            f"{'-':>16}"
            f"{fmt_money(table['total_unit_price']):>14}"
            f"{'加权平均':>14}"
            f"{fmt_money(table['total_value']):>16}"
            f"{'100.0%':>10}"
        )
    )
    lines.append(
        cyan(
            f"\nSolver 辅助估算总价: {fmt_money(table['total_value'])}"
            f"  (基于 solver 建议件数 × 可达均价求和)"
        )
    )
    return "\n".join(lines)
