//
// Created by fe11 on 2026/12/22.
//

#pragma once
#include <cstddef>
#include <string>
#include <utility>
#include <vector>

struct Item
{
    std::string name;
    std::string color;
    std::string shape;
    int         price;
};

enum class Mode
{
    EXACT,
    FLOOR,
    CEIL,
    ROUND,
    TRUNC
};

class Solver
{
public:
    Solver();

    /**
     * 读取 items.json 并缓存物品列表。
     *
     * @param path items.json 路径
     * @return 加载的 id(颜色) 集合（按首次出现顺序去重）
     */
    std::vector<std::string> load_items(const std::string& path);

    /**
     * 对某个颜色（list_id）下的物品价格集合枚举所有可行组合。
     *
     * @param list_id 颜色 id；使用该颜色下物品的 price 作为题目的 list
     * @param may_count 统计模型给出的可能数量（浮点，不精确）
     * @param avg 组合所有元素平均数取整后的目标值
     * @param may_count_is_min true 表示长度不得少于 may_count；false 表示从 floor 起搜索
     * @param modes 允许的取整规则集合（至少命中一种即可）
     * @param max_combinations 最大返回组合数，0 表示不限制
     * @param max_len 长度搜索上限，-1 表示使用 ceil(may_count) + 10
     * @return {所有可行组合, 是否因达到 max_combinations 而截断}
     */
    std::pair<std::vector<std::vector<Item>>, bool> solve(
        const std::string& list_id,
        double may_count,
        int avg,
        bool may_count_is_min,
        const std::vector<Mode>& modes,
        size_t max_combinations = 10,
        int max_len = -1
    );

private:
    std::vector<Item> items_;
};
