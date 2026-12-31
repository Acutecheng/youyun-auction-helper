# 命令行预测与回测

本文整理自 [FullError11/bbb_tool 的原版说明](https://github.com/FullError11/bbb_tool/blob/25412216018fef01ef96c15be3856b0310dfb953/README.md)。以下命令在仓库根目录执行，回测数据仅对应原版命令行模型，不代表游云网页版的准确率。完整测试还需要安装网页依赖并构建 C++ 扩展，详见[首页](../README.md)。

根据 `examples.jsonc` 样本数据集，在用户不断引入条件（pgr、各色数量范围、各色均价）时，
预测绿（green）/蓝（blue）/紫（purple）/金（golden）/红（red）各色及综合（total）的数量与价值。
命令行基础预测使用 Python 标准库；`--guess` 与 `--boost` 的
物品组合求解调用 `solver/` 下的 C++ 扩展（pybind11，需先按下方说明构建）。

## 快速开始

```powershell
# 交互式预测
python analyze.py

# 逐样例测试：输出每个样例的预测结果与偏差率（只给 pgr）
python analyze.py --test=examples.jsonc

# 渐进条件测试：逐步引入样例已知条件，看偏差如何收敛到 ±10%
python analyze.py --test-progressive=examples.jsonc

# 按 Items.json 反推可能的物品组合：COLOR:AVG[:COUNT]
python analyze.py --guess=red:1100000:1.8
python analyze.py --guess=red:2293333:1.9

# boost 模式：交互功能与默认相同，每次估算后追加 C++ solver 的数量/总价校验
python analyze.py --boost
python analyze.py --boost --boost-window=3 --boost-avg-tolerance=0.05

# 留一法回测（汇总指标）
python -m predictor.backtest

# 单元测试（含 --guess 的 C++ solver 测试；需先构建 solver/build）
python -m unittest discover -s tests -v
```

### `--test=<file>` 逐样例测试

对指定样例文件做留一法测试：每个样例都用其余样本建模后预测，逐样例输出：

- 各色（green / blue / purple / golden / red）数量与价值的 **预测值 / 实际值 / 偏差率**
- 综合（total）数量与价值
- 实际未统计的字段显示“未统计”，实际为 0 时偏差率显示“—（实际为 0）”
- 末尾汇总各色数量/价值的 MAE、MAPE；被判定为异常/伪造的样例单独列出（不参与打分）

偏差率定义：`(预测 - 实际) / 实际 × 100%`，正数表示预测偏高，负数表示预测偏低。
可配合 `--items`、`--bw` 使用，例如 `python analyze.py --test=examples.jsonc --bw=0.3`。

注意：该模式下只用 pgr 作为条件，偏差较大（总价 MAPE ≈ 23%）属客观规律——
仅凭 pgr 无法确定具体物品构成。要评估条件增加后的效果，用下面的渐进条件测试。

### `--test-progressive=<file>` 渐进条件测试

对每个样例（留一法训练）按样例自身已知字段逐步加入条件：

```text
pgr → red >= → purple avg → golden >= → golden avg → red avg
    → purple >= → blue >= → blue avg → green >= → 各色精确数量
```

每一步输出总数量、总价的预测值与偏差率（✓ / ✗ 是否在容差内），并给出：

- 每个样例在第几个条件后首次达标（`--tol` 可调，默认 10%）；
- 按条件类型汇总（pgr / count_lb / avg / count_eq）的平均与最大偏差；
- 达标样例数、所需条件数分布；缺少总数量/总价真实值的样例单列、不参与判定。

样例里缺失的字段会跳过（如 blue.price 恒为 null 不会出现 blue avg 条件）。

### `--guess=COLOR:AVG[:COUNT]` 物品组合猜测（C++ solver 实现）

结合 `Items.json` 的物品价格表与给定的均价/数量分析值，反推可能的物品组合。
具体计算由 [`solver/`](solver/) 下的 C++ 实现完成（pybind11 提供 Python 绑定），
本项目的 [`predictor/itemguess.py`](predictor/itemguess.py) 只负责加载扩展与展示结果。

C++ 扩展需要先构建（产物在 `solver/build/`）：

```powershell
cmake -S solver -B solver/build -G "MinGW Makefiles" -DCMAKE_CXX_COMPILER=C:/Dev/LLVM/bin/clang++.exe
cmake --build solver/build
```

用法：

```text
python analyze.py --guess=red:1100000:1.8
python analyze.py --guess=red:2293333:1.9
python analyze.py --guess=red:826667:1.9

# 可选参数
--modes=ROUND,TRUNC     取整规则（EXACT/FLOOR/CEIL/ROUND/TRUNC，默认 ROUND,TRUNC）
--max-combos=10         最多返回组合数（默认 10；<=0 不限制）
--max-len=12            数量搜索上限（默认交给 solver：ceil(may_count)+10）
--may-count-is-min      把数量分析值视为下界（对应 solver 的 may_count_is_min）
```

- 均价取整后作为目标平均 `avg`；数量分析值作为 `may_count`。
- 可行组合需满足：其平均值在至少一种给定取整规则下等于 `avg`，元素来自该颜色的物品价格表、可重复、非降序。
- 输出按数量 n 分组；`可行长度 [...] 均为 d 的倍数` 一行是从结果中统计出的所有可行长度的最大公约数。
- 返回数量达到上限时标注“结果被截断”。

示例（默认 ROUND+TRUNC，max-combos=10）：

```text
python analyze.py --guess=red:1100000:1.8
  目标均价: 1,100,000   数量分析值: 1.8
  n=2  [280,000, 1,920,000] 合计 2,200,000 均价 1,100,000.0
  返回 10 个组合（已达上限 10，结果被截断）

python analyze.py --guess=red:2293333:1.9
  可行长度 [6, 9] 均为 3 的倍数
  n=6  [304,000, 325,000, 715,000, 896,000, 5,760,000, 5,760,000] 合计 13,760,000

python analyze.py --guess=red:826667:1.9
  可行长度 [3, 6] 均为 3 的倍数
  n=3  [140,000, 420,000, 1,920,000] 合计 2,480,000
       [280,000, 280,000, 1,920,000] 合计 2,480,000
```

交互模式中也可用 `<color> guess [avg] [count]`，例如 `red guess 826667 1.9`。
注意：`Items.json` 中并不存在 `1920000 + 280000 + 280000` = 6,880,000 的 3 件组合
（2,480,000 的 3 件组合有 `[140000, 420000, 1920000]` 与 `[280000, 280000, 1920000]`，
均价约 826,667）；因此 `2293333` 示例的结果是 6 件或 9 件，符合物品表约束。

### `--boost` boost 模式（solver 辅助数量/总价估算）

`python analyze.py --boost` 的基础功能（交互命令、约束、`explain`、`reset`、`reload`）
与默认启动完全一致，只是**每次估算后**追加一段 `Boost 模式：C++ solver 辅助分析`。

**只有用户手动指定了某颜色 `avg`（`<color> avg <price>`）后，该颜色才会调用 solver
计算并辅助分析**；未指定 `avg` 的颜色标记为 `skipped`，不做任何 solver 搜索，表格回退
到基础模型值。

对需要分析的颜色：

- 基础模型给出估计数量 `n_est` 与单位均价 `a_est`（此时 `a_est` 就是用户指定值）；
- 在 `n_est ± boost-window` 的候选件数里，从 `a_est ± boost-avg-tolerance`
  范围内寻找物品表能真正凑出的“可达均价”，用 solver 枚举少量组合确认；
- **优先选精确命中**：若存在候选的“可达均价 == 给定 avg”（偏移 0，即某种取整规则下
  `sum/n` 正好等于 avg），只在这些候选中取件数最接近 `n_est` 的；只有全部候选都只是
  近似命中时，才用“件数偏移 + 0.5×均价偏移”打分。这样不会为了凑一个近似均价而选错
  件数（例如 red avg=774,666、数量估计 2.05 时会选精确命中的 3 件，而不是近似命中的
  2 件）。
- **pgr 再分配**：在 pgr 约束下，solver 确定紫/金/红中的部分颜色后，剩余 pgr 会按
  基础模型估计数量的比例重新分配给其余未确定的 pgr 颜色；已确定两者时剩余一者直接
  取得剩余值。再分配结果写入 boost 分析段与追加表格（来源标为 `pgr 再分配`，数量区间
  为再分配值）。
- 给出**建议件数、可达均价、均价偏移、建议总价**与 solver 枚举到的组合个数；
  状态 `ok` / `infeasible` / `zero` / `skipped`。
- 绿色数量估计≈0 时直接判 0，不做搜索。找不到可达解时用 yellow 提示，不会中断基础流程。

可调参数（可写在命令行，也可以在交互中重新运行）：

| 参数 | 默认 | 含义 |
| --- | ---: | --- |
| `--boost-window` | 2 | 候选件数取 `n_est ± N` |
| `--boost-avg-tolerance` | 0.02 | 可达均价允许偏离 `a_est` 的比例（±2%） |
| `--boost-max-count` | 30 | solver 校验的最大件数，超过则跳过并提示 |

示例（`pgr 12`，随后 `red avg 896000`）：

```text
=== Boost 模式：C++ solver 辅助分析（数量/总价校验）===
当前约束: pgr=12
  基础模型总价: 3,459,669  已分析颜色建议总价: 1,792,000  已分析颜色建议数量合计: 2.0
  solver 分析颜色: red
  搜索范围: 件数 ±2，均价 ±2.0%，取整规则 ROUND, TRUNC

颜色              模型均价      数量估计     建议件数        可达均价        均价偏移      solver总价      状态
green          8,320      0.00        -           -           -             - skipped
blue          23,194     20.00        -           -           -             - skipped
purple        75,481      6.61        -           -           -             - skipped
golden       198,527      3.35        -           -           -             - skipped
red          896,000      2.05        2     896,000           0     1,792,000      ok

  pgr=12 再分配（solver 已确定颜色后，剩余 pgr 按基础模型估计数量比例分给未确定颜色）:
    purple: 6.64，按基础模型均价计总价 501,039（剩余 pgr 10）
    golden: 3.36，按基础模型均价计总价 667,461（剩余 pgr 10）

=== Solver 辅助分析后的估算结果 ===
（手动指定 avg 的颜色用 solver 建议值；其余 pgr 颜色按剩余 pgr 再分配；其他回退基础模型）

颜色            估计数量            数量区间          单位均价          均价来源            估计总价      价值权重
----------------------------------------------------------------------------------------
green         0.00       0.00~0.00         8,320         物品表均值               0      0.0%
blue          20.00     12.20~27.80        23,194   total 反推中位数         463,880     13.5%
purple         6.64       6.64~6.64        75,481       pgr 再分配         501,039     14.6%
golden         3.36       3.36~3.36       198,527       pgr 再分配         667,461     19.5%
red            2.00             1~5       896,000     solver 校验       1,792,000     52.3%
----------------------------------------------------------------------------------------
total        32.00               -       107,012          加权平均     3,424,380    100.0%

Solver 辅助估算总价: 3,424,380  (基于 solver 建议件数 × 可达均价求和)
```

> 说明：模型均价是样本统计量，未必恰好等于某个物品组合的均价（如红色 882,748
> 在 2 件下凑不出，最近可达 896,000）。boost 只在用户给出 `avg` 后才对该颜色做小范围
> 校正；若希望“硬性”按某个均价猜测全部组合，用 `--guess`。

**追加的表格**：每次 boost 分析后还会输出一张与基础估算表同列的
`=== Solver 辅助分析后的估算结果 ===` 表格——手动指定了 `avg` 且 solver 找到可行解的颜色
使用 solver 的建议件数、可达均价与总价（均价来源列显示 `solver 校验`）；未指定 `avg` 的
pgr 颜色使用剩余 pgr 再分配后的数量与按基础模型均价计算的总价（显示 `pgr 再分配`）；
其余颜色回退到基础模型值。表格末尾给出 solver 辅助估算总价。

### 终端颜色

CLI 输出带 ANSI 颜色语义：**grey** 极不重要（帮助、说明、参考值）、**cyan** 重要
（标题、关键结果、成功提示）、**yellow** 警告（冲突、不可行、超容差、异常剔除）、
**red** 错误（非法输入、失败）。默认 `--color=auto`：仅在终端（TTY）且未设置
`NO_COLOR` 时着色，重定向/管道输出保持纯文本；可用 `--color=always` 或
`--color=never` 强制覆盖，`python -m predictor.backtest` 同样支持 `--color`。

## 交互命令

```text
pgr 8               # 指定紫/金/红三色数量之和
blue >= 20          # 给蓝色数量加下界（可叠加，-f/--force 覆盖）
purple avg 80000    # 指定紫色的单位均价
<color> guess [avg] [count]   # 按物品表反推物品组合，如 red guess 826667 1.9
explain             # 解释本次估算用了哪些条件、样本、权重与依据
reset / reload      # 重置约束 / 重新读取样本
quit
```

## 项目结构

```text
analyze.py              兼容入口（保留原 `python analyze.py` 用法）
predictor/
  data.py               读取 JSONC 样本与 Items.json、规范化样本
  model.py              清洗降权、pgr 核加权建模、条件估算、解释
  cli.py                交互式命令行与输出展示
  backtest.py           留一法回测与误差报告（--test）
  progressive.py        渐进条件测试（--test-progressive）
  boost.py              boost 模式：用 C++ solver 校验数量/总价估算
  itemguess.py          物品组合猜测的 Python 封装（调用 solver/ 的 C++ 扩展）
tests/test_predictor.py 单元测试（标准库 unittest）
solver/                 C++ 组合求解器（CMake + pybind11）
```

## 算法说明

1. **异常样本清洗**：对 pgr 与总数在对数空间计算中位数绝对偏差（MAD）稳健 z 值，
   超过阈值（3.5）的样本直接剔除（当前 samples 中已无伪造条目，机制保留）。
   OCR 数据可通过样本的 `"source": "ocr"` 或 `"weight"` 字段获得基础降权；
   价格不在物品表、明细长度与 count 不一致的样本也会再降权。
2. **pgr 核加权**：以 `log(pgr)` 距离构造高斯核，让高 pgr 与低 pgr 的样本互不污染。
   紫/金/红按“邻近样本中该颜色占 pgr 的比例 × 目标 pgr”估计；数量估计用**加权中位数**
   （对高价红色物品等极端样本更稳健）；核带宽默认 0.4，可用 `--bw` 调整，
   `explain` 会给出本次的有效样本量（ESS）与可信度。
3. **gb 与 pgr 制衡**：blue 数量用同一核加权的局部中位数估计，pgr 升高时邻近样本的
   blue 自然下降（数据中二者显著负相关），无需硬编码比例。
4. **单位均价**：优先使用样本里显式列出的价格明细（经 Items.json 校验、剔除未知价），
   取均值；蓝色无显式价格，由 total 反推中位数；缺失时回退 Items.json 的物品表均值。
5. **条件估算**：pgr 约束下紫/金/红按比例分配并满足数量范围（不可行时给出最接近解并提示）；
   未指定 pgr 时各色数量按核加权中位数估计后截断到给定范围；`avg` 覆盖单位均价。
6. **结果区间与可信度**：各色数量附带 ±1 加权标准差的估计区间，并给出 ESS 与可信度等级。

## 回测结果（留一法，bw=0.4，只用 pgr 条件）

| 颜色 | 数量 MAE | 数量 MAPE | 价值 MAE | 价值 MAPE | 基线数量 MAE | 基线数量 MAPE |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| green | 0.0 | - | 0 | - | 0.0 | - |
| blue | 5.7 | 29.3% | - | - | 7.6 | 54.0% |
| purple | 1.6 | 19.6% | 74,641 | 21.5% | 1.8 | 20.2% |
| golden | 1.0 | 21.0% | 247,982 | 33.9% | 1.1 | 24.1% |
| red | 1.1 | 35.2% | 900,278 | 45.1% | 1.2 | 41.6% |

- 有效样本 47 条，剔除异常样本 0 条（当前样本无伪造条目）。
- 综合数量：MAE=5.76，MAPE=16.8%
- 综合价值：MAE=826,956，MAPE=23.4%
- 基线（忽略 pgr，全局均值）：综合价值 MAE=919,553，MAPE=24.3%

> 说明：基线为“忽略 pgr 的全局加权均值”，对比可见核加权在 blue 数量与综合价值上更优；
> golden/red 的数量级本身波动较大，价值 MAPE 偏高属数据固有噪声。

## 渐进条件测试结果（留一法，±10% 容差）

- 45/45 可判定样例全部能在逐步引入条件后达标（另有 2 条缺总价/总数量真实值，不参与判定）。
- 仅 pgr：总价均值|偏差| 23.4%，达标 5/42；全部条件加满后：总价均值|偏差| 2.3%，达标 151/156。
- 达标所需条件数：最少 1，平均 6.1，最多 12。
- 各条件类型汇总（总价平均值|偏差|）：

| 条件类型 | 样本数 | 总价平均|偏差| | 总价达标 | 数量平均|偏差| | 数量达标 |
|---|---:|---:|---:|---:|---:|
| pgr | 42 | 23.4% | 5/42 | 16.8% | 18/42 |
| count_lb | 207 | 9.1% | 143/207 | 12.9% | 114/210 |
| avg | 102 | 13.9% | 52/102 | 17.1% | 41/102 |
| count_eq | 156 | 2.3% | 151/156 | 0.2% | 159/159 |

## 备注

- `examples.jsonc` 的样本已变化（原 pgr=1770 的伪造条目被移除，并新增了一条 pgr=10 样本），
  `Items.json` 未修改。
- 未实现 OCR 自动采集，仅预留了测源权重字段（`source` / `weight`）。
- 这里介绍的是原版命令行预测功能；游云网页的联合求解需按首页说明安装依赖。
