"""slover 示例 / 冒烟脚本。

构建：
    cmake -S . -B build -G "MinGW Makefiles" -DCMAKE_CXX_COMPILER=C:/Dev/LLVM/bin/clang++.exe
    cmake --build build

运行：
    python main.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "build"))

import slover


def run_examples():
    # 示例 1：会用到 ROUND，长度 3 的 [10,10,20] 与长度 4 的 [10,10,10,20]
    solver = slover.Solver()
    colors = solver.load_items(os.path.join(ROOT, "assets", "Items.json"))
    print("colors:", colors)

    # 用红颜色表做一次真实的求解
    combos, truncated = solver.solve(
        "red", 1.8, 1100000, False,
        [slover.Mode.ROUND], 10, 3,
    )
    print(f"red / avg=1100000 / may_count=1.8 -> {len(combos)} 个组合, truncated={truncated}")
    for combo in combos:
        print("  ", [f"{it.name}({it.price})" for it in combo])


if __name__ == "__main__":
    run_examples()
