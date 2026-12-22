#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""交互式命令行界面（CLI）。

命令语义与旧版 analyze.py 保持一致：
    pgr <count>
    <color> <</<=/>/>=/= <count> [-f/--force]
    <color> avg <price> [-f/--force]
    reset
    reload
    explain
    exit / quit
"""

from __future__ import annotations

import argparse
import shlex
import sys
from pathlib import Path

from .data import (
    COLORS,
    COLOR_ALIASES,
    build_catalog_stats,
    build_samples,
    load_catalog,
    load_jsonc,
)
from .ansi import cyan, grey, red, set_color_mode, yellow
from .boost import boost_analyze, format_boost, format_boost_table
from .itemguess import SolverUnavailable, format_guess, guess_items
from .model import (
    DEFAULT_KERNEL_BW,
    explain_estimate,
    estimate_from_model,
    learn_model,
    new_constraints,
    merge_ranges,
    make_range,
    parse_number,
    fmt_num,
    fmt_money,
    fmt_weight,
    fmt_range,
)


# ---------------------------------------------------------------------------
# 打印
# ---------------------------------------------------------------------------

def print_model(model):
    print(cyan("\n=== 从样本学习到的权重模型 ==="))

    header = (
        f"{'颜色':<8}"
        f"{'数量均值':>10}"
        f"{'数量范围':>14}"
        f"{'单位均价':>14}"
        f"{'均价来源':>18}"
    )
    print(grey(header))
    print(grey("-" * len(header)))

    for color in COLORS:
        obs = model["obs"]
        vals = [
            (o.get("counts") or {}).get(color)
            for o in obs
            if (o.get("counts") or {}).get(color) is not None
        ]
        count_range = f"{min(vals)}~{max(vals)}" if vals else "-"
        print(
            f"{color:<8}"
            f"{fmt_num(model['count_mean'].get(color)):>10}"
            f"{count_range:>14}"
            f"{fmt_money(model['unit_price'].get(color)):>14}"
            f"{model['unit_price_source'].get(color, '-'):>18}"
        )

    ratios = model.get("pgr_ratio") or {}
    print(
        grey(
            f"\npgr 比例: "
            f"purple={fmt_weight(ratios.get('purple'))}, "
            f"golden={fmt_weight(ratios.get('golden'))}, "
            f"red={fmt_weight(ratios.get('red'))}"
        )
    )
    print(
        grey(
            f"total.price 样本均值: {fmt_money(model['total_price_mean'])}"
            f"  中位数: {fmt_money(model['total_price_median'])}"
        )
    )
    print(
        grey(
            f"有效样本: {len(model.get('obs') or [])} 条；"
            f"剔除异常样本: {len(model.get('excluded') or [])} 条；"
            f"核带宽 bw={model.get('kernel_bw', DEFAULT_KERNEL_BW)}"
        )
    )
    for e in model.get("excluded") or []:
        print(yellow(f"  剔除样本 #{e['index']} (pgr={e['pgr']}): {e['reason']}"))


def print_estimate(model, constraints, est):
    print(cyan("\n=== 基于权重模型的估算结果 ==="))

    print(grey("当前约束:"))
    print(grey(f"  pgr: {'= ' + str(constraints['pgr']) if constraints['pgr'] is not None else '无'}"))

    count_parts = []
    for color in COLORS:
        low, high = constraints["counts"][color]
        if low is not None or high is not None:
            count_parts.append(f"{color} {fmt_range(low, high)}")
    print(grey("  count: " + ("; ".join(count_parts) if count_parts else "无")))

    avg_parts = []
    for color in COLORS:
        target = constraints["avgs"][color]
        if target is not None:
            avg_parts.append(f"{color} avg={fmt_money(target)}")
    print(grey("  avg: " + ("; ".join(avg_parts) if avg_parts else "无")))

    if est.get("pgr_message"):
        print(yellow(est["pgr_message"]))

    header = (
        f"{'颜色':<8}"
        f"{'估计数量':>10}"
        f"{'数量区间':>16}"
        f"{'单位均价':>14}"
        f"{'均价来源':>14}"
        f"{'估计总价':>16}"
        f"{'价值权重':>10}"
    )
    print(grey("\n" + header))
    print(grey("-" * len(header)))

    for color in COLORS:
        low, high = est["count_range"].get(color, (None, None))
        print(
            f"{color:<8}"
            f"{fmt_num(est['count'][color]):>10}"
            f"{fmt_num(low) + '~' + fmt_num(high):>16}"
            f"{fmt_money(est['unit_price'][color]):>14}"
            f"{est['price_source'][color]:>14}"
            f"{fmt_money(est['value'][color]):>16}"
            f"{fmt_weight(est['value_weight'][color]):>10}"
        )

    avg_unit = None
    if est["total_count"] > 0:
        avg_unit = est["total_value"] / est["total_count"]

    print(grey("-" * len(header)))
    print(
        cyan(
            f"{'total':<8}"
            f"{fmt_num(est['total_count']):>10}"
            f"{'-':>16}"
            f"{fmt_money(avg_unit):>14}"
            f"{'加权平均':>14}"
            f"{fmt_money(est['total_value']):>16}"
            f"{'100.0%':>10}"
        )
    )

    print(
        cyan(
            f"\n模型估计总价: {fmt_money(est['total_value'])}"
            f"  (基于颜色数量 × 单位均价求和)"
        )
    )
    print(
        grey(
            f"样本 total.price 局部参考: {fmt_money(est.get('total_price_ref'))}"
            f"  中位数参考: {fmt_money(est.get('total_price_ref_median'))}"
            f"  有效样本量 ESS≈{est.get('effective_n', 0):.1f}"
            f"  可信度: {est.get('confidence', '-')}"
        )
    )


# ---------------------------------------------------------------------------
# 解析辅助（自带，避免依赖旧 analyze.py）
# ---------------------------------------------------------------------------

def _resolve_paths(base: Path, data_path: str, items_path: str):
    data = Path(data_path)
    if not data.is_absolute():
        data = base / data
    items = Path(items_path)
    if not items.is_absolute():
        items = base / items
    return data, items


def load_data_and_model(data_path: Path, items_path: Path, kernel_bw: float):
    raw_data = load_jsonc(str(data_path))
    samples = build_samples(raw_data)
    catalog = None
    if items_path.exists():
        catalog = build_catalog_stats(load_catalog(str(items_path)))
    model = learn_model(samples, catalog, kernel_bw=kernel_bw)
    return samples, model


def _resolve_existing(path_text: str, root: Path) -> Path:
    """解析路径：先按当前目录，找不到再按项目根目录。"""
    candidate = Path(path_text)
    if candidate.is_absolute():
        return candidate
    cwd_candidate = (Path.cwd() / candidate).resolve()
    if cwd_candidate.exists():
        return cwd_candidate
    return (root / candidate).resolve()


def main(argv=None):
    parser = argparse.ArgumentParser(description="样本预测工具（交互式）")
    parser.add_argument("--data", default=None, help="样本数据路径 (默认 examples.jsonc)")
    parser.add_argument("--items", default=None, help="物品表路径 (默认 Items.json)")
    parser.add_argument("--bw", type=float, default=DEFAULT_KERNEL_BW, help="pgr 核带宽")
    parser.add_argument(
        "--test",
        dest="test_data",
        default=None,
        metavar="FILE",
        help="对指定样例文件做留一法测试，逐样例输出预测结果与偏差率后退出",
    )
    parser.add_argument(
        "--test-progressive",
        dest="test_progressive_data",
        default=None,
        metavar="FILE",
        help="渐进条件测试：逐步引入样例自身已知条件，观察偏差收敛到 ±tol 以内",
    )
    parser.add_argument(
        "--tol",
        type=float,
        default=10.0,
        help="渐进条件测试的达标容差百分比（默认 10）",
    )
    parser.add_argument(
        "--color",
        choices=("auto", "always", "never"),
        default="auto",
        help="终端颜色：auto 仅 TTY 着色，always 强制，never 关闭（默认 auto）",
    )
    parser.add_argument(
        "--guess",
        dest="guess_spec",
        default=None,
        metavar="COLOR:AVG[:COUNT]",
        help="按物品表反推可能组合（C++ solver），如 --guess=red:1100000:1.8",
    )
    parser.add_argument(
        "--modes",
        default=None,
        metavar="M1,M2",
        help="guess 的取整规则，逗号分隔：EXACT,FLOOR,CEIL,ROUND,TRUNC（默认 ROUND,TRUNC）",
    )
    parser.add_argument(
        "--max-combos",
        dest="max_combos",
        type=int,
        default=10,
        help="guess 最多返回的组合数（默认 10；<=0 不限制）",
    )
    parser.add_argument(
        "--max-len",
        dest="max_len",
        type=int,
        default=None,
        help="guess 的数量搜索上限（默认交给 solver：ceil(may_count)+10）",
    )
    parser.add_argument(
        "--may-count-is-min",
        dest="may_count_is_min",
        action="store_true",
        help="guess 中将数量分析值视为下界（对应 solver 的 may_count_is_min）",
    )
    parser.add_argument(
        "--boost",
        action="store_true",
        help="boost 模式：基础功能不变，额外对已手动指定 avg 的颜色用 C++ solver 校验数量/总价",
    )
    parser.add_argument(
        "--boost-window",
        dest="boost_window",
        type=int,
        default=2,
        help="boost 模式的候选件数范围：模型估计数量 ±N（默认 2）",
    )
    parser.add_argument(
        "--boost-avg-tolerance",
        dest="boost_avg_tol",
        type=float,
        default=0.02,
        help="boost 模式允许的可达均价偏移比例（默认 0.02，即 ±2%%）",
    )
    parser.add_argument(
        "--boost-max-count",
        dest="boost_max_count",
        type=int,
        default=30,
        help="boost 模式中 solver 校验的最大件数（默认 30）",
    )
    args = parser.parse_args(argv)
    set_color_mode(args.color)
    boost_enabled = bool(args.boost)

    root = Path(__file__).resolve().parent.parent
    items_arg = args.items if args.items is not None else str(root / "Items.json")
    items_path = Path(items_arg).resolve()

    if args.guess_spec is not None:
        parts = args.guess_spec.split(":")
        if not parts or parts[0] not in COLOR_ALIASES:
            print(red(f"未知颜色或格式错误: {args.guess_spec}（应为 COLOR:AVG[:COUNT]）"), file=sys.stderr)
            return 1
        color = COLOR_ALIASES[parts[0]]
        try:
            avg = parse_number(parts[1]) if len(parts) >= 2 and parts[1] else None
            est_count = parse_number(parts[2]) if len(parts) >= 3 and parts[2] else None
        except (ValueError, IndexError):
            print(red(f"格式错误: {args.guess_spec}（应为 COLOR:AVG[:COUNT]）"), file=sys.stderr)
            return 1
        if len(parts) > 3 or avg is None:
            print(red(f"格式错误: {args.guess_spec}（应为 COLOR:AVG[:COUNT]）"), file=sys.stderr)
            return 1
        if not items_path.exists():
            print(red(f"错误: 找不到物品表 {items_path}"), file=sys.stderr)
            return 1
        try:
            result = guess_items(
                items_path, color, avg=avg, est_count=est_count,
                modes=args.modes, max_combinations=args.max_combos,
                max_len=args.max_len, may_count_is_min=args.may_count_is_min,
            )
        except SolverUnavailable as exc:
            print(red(str(exc)), file=sys.stderr)
            return 1
        except Exception as exc:
            print(red(f"组合猜测失败: {exc}"), file=sys.stderr)
            return 1
        print(format_guess(result))
        return 0

    if args.test_progressive_data is not None:
        from .progressive import format_progressive_test, run_progressive_test

        test_path = _resolve_existing(args.test_progressive_data, root)
        if not test_path.exists():
            print(red(f"错误: 找不到测试文件 {test_path}"), file=sys.stderr)
            return 1
        try:
            result = run_progressive_test(
                test_path, items_path, kernel_bw=args.bw, tolerance=args.tol
            )
        except Exception as e:
            print(red(f"测试失败: {e}"), file=sys.stderr)
            return 1
        print(format_progressive_test(result, str(test_path)))
        return 0

    if args.test_data is not None:
        from .backtest import format_sample_test, run_sample_test

        test_path = _resolve_existing(args.test_data, root)
        if not test_path.exists():
            print(red(f"错误: 找不到测试文件 {test_path}"), file=sys.stderr)
            return 1
        try:
            metrics, samples = run_sample_test(test_path, items_path, kernel_bw=args.bw)
        except Exception as e:
            print(red(f"测试失败: {e}"), file=sys.stderr)
            return 1
        print(format_sample_test(metrics, str(test_path)))
        return 0

    data_arg = args.data if args.data is not None else str(root / "examples.jsonc")
    data_path = Path(data_arg).resolve()

    if not data_path.exists():
        print(red(f"错误: 找不到文件 {data_path}"), file=sys.stderr)
        return 1

    samples, model = load_data_and_model(data_path, items_path, args.bw)

    print(cyan(f"已读取 {len(samples)} 条样本: {data_path}"))
    print_model(model)

    if boost_enabled:
        print(yellow(
            "Boost 模式已开启：仅对手动指定 avg 的颜色用 C++ solver 校验数量与总价。"
        ))

    constraints = new_constraints()

    def estimate_and_print():
        """统一入口：估算 +（boost 模式下）solver 辅助分析。"""
        est = estimate_from_model(model, constraints)
        print_estimate(model, constraints, est)
        if boost_enabled:
            try:
                boost = boost_analyze(
                    est,
                    model.get("catalog") or {},
                    items_path,
                    constraints=constraints,
                    window=args.boost_window,
                    max_offset=args.boost_avg_tol,
                    max_solver_count=args.boost_max_count,
                )
                print(format_boost(boost, constraints))
                print(format_boost_table(boost, est))
            except SolverUnavailable as exc:
                print(yellow(str(exc)))
            except Exception as exc:
                print(yellow(f"boost 分析失败: {exc}"))
        return est

    print(grey("\n可用命令:"))
    print(grey("  pgr <count>"))
    print(grey("  <color> <</<=/>/>=/= <count> [-f/--force]"))
    print(grey("  <color> avg <price> [-f/--force]"))
    print(grey("  <color> guess [avg] [count]   # 按物品表反推可能的物品组合"))
    print(grey("  explain       # 解释当前估算所用的样本、权重与依据"))
    print(grey("  reset"))
    print(grey("  reload        # 重新读取样本并重建模型"))
    print(grey("  exit / quit"))
    if boost_enabled:
        print(grey("Boost: 仅对已手动指定 avg 的颜色做 C++ solver 校验（--boost-window / --boost-avg-tolerance / --boost-max-count 可调）"))
    print(grey("颜色: green, blue, purple, golden, red"))
    print(grey("说明: 估算基于从样本学习到的核加权模型，不依赖样本精确匹配。"))

    while True:
        try:
            line = input("\n约束> ").strip()
        except (EOFError, KeyboardInterrupt):
            print(grey("\n退出。"))
            break

        if not line:
            continue

        if line in ("exit", "quit"):
            print(grey("退出。"))
            break

        try:
            tokens = shlex.split(line)
        except ValueError as e:
            print(red(f"命令解析失败: {e}"))
            continue

        if not tokens:
            continue

        cmd = tokens[0].lower()

        if cmd == "reload":
            if not data_path.exists():
                print(red(f"错误: 找不到文件 {data_path}"))
                continue
            try:
                samples, model = load_data_and_model(data_path, items_path, args.bw)
            except Exception as e:
                print(red(f"重加载失败，保留旧模型: {e}"))
                continue
            constraints = new_constraints()
            print(cyan(f"已重新加载 {len(samples)} 条样本，约束已重置。"))
            print_model(model)
            estimate_and_print()
            continue

        if cmd == "reset":
            constraints = new_constraints()
            print(cyan("已重置所有约束，开始新一轮。"))
            estimate_and_print()
            continue

        if cmd == "explain":
            est = estimate_from_model(model, constraints)
            for row in explain_estimate(model, constraints, est):
                print(grey("  " + row))
            continue

        force = False
        filtered_tokens = []
        for token in tokens:
            if token in ("-f", "--force"):
                force = True
            else:
                filtered_tokens.append(token)
        tokens = filtered_tokens

        if not tokens:
            print(red("命令不完整。"))
            continue

        if cmd == "pgr":
            if len(tokens) != 2:
                print(grey("用法: pgr <count>"))
                continue

            try:
                value = int(parse_number(tokens[1]))
            except ValueError:
                print(red("pgr 的 count 必须是整数。"))
                continue

            if value < 0:
                print(red("pgr 的 count 不能为负数。"))
                continue

            if constraints["pgr"] is not None and constraints["pgr"] != value:
                print(
                    yellow(
                        f"冲突: 已有 pgr = {constraints['pgr']}，"
                        f"新输入 pgr = {value}。请使用 reset 重置。"
                    )
                )
                continue

            constraints["pgr"] = value
            print(cyan(f"已设置 pgr = {value}"))

            estimate_and_print()
            continue

        color_key = cmd
        if color_key not in COLOR_ALIASES:
            print(red(f"未知命令或颜色: {tokens[0]}"))
            continue

        color = COLOR_ALIASES[color_key]

        if len(tokens) >= 2 and tokens[1].lower() == "guess":
            # <color> guess [avg] [count]
            avg = None
            est_count = None
            try:
                if len(tokens) >= 3:
                    avg = parse_number(tokens[2])
                if len(tokens) >= 4:
                    est_count = parse_number(tokens[3])
            except ValueError:
                print(red(f"用法: {color} guess [avg] [count]"))
                continue
            if len(tokens) > 4 or avg is None:
                print(red(f"用法: {color} guess [avg] [count]"))
                continue
            try:
                result = guess_items(
                    items_path, color, avg=avg, est_count=est_count,
                    modes=args.modes, max_combinations=args.max_combos,
                    max_len=args.max_len, may_count_is_min=args.may_count_is_min,
                )
            except SolverUnavailable as exc:
                print(red(str(exc)))
                continue
            except Exception as exc:
                print(red(f"组合猜测失败: {exc}"))
                continue
            print(format_guess(result))
            continue

        if len(tokens) < 2:
            print(
                grey(
                    f"用法: {color} <</<=/>/>=/= <count> [-f] "
                    f"或 {color} avg <price> [-f]"
                )
            )
            continue

        if tokens[1].lower() == "avg":
            if len(tokens) != 3:
                print(grey(f"用法: {color} avg <price> [-f/--force]"))
                continue

            try:
                target = parse_number(tokens[2])
            except ValueError:
                print(red("avg 的 price 必须是数字。"))
                continue

            if target < 0:
                print(red("avg 的 price 不能为负数。"))
                continue

            old_target = constraints["avgs"][color]

            if old_target is not None and abs(old_target - target) > 1e-9:
                if not force:
                    print(
                        yellow(
                            f"冲突: {color} 已有 avg = {fmt_money(old_target)}，"
                            f"新输入 avg = {fmt_money(target)}。"
                            f"使用 -f/--force 可覆盖。"
                        )
                    )
                    continue

                print(
                    yellow(
                        f"已覆盖 {color} 的均价目标: "
                        f"{fmt_money(old_target)} -> {fmt_money(target)}"
                    )
                )

            constraints["avgs"][color] = target
            print(cyan(f"已设置 {color} avg = {fmt_money(target)}"))

            estimate_and_print()
            continue

        if len(tokens) != 3:
            print(grey(f"用法: {color} <</<=/>/>=/= <count> [-f/--force]"))
            continue

        op = tokens[1]

        if op not in ("<", "<=", ">", ">=", "="):
            print(red(f"不支持的操作符: {op}"))
            continue

        try:
            count = int(parse_number(tokens[2]))
        except ValueError:
            print(red("count 必须是整数。"))
            continue

        if count < 0:
            print(red("count 不能为负数。"))
            continue

        new_low, new_high = make_range(op, count)
        old_low, old_high = constraints["counts"][color]

        if force:
            constraints["counts"][color] = (new_low, new_high)
            print(
                cyan(
                    f"已覆盖 {color} 的数量约束: "
                    f"{fmt_range(old_low, old_high)} -> "
                    f"{fmt_range(new_low, new_high)}"
                )
            )
        else:
            merged_low, merged_high = merge_ranges(
                old_low, old_high, new_low, new_high
            )

            conflict = (
                merged_low is not None
                and merged_high is not None
                and merged_low > merged_high
            )

            if conflict:
                print(
                    yellow(
                        f"冲突: {color} 当前约束为 {fmt_range(old_low, old_high)}，"
                        f"新约束为 {color} {op} {count}。"
                        f"使用 -f/--force 可覆盖该颜色的旧数量约束。"
                    )
                )
                continue

            constraints["counts"][color] = (merged_low, merged_high)
            print(
                cyan(
                    f"已更新 {color} 的数量约束为: "
                    f"{fmt_range(merged_low, merged_high)}"
                )
            )

        estimate_and_print()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
