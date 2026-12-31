//
// Created by fe11 on 2026/12/22.
//

#include "Solver.h"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <unordered_map>

#include <nlohmann/json.hpp>

namespace
{
// 浮点长度判定使用的容差，避免 may_count 的表示误差影响 ceil/floor 结果
constexpr double kEps = 1e-12;

bool mode_matches(Mode mode, long long sum, int n, int avg)
{
    const long long a = avg;
    const long long nn = n;
    const long long s = sum;
    switch (mode)
    {
    case Mode::EXACT:
        return s == a * nn;
    case Mode::FLOOR:
        return a * nn <= s && s < (a + 1) * nn;
    case Mode::CEIL:
        return (a - 1) * nn < s && s <= a * nn;
    case Mode::ROUND:
        // 2S >= (2a-1)*n 且 2S < (2a+1)*n
        return 2 * s >= (2 * a - 1) * nn && 2 * s < (2 * a + 1) * nn;
    case Mode::TRUNC:
        if (avg > 0)
        {
            return a * nn <= s && s < (a + 1) * nn;
        }
        if (avg < 0)
        {
            return (a - 1) * nn < s && s <= a * nn;
        }
        // avg == 0: -n < S < n
        return -nn < s && s < nn;
    }
    return false;
}

bool any_mode_matches(const std::vector<Mode>& modes, long long sum, int n, int avg)
{
    for (Mode mode : modes)
    {
        if (mode_matches(mode, sum, n, avg))
        {
            return true;
        }
    }
    return false;
}
} // namespace

Solver::Solver() = default;

std::vector<std::string> Solver::load_items(const std::string& path)
{
    items_.clear();
    std::vector<std::string> colors;

    // pybind11 supplies UTF-8, not the Windows system code page.
    std::ifstream file{std::filesystem::path{std::u8string(path.begin(), path.end())}};
    if (!file)
    {
        return colors;
    }

    nlohmann::json doc;
    try
    {
        file >> doc;
    }
    catch (const std::exception&)
    {
        return colors;
    }

    if (!doc.is_object() || !doc.contains("items") || !doc.at("items").is_array())
    {
        return colors;
    }

    for (const auto& entry : doc.at("items"))
    {
        if (!entry.is_object())
        {
            continue;
        }
        Item item;
        item.name = entry.value("name", std::string{});
        item.color = entry.value("color", std::string{});
        item.shape = entry.value("shape", std::string{});
        item.price = entry.value("price", 0);

        if (std::find(colors.begin(), colors.end(), item.color) == colors.end())
        {
            colors.push_back(item.color);
        }
        items_.push_back(std::move(item));
    }
    return colors;
}

std::pair<std::vector<std::vector<Item>>, bool> Solver::solve(
    const std::string& list_id,
    double may_count,
    int avg,
    bool may_count_is_min,
    const std::vector<Mode>& modes,
    size_t max_combinations,
    int max_len
)
{
    std::pair<std::vector<std::vector<Item>>, bool> result{{}, false};
    if (modes.empty())
    {
        return result;
    }

    // 1. 取得该颜色下的物品，按价格去重并建立价格 -> 代表物品 的映射。
    //    价格相同时视为同一个数值，返回第一个出现的物品作为代表。
    std::unordered_map<int, Item> representative;
    std::vector<int> prices;
    for (const Item& item : items_)
    {
        if (item.color != list_id)
        {
            continue;
        }
        if (representative.find(item.price) == representative.end())
        {
            representative.emplace(item.price, item);
            prices.push_back(item.price);
        }
    }
    if (prices.empty())
    {
        return result;
    }
    std::sort(prices.begin(), prices.end());

    // 2. 计算长度范围（含 eps 容差）
    int min_len;
    if (may_count_is_min)
    {
        min_len = static_cast<int>(std::ceil(may_count - kEps));
    }
    else
    {
        min_len = static_cast<int>(std::floor(may_count + kEps));
    }
    min_len = std::max(1, min_len);

    if (max_len < 0)
    {
        max_len = static_cast<int>(std::ceil(may_count - kEps)) + 10;
    }
    if (max_len < min_len)
    {
        return result;
    }

    // 3. 递归枚举：长度优先；同一长度内按价格非降序（即字典序）枚举。
    const long long max_price = prices.back();
    const size_t limit = max_combinations; // 0 表示不限制
    std::vector<int> current;              // 当前组合在 prices 中的下标
    std::vector<std::vector<Item>>& answers = result.first;
    bool& truncated = result.second;

    // 每个长度共享的宽松和值范围，覆盖所有取整模式
    long long min_sum = 0;
    long long max_sum = 0;

    // 递归深度 / 剩余长度 / 当前起始下标 / 当前和
    auto dfs = [&](auto&& self, int depth, int n, int start, long long sum) -> void
    {
        const int remaining = n - depth;
        if (remaining == 0)
        {
            if (!any_mode_matches(modes, sum, n, avg))
            {
                return;
            }
            // 已经达到上限后又发现了一个可行解，说明结果确实被截断
            if (limit != 0 && answers.size() >= limit)
            {
                truncated = true;
                return;
            }
            std::vector<Item> combo;
            combo.reserve(static_cast<size_t>(n));
            for (int idx : current)
            {
                combo.push_back(representative.at(prices[static_cast<size_t>(idx)]));
            }
            answers.push_back(std::move(combo));
            return;
        }

        for (int j = start; j < static_cast<int>(prices.size()); ++j)
        {
            const long long value = prices[static_cast<size_t>(j)];
            // 当前值作为后续最小值时的最小可达和；超过 max_sum 后更大的值也不可能
            const long long min_possible = sum + value + static_cast<long long>(remaining - 1) * value;
            if (min_possible > max_sum)
            {
                break;
            }
            // 即使后面都取最大值也达不到 min_sum，跳过当前分支
            const long long max_possible = sum + value + static_cast<long long>(remaining - 1) * max_price;
            if (max_possible < min_sum)
            {
                continue;
            }
            current.push_back(j);
            self(self, depth + 1, n, j, sum + value);
            current.pop_back();
            if (truncated)
            {
                return;
            }
        }
    };

    for (int n = min_len; n <= max_len; ++n)
    {
        const long long nn = n;
        min_sum = (static_cast<long long>(avg) - 1) * nn;
        max_sum = (static_cast<long long>(avg) + 1) * nn;

        dfs(dfs, 0, n, 0, 0);
        if (truncated)
        {
            break;
        }
    }

    return result;
}
