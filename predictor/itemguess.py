#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""物品组合猜测：调用 C++ 求解器（solver，pybind11 绑定）按均价/数量反推组合。

C++ 求解器位于 ``solver/``，实现见 ``solver/src/Solver.cpp``：
给定某颜色的物品价格集合、均价（取整后的 int）、数量分析值 ``may_count``
与取整规则集合（EXACT / FLOOR / CEIL / ROUND / TRUNC），枚举所有满足
``sum / n`` 在至少一种取整规则下等于均价的可重复组合（组合内非降序）。

本模块只做：
1. 加载 ``solver/build`` 下的 ``slover`` 扩展（未构建时给出明确提示）；
2. 把 Python 侧的简单参数转换成 C++ 求解器参数；
3. 把结果整理成便于 CLI 展示的结构（按数量分组、计算合计与均价）。
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_BUILD_DIR = _ROOT / "solver" / "build"

ALL_MODES = ("EXACT", "FLOOR", "CEIL", "ROUND", "TRUNC")
# 默认同时考虑“四舍五入”和“截断”（对应 TODO 说明：非整除时两者都可能）。
DEFAULT_MODES = ("ROUND", "TRUNC")

_BUILD_HINT = (
    "未找到 C++ 求解器构建产物 solver/build/slover*.pyd。\n"
    "请先构建：\n"
    '  cmake -S solver -B solver/build -G "MinGW Makefiles" '
    "-DCMAKE_CXX_COMPILER=C:/Dev/LLVM/bin/clang++.exe\n"
    "  cmake --build solver/build"
)


class SolverUnavailable(RuntimeError):
    """solver 扩展未构建或无法导入。"""


def _load_slover():
    """导入 C++ 扩展模块 slover（优先已安装路径，其次 solver/build）。"""
    try:
        import slover as _slover

        return _slover
    except ImportError:
        pass
    build_dir = str(_BUILD_DIR)
    if build_dir not in sys.path:
        sys.path.insert(0, build_dir)
    try:
        import slover as _slover

        return _slover
    except ImportError as exc:  # pragma: no cover - 依赖构建产物
        raise SolverUnavailable(_BUILD_HINT) from exc


def normalize_modes(modes):
    """规范化取整规则：接受 None / 'ROUND,TRUNC' / ['ROUND'] / Mode 列表。"""
    if modes is None:
        return list(DEFAULT_MODES)
    if isinstance(modes, str):
        items = [part.strip() for part in modes.split(",") if part.strip()]
    else:
        items = list(modes)
    result = []
    for mode in items:
        name = getattr(mode, "name", mode)
        name = str(name).upper()
        if name not in ALL_MODES:
            raise ValueError(
                f"未知的取整规则: {mode}（可用: {', '.join(ALL_MODES)}）"
            )
        if name not in result:
            result.append(name)
    return result or list(DEFAULT_MODES)


def solve_items(
    items_path,
    color,
    avg,
    may_count,
    may_count_is_min=False,
    modes=None,
    max_combinations=30,
    max_len=None,
):
    """直接调用 C++ 求解器，返回 ``(combos, truncated, modes_used)``。

    combos 中每个元素是 C++ 返回的 ``vector<Item>``（可迭代 Item，含
    name/color/shape/price）。``max_len=None`` 时交给 C++ 使用默认上限
    ``ceil(may_count) + 10``。
    """
    slover = _load_slover()
    solver = slover.Solver()
    colors = solver.load_items(str(items_path))
    if not colors:
        raise ValueError(f"无法从 {items_path} 读取物品表")
    if color not in colors:
        raise ValueError(f"物品表中没有颜色 {color}（可用: {', '.join(colors)}）")
    if avg is None:
        raise ValueError("需要提供 avg（均价，按整数取整后作为目标平均）")
    if may_count is None:
        may_count = 1.0

    mode_names = normalize_modes(modes)
    mode_values = [getattr(slover.Mode, name) for name in mode_names]

    try:
        combos, truncated = solver.solve(
            color,
            float(may_count),
            int(round(float(avg))),
            bool(may_count_is_min),
            mode_values,
            int(max_combinations) if max_combinations else 0,
            -1 if max_len is None else int(max_len),
        )
    except Exception as exc:  # pragma: no cover - C++ 侧异常转为可读错误
        raise RuntimeError(f"C++ 求解失败: {exc}") from exc
    return combos, bool(truncated), mode_names


def guess_items(
    items_path,
    color,
    avg,
    est_count=None,
    *,
    count=None,
    modes=None,
    may_count_is_min=False,
    max_combinations=30,
    max_len=None,
):
    """按均价与数量分析值猜测可能的物品组合（使用 C++ 求解器）。

    参数：
        items_path: Items.json 路径（或可被 C++ load_items 读取的 JSON 路径）
        color: green/blue/purple/golden/red
        avg: 单位均价（可带小数，取整后作为 C++ 的目标平均 int）
        est_count: 分析给出的数量估计（浮点，传给 may_count）
        count: 可选的明确数量；给出时只返回该长度的组合
        modes: 取整规则，默认 ROUND + TRUNC
        may_count_is_min: 对应 C++ 的 may_count_is_min（数量下界语义）
        max_combinations: 最多返回组合数（0 表示不限制）
        max_len: 长度上限（None 使用 C++ 默认 ceil(may_count)+10）
    """
    if avg is None:
        raise ValueError("需要提供 avg（均价，按整数取整后作为目标平均）")
    avg_value = float(avg)
    if count is not None:
        may_count = float(count)
        is_min = False
        max_len_eff = int(count)
    else:
        may_count = float(est_count) if est_count is not None else 1.0
        is_min = bool(may_count_is_min)
        max_len_eff = max_len

    combos, truncated, modes_used = solve_items(
        items_path,
        color,
        avg_value,
        may_count,
        may_count_is_min=is_min,
        modes=modes,
        max_combinations=max_combinations,
        max_len=max_len_eff,
    )

    grouped = {}
    all_entries = []
    for combo in combos:
        prices = [int(it.price) for it in combo]
        n = len(prices)
        entry = {
            "count": n,
            "prices": prices,
            "items": [
                {
                    "name": it.name,
                    "color": it.color,
                    "shape": it.shape,
                    "price": int(it.price),
                }
                for it in combo
            ],
            "sum": sum(prices),
            "avg": (sum(prices) / n) if n else 0.0,
        }
        grouped.setdefault(n, []).append(entry)
        all_entries.append(entry)

    lengths = sorted(grouped)
    divisor = 0
    for n in lengths:
        divisor = math.gcd(divisor, n)

    candidates = []
    for n in lengths:
        entries = grouped[n]
        candidates.append({
            "count": n,
            "combos": entries,
            "count_deviation": (
                abs(n - est_count) / est_count * 100.0
                if est_count not in (None, 0)
                else None
            ),
        })

    return {
        "color": color,
        "avg": avg_value,
        "avg_int": int(round(avg_value)),
        "est_count": est_count,
        "count": count,
        "may_count": may_count,
        "may_count_is_min": is_min,
        "modes": modes_used,
        "max_combinations": max_combinations,
        "max_len": max_len_eff,
        "truncated": truncated,
        "total": len(all_entries),
        "lengths": lengths,
        "length_gcd": divisor if divisor > 1 else None,
        "candidates": candidates,
    }


def format_guess(result):
    """把 guess_items 的结果格式化为可打印字符串（带 ANSI 颜色）。"""
    from .ansi import cyan, grey, yellow

    color = result["color"]
    lines = []
    lines.append(cyan(f"物品组合猜测 ({color}，C++ solver):"))
    avg_int = result["avg_int"]
    lines.append(grey(f"  目标均价: {avg_int:,}（输入 {result['avg']:,.1f}）"))
    if result.get("est_count") is not None:
        lines.append(grey(f"  数量分析值: {result['est_count']:g}"))
    if result.get("count") is not None:
        lines.append(grey(f"  指定数量: {result['count']}"))
    lines.append(grey(f"  取整规则: {', '.join(result['modes'])}"))

    if result.get("length_gcd"):
        lines.append(
            yellow(
                f"  可行长度 {result['lengths']} 均为 {result['length_gcd']} 的倍数"
            )
        )

    if result["total"] == 0:
        lines.append(yellow("  没有满足条件的组合。"))
        return "\n".join(lines)

    if result.get("truncated"):
        lines.append(
            yellow(
                f"  返回 {result['total']} 个组合（已达上限 "
                f"{result['max_combinations']}，结果被截断）"
            )
        )
    else:
        lines.append(grey(f"  返回 {result['total']} 个组合（完整）"))

    for cand in result["candidates"]:
        dev_text = ""
        if cand.get("count_deviation") is not None:
            dev_text = f"，数量偏差 {cand['count_deviation']:.1f}%"
        lines.append(cyan(f"  n={cand['count']} ({len(cand['combos'])} 组{dev_text}):"))
        for combo in cand["combos"]:
            items_text = ", ".join(f"{p:,}" for p in combo["prices"])
            lines.append(
                f"      [{items_text}]  合计 {combo['sum']:,}  均价 {combo['avg']:,.1f}"
            )
    return "\n".join(lines)
