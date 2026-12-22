# -*- coding: utf-8 -*-
"""predictor 包的单元测试（标准库 unittest）。"""

from __future__ import annotations

import io
import statistics
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from predictor.data import (  # noqa: E402
    COLORS,
    PGR_COLORS,
    build_catalog_stats,
    build_samples,
    load_catalog,
    load_jsonc,
    price_value,
)
from predictor.model import (  # noqa: E402
    allocate_with_bounds,
    classify_samples,
    estimate_from_model,
    explain_estimate,
    fmt_range,
    learn_model,
    make_range,
    merge_ranges,
    new_constraints,
    parse_number,
    pgr_kernel,
)


def _load_real_data():
    raw = load_jsonc(str(ROOT / "examples.jsonc"))
    samples = build_samples(raw)
    catalog = build_catalog_stats(load_catalog(str(ROOT / "Items.json")))
    return samples, catalog


class DataTests(unittest.TestCase):
    def test_jsonc_comments(self):
        raw = load_jsonc(str(ROOT / "examples.jsonc"))
        self.assertIn("examples", raw)
        self.assertEqual(raw["name"], "Max-Mode")

    def test_price_value(self):
        self.assertIsNone(price_value(None))
        self.assertEqual(price_value(100), 100)
        self.assertEqual(price_value([1, 2, 3]), 6)

    def test_build_samples_shapes(self):
        raw = {
            "examples": [
                {
                    "pgr": None,
                    "green": {"count": 0, "price": 0},
                    "blue": {"count": 2, "price": None},
                    "purple": {"count": 1, "price": [100]},
                    "golden": {"count": 2, "price": [10, 20]},
                    "red": {"count": 3, "price": [1, 2, 3]},
                    "total": {"count": 8, "price": 136},
                }
            ]
        }
        samples = build_samples(raw)
        s = samples[0]
        self.assertEqual(s["pgr"], 6)
        self.assertEqual(s["counts"]["blue"], 2)
        self.assertEqual(s["values"]["purple"], 100)
        self.assertEqual(s["prices"]["golden"], [10, 20])
        self.assertEqual(s["total_price"], 136)
        self.assertEqual(s["weight"], 1.0)
        self.assertEqual(s["source"], "manual")

    def test_source_and_weight(self):
        raw = {
            "examples": [
                {"pgr": 3, "source": "ocr", "weight": 0.8},
                {"pgr": 3, "weight": 0.25},
                {"pgr": 3},
            ]
        }
        samples = build_samples(raw)
        self.assertAlmostEqual(samples[0]["weight"], 0.4)
        self.assertAlmostEqual(samples[1]["weight"], 0.25)
        self.assertAlmostEqual(samples[2]["weight"], 1.0)

    def test_catalog_stats(self):
        items = [
            {"color": "red", "price": 10},
            {"color": "red", "price": 20},
            {"color": "blue", "price": 5},
        ]
        stats = build_catalog_stats(items)
        self.assertEqual(stats["red"]["count"], 2)
        self.assertEqual(stats["red"]["mean"], 15)
        self.assertEqual(stats["blue"]["mean"], 5)
        self.assertIsNone(stats["green"]["mean"])


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.samples, self.catalog = _load_real_data()

    def test_fake_sample_excluded(self):
        """人为构造一个极端离群样本，确认会被清洗并给出原因。"""
        fake = {
            "index": 999,
            "pgr": 100000,
            "counts": {"green": 0, "blue": 400, "purple": 99900, "golden": 80, "red": 20},
            "values": {"green": 0, "blue": None, "purple": None, "golden": None, "red": None},
            "prices": {"green": [], "blue": [], "purple": [], "golden": [], "red": []},
            "total_price": None,
            "total_count": None,
            "source": "manual",
            "weight": 1.0,
        }
        samples = list(self.samples) + [fake]
        obs, excluded = classify_samples(samples, self.catalog)
        excluded_indexes = {e["index"] for e in excluded}
        self.assertIn(999, excluded_indexes)
        self.assertEqual(len(obs), len(samples) - len(excluded))
        self.assertTrue(any(e["pgr"] == 100000 for e in excluded))

    def test_kernel_properties(self):
        self.assertAlmostEqual(pgr_kernel(10, 10, 0.4), 1.0)
        self.assertGreater(pgr_kernel(10, 10, 0.4), pgr_kernel(10, 20, 0.4))
        self.assertGreater(pgr_kernel(10, 20, 0.4), pgr_kernel(10, 40, 0.4))
        self.assertEqual(pgr_kernel(0, 10, 0.4), 0.0)
        self.assertEqual(pgr_kernel(None, 10, 0.4), 0.0)

    def test_model_learns_expected_unit_prices(self):
        model = learn_model(self.samples, self.catalog)
        self.assertEqual(model["unit_price_source"]["purple"], "样本明细均值")
        self.assertEqual(model["unit_price_source"]["golden"], "样本明细均值")
        self.assertEqual(model["unit_price_source"]["red"], "样本明细均值")
        self.assertAlmostEqual(model["unit_price"]["blue"], 23188, delta=500)
        self.assertEqual(model["unit_price"]["green"], 8320)

    def test_blue_has_gb_constraint(self):
        """pgr 越高，blue 的估计数量越低（核加权带来的制衡）。"""
        model = learn_model(self.samples, self.catalog)
        blues = []
        for pgr in (3, 8, 12, 20, 27, 40):
            constraints = new_constraints()
            constraints["pgr"] = pgr
            est = estimate_from_model(model, constraints)
            blues.append(est["count"]["blue"])
        # 整体趋势下降：高 pgr 的 blue 应小于低 pgr
        self.assertLess(blues[-1], blues[0])
        self.assertLess(blues[3], blues[0])
        # pgr 成分之和等于 pgr
        for pgr, est in zip((3, 8, 12), [estimate_from_model(model, {**new_constraints(), "pgr": p}) for p in (3, 8, 12)]):
            total = sum(est["count"][c] for c in PGR_COLORS)
            self.assertAlmostEqual(total, pgr, places=5)

    def test_pgr_layer_less_pollution(self):
        """高 pgr 条件下，golden/red 占比不应被低 pgr 样本抬高。

        旧版用全局均值比例，低 pgr 样本的 golden/red 占比会污染高 pgr 估计；
        核加权后高 pgr 附近的 golden 占比应低于全局样本比例。
        """
        model = learn_model(self.samples, self.catalog)
        low = estimate_from_model(model, {**new_constraints(), "pgr": 5})
        high = estimate_from_model(model, {**new_constraints(), "pgr": 40})
        low_golden_ratio = low["count"]["golden"] / 5
        high_golden_ratio = high["count"]["golden"] / 40
        self.assertLess(high_golden_ratio, low_golden_ratio)
        self.assertLess(high_golden_ratio, model["pgr_ratio"]["golden"])
        self.assertLess(high["count"]["red"] / 40, model["pgr_ratio"]["red"])

    def test_avg_constraint_overrides_price(self):
        model = learn_model(self.samples, self.catalog)
        constraints = new_constraints()
        constraints["pgr"] = 8
        constraints["avgs"]["blue"] = 25000
        est = estimate_from_model(model, constraints)
        self.assertEqual(est["unit_price"]["blue"], 25000)
        self.assertEqual(est["price_source"]["blue"], "用户指定")
        self.assertAlmostEqual(est["value"]["blue"], est["count"]["blue"] * 25000)

    def test_count_constraint_clamps(self):
        model = learn_model(self.samples, self.catalog)
        constraints = new_constraints()
        constraints["counts"]["blue"] = (0, 5)
        est = estimate_from_model(model, constraints)
        self.assertLessEqual(est["count"]["blue"], 5)
        self.assertAlmostEqual(est["count"]["blue"], 5)

    def test_pgr_and_count_bounds_infeasible(self):
        model = learn_model(self.samples, self.catalog)
        constraints = new_constraints()
        constraints["pgr"] = 10
        constraints["counts"]["purple"] = (0, 1)
        constraints["counts"]["golden"] = (0, 1)
        constraints["counts"]["red"] = (0, 1)
        est = estimate_from_model(model, constraints)
        self.assertFalse(est["feasible"])
        self.assertTrue(est["pgr_message"])

    def test_explain_outputs_conditions(self):
        model = learn_model(self.samples, self.catalog)
        constraints = new_constraints()
        constraints["pgr"] = 8
        est = estimate_from_model(model, constraints)
        rows = explain_estimate(model, constraints, est)
        text = "\n".join(rows)
        self.assertIn("pgr=8", text)
        self.assertIn("ESS", text)
        self.assertIn("剔除", text)
        self.assertIn("blue", text)

    def test_confidence_levels(self):
        model = learn_model(self.samples, self.catalog)
        est8 = estimate_from_model(model, {**new_constraints(), "pgr": 8})
        est_far = estimate_from_model(model, {**new_constraints(), "pgr": 120})
        self.assertEqual(est8["confidence"], "高")
        # 极端远处目标 ESS 会下降
        self.assertLess(est_far["effective_n"], est8["effective_n"])


class HelperTests(unittest.TestCase):
    def test_parse_number(self):
        self.assertEqual(parse_number("1,000"), 1000)
        self.assertEqual(parse_number("2.5"), 2.5)

    def test_range_helpers(self):
        self.assertEqual(make_range("<", 5), (None, 4))
        self.assertEqual(make_range(">=", 5), (5, None))
        self.assertEqual(make_range("=", 5), (5, 5))
        self.assertEqual(merge_ranges(2, None, None, 8), (2, 8))
        self.assertEqual(fmt_range(2, 8), "[2, 8]")

    def test_allocate_with_bounds(self):
        alloc, ok = allocate_with_bounds(
            10, ["a", "b"], {"a": 0.8, "b": 0.2}, {"a": (3, 4), "b": (0, 100)}
        )
        self.assertTrue(ok)
        self.assertAlmostEqual(sum(alloc.values()), 10)
        self.assertLessEqual(alloc["a"], 4)
        self.assertGreaterEqual(alloc["a"], 3)

    def test_allocate_infeasible(self):
        alloc, ok = allocate_with_bounds(
            10, ["a", "b"], {"a": 0.5, "b": 0.5}, {"a": (0, 1), "b": (0, 1)}
        )
        self.assertFalse(ok)


class BacktestTests(unittest.TestCase):
    def test_leave_one_out(self):
        from predictor.backtest import backtest, format_backtest

        samples, catalog = _load_real_data()
        metrics = backtest(samples, catalog)
        self.assertEqual(metrics["n_excluded"], len(metrics["excluded"]))
        self.assertEqual(metrics["n_valid"], len(samples) - metrics["n_excluded"])
        self.assertIsNotNone(metrics["total_value_mae"])
        self.assertLess(metrics["total_value_mae"], 2_000_000)
        self.assertIsNotNone(metrics["count_mae"]["blue"])
        text = format_backtest(metrics)
        self.assertIn("留一法回测", text)
        self.assertIn("剔除异常样本", text)

    def test_deviation_rate(self):
        from predictor.backtest import _deviation_rate

        self.assertAlmostEqual(_deviation_rate(110, 100), 10.0)
        self.assertAlmostEqual(_deviation_rate(90, 100), -10.0)
        self.assertEqual(_deviation_rate(0, 0), 0.0)
        self.assertIsNone(_deviation_rate(5, 0))
        self.assertIsNone(_deviation_rate(5, None))

    def test_sample_test_output(self):
        from predictor.backtest import backtest, format_sample_test

        samples, catalog = _load_real_data()
        metrics = backtest(samples, catalog)
        self.assertIn("details", metrics)
        self.assertIn("pred_value", metrics["details"][0])
        text = format_sample_test(metrics)
        self.assertIn("样例测试", text)
        self.assertIn("[#0] pgr=27", text)
        self.assertIn("偏差率", text)
        self.assertIn("预测 0.00/实际 0.00 (+0.0%)", text)
        self.assertIn("综合  数量", text)
        if metrics["n_excluded"]:
            self.assertIn("异常剔除", text)
        # 每个有效样例都有独立标题行
        for row in metrics["details"]:
            self.assertIn(f"[#{row['index']}]", text)

    def test_test_flag_via_cli(self):
        from predictor.cli import main

        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["--test=examples.jsonc"])
        text = out.getvalue()
        self.assertEqual(code, 0)
        self.assertIn("样例测试", text)
        self.assertIn("[#0] pgr=27", text)
        self.assertIn("综合", text)
        # 非交互：不应出现约束提示符
        self.assertNotIn("约束>", text)

    def test_test_flag_missing_file(self):
        from predictor.cli import main

        out = io.StringIO()
        err = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["--test=no_such_file.jsonc"])
        self.assertEqual(code, 1)
        self.assertIn("找不到测试文件", err.getvalue())


class CliTests(unittest.TestCase):
    def _run(self, commands):
        from predictor.cli import main

        stdin = io.StringIO(commands + "\nquit\n")
        old_stdin = sys.stdin
        try:
            sys.stdin = stdin
            out = io.StringIO()
            with redirect_stdout(out):
                code = main([])
        finally:
            sys.stdin = old_stdin
        return code, out.getvalue()

    def test_cli_basic_flow(self):
        code, out = self._run("pgr 8\nblue >= 20\npurple avg 80000\nreset\nexplain")
        self.assertEqual(code, 0)
        self.assertIn("已设置 pgr = 8", out)
        self.assertIn("已更新 blue 的数量约束为", out)
        self.assertIn("已设置 purple avg = 80,000", out)
        self.assertIn("已重置所有约束", out)
        self.assertIn("模型估计总价", out)
        self.assertIn("剔除异常样本", out)

    def test_cli_conflicts_and_force(self):
        code, out = self._run(
            "pgr 8\npgr 9\nblue >= 20\nblue <= 10\nblue <= 10 -f\nblue >= 30"
        )
        self.assertEqual(code, 0)
        self.assertIn("冲突: 已有 pgr = 8", out)
        self.assertIn("冲突: blue 当前约束为", out)
        self.assertIn("已覆盖 blue 的数量约束", out)

    def test_cli_invalid_input(self):
        code, out = self._run("pgr abc\nblue ~ 5\npurple avg -1\nunknown 1")
        self.assertEqual(code, 0)
        self.assertIn("pgr 的 count 必须是整数", out)
        self.assertIn("不支持的操作符: ~", out)
        self.assertIn("avg 的 price 不能为负数", out)
        self.assertIn("未知命令或颜色", out)

    def test_cli_reload(self):
        code, out = self._run("reload")
        self.assertEqual(code, 0)
        self.assertIn("已重新加载", out)


class ProgressiveTests(unittest.TestCase):
    def setUp(self):
        self.samples, self.catalog = _load_real_data()
        self.by_index = {s["index"]: s for s in self.samples}

    def test_ladder_order_and_labels(self):
        from predictor.progressive import build_condition_ladder

        ladder = build_condition_ladder(self.by_index[2])
        labels = [step["label"] for step in ladder]
        self.assertTrue(labels[0].startswith("pgr = 7"))
        self.assertIn("red >= 1", labels)
        self.assertIn("golden >= 2", labels)
        self.assertIn("purple >= 4", labels)
        self.assertIn("blue >= 18", labels)
        self.assertTrue(any("avg" in label for label in labels))
        kinds = {step["kind"] for step in ladder}
        self.assertIn("pgr", kinds)
        self.assertIn("count_lb", kinds)
        self.assertIn("avg", kinds)
        self.assertIn("count_eq", kinds)
        # 阶梯中条件逐步收紧：最后一个条件应含精确数量
        self.assertEqual(ladder[-1]["constraints"]["counts"]["red"], (1, 1))

    def test_ladder_skips_missing_fields(self):
        from predictor.progressive import build_condition_ladder

        sample = self.by_index[4]  # blue.count、total 均为 null
        ladder = build_condition_ladder(sample)
        labels = [step["label"] for step in ladder]
        self.assertFalse(any(label.startswith("blue") for label in labels))
        self.assertTrue(labels[0].startswith("pgr = 8"))

    def test_avg_unit_of_sample(self):
        from predictor.progressive import avg_unit_of_sample

        sample = self.by_index[2]
        self.assertAlmostEqual(avg_unit_of_sample(sample, "red"), 1_920_000)
        self.assertAlmostEqual(avg_unit_of_sample(sample, "golden"), 207_300)
        self.assertIsNone(avg_unit_of_sample(sample, "blue"))

    def test_progressive_test_structure(self):
        from predictor.progressive import progressive_test

        result = progressive_test(self.samples, self.catalog)
        self.assertEqual(result["n_excluded"], len(result["excluded"]))
        self.assertEqual(result["n_valid"], len(self.samples) - result["n_excluded"])
        self.assertEqual(len(result["rows"]), result["n_valid"])
        first = result["rows"][0]
        self.assertEqual(first["index"], 0)
        self.assertGreaterEqual(len(first["stages"]), 2)
        # 第一个阶段一定是 pgr
        self.assertEqual(first["stages"][0]["kind"], "pgr")
        # 每条可测量样例行最终都应达标（精确数量阶段给出接近真值）
        measurable = [r for r in result["rows"] if r.get("measurable")]
        self.assertTrue(measurable)
        self.assertTrue(all(r["first_ok_stage"] is not None for r in measurable))

    def test_progressive_tolerance_controls_ok(self):
        from predictor.progressive import progressive_test

        loose = progressive_test(self.samples, self.catalog, tolerance=1_000.0)
        strict = progressive_test(self.samples, self.catalog, tolerance=0.0)
        self.assertTrue(all(r["first_ok_stage"] == 0 for r in loose["rows"] if r.get("measurable")))
        # 严格容差下大多数样例应无法在早期达标（只允许极少数恰好精确命中）
        reached_strict = [r for r in strict["rows"] if r.get("measurable") and r["first_ok_stage"] is not None]
        self.assertLess(len(reached_strict), 5)

    def test_progressive_output_text(self):
        from predictor.progressive import format_progressive_test, progressive_test

        result = progressive_test(self.samples, self.catalog)
        text = format_progressive_test(result, "examples.jsonc")
        self.assertIn("渐进条件测试", text)
        self.assertIn("[#0] pgr=27", text)
        self.assertIn("+red >= 2", text)
        self.assertIn("达标情况", text)
        self.assertIn("各阶段汇总", text)
        if result["excluded"]:
            self.assertIn("异常剔除", text)

    def test_progressive_flag_via_cli(self):
        from predictor.cli import main

        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["--test-progressive=examples.jsonc"])
        text = out.getvalue()
        self.assertEqual(code, 0)
        self.assertIn("渐进条件测试", text)
        self.assertIn("[#0] pgr=27", text)
        self.assertNotIn("约束>", text)

    def test_progressive_flag_missing_file(self):
        from predictor.cli import main

        err = io.StringIO()
        with redirect_stderr(err):
            code = main(["--test-progressive=missing.jsonc"])
        self.assertEqual(code, 1)
        self.assertIn("找不到测试文件", err.getvalue())


class ColorTests(unittest.TestCase):
    def setUp(self):
        from predictor.ansi import get_color_mode

        self._old_mode = get_color_mode()

    def tearDown(self):
        from predictor.ansi import set_color_mode

        set_color_mode(self._old_mode)

    def test_ansi_codes(self):
        from predictor.ansi import cyan, grey, red, set_color_mode, yellow

        set_color_mode("always")
        for fn, code in ((grey, "90"), (cyan, "36"), (yellow, "33"), (red, "31")):
            text = fn("x")
            self.assertEqual(text, f"\033[{code}mx\033[0m")

    def test_never_disables_color(self):
        from predictor.ansi import cyan, set_color_mode

        set_color_mode("never")
        self.assertEqual(cyan("x"), "x")

    def test_auto_pipe_no_color(self):
        from predictor.ansi import cyan, set_color_mode

        set_color_mode("auto")
        self.assertEqual(cyan("x"), "x")  # 捕获的 stdout 不是 TTY

    def test_cli_color_always_emits_ansi_and_never_does_not(self):
        from predictor.cli import main

        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["--color=always", "--test=examples.jsonc"])
        self.assertEqual(code, 0)
        self.assertIn("\033[", out.getvalue())

        out2 = io.StringIO()
        with redirect_stdout(out2):
            code = main(["--color=never", "--test=examples.jsonc"])
        self.assertEqual(code, 0)
        self.assertNotIn("\033[", out2.getvalue())

    def test_interactive_cli_warning_and_error_colors(self):
        from predictor.cli import main

        old_stdin = sys.stdin
        sys.stdin = io.StringIO("pgr 8\npgr 9\nblue ~ 5\nquit\n")
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                main(["--color=always"])
        finally:
            sys.stdin = old_stdin
        text = out.getvalue()
        # 冲突 = yellow
        self.assertIn("\033[33m冲突: 已有 pgr = 8", text)
        # 非法输入 = red
        self.assertIn("\033[31m不支持的操作符: ~", text)
        # 成功设置 = cyan
        self.assertIn("\033[36m已设置 pgr = 8", text)

    def test_print_model_uses_grey_for_help_lines(self):
        from predictor.cli import print_model

        samples, catalog = _load_real_data()
        from predictor.model import learn_model

        model = learn_model(samples, catalog)
        from predictor.ansi import set_color_mode

        set_color_mode("always")
        out = io.StringIO()
        with redirect_stdout(out):
            print_model(model)
        text = out.getvalue()
        self.assertIn("\033[90m", text)  # grey 说明行
        self.assertIn("\033[36m", text)  # cyan 标题


class ItemGuessTests(unittest.TestCase):
    """物品组合猜测：走 C++ solver（solver/build/slover*.pyd）。"""

    def setUp(self):
        self.items_path = ROOT / "Items.json"

    def test_solver_available(self):
        from predictor.itemguess import _load_slover

        slover = _load_slover()
        self.assertTrue(hasattr(slover, "Solver"))
        self.assertTrue(hasattr(slover, "Mode"))

    def test_normalize_modes(self):
        from predictor.itemguess import normalize_modes

        self.assertEqual(normalize_modes(None), ["ROUND", "TRUNC"])
        self.assertEqual(normalize_modes("round,trunc"), ["ROUND", "TRUNC"])
        self.assertEqual(normalize_modes(["EXACT", "Floor"]), ["EXACT", "FLOOR"])
        with self.assertRaises(ValueError):
            normalize_modes(["NOT_A_MODE"])

    def test_example_average_1100000_est_1_8(self):
        """用户示例 1：红色均价 1,100,000、分析值 1.8 → [1920000, 280000] 在结果中。"""
        from predictor.itemguess import guess_items

        result = guess_items(self.items_path, "red", avg=1100000, est_count=1.8)
        self.assertEqual(result["color"], "red")
        self.assertEqual(result["avg_int"], 1100000)
        n2 = [c for c in result["candidates"] if c["count"] == 2]
        self.assertEqual(len(n2), 1)
        self.assertEqual(n2[0]["combos"][0]["prices"], [280000, 1920000])
        self.assertEqual(n2[0]["combos"][0]["sum"], 2200000)

    def test_example_average_2293333_est_1_9(self):
        """用户示例 2：均价 2,293,333、分析值 1.9 → 可行数量均为 3 的倍数。"""
        from predictor.itemguess import guess_items

        result = guess_items(self.items_path, "red", avg=2293333, est_count=1.9)
        self.assertEqual(result["avg_int"], 2293333)
        self.assertIsNotNone(result["length_gcd"])
        self.assertEqual(result["length_gcd"] % 3, 0)
        for cand in result["candidates"]:
            self.assertEqual(cand["count"] % 3, 0)
            for combo in cand["combos"]:
                self.assertEqual(len(combo["prices"]), cand["count"])

    def test_example_average_826667_est_1_9(self):
        """均价 826,667、分析值 1.9 → 3 件组合 [140000,420000,1920000] 等。"""
        from predictor.itemguess import guess_items

        result = guess_items(self.items_path, "red", avg=826667, est_count=1.9)
        n3 = [c for c in result["candidates"] if c["count"] == 3]
        self.assertEqual(len(n3), 1)
        prices = [combo["prices"] for combo in n3[0]["combos"]]
        self.assertIn([140000, 420000, 1920000], prices)
        self.assertIn([280000, 280000, 1920000], prices)

    def test_count_option_limits_length(self):
        from predictor.itemguess import guess_items

        result = guess_items(self.items_path, "red", avg=826667, est_count=1.9, count=3)
        self.assertEqual(result["lengths"], [3])
        self.assertEqual(result["count"], 3)

    def test_modes_control_rounding_rules(self):
        from predictor.itemguess import guess_items

        # 826667 在 FLOOR 下无解，在 ROUND 下有解
        strict = guess_items(
            self.items_path, "red", avg=826667, est_count=1.9,
            modes=("FLOOR",), max_len=3,
        )
        self.assertEqual(strict["total"], 0)
        rounded = guess_items(
            self.items_path, "red", avg=826667, est_count=1.9,
            modes=("ROUND",), max_len=3,
        )
        self.assertGreater(rounded["total"], 0)

    def test_may_count_is_min(self):
        from predictor.itemguess import guess_items

        # 1.8 视为下界 → 从 ceil(1.8)=2 起，仍能找到 n=2
        result = guess_items(
            self.items_path, "red", avg=1100000, est_count=1.8,
            may_count_is_min=True, max_len=3,
        )
        self.assertTrue(result["may_count_is_min"])
        self.assertIn(2, result["lengths"])

    def test_empty_or_unknown_color_raises(self):
        from predictor.itemguess import guess_items

        with self.assertRaises(ValueError):
            guess_items(self.items_path, "unknown", avg=100)
        with self.assertRaises(ValueError):
            guess_items(self.items_path, "red", avg=None)

    def test_guess_cli_flag(self):
        from predictor.cli import main

        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["--guess=red:1100000:1.8"])
        text = out.getvalue()
        self.assertEqual(code, 0)
        self.assertIn("物品组合猜测", text)
        self.assertIn("C++ solver", text)
        self.assertIn("280,000", text)
        self.assertIn("1,920,000", text)

    def test_guess_cli_flag_bad_format(self):
        from predictor.cli import main

        err = io.StringIO()
        with redirect_stderr(err):
            code = main(["--guess=red:abc"])
        self.assertEqual(code, 1)
        self.assertIn("格式错误", err.getvalue())

    def test_guess_cli_modes_and_max_combos(self):
        from predictor.cli import main

        out = io.StringIO()
        with redirect_stdout(out):
            code = main(
                ["--guess=red:826667:1.9", "--modes=ROUND", "--max-combos=2",
                 "--max-len=3", "--color=never"]
            )
        text = out.getvalue()
        self.assertEqual(code, 0)
        self.assertIn("取整规则: ROUND", text)
        self.assertIn("返回 2 个组合", text)
        self.assertIn("n=3 (2 组", text)

    def test_guess_cli_missing_solver_hint(self):
        """solver 未构建时应给出明确的构建提示，而不是 traceback。"""
        from predictor import itemguess

        old_build = itemguess._BUILD_DIR
        saved_mod = sys.modules.pop("slover", None)
        build_str = str(ROOT / "solver" / "build")
        removed_paths = [p for p in sys.path if p == build_str]
        for p in removed_paths:
            sys.path.remove(p)
        try:
            itemguess._BUILD_DIR = ROOT / "no_such_build_dir"
            with self.assertRaises(itemguess.SolverUnavailable) as ctx:
                itemguess._load_slover()
            self.assertIn("cmake", str(ctx.exception))
        finally:
            itemguess._BUILD_DIR = old_build
            for p in removed_paths:
                sys.path.insert(0, p)
            if saved_mod is not None:
                sys.modules["slover"] = saved_mod

    def test_guess_interactive_command(self):
        from predictor.cli import main

        old_stdin = sys.stdin
        sys.stdin = io.StringIO("red guess 826667 1.9\nquit\n")
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                main(["--color=never"])
        finally:
            sys.stdin = old_stdin
        text = out.getvalue()
        self.assertIn("物品组合猜测 (red", text)
        self.assertIn("140,000", text)
        self.assertIn("1,920,000", text)

    def test_format_guess_output(self):
        from predictor.itemguess import format_guess, guess_items

        result = guess_items(self.items_path, "red", avg=1100000, est_count=1.8)
        text = format_guess(result)
        self.assertIn("物品组合猜测", text)
        self.assertIn("n=2", text)
        self.assertIn("2,200,000", text)


class BoostTests(unittest.TestCase):
    """--boost 模式：仅对用户手动指定 avg 的颜色用 solver 校验数量/总价。"""

    @classmethod
    def setUpClass(cls):
        cls.samples, cls.catalog = _load_real_data()
        cls.model = learn_model(cls.samples, cls.catalog)
        cls.items_path = ROOT / "Items.json"

    def _estimate(self, pgr=12, **avgs):
        constraints = new_constraints()
        constraints["pgr"] = pgr
        for color, value in avgs.items():
            constraints["avgs"][color] = value
        return constraints, estimate_from_model(self.model, constraints)

    def test_count_is_feasible_filters_impossible_counts(self):
        from predictor.boost import count_is_feasible

        blue = sorted(set(self.catalog["blue"]["prices"]))
        self.assertTrue(count_is_feasible(blue, 23188, 18))
        self.assertFalse(count_is_feasible(blue, 23188, 12))
        red = sorted(set(self.catalog["red"]["prices"]))
        # 红色均价 882,748 在 n=2 时物品表凑不出来（最近的可达均价为 896,000）
        self.assertFalse(count_is_feasible(red, 882748, 2))

    def test_sum_windows_match_solver_semantics(self):
        from predictor.boost import _sum_windows

        self.assertEqual(_sum_windows(1100000, 2, ("EXACT",)), [(2200000, 2200000)])
        self.assertEqual(_sum_windows(1100000, 2, ("FLOOR",)), [(2200000, 2200001)])
        lo, hi = _sum_windows(1100000, 2, ("ROUND",))[0]
        self.assertLessEqual(lo, 2200000)
        self.assertGreaterEqual(hi, 2200000)

    def test_boost_skips_colors_without_manual_avg(self):
        from predictor.boost import boost_analyze

        constraints, est = self._estimate()
        result = boost_analyze(est, self.catalog, self.items_path, constraints=constraints)
        for color in COLORS:
            entry = result["colors"][color]
            self.assertFalse(entry["manual_avg"], color)
            self.assertEqual(entry["status"], "skipped", color)
            self.assertIsNone(entry["suggested_count"], color)
            self.assertIsNone(entry["suggested_avg"], color)
            self.assertIsNone(entry["suggested_value"], color)
            self.assertIn("未手动指定均价", entry["note"])
        self.assertEqual(result["total_suggested_value"], 0.0)
        self.assertEqual(result["total_suggested_count"], 0.0)

    def test_boost_without_constraints_uses_price_source(self):
        from predictor.boost import boost_analyze

        # 不传 constraints 时按 est["price_source"] == "用户指定" 判定
        _, est = self._estimate(red=896000)
        result = boost_analyze(est, self.catalog, self.items_path)
        self.assertTrue(result["colors"]["red"]["manual_avg"])
        self.assertEqual(result["colors"]["red"]["status"], "ok")
        self.assertFalse(result["colors"]["blue"]["manual_avg"])
        self.assertEqual(result["colors"]["blue"]["status"], "skipped")

    def test_boost_only_analyzes_manual_avg_colors(self):
        from predictor.boost import boost_analyze

        # 只手动指定红色均价 → 仅红色走 solver，其余颜色跳过
        constraints, est = self._estimate(red=896000)
        result = boost_analyze(est, self.catalog, self.items_path, constraints=constraints)
        red = result["colors"]["red"]
        self.assertEqual(red["status"], "ok")
        self.assertEqual(red["suggested_avg"], 896000)
        self.assertEqual(red["avg_offset"], 0)
        self.assertEqual(red["suggested_count"], 2)
        self.assertGreater(red["suggested_value"], 0)
        for color in ("green", "blue", "purple", "golden"):
            self.assertEqual(result["colors"][color]["status"], "skipped", color)
        # 汇总只统计已分析颜色
        self.assertEqual(result["total_suggested_count"], red["suggested_count"])
        self.assertEqual(result["total_suggested_value"], red["suggested_value"])

    def test_boost_multiple_manual_avgs(self):
        from predictor.boost import boost_analyze

        constraints, est = self._estimate(red=896000, golden=198333)
        result = boost_analyze(est, self.catalog, self.items_path, constraints=constraints)
        self.assertEqual(result["colors"]["red"]["status"], "ok")
        self.assertEqual(result["colors"]["golden"]["status"], "ok")
        self.assertEqual(result["colors"]["blue"]["status"], "skipped")
        self.assertEqual(result["colors"]["purple"]["status"], "skipped")

    def test_boost_infeasible_when_tolerance_too_small(self):
        from predictor.boost import boost_analyze

        # 红色 882,748 在 ±0 容差、±0 件数下无解
        constraints, est = self._estimate(red=882748)
        result = boost_analyze(
            est, self.catalog, self.items_path, constraints=constraints,
            window=0, max_offset=0.0,
        )
        self.assertEqual(result["colors"]["red"]["status"], "infeasible")
        self.assertIn("找不到", result["colors"]["red"]["note"])

    def test_boost_max_solver_count_guard(self):
        from predictor.boost import boost_analyze

        constraints, est = self._estimate(red=896000)
        result = boost_analyze(
            est, self.catalog, self.items_path, constraints=constraints,
            max_solver_count=0,
        )
        # 候选件数超过上限 → 不做 solver 校验，并说明原因
        entry = result["colors"]["red"]
        self.assertEqual(entry["status"], "infeasible")
        self.assertIn("上限", entry["note"])
        self.assertEqual(result["colors"]["blue"]["status"], "skipped")

    def test_format_boost_output(self):
        from predictor.boost import boost_analyze, format_boost

        constraints, est = self._estimate(red=896000)
        text = format_boost(
            boost_analyze(est, self.catalog, self.items_path, constraints=constraints),
            constraints,
        )
        self.assertIn("Boost 模式", text)
        self.assertIn("solver 分析颜色: red", text)
        self.assertIn("pgr=12", text)
        self.assertIn("skipped", text)

    def test_format_boost_output_no_manual_avg(self):
        from predictor.boost import boost_analyze, format_boost

        constraints, est = self._estimate()
        text = format_boost(
            boost_analyze(est, self.catalog, self.items_path, constraints=constraints),
            constraints,
        )
        self.assertIn("solver 分析颜色: 无", text)
        self.assertIn("未手动指定均价", text)

    def test_build_boost_table_uses_solver_suggestions(self):
        from predictor.boost import boost_analyze, build_boost_table

        constraints, est = self._estimate(red=896000)
        boost = boost_analyze(
            est, self.catalog, self.items_path, constraints=constraints
        )
        table = build_boost_table(boost, est)
        rows = {row["color"]: row for row in table["rows"]}
        self.assertEqual(len(table["rows"]), 5)
        # 手动指定了 avg 的红色用 solver 建议值
        self.assertEqual(rows["red"]["count"], boost["colors"]["red"]["suggested_count"])
        self.assertEqual(rows["red"]["unit_price"], boost["colors"]["red"]["suggested_avg"])
        self.assertEqual(rows["red"]["value"], boost["colors"]["red"]["suggested_value"])
        self.assertEqual(rows["red"]["price_source"], "solver 校验")
        # 未指定 avg 的蓝色回退到基础模型
        self.assertEqual(rows["blue"]["count"], est["count"]["blue"])
        self.assertEqual(rows["blue"]["unit_price"], est["unit_price"]["blue"])
        self.assertNotEqual(rows["blue"]["price_source"], "solver 校验")
        # 合计与各色求和一致，权重合计 100%
        self.assertAlmostEqual(
            table["total_value"],
            sum(row["value"] for row in table["rows"]),
            places=6,
        )
        self.assertAlmostEqual(
            sum(row["value_weight"] for row in table["rows"]), 1.0, places=6
        )
        self.assertAlmostEqual(
            table["total_count"], sum(row["count"] for row in table["rows"]), places=6
        )

    def test_build_boost_table_all_fallback_without_manual_avg(self):
        from predictor.boost import boost_analyze, build_boost_table

        # 不带 pgr 约束 → 没有 pgr 再分配，所有颜色都回退基础模型
        constraints, est = self._estimate(pgr=None)
        boost = boost_analyze(
            est, self.catalog, self.items_path, constraints=constraints
        )
        table = build_boost_table(boost, est)
        rows = {row["color"]: row for row in table["rows"]}
        for color in COLORS:
            self.assertEqual(rows[color]["count"], est["count"][color], color)
            self.assertEqual(rows[color]["unit_price"], est["unit_price"][color], color)
            self.assertEqual(rows[color]["value"], est["value"][color], color)
            self.assertNotEqual(rows[color]["price_source"], "solver 校验", color)

    def test_build_boost_table_falls_back_when_infeasible(self):
        from predictor.boost import boost_analyze, build_boost_table

        constraints, est = self._estimate(red=882748)
        boost = boost_analyze(
            est, self.catalog, self.items_path, constraints=constraints,
            window=0, max_offset=0.0,
        )
        table = build_boost_table(boost, est)
        rows = {row["color"]: row for row in table["rows"]}
        # 红色在无容差时不可行 → 不标为 solver 校验
        self.assertEqual(boost["colors"]["red"]["status"], "infeasible")
        self.assertNotEqual(rows["red"]["price_source"], "solver 校验")
        # 三个 pgr 颜色都未确定 → 剩余 pgr=12 在它们之间再分配
        pgr_counts = sum(rows[c]["count"] for c in ("purple", "golden", "red"))
        self.assertAlmostEqual(pgr_counts, 12.0, places=6)
        for color in ("purple", "golden", "red"):
            self.assertEqual(rows[color]["price_source"], "pgr 再分配", color)

    def test_format_boost_table_output(self):
        from predictor.boost import boost_analyze, format_boost_table

        constraints, est = self._estimate(red=896000)
        text = format_boost_table(
            boost_analyze(est, self.catalog, self.items_path, constraints=constraints),
            est,
        )
        self.assertIn("Solver 辅助分析后的估算结果", text)
        self.assertIn("solver 校验", text)
        self.assertIn("手动指定 avg 的颜色用 solver 建议值", text)
        self.assertIn("pgr 再分配", text)
        self.assertIn("Solver 辅助估算总价", text)
        self.assertIn("total", text)
        self.assertIn("100.0%", text)

    def test_boost_exact_avg_wins_over_nearer_count(self):
        """BUG 回归：red avg=774,666、数量估计 2.05 时，应选精确命中的 3 件而非近似的 2 件。"""
        from predictor.boost import boost_analyze

        constraints, est = self._estimate(red=774666)
        result = boost_analyze(
            est, self.catalog, self.items_path, constraints=constraints, window=4
        )
        red = result["colors"]["red"]
        self.assertEqual(red["status"], "ok")
        self.assertEqual(red["avg_offset"], 0)
        self.assertEqual(red["suggested_count"], 3)
        self.assertEqual(red["suggested_avg"], 774666)
        # 精确候选里还应有 6 件（同样偏移 0），但更接近数量估计的是 3 件
        exact_counts = [c["count"] for c in red["candidates"] if c["offset"] == 0]
        self.assertIn(3, exact_counts)
        self.assertIn(6, exact_counts)

    def test_pgr_redistribution_after_solver_determines_one(self):
        from predictor.boost import boost_analyze

        constraints, est = self._estimate(red=774666)
        result = boost_analyze(
            est, self.catalog, self.items_path, constraints=constraints
        )
        # solver 确定 red=3 → 剩余 pgr 9 分给 purple/golden
        self.assertEqual(result["pgr_target"], 12.0)
        redistribution = result["pgr_redistribution"]
        self.assertIn("purple", redistribution)
        self.assertIn("golden", redistribution)
        self.assertNotIn("red", redistribution)
        self.assertAlmostEqual(redistribution["purple"]["count"], 5.97, places=1)
        self.assertAlmostEqual(redistribution["golden"]["count"], 3.03, places=1)
        self.assertAlmostEqual(
            redistribution["purple"]["count"] + redistribution["golden"]["count"],
            9.0,
            places=6,
        )
        self.assertEqual(redistribution["purple"]["remaining"], 9.0)

    def test_pgr_redistribution_after_solver_determines_two(self):
        from predictor.boost import boost_analyze

        constraints, est = self._estimate(red=896000, golden=198333)
        result = boost_analyze(
            est, self.catalog, self.items_path, constraints=constraints
        )
        self.assertEqual(result["colors"]["red"]["status"], "ok")
        self.assertEqual(result["colors"]["golden"]["status"], "ok")
        redistribution = result["pgr_redistribution"]
        self.assertIn("purple", redistribution)
        self.assertNotIn("red", redistribution)
        self.assertNotIn("golden", redistribution)
        expected = 12.0 - result["colors"]["red"]["suggested_count"] - result["colors"]["golden"]["suggested_count"]
        self.assertAlmostEqual(redistribution["purple"]["count"], expected, places=6)

    def test_pgr_redistribution_without_manual_avg(self):
        from predictor.boost import boost_analyze

        constraints, est = self._estimate()
        result = boost_analyze(
            est, self.catalog, self.items_path, constraints=constraints
        )
        redistribution = result["pgr_redistribution"]
        self.assertEqual(set(redistribution), {"purple", "golden", "red"})
        total = sum(info["count"] for info in redistribution.values())
        self.assertAlmostEqual(total, 12.0, places=6)
        # 按基础模型估计数量比例分配
        est_total = sum(est["count"][c] for c in ("purple", "golden", "red"))
        for color in ("purple", "golden", "red"):
            expected = 12.0 * est["count"][color] / est_total
            self.assertAlmostEqual(redistribution[color]["count"], expected, places=6)

    def test_no_pgr_redistribution_without_pgr_constraint(self):
        from predictor.boost import boost_analyze

        constraints, est = self._estimate(pgr=None, red=896000)
        result = boost_analyze(
            est, self.catalog, self.items_path, constraints=constraints
        )
        self.assertEqual(result["pgr_redistribution"], {})
        self.assertEqual(result["colors"]["red"]["status"], "ok")
        self.assertEqual(result["colors"]["purple"]["status"], "skipped")

    def test_boost_cli_flag(self):
        from predictor.cli import main

        old_stdin = sys.stdin
        sys.stdin = io.StringIO("pgr 12\nred avg 896000\nquit\n")
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                code = main(["--boost", "--color=never"])
        finally:
            sys.stdin = old_stdin
        text = out.getvalue()
        self.assertEqual(code, 0)
        self.assertIn("Boost 模式已开启", text)
        self.assertIn("Boost 模式：C++ solver 辅助分析", text)
        self.assertIn("solver 分析颜色: red", text)
        # 基础估算结果仍然输出
        self.assertIn("基于权重模型的估算结果", text)
        # 单次输出后追加 solver 辅助分析后的表格
        self.assertIn("Solver 辅助分析后的估算结果", text)
        self.assertIn("Solver 辅助估算总价", text)
        self.assertIn("solver 校验", text)
        # 剩余 pgr 再分配
        self.assertIn("pgr=12 再分配", text)
        self.assertIn("pgr 再分配", text)
        # 追加的表格位于 boost 分析之后
        self.assertLess(
            text.index("Boost 模式：C++ solver 辅助分析"),
            text.index("Solver 辅助分析后的估算结果"),
        )

    def test_boost_cli_only_pgr_skips_all(self):
        from predictor.cli import main

        old_stdin = sys.stdin
        sys.stdin = io.StringIO("pgr 12\nquit\n")
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                code = main(["--boost", "--color=never"])
        finally:
            sys.stdin = old_stdin
        text = out.getvalue()
        self.assertEqual(code, 0)
        self.assertIn("solver 分析颜色: 无", text)
        self.assertIn("未手动指定均价", text)
        # 追加表格里没有任何颜色标为 solver 校验来源
        table_part = text.split("Solver 辅助分析后的估算结果", 1)[1]
        self.assertNotIn("solver 校验", table_part)

    def test_default_mode_has_no_boost_output(self):
        from predictor.cli import main

        old_stdin = sys.stdin
        sys.stdin = io.StringIO("pgr 12\nquit\n")
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                code = main(["--color=never"])
        finally:
            sys.stdin = old_stdin
        text = out.getvalue()
        self.assertEqual(code, 0)
        self.assertNotIn("Boost 模式", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
