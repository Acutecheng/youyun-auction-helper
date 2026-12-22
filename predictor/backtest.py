#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回测：留一法（Leave-One-Out）评估预测误差。

做法：
    for 每个样本 i:
        1. 用其余样本建模（learn_model）；
        2. 以样本 i 的真实 pgr 作为条件，调用 estimate_from_model；
        3. 与样本 i 的真实各色数量、价值、total.price 比较。
同时给出“忽略 pgr 的全局均值基线”作对比。

注意：伪造/异常样本会在建模阶段被剔除；它们本身不参与打分。
"""

from __future__ import annotations

import statistics

from .ansi import cyan, grey, yellow
from .data import COLORS, PGR_COLORS
from .model import (
    DEFAULT_KERNEL_BW,
    _local_weights,
    _wmean,
    classify_samples,
    estimate_from_model,
    learn_model,
    new_constraints,
)


def _mae(pairs):
    if not pairs:
        return None
    return sum(abs(a - b) for a, b in pairs) / len(pairs)


def _mape(pairs):
    """平均绝对百分比误差（百分比数值，跳过真实值为 0 的点）。"""
    valid = [(a, b) for a, b in pairs if abs(b) > 1e-9]
    if not valid:
        return None
    return sum(abs(a - b) / abs(b) for a, b in valid) / len(valid) * 100.0


def _baseline_estimate(model, target_pgr):
    """基线：不使用 pgr 核加权，直接用全局加权均值/占比。"""
    obs = model.get("obs") or []
    est = {}
    for color in COLORS:
        vals = []
        ws = []
        for o in obs:
            cnt = (o.get("counts") or {}).get(color)
            if cnt is not None:
                vals.append(cnt)
                ws.append(o["weight"])
        est[color] = _wmean(vals, ws) if vals else 0.0

    if target_pgr is not None:
        base = sum(est[c] for c in PGR_COLORS)
        for c in PGR_COLORS:
            est[c] = target_pgr * (est[c] / base) if base > 0 else 0.0
    return est


def backtest(samples, catalog=None, kernel_bw=DEFAULT_KERNEL_BW, verbose=False):
    """执行留一法回测，返回指标字典。

    异常样本（由 classify_samples 判定）不参与训练也不计分。
    """
    observations, excluded = classify_samples(samples, catalog)
    if len(observations) < 3:
        raise ValueError("有效样本太少，无法回测")

    count_err = {c: [] for c in COLORS}
    value_err = {c: [] for c in COLORS}
    total_count_err = []
    total_value_err = []
    total_price_err = []
    base_count_err = {c: [] for c in COLORS}
    base_total_price_err = []
    details = []

    for position, held in enumerate(observations):
        train = observations[:position] + observations[position + 1:]
        model = learn_model(train, catalog, kernel_bw=kernel_bw)
        target_pgr = held.get("pgr")

        constraints = new_constraints()
        constraints["pgr"] = target_pgr
        est = estimate_from_model(model, constraints)

        baseline = _baseline_estimate(model, target_pgr)

        actual_counts = dict(held.get("counts") or {})
        actual_total_count = held.get("total_count")
        if actual_total_count is None and all(actual_counts.get(c) is not None for c in COLORS):
            actual_total_count = sum(actual_counts[c] for c in COLORS)

        row = {
            "index": held.get("index"),
            "pgr": target_pgr,
            "actual": actual_counts,
            "pred": {c: est["count"][c] for c in COLORS},
            "actual_value": dict(held.get("values") or {}),
            "pred_value": {c: est["value"][c] for c in COLORS},
            "base": baseline,
            "total_count": est["total_count"],
            "actual_total_count": actual_total_count,
            "total_value": est["total_value"],
            "total_price": held.get("total_price"),
        }
        details.append(row)

        for color in COLORS:
            actual = (held.get("counts") or {}).get(color)
            if actual is not None:
                count_err[color].append((est["count"][color], actual))
                base_count_err[color].append((baseline[color], actual))

            actual_value = (held.get("values") or {}).get(color)
            if actual_value is not None:
                value_err[color].append((est["value"][color], actual_value))

        if held.get("total_count") is not None:
            total_count_err.append((est["total_count"], held["total_count"]))
        elif all((held.get("counts") or {}).get(c) is not None for c in COLORS):
            actual_total_count = sum(held["counts"][c] for c in COLORS)
            total_count_err.append((est["total_count"], actual_total_count))
        if held.get("total_price") is not None:
            total_price_err.append((est["total_value"], held["total_price"]))
            base_total_price_err.append(
                (
                    sum(baseline[c] * model["unit_price"][c] for c in COLORS),
                    held["total_price"],
                )
            )
        if verbose:
            print(
                f"#{held.get('index'):>3} pgr={str(target_pgr):>4} "
                f"pred total={est['total_value']:,.0f} actual={held.get('total_price')}"
            )

    excluded_details = []
    full_model = learn_model(observations, catalog, kernel_bw=kernel_bw) if observations else None
    sample_by_index = {s.get("index", pos): s for pos, s in enumerate(samples)}
    for e in excluded:
        sample = sample_by_index.get(e["index"])
        if sample is None or full_model is None:
            excluded_details.append({"index": e["index"], "pgr": e["pgr"], "reason": e["reason"]})
            continue
        constraints = new_constraints()
        constraints["pgr"] = sample.get("pgr")
        est = estimate_from_model(full_model, constraints)
        actual_counts = dict(sample.get("counts") or {})
        actual_total_count = sample.get("total_count")
        if actual_total_count is None and all(actual_counts.get(c) is not None for c in COLORS):
            actual_total_count = sum(actual_counts[c] for c in COLORS)
        excluded_details.append({
            "index": e["index"],
            "pgr": e["pgr"],
            "reason": e["reason"],
            "actual": actual_counts,
            "pred": {c: est["count"][c] for c in COLORS},
            "actual_value": dict(sample.get("values") or {}),
            "pred_value": {c: est["value"][c] for c in COLORS},
            "total_count": est["total_count"],
            "actual_total_count": actual_total_count,
            "total_value": est["total_value"],
            "total_price": sample.get("total_price"),
        })

    metrics = {
        "n_valid": len(observations),
        "n_excluded": len(excluded),
        "excluded": excluded,
        "excluded_details": excluded_details,
        "count_mae": {c: _mae(count_err[c]) for c in COLORS},
        "count_mape": {c: _mape(count_err[c]) for c in COLORS},
        "value_mae": {c: _mae(value_err[c]) for c in COLORS},
        "value_mape": {c: _mape(value_err[c]) for c in COLORS},
        "total_count_mae": _mae(total_count_err),
        "total_count_mape": _mape(total_count_err),
        "total_value_mae": _mae(total_price_err),
        "total_value_mape": _mape(total_price_err),
        "baseline_count_mae": {c: _mae(base_count_err[c]) for c in COLORS},
        "baseline_count_mape": {c: _mape(base_count_err[c]) for c in COLORS},
        "baseline_total_value_mae": _mae(base_total_price_err),
        "baseline_total_value_mape": _mape(base_total_price_err),
        "details": details,
    }
    return metrics


def format_backtest(metrics):
    """把回测指标格式化为可打印的字符串。"""
    lines = []
    lines.append(cyan("=== 留一法回测（每个样本都用其余样本训练）==="))
    lines.append(
        grey(
            f"有效样本: {metrics['n_valid']} 条；剔除异常样本: {metrics['n_excluded']} 条"
        )
    )
    for e in metrics["excluded"]:
        lines.append(yellow(f"  - 样本 #{e['index']} (pgr={e['pgr']}): {e['reason']}"))

    lines.append("")
    lines.append(grey(f"{'颜色':<8}{'数量MAE':>12}{'数量MAPE':>12}{'价值MAE':>16}{'价值MAPE':>12}{'基线数量MAE':>14}{'基线数量MAPE':>14}"))
    for color in COLORS:
        def fmt(x, digits=1):
            return "-" if x is None else f"{x:,.{digits}f}"

        lines.append(
            f"{color:<8}"
            f"{fmt(metrics['count_mae'][color]):>12}"
            f"{fmt(metrics['count_mape'][color]):>12}"
            f"{fmt(metrics['value_mae'][color], 0):>16}"
            f"{fmt(metrics['value_mape'][color]):>12}"
            f"{fmt(metrics['baseline_count_mae'][color]):>14}"
            f"{fmt(metrics['baseline_count_mape'][color]):>14}"
        )
    lines.append("")
    lines.append(
        cyan(
            f"综合数量: MAE={metrics['total_count_mae']:.2f}  MAPE={metrics['total_count_mape']:.1f}%"
        )
        if metrics["total_count_mae"] is not None
        else grey("综合数量: 无可用真实值")
    )
    lines.append(
        cyan(
            f"综合价值: MAE={metrics['total_value_mae']:,.0f}  MAPE={metrics['total_value_mape']:.1f}%"
        )
        if metrics["total_value_mae"] is not None
        else grey("综合价值: 无可用真实值")
    )
    if metrics.get("baseline_total_value_mae") is not None:
        lines.append(
            grey(
                f"基线（忽略 pgr）综合价值: MAE={metrics['baseline_total_value_mae']:,.0f}  "
                f"MAPE={metrics['baseline_total_value_mape']:.1f}%"
            )
        )
    return "\n".join(lines)


def _deviation_rate(pred, actual):
    """偏差率（百分比）= (pred - actual) / actual * 100。

    实际值为 0 时：预测也为 0 记 0.0%；否则返回 None（无法计算百分比）。
    """
    if pred is None or actual is None:
        return None
    if abs(actual) <= 1e-9:
        return 0.0 if abs(pred) <= 1e-9 else None
    return (pred - actual) / abs(actual) * 100.0


def _format_pair(pred, actual, is_money=False):
    """格式化“预测/实际 (偏差率)”片段。"""
    if actual is None:
        return f"预测 {_fmt_sample_num(pred, is_money)}/实际 未统计 (—)"
    rate = _deviation_rate(pred, actual)
    if rate is None:
        rate_text = "—（实际为 0）"
    else:
        rate_text = f"{rate:+.1f}%"
    return (
        f"预测 {_fmt_sample_num(pred, is_money)}/实际 {_fmt_sample_num(actual, is_money)}"
        f" ({rate_text})"
    )


def _fmt_sample_num(x, is_money=False):
    if x is None:
        return "—"
    if is_money:
        return f"{x:,.0f}"
    return f"{x:,.2f}"


def _format_pair(pred, actual, is_money=False):
    """格式化“预测/实际 (偏差率)”片段。"""
    if actual is None:
        return grey(
            f"预测 {_fmt_sample_num(pred, is_money)}/实际 未统计 (—)"
        )
    rate = _deviation_rate(pred, actual)
    if rate is None:
        rate_text = grey("—（实际为 0）")
    else:
        ok = abs(rate) <= 10.0
        color = cyan if ok else yellow
        rate_text = color(f"{rate:+.1f}%")
    return (
        f"预测 {_fmt_sample_num(pred, is_money)}/实际 {_fmt_sample_num(actual, is_money)}"
        f" ({rate_text})"
    )


def _fmt_sample_num(x, is_money=False):
    if x is None:
        return "—"
    if is_money:
        return f"{x:,.0f}"
    return f"{x:,.2f}"


def format_sample_test(metrics, data_path=None):
    """逐样例输出测试结果及偏差率。

    metrics 来自 backtest()：details 中每个样例都有各色数量/价值的预测与实际值，
    以及综合数量、总价。被剔除的异常样例单独列出（不参与打分）。
    """
    lines = []
    title = "=== 样例测试（留一法：每个样例都用其余样本建模后预测）==="
    lines.append(cyan(title))
    if data_path is not None:
        lines.append(grey(f"测试文件: {data_path}"))
    lines.append(
        grey(
            f"有效样本: {metrics['n_valid']} 条；剔除异常样本: {metrics['n_excluded']} 条"
        )
    )
    lines.append(
        grey(
            "说明: 偏差率 = (预测 - 实际) / 实际 × 100%；正数表示预测偏高，负数表示预测偏低；"
            "±10% 内为 cyan，超出为 yellow。"
        )
    )
    lines.append("")

    for row in metrics.get("details") or []:
        lines.append(cyan(f"[#{row['index']}] pgr={row['pgr']}"))
        count_parts = []
        for color in COLORS:
            count_parts.append(
                f"{color} {_format_pair(row['pred'][color], row['actual'].get(color))}"
            )
        lines.append("  数量  " + " | ".join(count_parts))

        value_parts = []
        for color in COLORS:
            actual_value = (row.get("actual_value") or {}).get(color)
            if actual_value is None:
                continue
            value_parts.append(
                f"{color} {_format_pair((row.get('pred_value') or {}).get(color), actual_value, True)}"
            )
        if value_parts:
            lines.append("  价值  " + " | ".join(value_parts))
        else:
            lines.append(grey("  价值  实际值未统计"))

        total_parts = [
            "数量 " + _format_pair(
                row.get("total_count"),
                row.get("actual_total_count"),
            )
        ]
        if row.get("total_price") is not None:
            total_parts.append(
                "价值 " + _format_pair(row.get("total_value"), row.get("total_price"), True)
            )
        else:
            total_parts.append(grey("价值 实际未统计"))
        lines.append("  综合  " + " | ".join(total_parts))
        lines.append("")

    for e in metrics.get("excluded_details") or metrics["excluded"]:
        lines.append(
            yellow(
                f"[异常剔除·仅参考] #{e['index']} pgr={e['pgr']} — 不参与打分（{e['reason']}）"
            )
        )
        if e.get("pred") is not None:
            count_parts = []
            for color in COLORS:
                count_parts.append(
                    f"{color} {_format_pair(e['pred'][color], e['actual'].get(color))}"
                )
            lines.append("  数量  " + " | ".join(count_parts))
            value_parts = []
            for color in COLORS:
                actual_value = (e.get("actual_value") or {}).get(color)
                if actual_value is None:
                    continue
                value_parts.append(
                    f"{color} {_format_pair((e.get('pred_value') or {}).get(color), actual_value, True)}"
                )
            if value_parts:
                lines.append("  价值  " + " | ".join(value_parts))
            total_parts = [
                "数量 " + _format_pair(
                    e.get("total_count"),
                    e.get("actual_total_count"),
                )
            ]
            if e.get("total_price") is not None:
                total_parts.append(
                    "价值 " + _format_pair(e.get("total_value"), e.get("total_price"), True)
                )
            else:
                total_parts.append(grey("价值 实际未统计"))
            lines.append("  综合  " + " | ".join(total_parts))
        lines.append("")

    lines.append(grey("--- 汇总（全部有效样例）---"))
    lines.append(grey(f"{'颜色':<8}{'数量MAE':>10}{'数量MAPE':>10}{'价值MAE':>14}{'价值MAPE':>10}"))
    for color in COLORS:
        def fmt(x, digits=1):
            return "-" if x is None else f"{x:,.{digits}f}"

        lines.append(
            f"{color:<8}"
            f"{fmt(metrics['count_mae'][color]):>10}"
            f"{fmt(metrics['count_mape'][color]):>10}"
            f"{fmt(metrics['value_mae'][color], 0):>14}"
            f"{fmt(metrics['value_mape'][color]):>10}"
        )
    if metrics.get("total_count_mae") is not None:
        lines.append(
            cyan(
                f"综合数量: MAE={metrics['total_count_mae']:.2f}  "
                f"MAPE={metrics['total_count_mape']:.1f}%"
            )
        )
    if metrics.get("total_value_mae") is not None:
        lines.append(
            cyan(
                f"综合价值: MAE={metrics['total_value_mae']:,.0f}  "
                f"MAPE={metrics['total_value_mape']:.1f}%"
            )
        )
    return "\n".join(lines)


def run_sample_test(data_path, items_path, kernel_bw=DEFAULT_KERNEL_BW):
    """读取文件并执行样例测试，返回 (metrics, samples)。"""
    from .data import build_catalog_stats, build_samples, load_catalog, load_jsonc

    raw = load_jsonc(str(data_path))
    samples = build_samples(raw)
    catalog = None
    if items_path:
        catalog = build_catalog_stats(load_catalog(str(items_path)))
    metrics = backtest(samples, catalog, kernel_bw=kernel_bw)
    return metrics, samples


if __name__ == "__main__":
    import argparse

    from .data import build_catalog_stats, build_samples, load_catalog, load_jsonc

    from .ansi import set_color_mode

    parser = argparse.ArgumentParser(description="留一法回测")
    parser.add_argument("--data", default="examples.jsonc")
    parser.add_argument("--test", dest="test_data", default=None,
                        help="以该文件作为测试样例，逐样例输出预测结果与偏差率")
    parser.add_argument("--items", default="Items.json")
    parser.add_argument("--bw", type=float, default=DEFAULT_KERNEL_BW)
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--color", choices=("auto", "always", "never"), default="auto",
                        help="终端颜色：auto 仅 TTY 着色，always 强制，never 关闭")
    args = parser.parse_args()
    set_color_mode(args.color)

    data_path = args.test_data if args.test_data is not None else args.data
    raw = load_jsonc(data_path)
    samples = build_samples(raw)
    catalog = build_catalog_stats(load_catalog(args.items))
    metrics = backtest(samples, catalog, kernel_bw=args.bw, verbose=args.verbose)
    if args.test_data is not None:
        print(format_sample_test(metrics, data_path))
    else:
        print(format_backtest(metrics))
