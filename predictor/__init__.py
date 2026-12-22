#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""预测工具包：数据读取、统计建模、回测与交互式命令行。"""

from .data import COLORS, PGR_COLORS, load_jsonc, load_catalog, build_catalog_stats, build_samples
from .model import (
    DEFAULT_KERNEL_BW,
    learn_model,
    estimate_from_model,
    explain_estimate,
    new_constraints,
)
from .progressive import (
    build_condition_ladder,
    progressive_test,
    format_progressive_test,
    run_progressive_test,
)

__all__ = [
    "COLORS",
    "PGR_COLORS",
    "load_jsonc",
    "load_catalog",
    "build_catalog_stats",
    "build_samples",
    "DEFAULT_KERNEL_BW",
    "learn_model",
    "estimate_from_model",
    "explain_estimate",
    "new_constraints",
    "build_condition_ladder",
    "progressive_test",
    "format_progressive_test",
    "run_progressive_test",
]
