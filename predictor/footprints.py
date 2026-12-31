"""Reconcile size clues with the existing quality estimate for the same lot."""
from collections import defaultdict
from functools import lru_cache
from statistics import mean

from .data import COLORS, load_catalog
from .model import allocate_with_bounds

SHAPES = tuple(f'{x}x{y}' for x in range(1, 4) for y in range(1, 4))


@lru_cache(maxsize=1)
def catalog_prices(path):
    prices = defaultdict(list)
    for item in load_catalog(path):
        prices[item['color'], item['shape']].append(item['price'])
    return prices


def size_limits(sizes, total):
    """An average implies at least one item. Blank dimensions are not zero."""
    bounds = {}
    for s in SHAPES:
        low, high = sizes.get(s, {}).get('bounds', (None, None))
        minimum = max(low or 0, int(bool(sizes.get(s, {}).get('avg'))))
        if high is not None and minimum > high:
            raise ValueError(f"{s.replace('x', '×')} 数量为 0，不能同时填写均价。")
        bounds[s] = minimum, high
    lower = sum(lo for lo, _ in bounds.values())
    upper = sum(hi if hi is not None else float('inf') for _, hi in bounds.values())
    if total is not None and not lower <= total <= upper:
        raise ValueError('各尺寸的数量与藏品总件数冲突，请检查尺寸线索。')
    return bounds, lower, upper


def distribute(matrix, groups, targets):
    """Scale each nonempty group to a known marginal, preserving relative shares."""
    for key, target in targets.items():
        cells = groups[key]
        current = sum(matrix[cell] for cell in cells)
        if current:
            factor = target / current
            for cell in cells:
                matrix[cell] *= factor


def fit_margins(matrix, rows, columns, by_color, by_size):
    # Raking: only constrain known margins, never sum two views of the same lot.
    for _ in range(500):
        distribute(matrix, rows, by_color)
        distribute(matrix, columns, by_size)
        if all(abs(sum(matrix[cell] for cell in groups[k]) - target) < 1e-7 * max(1, target)
               for groups, targets in ((rows, by_color), (columns, by_size))
               for k, target in targets.items()):
            return True
    return False


def reconcile(table, sizes, bounds, avgs, items_path):
    """Use the catalogue as a prior, not as a second lot added to the price."""
    prices = catalog_prices(items_path)
    rows = {k: [(k, s) for s in SHAPES] for k in COLORS}
    cols = {s: [(k, s) for k in COLORS] for s in SHAPES}
    qualities = {r['color']: r.copy() for r in table['rows']}
    by_color = {k: r['count'] for k, r in qualities.items()}
    counts = {}
    for k in COLORS:
        variants = sum(len(prices[cell]) for cell in rows[k])
        for cell in rows[k]:
            counts[cell] = by_color[k] * len(prices[cell]) / variants
    weights = {s: sum(counts[cell] for cell in cols[s]) for s in SHAPES}
    total_count = round(table['total_count'], 8)
    if not sizes:
        # Preview the size distribution without changing any quality-only result.
        values = {}
        for k in COLORS:
            scale = qualities[k]['value'] / sum(sum(prices[cell]) for cell in rows[k])
            for cell in rows[k]:
                values[cell] = sum(prices[cell]) * scale
        return {**table, 'size_rows': size_rows(weights, cols, values, table['total_value'])}

    by_size, feasible = allocate_with_bounds(total_count, SHAPES, weights, bounds)
    if not feasible:
        raise ValueError('各尺寸的件数与品质件数冲突，请检查线索。')

    by_size = {s: 0.0 if abs(n) < 1e-7 else n for s, n in by_size.items()}

    # Green has no 3×1 or 3×3 in the catalogue. Reserve its capacity before fitting.
    supported = [s for s in SHAPES if prices['green', s]]
    rest = [s for s in SHAPES if s not in supported]
    green = by_color['green']
    capacity = sum(by_size[s] for s in supported)
    if green > capacity + 1e-7:
        for group, n in ((supported, green), (rest, table['total_count'] - green)):
            subset, ok = allocate_with_bounds(n, group, weights, bounds)
            if not ok:
                raise ValueError('图鉴中没有 3×1 或 3×3 的绿色藏品，请检查绿色件数与尺寸。')
            by_size.update(subset)
        capacity = green
    if green and abs(green - capacity) < 1e-7:
        for s in supported:
            for k in COLORS:
                if k != 'green':
                    counts[k, s] = 0
    if not fit_margins(counts, rows, cols, by_color, by_size):
        raise ValueError('无法同时分配尺寸与品质件数，请检查这两组线索。')

    values = {cell: n * mean(prices[cell]) if n else 0 for cell, n in counts.items()}
    # Keep the learned unit price for unreported dimensions, adjusted for the
    # shapes excluded by the clues. Fully described cells use their actual price.
    for k in COLORS:
        baseline = sum(sum(prices[cell]) for cell in rows[k]) / sum(len(prices[cell]) for cell in rows[k])
        for cell in rows[k]:
            if cell[1] not in sizes:
                values[cell] *= qualities[k]['unit_price'] / baseline
    known_colors = {k: by_color[k] * avg for k, avg in avgs.items() if avg and by_color[k]}
    known_sizes = {s: by_size[s] * row['avg'] for s, row in sizes.items() if row['avg']}
    if known_sizes and known_colors:
        # Where one axis is complete, its sum fixes the other axis's residual.
        # Scale the remaining group as a whole to avoid slow convergence when
        # a single high-value item accounts for almost all of the total.
        complete_colors = all(n < 1e-7 or k in known_colors for k, n in by_color.items())
        complete_sizes = all(n < 1e-7 or s in known_sizes for s, n in by_size.items())
        if complete_colors and complete_sizes:
            delta = abs(sum(known_colors.values()) - sum(known_sizes.values()))
            if delta > total_count + 1e-6:
                raise ValueError('按品质和按尺寸计算的总价不一致，请检查件数及均价。')
            factor = sum(known_sizes.values()) / sum(known_colors.values())
            known_colors = {k: value * factor for k, value in known_colors.items()}
        elif complete_sizes or complete_colors:
            groups, partial, complete = ((rows, known_colors, known_sizes) if complete_sizes
                                          else (cols, known_sizes, known_colors))
            remainder = sum(complete.values()) - sum(partial.values())
            if remainder <= 0:
                raise ValueError('已知分项价值超过可分配总价，请检查品质和尺寸线索。')
            groups['other'] = [cell for key, cells in groups.items() if key not in partial for cell in cells]
            partial['other'] = remainder
    if not fit_margins(values, rows, cols, known_colors, known_sizes):
        raise ValueError('尺寸均价与品质均价无法同时满足，请检查均价和件数。')

    total = sum(values.values())
    for k, row in qualities.items():
        row['value'] = sum(values[cell] for cell in rows[k])
        row['value_weight'] = row['value'] / total if total else 0
        if row['count']:
            row['unit_price'] = row['value'] / row['count']
            row['price_source'] = '指定品质均价' if k in known_colors else '结合尺寸估算'
    return {**table, 'rows': list(qualities.values()), 'size_rows': size_rows(by_size, cols, values, total),
            'total_value': total, 'total_unit_price': total / total_count if total_count else None}


def size_rows(by_size, columns, values, total):
    result = []
    for shape, count in by_size.items():
        value = sum(values[cell] for cell in columns[shape])
        result.append({'shape': shape, 'count': count, 'value': value,
                       'unit_price': value / count if count else None,
                       'value_weight': value / total if total else 0})
    return result
