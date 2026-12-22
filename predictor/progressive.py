#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""渐进条件测试。

对每个样例做留一法（用其余样例训练），然后按“逐步引入条件”的顺序
（pgr → 各色数量下界 → 各色均价 → 各色精确数量）不断收紧条件，
观察预测偏差是否逐步收敛到容差（默认 ±10%）以内。

条件值来自该样例自身已知的字段（相当于评测时的“答案”），
并不参与训练，因此不构成信息泄漏。
"""

from __future__ import annotations

import statistics

from .ansi import cyan, grey, red, yellow
from .data import COLORS
from .model import (
    DEFAULT_KERNEL_BW,
    classify_samples,
    estimate_from_model,
    learn_model,
    new_constraints,
)


def _clone_constraints(cons):
    return {
        "pgr": cons["pgr"],
        "counts": {c: tuple(cons["counts"][c]) for c in COLORS},
        "avgs": dict(cons["avgs"]),
    }


def avg_unit_of_sample(sample, color):
    """样例中该颜色的已知单位均价：优先用 value/count，其次用单价明细均值。"""
    counts = sample.get("counts") or {}
    values = sample.get("values") or {}
    cnt = counts.get(color)
    val = values.get(color)
    if cnt and val is not None:
        return val / cnt
    prices = (sample.get("prices") or {}).get(color) or []
    if prices:
        return statistics.mean(prices)
    return None


def build_condition_ladder(sample):
    """根据样例已知字段构造逐步收紧的条件阶梯。

    顺序贴近自然的使用方式：
        pgr → red >= → purple avg → golden >= → golden avg → red avg
        → purple >= → blue >= → blue avg → green >= → 各色精确数量
    缺失的字段会被跳过（不影响顺序）。

    返回列表，每项为：
        {"label": 可读条件, "kind": 条件类型, "constraints": 条件快照}
    """
    cons = new_constraints()
    ladder = []

    def snap(label, kind):
        ladder.append({
            "label": label,
            "kind": kind,
            "constraints": _clone_constraints(cons),
        })

    if sample.get("pgr") is not None:
        cons["pgr"] = sample["pgr"]
        snap(f"pgr = {sample['pgr']}", "pgr")

    counts = sample.get("counts") or {}

    def add_lower_bound(color):
        cnt = counts.get(color)
        if cnt is None:
            return
        if cnt == 0:
            cons["counts"][color] = (0, 0)
            snap(f"{color} = 0", "count_lb")
        else:
            cons["counts"][color] = (cnt, None)
            snap(f"{color} >= {cnt}", "count_lb")

    def add_avg(color):
        avg = avg_unit_of_sample(sample, color)
        if avg is not None:
            cons["avgs"][color] = avg
            snap(f"{color} avg = {avg:,.0f}", "avg")

    add_lower_bound("red")
    add_avg("purple")
    add_lower_bound("golden")
    add_avg("golden")
    add_avg("red")
    add_lower_bound("purple")
    add_lower_bound("blue")
    add_avg("blue")
    add_lower_bound("green")

    # 进一步收紧：把已知数量固定为精确值
    for color in COLORS:
        cnt = counts.get(color)
        if cnt is None:
            continue
        lo, hi = cons["counts"][color]
        if lo == hi and lo == cnt:
            continue  # 已经是精确值
        cons["counts"][color] = (cnt, cnt)
        snap(f"{color} = {cnt}", "count_eq")

    return ladder


def _deviation(pred, actual):
    if pred is None or actual is None:
        return None
    if abs(actual) <= 1e-9:
        return 0.0 if abs(pred) <= 1e-9 else None
    return (pred - actual) / abs(actual) * 100.0


def _sample_actuals(sample):
    counts = sample.get("counts") or {}
    total_count = sample.get("total_count")
    if total_count is None and all(counts.get(c) is not None for c in COLORS):
        total_count = sum(counts[c] for c in COLORS)
    return total_count, sample.get("total_price")


def progressive_test(samples, catalog=None, kernel_bw=DEFAULT_KERNEL_BW, tolerance=10.0):
    """对每个有效样例做渐进条件测试（留一法）。

    返回 dict：
        n_valid / n_excluded / excluded / tolerance
        rows: 每个样例的结果，含 stages、first_ok_stage 等。
    """
    observations, excluded = classify_samples(samples, catalog)
    if len(observations) < 3:
        raise ValueError("有效样本太少，无法测试")

    rows = []
    for position, held in enumerate(observations):
        train = observations[:position] + observations[position + 1:]
        model = learn_model(train, catalog, kernel_bw=kernel_bw)
        ladder = build_condition_ladder(held)
        actual_total_count, actual_total_price = _sample_actuals(held)

        stages = []
        first_ok = None
        for idx, step in enumerate(ladder):
            est = estimate_from_model(model, step["constraints"])
            total_value = est["total_value"]
            total_count = est["total_count"]
            value_dev = _deviation(total_value, actual_total_price)
            count_dev = _deviation(total_count, actual_total_count)

            value_ok = None if value_dev is None else abs(value_dev) <= tolerance
            count_ok = None if count_dev is None else abs(count_dev) <= tolerance
            checks = [x for x in (value_ok, count_ok) if x is not None]
            ok = all(checks) if checks else None

            stages.append({
                "index": idx,
                "label": step["label"],
                "kind": step["kind"],
                "total_value": total_value,
                "total_value_dev": value_dev,
                "value_ok": value_ok,
                "total_count": total_count,
                "total_count_dev": count_dev,
                "count_ok": count_ok,
                "ok": ok,
                "feasible": est.get("feasible", True),
            })
            if first_ok is None and ok is True:
                first_ok = idx

        rows.append({
            "index": held.get("index"),
            "pgr": held.get("pgr"),
            "actual_total_count": actual_total_count,
            "actual_total_price": actual_total_price,
            "measurable": actual_total_price is not None or actual_total_count is not None,
            "stages": stages,
            "first_ok_stage": first_ok,
            "n_stages": len(stages),
        })

    return {
        "n_valid": len(observations),
        "n_excluded": len(excluded),
        "excluded": excluded,
        "tolerance": tolerance,
        "rows": rows,
    }


def _fmt_num(x, is_money=False):
    if x is None:
        return "未统计"
    if is_money:
        return f"{x:,.0f}"
    return f"{x:,.2f}"


def _fmt_dev(dev, ok):
    if dev is None:
        return grey("—")
    mark = "" if ok is None else (" ✓" if ok else " ✗")
    text = f"{dev:+.1f}%{mark}"
    if ok is None:
        return text
    return cyan(text) if ok else yellow(text)


def format_progressive_test(result, data_path=None):
    """把渐进条件测试结果格式化为可打印字符串。"""
    tol = result.get("tolerance", 10.0)
    lines = []
    lines.append(cyan("=== 渐进条件测试（留一法：每个样例用其余样本训练，逐步引入自身已知条件）==="))
    if data_path is not None:
        lines.append(grey(f"测试文件: {data_path}"))
    lines.append(
        grey(
            f"有效样本: {result['n_valid']} 条；剔除异常样本: {result['n_excluded']} 条；"
            f"达标线: ±{tol:g}%"
        )
    )
    lines.append(
        grey(
            "说明: 每个样例从 pgr 开始，按样例自身已知字段逐步加入条件（数量下界 / 均价 / 精确数量），"
            "观察总数量与总价偏差；行首 \"+\" 表示本步新加入的条件，✓ = 该步达标。"
        )
    )
    lines.append("")

    all_ok = 0
    for row in result["rows"]:
        lines.append(
            cyan(
                f"[#{row['index']}] pgr={row['pgr']}  "
                f"实际: 总数量={_fmt_num(row['actual_total_count'])}, "
                f"总价={_fmt_num(row['actual_total_price'], True)}"
            )
        )
        for stage in row["stages"]:
            prefix = "" if stage["index"] == 0 else "+"
            lines.append(
                f"  {stage['index']:>2} {prefix}{stage['label']:<22}"
                f"总数量 {_fmt_num(stage['total_count'])}"
                f" ({_fmt_dev(stage['total_count_dev'], stage['count_ok'])})"
                f"  总价 {_fmt_num(stage['total_value'], True)}"
                f" ({_fmt_dev(stage['total_value_dev'], stage['value_ok'])})"
            )
        if row["first_ok_stage"] is None:
            if not row.get("measurable", True):
                lines.append(yellow("  → 该样例缺少总数量/总价真实值，无法判定达标（跳过判定）"))
            else:
                lines.append(yellow("  → 未能在现有条件下达到容差"))
        else:
            stage = row["stages"][row["first_ok_stage"]]
            lines.append(
                cyan(
                    f"  → 第 {row['first_ok_stage'] + 1} 个条件后达标"
                    f"（{stage['label']}；共 {row['n_stages']} 个可用条件）"
                )
            )
            all_ok += 1
        lines.append("")

    lines.append(grey("=== 各阶段汇总（按条件类型）==="))
    stage_kinds = []
    for row in result["rows"]:
        for stage in row["stages"]:
            if stage["kind"] not in stage_kinds:
                stage_kinds.append(stage["kind"])
    # 以第一次出现的顺序为准（阶梯顺序固定）
    lines.append(
        grey(
            f"{'条件类型':<12}{'n':>4}{'总价均值|偏差|':>14}{'总价最大|偏差|':>14}"
            f"{'总价达标':>10}{'数量均值|偏差|':>14}{'数量达标':>10}"
        )
    )
    for kind in stage_kinds:
        vals = []
        counts = []
        for row in result["rows"]:
            for stage in row["stages"]:
                if stage["kind"] == kind:
                    if stage["total_value_dev"] is not None:
                        vals.append(stage["total_value_dev"])
                    if stage["total_count_dev"] is not None:
                        counts.append(stage["total_count_dev"])
        if not vals and not counts:
            continue
        vmean = statistics.mean(abs(x) for x in vals) if vals else None
        vmax = max(abs(x) for x in vals) if vals else None
        vok = sum(1 for x in vals if abs(x) <= tol)
        cmean = statistics.mean(abs(x) for x in counts) if counts else None
        cok = sum(1 for x in counts if abs(x) <= tol)
        lines.append(
            f"{kind:<12}{len(vals):>4}"
            f"{(f'{vmean:.1f}%' if vmean is not None else '-'):>14}"
            f"{(f'{vmax:.1f}%' if vmax is not None else '-'):>14}"
            f"{f'{vok}/{len(vals)}':>10}"
            f"{(f'{cmean:.1f}%' if cmean is not None else '-'):>14}"
            f"{f'{cok}/{len(counts)}':>10}"
        )

    lines.append("")
    lines.append(grey("=== 达标情况 ==="))
    dist = {}
    unmeasurable = [row for row in result["rows"] if not row.get("measurable", True)]
    measurable_rows = [row for row in result["rows"] if row.get("measurable", True)]
    for row in measurable_rows:
        key = row["first_ok_stage"]
        dist[key] = dist.get(key, 0) + 1
    total = len(measurable_rows)
    reached = total - dist.get(None, 0)
    lines.append(
        cyan(
            f"达标样例: {reached}/{total}（另有 {len(unmeasurable)} 条缺少总价/总数量真实值，未参与判定）"
        )
    )
    for key in sorted(k for k in dist if k is not None):
        lines.append(f"  第 {key + 1} 个条件后达标: {dist[key]} 条")
    if dist.get(None):
        worst = [r for r in measurable_rows if r["first_ok_stage"] is None]
        lines.append(
            yellow(f"  未达标: {len(worst)} 条 → " + ", ".join(f"#{r['index']}" for r in worst))
        )
    if reached:
        need = [r["first_ok_stage"] + 1 for r in measurable_rows if r["first_ok_stage"] is not None]
        lines.append(
            grey(f"  达标所需条件数: 最少 {min(need)}，平均 {statistics.mean(need):.1f}，最多 {max(need)}")
        )

    for e in result["excluded"]:
        lines.append(
            yellow(
                f"[异常剔除·仅参考] #{e['index']} pgr={e['pgr']} — 不参与测试（{e['reason']}）"
            )
        )
    return "\n".join(lines)


def run_progressive_test(data_path, items_path, kernel_bw=DEFAULT_KERNEL_BW, tolerance=10.0):
    """读取文件并执行渐进条件测试，返回 result。"""
    from .data import build_catalog_stats, build_samples, load_catalog, load_jsonc

    raw = load_jsonc(str(data_path))
    samples = build_samples(raw)
    catalog = None
    if items_path:
        catalog = build_catalog_stats(load_catalog(str(items_path)))
    return progressive_test(samples, catalog, kernel_bw=kernel_bw, tolerance=tolerance)
