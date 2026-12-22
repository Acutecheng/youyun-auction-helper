import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "build"))

import slover  # noqa: E402

Mode = slover.Mode


def make_solver(prices):
    tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
    json.dump(
        {"items": [{"name": f"i{p}", "color": "test", "shape": "1x1", "price": p} for p in prices]},
        tmp,
        ensure_ascii=False,
    )
    tmp.close()
    s = slover.Solver()
    colors = s.load_items(tmp.name)
    os.unlink(tmp.name)
    assert colors == ["test"], colors
    return s


class SolverTests(unittest.TestCase):
    def test_example1(self):
        s = make_solver([10, 20])
        combos, truncated = s.solve("test", 1.1, 13, False,
                                    [Mode.FLOOR, Mode.CEIL, Mode.ROUND, Mode.TRUNC],
                                    100, 5)
        prices = [[it.price for it in c] for c in combos]
        self.assertEqual(prices[:2], [[10, 10, 20], [10, 10, 10, 20]])
        self.assertFalse(truncated)

    def test_example2_and_3(self):
        s = make_solver([1, 2, 3])
        combos, _ = s.solve("test", 3.2, 2, True, [Mode.ROUND, Mode.EXACT], 100, 5)
        for c in combos:
            self.assertGreaterEqual(len(c), 4)
        s2 = make_solver([1, 2, 3])
        combos3, _ = s2.solve("test", 3.2, 2, False, [Mode.EXACT], 100, 5)
        prices = [[it.price for it in c] for c in combos3]
        self.assertIn([1, 2, 3], prices)
        self.assertIn([2, 2, 2], prices)

    def test_dedup_and_order(self):
        s = make_solver([10, 20, 10])
        combos, _ = s.solve("test", 1.0, 10, True, [Mode.EXACT], 0, 3)
        prices = [[it.price for it in c] for c in combos]
        # 重复价格只保留一份代表物品；长度 1..3 全部精确平均为 10
        self.assertEqual(prices, [[10], [10, 10], [10, 10, 10]])
        self.assertTrue(all(c[i].price <= c[i + 1].price for c in combos for i in range(len(c) - 1)))

    def test_truncated(self):
        s = make_solver([1, 2, 3])
        combos, truncated = s.solve("test", 1.0, 2, True, [Mode.ROUND], 2, 5)
        self.assertEqual(len(combos), 2)
        self.assertTrue(truncated)

    def test_load_real_items(self):
        s = slover.Solver()
        colors = s.load_items(os.path.join(ROOT, "assets", "Items.json"))
        self.assertEqual(colors, ["green", "blue", "purple", "golden", "red"])


if __name__ == "__main__":
    unittest.main()
