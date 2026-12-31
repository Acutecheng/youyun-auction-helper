import unittest
from unittest.mock import patch

from webapp import constraints, predict, guess


class WebTests(unittest.TestCase):
    def test_blank_is_not_zero(self):
        self.assertGreater(predict({})['total_value'], 0)
        zero = predict({'pgr': 0, 'blue': {'count': 0}, 'green': {'count': 0}})
        self.assertEqual(zero['total_value'], 0)
        self.assertIsNone(zero['total_unit_price'])

    def test_bounds(self):
        data = {'red': {'op': 'range', 'count': 2, 'end': 4}, 'blue': {'op': '<', 'count': 5}}
        self.assertEqual(constraints(data)['counts']['red'], (2, 4))
        self.assertEqual(constraints(data)['counts']['blue'], (None, 4))

    def test_invalid_inputs(self):
        for data in ({'pgr': 1, 'red': {'op': '>=', 'count': 2}},
                     {'pgr': 3, **{k: {'count': 0} for k in ('red', 'golden', 'purple')}},
                     {'purple': {'op': 'range', 'count': 5, 'end': 4}},
                     {'green': {'op': '<', 'count': 0}}, {'pgr': -1}, {'pgr': False},
                     {'red': {'avg': 0}}, {'blue': {'count': 1.5}}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                predict(data)

    @patch('webapp.run_worker', side_effect=TimeoutError)
    def test_timeout_falls_back(self, worker):
        data = {'red': {'avg': 896000}, 'pgr': 12}
        result = predict(data)
        self.assertTrue(result['notes'])
        self.assertEqual(result['total_value'], predict({**data, 'boost': False})['total_value'])
        worker.assert_called_once()

    def test_boost(self):
        table = predict({'pgr': 12, 'red': {'avg': 896000}})
        self.assertTrue(any(row['status'] == 'ok' for row in table['rows']))
        self.assertEqual(round(table['total_value']), 3424380)

    def test_guess(self):
        res = guess({'color': 'red', 'avg': 826667, 'count': 3})
        self.assertEqual(len(res['combos']), 2)
        for combo in res['combos']:
            self.assertEqual(len(combo), 3)
            self.assertEqual(sum(it['price'] for it in combo), 2480000)

    def test_total_only_and_zero(self):
        self.assertEqual(predict({'total_count': 0})['total_value'], 0)
        for total in (1, 20, 40):
            result = predict({'total_count': total})
            self.assertAlmostEqual(result['total_count'], total)
            self.assertAlmostEqual(sum(r['count'] for r in result['rows']), total)
            self.assertAlmostEqual(result['total_unit_price'] * total, result['total_value'])

    def test_total_with_subtotal(self):
        data = {'total_count': 35, 'pgr': 12, 'red': {'avg': 896000}, 'blue': {'count': 20}}
        for boost in (True, False):
            table = predict({**data, 'boost': boost})
            counts = {r['color']: r['count'] for r in table['rows']}
            self.assertAlmostEqual(counts['green'], 3)
            self.assertAlmostEqual(counts['blue'], 20)
            self.assertAlmostEqual(table['total_count'], 35)
            self.assertAlmostEqual(table['total_value'], sum(r['value'] for r in table['rows']))
        self.assertAlmostEqual(predict(data)['total_value'] - predict({**data, 'total_count': 32})['total_value'], 3 * 8320)

    def test_total_conflicts(self):
        for data in ({'total_count': 11, 'pgr': 12}, {'total_count': 0, 'blue': {'count': 1}},
                     {'total_count': 30, 'pgr': 15, 'blue': {'op': '>', 'count': 15}},
                     {'total_count': 30, 'pgr': 12, 'blue': {'count': 12}, 'green': {'count': 1}},
                     {'total_count': -1}, {'total_count': 2.3}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                predict(data)

    def test_total_with_solver_without_subtotal(self):
        table = predict({'total_count': 33, 'red': {'avg': 826667}})
        self.assertAlmostEqual(table['total_count'], 33)
        red = next(r for r in table['rows'] if r['color'] == 'red')
        self.assertEqual(red['status'], 'ok')
        self.assertEqual(red['count'], 3)

class SizeClueTests(unittest.TestCase):
    def test_all_dimensions_including_rotations(self):
        shapes = {f'{x}x{y}': {'count': x, 'avg': 10000 * x + y}
                  for x in range(1, 4) for y in range(1, 4)}
        result = predict({'sizes': shapes})
        self.assertAlmostEqual(result['total_count'], 18)
        expected = sum(d['count'] * d['avg'] for d in shapes.values())
        self.assertAlmostEqual(result['total_value'], expected)
        self.assertAlmostEqual(sum(r['value'] for r in result['rows']), expected)
        self.assertEqual(len(result['size_rows']), 9)
        for row in result['size_rows']:
            self.assertAlmostEqual(row['unit_price'], shapes[row['shape']]['avg'])
            self.assertEqual(row['count'], shapes[row['shape']]['count'])

    def test_no_double_counting(self):
        sizes = {'3x3': {'count': 2, 'avg': 896000}, '1x1': {'count': 1, 'avg': 35000}}
        for boost in (True, False):
            result = predict({'total_count': 3, 'red': {'count': 2, 'avg': 896000},
                              'sizes': sizes, 'boost': boost})
            self.assertAlmostEqual(result['total_value'], 1827000)
            self.assertAlmostEqual(sum(row['value'] for row in result['size_rows']), 1827000)
            self.assertAlmostEqual(sum(row['value'] for row in result['rows']), 1827000)
            self.assertAlmostEqual(sum(row['count'] for row in result['size_rows']), 3)
            self.assertAlmostEqual(next(row['unit_price'] for row in result['rows']
                                        if row['color'] == 'red'), 896000, delta=0.5)

    def test_sparse_and_bounded_clues(self):
        data = {'total_count': 30, 'pgr': 12}
        original = predict(data)
        self.assertEqual(original, predict({**data, 'sizes': {'1x1': {}}}))
        result = predict({**data, 'sizes': {'1x2': {'count': 0}, '2x1': {'avg': 17700},
                         '3x3': {'op': 'range', 'count': 5, 'end': 6}}})
        rows = {r['shape']: r for r in result['size_rows']}
        self.assertNotEqual(result['total_value'], original['total_value'])
        self.assertEqual(rows['1x2']['value'], 0)
        self.assertGreaterEqual(rows['2x1']['count'], 1)
        self.assertAlmostEqual(rows['2x1']['unit_price'], 17700)
        self.assertTrue(5 <= rows['3x3']['count'] <= 6)
        self.assertAlmostEqual(sum(r['count'] for r in rows.values()), 30)
        self.assertAlmostEqual(sum(r['count'] for r in result['rows'] if r['color'] in ('red','purple','golden')), 12)

    def test_conflicting_clues(self):
        for data in ({'total_count': 1, 'sizes': {'1x1': {'count': 2}}},
                     {'sizes': {'1x3': {'count': 0, 'avg': 30000}}},
                     {'total_count': 1, 'red': {'count': 1, 'avg': 896000},
                      'sizes': {'1x1': {'count': 1, 'avg': 12500}}},
                     {'sizes': {'3x1': {'op': 'range', 'count': 5, 'end': 2}}},
                     {'sizes': {'2x3': {'avg': -1}}}, {'sizes': {'4x4': {}}},
                     {'sizes': {'3x1': 4}}, {'sizes': []}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                predict(data)

    def test_size_only_increases_minimum_and_zero_is_not_blank(self):
        self.assertAlmostEqual(predict({'sizes': {'3x2': {'op': '>=', 'count': 40}}})['total_count'], 40)
        zero = predict({'sizes': {r['shape']: {'count': 0} for r in predict({})['size_rows']}})
        self.assertEqual(zero['total_value'], 0)
        self.assertEqual(zero['total_count'], 0)
