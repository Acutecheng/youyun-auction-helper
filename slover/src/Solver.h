//
// Created by fe11 on 2026/12/22.
//

#pragma once
#include <string>
#include <vector>

struct Item
{
    std::string name;
    std::string color;
    std::string shape;
    int         price;
};

class Slover
{
public:
    Slover();

    /**
     *
     * @param path items.json 路径
     * @return 加载的 id(颜色) 集合
     */
    std::vector<std::string> load_items(const std::string& path);

    std::pair<std::vector<std::vector<Item>>, bool> solve
};
