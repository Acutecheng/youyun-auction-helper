#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""兼容入口：保留 analyze.py 的调用方式，实际实现位于 predictor 包。

用法（与旧版一致）：
    python analyze.py

模块划分：
    predictor/data.py      读取 JSONC 样本与物品表、规范化样本结构
    predictor/model.py     清洗降权、pgr 核加权建模、条件估算、解释
    predictor/cli.py       交互式命令行与输出展示
    predictor/backtest.py  留一法回测与误差报告
"""

from predictor.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
