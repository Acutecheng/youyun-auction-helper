# TODO

> [!NOTE]
> 已实现.

使用 cpp 完成此题目，并使用 pybind11 提供 python 绑定。

> [!NOTE]
> 题目的签名要求等与已有代码框架存在冲突，以已有代码框架为准。

关于引入第三方库，直接拉取源码到 [third_party](./third_party) 下。

允许无限制引入第三方库。

## 完整题目

### 题目名称

给定数值集合与统计平均值的所有可能组合枚举

### 题目描述

给定一个整数列表 list、一个浮点数量 may_count（由统计模型得出，不精确）、一个整数 avg（组合所有值的平均数，不整除时对小数部分的处理方式不确定），要求返回所有可能的组合（允许相同元素重复出现）。

组合的长度不是固定的，需要同时满足以下条件：

1. 组合长度与 may_count 相关：
   · 若 may_count_is_min == true，组合元素个数不得少于 may_count 个；
   · 若 may_count_is_min == false，组合长度应趋近 may_count，但实际可行长度可能更大（由 avg 和 list 共同决定）。
2. 组合所有元素的平均值，在某种取整规则下等于 avg。由于题目说明"不整除时对小数部分的处理不确定"，需要枚举常见取整规则（精确、向下取整、向上取整、四舍五入、向零取整）。
3. 允许同一个数值重复选取。
4. 组合是无序的，返回时每个组合内部按非降序排列。
5. 当结果数量达到 max_combinations 时立即停止计算，返回已得到的组合。

### 输入参数

参数 类型 说明
list int[] 可选取的数值列表，可能包含重复值
may_count float 统计模型得出的可能数量，不精确
avg int 组合所有值的平均数（取整后）
may_count_is_min bool true 表示组合长度不得少于 may_count；false 表示长度趋近 may_count
max_combinations int 最大返回组合数，达到上限后停止计算；<= 0 表示不限制
modes Mode[] 允许的取整规则集合，例如 {FLOOR, CEIL, ROUND, TRUNC}
maxLen int 长度搜索上限（可选，默认 ceil(may_count) + 10）

### 输出

返回 `vector<vector<int>>`，每个内层 `vector<int>` 是一个可行组合，满足：

· 组合内部非降序；
· 组合长度在 `[minLen, maxLen]` 范围内；
· 组合元素均来自 list，允许重复；
· 组合所有元素之和 S 与长度 n 满足 S/n 在至少一种 Mode 下取整等于 avg；
· 组合总数不超过 max_combinations（若不限制则为全部）。

### 关键定义

#### 长度下限 minLen

· 若 may_count_is_min == true：minLen = max(1, ceil(may_count))；
· 若 may_count_is_min == false：minLen = max(1, floor(may_count))。

注意：minLen 只是搜索起点，实际可行长度可能更大。例如 list = {10, 20}、avg = 13、may_count = 1.1 时，长度 1、2 均无法凑出平均值 13，长度 3 的 {10, 10, 20} 平均 13.33 四舍五入为 13，因此长度至少为 3。

#### 取整规则 Mode

设组合和为 S，长度为 n，目标平均值为 a = avg：

| 模式 | 条件 |
| --- | --- |
| `EXACT` | `S == a * n` |
| `FLOOR` | `a * n <= S < (a + 1) * n` |
| `CEIL` | `(a - 1) * n < S <= a * n` |
| `ROUND` | `2S >= (2a - 1) * n 且 2S < (2a + 1) * n（四舍五入，half-up）` |
| `TRUNC` | `a > 0 同 FLOOR；a < 0 同 CEIL；a == 0 时 -n < S < n` |

组合可行当且仅当在 modes 中至少存在一种模式使其成立。

#### 组合去重

· list 中重复值先去重，因为允许数值重复选取，重复值作为不同下标不产生新的数值组合；
· 组合内部按非降序生成，避免排列导致的重复。

#### 截断策略

按长度从小到大遍历，每个长度内按字典序（非降序组合的生成顺序）枚举。一旦 ans.size() >= max_combinations，立即终止所有递归和长度循环，返回已得到的组合，并通过 truncated 标志告知调用者结果是否完整。

### 示例

#### 示例 1

```text
list = {10, 20}
may_count = 1.1
avg = 13
may_count_is_min = false
modes = {FLOOR, CEIL, ROUND, TRUNC}
max_combinations = 100
maxLen = 5
```

输出（按长度优先）：

```text
[10,10,20]         // 长度 3，平均 13.33，ROUND -> 13
[10,10,10,20]      // 长度 4，平均 12.5，ROUND -> 13
...
```

#### 示例 2

```text
list = {1, 2, 3}
may_count = 3.2
avg = 2
may_count_is_min = true
```

minLen = ceil(3.2) = 4，因此只搜索长度 >= 4 的组合。

#### 示例 3

```text
list = {1, 2, 3}
may_count = 3.2
avg = 2
may_count_is_min = false
```

minLen = floor(3.2) = 3，从长度 3 开始向上搜索，长度 3 的 {1, 2, 3}、{2, 2, 2} 等均可返回。

### 约束与注意事项

1. may_count 是浮点数且不精确，长度判定需使用 eps（如 1e-12）避免浮点误差。
2. avg 的取整规则不确定，必须通过 modes 枚举；若只需精确平均，传 {EXACT}。
3. 长度范围必须有上限（maxLen），否则某些输入下可行长度无限（例如 list = {0, 2}、avg = 1 时任意偶数长度都可）。
4. 组合数量可能指数级增长，max_combinations 用于控制资源消耗。
5. 递归中需做剪枝：
   · 当前和 + 剩余长度 × 当前最小值 > 允许的最大和时，可提前结束循环；
   · 当前和 + 当前值 + (剩余长度 - 1) × 最大值 < 允许的最小和时，跳过当前分支。
6. 允许的最大和/最小和按 `globalMax = (avg + 1) * n`、`globalMin = (avg - 1) * n` 宽松估计，覆盖所有取整模式。

### 函数签名（C++）

```cpp
enum class Mode { EXACT, FLOOR, CEIL, ROUND, TRUNC };

vector<vector<int>> solve(
    const vector<int>& list,
    double may_count,
    int avg,
    bool may_count_is_min,
    const vector<Mode>& modes,
    size_t max_combinations = 0,
    int maxLen = -1
);
```

返回值为所有可行组合；调用方可通过额外输出参数或成员变量获取"是否因达到 max_combinations 而截断"的信息。
