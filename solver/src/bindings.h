//
// Created by fe11 on 2026/12/22.
//

#pragma once

#include <pybind11/pybind11.h>

namespace slover_bindings
{
// 将 Solver / Mode / Item 注册到给定 Python 模块
void register_module(pybind11::module_& m);
} // namespace slover_bindings
