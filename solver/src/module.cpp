#include <pybind11/pybind11.h>

#include "bindings.h"

PYBIND11_MODULE(slover, m)
{
    m.doc() = "C++ 组合枚举求解器（slover）的 pybind11 绑定";
    slover_bindings::register_module(m);
}
