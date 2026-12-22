//
// Created by fe11 on 2026/12/22.
//

#include "bindings.h"

#include "Solver.h"

#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

namespace py = pybind11;

namespace slover_bindings
{
void register_module(pybind11::module_& m)
{
    py::enum_<Mode>(m, "Mode")
        .value("EXACT", Mode::EXACT)
        .value("FLOOR", Mode::FLOOR)
        .value("CEIL", Mode::CEIL)
        .value("ROUND", Mode::ROUND)
        .value("TRUNC", Mode::TRUNC);

    py::class_<Item>(m, "Item")
        .def(py::init<>())
        .def_readwrite("name", &Item::name)
        .def_readwrite("color", &Item::color)
        .def_readwrite("shape", &Item::shape)
        .def_readwrite("price", &Item::price)
        .def("__repr__", [](const Item& item)
        {
            return "<Item name='" + item.name + "', color='" + item.color + "', shape='" + item.shape
                + "', price=" + std::to_string(item.price) + ">";
        });

    py::class_<Solver>(m, "Solver")
        .def(py::init<>())
        .def("load_items", &Solver::load_items, py::arg("path"))
        .def(
            "solve",
            [](Solver& self,
               const std::string& list_id,
               double may_count,
               int avg,
               bool may_count_is_min,
               const std::vector<Mode>& modes,
               long long max_combinations,
               int max_len)
            {
                // 题面约定 <= 0 表示不限制；C++ 侧用 size_t 0 表示不限制
                const size_t limit = max_combinations <= 0 ? 0 : static_cast<size_t>(max_combinations);
                return self.solve(list_id, may_count, avg, may_count_is_min, modes, limit, max_len);
            },
            py::arg("list_id"),
            py::arg("may_count"),
            py::arg("avg"),
            py::arg("may_count_is_min"),
            py::arg("modes"),
            py::arg("max_combinations") = 10,
            py::arg("max_len") = -1
        );
}
} // namespace slover_bindings
