"""Youyun: all clues refer to the same multiset of catalogue items."""
from functools import lru_cache
from math import gcd
from pathlib import Path
import sys

from .data import (COLORS, PGR_COLORS, build_catalog_stats, build_samples,
                   load_catalog, load_jsonc)
from .footprints import SHAPES
from .model import estimate_from_model, learn_model, new_constraints

ROOT = Path(__file__).resolve().parents[1]
LIBS = ROOT / '.auction-libs'
if LIBS.is_dir() and str(LIBS) not in sys.path:
    sys.path.insert(0, str(LIBS))
from ortools.sat.python import cp_model as cp

AREA = {s: int(s[0]) * int(s[2]) for s in SHAPES}
LABEL = dict(zip(COLORS, ('绿色', '蓝色', '紫色', '金色', '红色')))
LABEL.update({s: s.replace('x', '×') for s in SHAPES})
ITEMS = load_catalog(ROOT / 'Items.json')
UNIT = gcd(*(i['price'] for i in ITEMS))
GROUPS = {k: [j for j, i in enumerate(ITEMS) if k in (i['color'], i['shape'])]
          for k in (*COLORS, *SHAPES)}


@lru_cache(maxsize=1)
def history():
    stats = build_catalog_stats(ITEMS)
    samples = []
    for row in build_samples(load_jsonc(ROOT / 'examples.jsonc')):
        counts = row['counts']
        if all(counts[k] is not None for k in PGR_COLORS) and sum(counts[k] for k in PGR_COLORS) != row['pgr']:
            continue
        if any(v not in stats[k]['prices'] for k in COLORS for v in row['prices'][k]):
            continue
        if any(row['prices'][k] and len(row['prices'][k]) != counts[k] for k in COLORS):
            continue
        samples.append(row)
    return learn_model(samples, stats)


def integer(n, name, limit=999, low=0):
    if n is not None and (type(n) is not int or not low <= n <= limit):
        raise ValueError(f'{name}请填 {low} 至 {limit:,} 的整数。')
    return n


def parse(data):
    pgr = integer(data.get('pgr'), '紫金红总件数')
    cells = integer(data.get('total_cells'), '藏品总占格', 9999)
    shapes = data.get('sizes', {})
    if not isinstance(shapes, dict) or any(s not in SHAPES for s in shapes):
        raise ValueError('请核对尺寸名称。')
    counts, avgs = {}, {}
    for k in (*PGR_COLORS, *SHAPES):
        row = (shapes if k in AREA else data).get(k, {})
        if not isinstance(row, dict):
            raise ValueError(f'{LABEL[k]}情报格式有误。')
        n = integer(row.get('count'), LABEL[k] + '件数')
        a = integer(row.get('avg'), LABEL[k] + '均价', 99999999, 1)
        if n is not None:
            counts[k] = n
        if a is not None:
            if n == 0:
                raise ValueError(f'{LABEL[k]}为 0 件，不能同时填写均价。')
            avgs[k] = a
    missing = [k for k in PGR_COLORS if k not in counts]
    known = sum(counts.get(k, 0) for k in PGR_COLORS)
    if pgr is None and not missing:
        pgr = known
    derived = {}
    if pgr is not None:
        if known + sum(k in avgs for k in missing) > pgr or (not missing and known != pgr):
            raise ValueError('紫金红总件数与品质情报冲突。填写均价的品质至少有 1 件。')
        if len(missing) == 1:
            derived[missing[0]] = pgr - known
            counts.update(derived)
    covered = sum(counts.get(s, 0) * AREA[s] for s in SHAPES)
    open_sizes = [s for s in SHAPES if s not in counts]
    if cells is None and not open_sizes:
        cells = covered
    if cells is not None:
        remaining = cells - covered - sum(AREA[s] for s in open_sizes if s in avgs)
        if remaining < 0 or (not open_sizes and remaining):
            raise ValueError(f'尺寸件数与总占格冲突：已填件数占 {covered} 格，总共 {cells} 格。仅填均价也至少占 1 件。')
        if (pgr or known) > cells:
            raise ValueError('紫金红件数超过总占格，每件藏品至少占 1 格。')
    return pgr, cells, counts, avgs, derived


# For a small group a bit at position t means a subtotal of t * UNIT is attainable.
# Repeated items are allowed. Large groups are handled directly by CP-SAT.
@lru_cache(maxsize=512)
def reachable(k, n):
    if not n:
        return 1
    prev = reachable(k, n - 1)
    bits = 0
    for j in GROUPS[k]:
        bits |= prev << (ITEMS[j]['price'] // UNIT)
    return bits


def average(m, k, n, value, a, limit, fixed):
    # Union of half-up rounding and truncation: (a-.5)n <= value < (a+1)n.
    # Keep arithmetic integral even for a game-displayed mean of 826667.
    prices = [ITEMS[i]['price'] for i in GROUPS[k]]
    if not min(prices) <= a <= max(prices):
        raise ValueError(f'{LABEL[k]}均价 {a:,} 超出图鉴范围 {min(prices):,} 至 {max(prices):,}。')
    options = []
    for count in ([fixed] if fixed is not None else range(1, limit + 1)):
        low = ((2*a-1)*count + 2*UNIT-1) // (2*UNIT)
        high = ((a+1)*count-1) // UNIT
        if low > high:
            continue
        if count <= 32:
            bits = reachable(k, count)
            if not (bits >> low) & ((1 << (high-low+1))-1):
                continue
        options.append(count)
    if not options:
        raise ValueError(f'{LABEL[k]}均价 {a:,} 与图鉴、件数或占格冲突，请核对。')
    m.add_linear_expression_in_domain(n, cp.Domain.from_values(options))
    m.add(2 * UNIT * value >= (2*a-1) * n)
    m.add(UNIT * value < (a+1) * n)


class Lot:
    def __init__(self, pgr, cells, counts, avgs):
        self.pgr, self.cells, self.counts, self.avgs = pgr, cells, counts, avgs
        m = self.model = cp.CpModel()
        # Without area, allow the maximum entry independently for all nine sizes.
        cap = cells if cells is not None else 999 * len(SHAPES)
        self.x = [m.new_int_var(0, cap // AREA[it['shape']] if cells is not None else 999,
                                it['name']) for it in ITEMS]
        self.n, self.v = {}, {}
        for k, indices in GROUPS.items():
            limit = cap // AREA[k] if cells is not None and k in AREA else cap
            if cells is None and k in AREA:
                limit = 999
            if k in PGR_COLORS and pgr is not None:
                limit = min(limit, pgr)
            n = self.n[k] = m.new_int_var(0, limit, k)
            v = self.v[k] = m.new_int_var(0, limit * max(ITEMS[i]['price'] // UNIT for i in indices), k+'Value')
            m.add(n == sum(self.x[i] for i in indices))
            m.add(v == sum(self.x[i] * (ITEMS[i]['price'] // UNIT) for i in indices))
            if k in counts:
                m.add(n == counts[k])
            if k in avgs:
                average(m, k, n, v, avgs[k], limit, counts.get(k))
        if cells is not None:
            m.add(sum(self.n[s] * AREA[s] for s in SHAPES) == cells)
        if pgr is not None:
            m.add(sum(self.n[k] for k in PGR_COLORS) == pgr)
        self.total = sum(self.v[k] for k in COLORS)

    def targets(self):
        c = new_constraints()
        c['pgr'] = self.pgr
        for k in PGR_COLORS:
            if k in self.counts:
                c['counts'][k] = (self.counts[k], self.counts[k])
        prior = estimate_from_model(history(), c)
        target = prior['count'].copy()
        # Scale only unknown counts. An exact area never implies a fixed item count.
        if self.cells is not None:
            typical = {k: sum(AREA[ITEMS[i]['shape']] for i in ids)/len(ids)
                       for k, ids in GROUPS.items() if k in COLORS}
            adjustable = [k for k in COLORS if k not in self.counts and
                          (self.pgr is None or k not in PGR_COLORS)]
            spare = self.cells - sum(typical[k]*target[k] for k in COLORS if k not in adjustable)
            area = sum(typical[k]*target[k] for k in adjustable)
            if area:
                for k in adjustable:
                    target[k] *= max(0, spare)/area
        return target

    def objective(self, target):
        # Historical counts and unit prices are soft preferences, never constraints.
        loss = []
        def prefer(expr, weight):
            d = self.model.new_int_var(0, 10**10, '')
            self.model.add(d >= expr)
            self.model.add(d >= -expr)
            loss.append(weight*d)
        for k in COLORS:
            n = self.n[k]
            if k not in self.counts:
                weight = {'green': 600, 'blue': 40, 'purple': 90, 'golden': 140, 'red': 240}[k]
                prefer(10*n - round(10*target[k]), weight)
            if k not in self.avgs:
                unit = history()['unit_price'][k] / UNIT
                price = round(unit)
                prefer(self.v[k] - price*n, max(1, round(1300/unit)))
        self.model.minimize(sum(loss))

    def solve(self, timeout, budget):
        solver = cp.CpSolver()
        solver.parameters.num_search_workers = 1
        solver.parameters.max_time_in_seconds = timeout
        solver.parameters.max_deterministic_time = budget
        status = solver.solve(self.model)
        if status == cp.INFEASIBLE:
            raise ValueError('情报冲突：图鉴中没有同时满足品质、尺寸和占格的组合。请核对均价、横竖方向及数量。')
        if status == cp.MODEL_INVALID:
            raise RuntimeError(self.model.validate())
        if status == cp.UNKNOWN:
            return None, False
        return [solver.value(x) for x in self.x], status == cp.OPTIMAL

    def value(self, solution):
        return sum(it['price']*n for it, n in zip(ITEMS, solution))

    def describe(self, solution, key):
        n = sum(solution[i] for i in GROUPS[key])
        v = sum(solution[i] * ITEMS[i]['price'] for i in GROUPS[key])
        return {'key': key, 'count': n, 'value': v, 'unit_price': v/n if n else None}


def estimate(data):
    pgr, cells, counts, avgs, derived = parse(data)
    lot = Lot(pgr, cells, counts, avgs)
    base = lot.model.clone()
    targets = lot.targets()
    lot.objective(targets)
    main, optimum = lot.solve(0.65, 0.17)
    if main is None:
        # Keep the historical objective on retry: a bare feasibility search can
        # return a completely arbitrary number of unreported blue items.
        main, optimum = lot.solve(1.4, 0.45)
        if main is None:
            raise TimeoutError('较复杂的组合未在时限内解出，并非确认冲突。请补充件数或占格后重试。')
    value = lot.value(main)
    for var, n in zip(lot.x, main):
        base.add_hint(var, n)
    bounds = []
    if cells is not None:
        for sign in (1, -1):
            lot.model = base.clone()
            lot.model.minimize(sign*lot.total)
            sol, proven = lot.solve(.14, .035)
            bounds.append(lot.value(sol) if proven else None)
    exact = bounds == [value, value]
    # Sensitivity band: allow an extra or missing blue item, varying only unknown
    # averages. Both endpoints must themselves be feasible catalogue combinations.
    scenarios = [value]
    if not exact:
        for k in COLORS:
            row = lot.describe(main, k)
            count = row['count']
            if k == 'blue' and count:
                base.add_linear_constraint(lot.n[k], count - 1, count + 1)
            else:
                base.add(lot.n[k] == count)
            if k not in avgs and count:
                pct = 35 if k == 'red' else 15
                reference = row['value'] // UNIT * lot.n[k]
                base.add(100 * count * lot.v[k] >= (100 - pct) * reference)
                base.add(100 * count * lot.v[k] <= (100 + pct) * reference)
        for sign in (1, -1):
            lot.model = base.clone()
            lot.model.minimize(sign*lot.total)
            sol, _ = lot.solve(.16, .04)
            if sol is not None:
                scenarios.append(lot.value(sol))
    status = '价值确定' if exact else '部分确定' if any(k in counts for k in avgs) else '情报不足'
    if not exact and len(set(scenarios)) > 1 and avgs and status != '部分确定':
        status = '多组可行'
    return {'total_value': value, 'low': min(scenarios), 'high': max(scenarios),
            'bounds': bounds, 'status': status, 'derived': derived, 'pgr': pgr,
            'total_cells': cells, 'samples': len(history()['obs']), 'optimal': optimum,
            'rows': [lot.describe(main, k) for k in reversed(COLORS)],
            'size_rows': [lot.describe(main, s) for s in SHAPES],
            'items': [{'name': it['name'], 'shape': it['shape'], 'color': it['color'],
                       'price': it['price'], 'count': n} for it, n in zip(ITEMS, main) if n]}
