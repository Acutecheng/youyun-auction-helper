"""End-to-end checks of catalogue-feasible Youyun lots and the returned totals."""
import unittest
from unittest.mock import patch

from predictor.youyun import AREA, SHAPES, Lot, estimate, parse


class YouyunTest(unittest.TestCase):
    def check_lot(self, r):
        total = r['total_value']
        self.assertEqual(sum(it['count'] * it['price'] for it in r['items']), total)
        self.assertEqual(sum(row['value'] for row in r['rows']), total)
        self.assertEqual(sum(row['value'] for row in r['size_rows']), total)
        if r['total_cells'] is not None:
            self.assertEqual(sum(it['count'] * AREA[it['shape']] for it in r['items']), r['total_cells'])
        if r['pgr'] is not None:
            self.assertEqual(sum(row['count'] for row in r['rows'][:3]), r['pgr'])
        self.assertLessEqual(r['low'], total)
        self.assertGreaterEqual(r['high'], total)
        self.assertTrue(all(isinstance(it['count'], int) and it['count'] > 0 for it in r['items']))

    def test_rotations_and_total_area_from_nine_counts(self):
        prices = [12500, 14800, 17200, 13800, 22000, 28000, 18000, 29200, 40000]
        sizes = {s: {'count': 1, 'avg': price} for s, price in zip(SHAPES, prices)}
        r = estimate({'pgr': 0, 'sizes': sizes})
        self.check_lot(r)
        self.assertEqual(r['total_cells'], 36)
        self.assertEqual(r['total_value'], sum(prices))
        self.assertEqual(r['bounds'], [sum(prices)] * 2)
        self.assertEqual(r['status'], '价值确定')

    def test_same_items_not_added_twice_and_missing_count(self):
        r = estimate({'pgr': 3, 'total_cells': 19, 'purple': {'count': 1}, 'golden': {'count': 0},
                      'red': {'avg': 896000}, 'sizes': {'3x3': {'count': 2, 'avg': 896000},
                                                       '1x1': {'count': 1, 'avg': 35000}}})
        self.check_lot(r)
        self.assertEqual(r['total_value'], 1827000)
        self.assertEqual(r['derived'], {'red': 2})
        self.assertEqual(r['rows'][0]['value'], 1792000)

    def test_both_rounding_modes_use_original_prices(self):
        # 1x2: 6,100 + 6,900 + 14,800 = 27,800; displayed mean 9,266 or 9,267.
        for average in (9266, 9267):
            with self.subTest(average=average):
                r = estimate({'total_cells': 6, 'sizes': {'1x2': {'count': 3, 'avg': average}}})
                self.assertEqual(r['total_value'], 27800)
                self.assertEqual(r['status'], '价值确定')

    def test_average_alone_and_partial_counts(self):
        r = estimate({'pgr': 7, 'total_cells': 96, 'purple': {'avg': 72150},
                      'golden': {'avg': 207300}, 'red': {'avg': 1920000}})
        self.check_lot(r)
        self.assertEqual([row['count'] for row in r['rows'][:3]], [1, 2, 4])
        self.assertEqual(sum(row['value'] for row in r['rows'][:3]), 2623200)
        self.assertEqual(r['derived'], {})

    def test_size_average_implies_presence(self):
        r = estimate({'pgr': 1, 'total_cells': 9, 'sizes': {'3x3': {'avg': 896000}}})
        self.check_lot(r)
        self.assertEqual(r['total_value'], 896000)
        self.assertEqual(r['size_rows'][-1]['count'], 1)

    def test_zero_and_blank_differ(self):
        self.assertEqual(estimate({'total_cells': 0})['total_value'], 0)
        r = estimate({'sizes': {'1x2': {'count': 0}}, 'pgr': 1})
        self.check_lot(r)
        self.assertGreater(r['total_value'], 0)
        self.assertEqual(r['size_rows'][1]['count'], 0)
        self.assertEqual(r['bounds'], [])
        self.assertNotEqual(r['status'], '价值确定')

    def test_reject_bad_clues(self):
        for data in ({'total_cells': -1}, {'pgr': True}, {'sizes': {'3x3': None}},
                     {'sizes': {'3x4': {'avg': 10}}}, {'red': {'count': 0, 'avg': 896000}},
                     {'total_cells': 8, 'sizes': {'3x3': {'count': 1}}},
                     {'pgr': 2, 'purple': {'count': 1}, 'red': {'count': 2}},
                     {'pgr': 0, 'red': {'avg': 100000}},
                     {'total_cells': 99, 'sizes': {s: {'count': 1} for s in SHAPES}}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                parse(data)

    def test_cross_axis_impossibility(self):
        # The only 3x3 item cannot simultaneously be a red 896000 and a gold 320000.
        with self.assertRaisesRegex(ValueError, '冲突'):
            estimate({'pgr': 1, 'total_cells': 9, 'red': {'count': 1, 'avg': 896000},
                      'sizes': {'3x3': {'count': 1, 'avg': 320000}}})

    def test_mismatched_direction_and_unattainable_average(self):
        for avg in (45601, 50400):
            with self.assertRaisesRegex(ValueError, '3×1'):
                estimate({'sizes': {'3x1': {'count': 1, 'avg': avg}}})

    @patch.object(Lot, 'solve', return_value=(None, False))
    def test_timeout_is_not_a_conflict(self, _):
        with self.assertRaises(TimeoutError):
            estimate({'pgr': 12})
