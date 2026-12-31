"""Local auction UI. Run with py -3.13 webapp.py, or use the Windows launcher."""
import argparse
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import sys
import threading
from urllib.request import urlopen
import webbrowser

from predictor.boost import boost_analyze, build_boost_table
from predictor.cli import load_data_and_model
from predictor.data import COLORS, PGR_COLORS, load_catalog
from predictor.footprints import SHAPES, reconcile, size_limits
from predictor.itemguess import solve_items, SolverUnavailable, _load_slover
from predictor.model import DEFAULT_KERNEL_BW, allocate_with_bounds, estimate_from_model, make_range, new_constraints

ROOT = Path(__file__).resolve().parent
ITEMS = ROOT / 'Items.json'
LABELS = dict(zip(COLORS, ('绿色', '蓝色', '紫色', '金色', '红色')))
ASSETS = {'/': ('index.html', 'text/html'), '/app.js': ('app.js', 'text/javascript'),
          '/style.css': ('style.css', 'text/css'), '/gavel.svg': ('gavel.svg', 'image/svg+xml'),
          '/logo.svg': ('logo.svg', 'image/svg+xml')}
SLOTS = threading.BoundedSemaphore(2)


@lru_cache(maxsize=1)
def model():
    return load_data_and_model(ROOT / 'examples.jsonc', ITEMS, DEFAULT_KERNEL_BW)[1]


def number(n, label, maximum=999, minimum=0):
    if n is not None and (type(n) is not int or not minimum <= n <= maximum):
        raise ValueError(f'{label}请填写 {minimum} 到 {maximum:,} 之间的整数。')
    return n


def parse_clue(row, label):
    if not isinstance(row, dict):
        raise ValueError('线索格式有误。')
    count = number(row.get('count'), label + '数量')
    op = row.get('op', '=')
    if op not in ('=', '>=', '<=', '>', '<', 'range'):
        raise ValueError('请选择数量条件。')
    if op == 'range':
        bounds = count, number(row.get('end'), label + '上限')
    else:
        bounds = make_range(op, count) if count is not None else (None, None)
    low, high = bounds
    if high is not None and high < (low or 0):
        raise ValueError(label + '数量范围不成立，请检查上下限。')
    return bounds, number(row.get('avg'), label + '均价', 99_999_999, 1)


def constraints(data):
    c = new_constraints()
    c['total_count'] = number(data.get('total_count'), '藏品总件数')
    c['pgr'] = number(data.get('pgr'), '紫金红总件数')
    for color, label in LABELS.items():
        c['counts'][color], c['avgs'][color] = parse_clue(data.get(color, {}), label)
    sizes = data.get('sizes', {})
    if not isinstance(sizes, dict) or any(s not in SHAPES for s in sizes):
        raise ValueError('请选择 1×1 至 3×3 的有效尺寸。')
    c['sizes'] = {}
    for shape, row in sizes.items():
        bounds, avg = parse_clue(row, shape.replace('x', '×') + ' ')
        if bounds != (None, None) or avg is not None:
            c['sizes'][shape] = {'bounds': bounds, 'avg': avg}
    if c['pgr'] is not None:
        lows, highs = zip(*(c['counts'][k] for k in PGR_COLORS))
        if sum(x or 0 for x in lows) > c['pgr'] or (None not in highs and sum(highs) < c['pgr']):
            raise ValueError('紫、金、红的数量与紫金红总件数冲突，请检查这三行。')
        if c['total_count'] is not None and c['total_count'] < c['pgr']:
            raise ValueError('藏品总件数不能少于紫金红总件数。')
    return c


def fit_total(est, c, boost=None):
    """Distribute the known total without moving fixed clues or solver matches."""
    if c['total_count'] is None:
        return True
    target = c['total_count']
    group = COLORS
    if c['pgr'] is not None:
        # The model and boost already allocate the PGR subtotal independently.
        target -= c['pgr']
        group = ('blue', 'green')
    bounds = c['counts'].copy()
    if boost:
        for k in group:
            item = boost['colors'][k]
            if item['status'] == 'ok':
                n = item['suggested_count']
                bounds[k] = (n, n)
    counts, feasible = allocate_with_bounds(target, group, est['count'], bounds)
    if not feasible:
        return False
    for k, n in counts.items():
        est['count'][k] = n
        est['value'][k] = n * est['unit_price'][k]
    return True


def base_estimate(c):
    est = estimate_from_model(model(), c)
    if not fit_total(est, c):
        if c['pgr'] is not None:
            raise ValueError(f"蓝色和绿色应合计 {c['total_count'] - c['pgr']} 件，请检查这两行的数量条件。")
        raise ValueError('藏品总件数与各品质数量冲突，请检查数量条件。')
    return est


def solve(job):
    _load_slover()  # Fail immediately if the binary does not match the Python runtime.
    if job['kind'] == 'guess':
        color, avg, count = job['args']
        combos, more, _ = solve_items(ITEMS, color, avg, count or 1, max_len=count or 12,
                                      max_combinations=10)
        return {'combos': [[{'name': i.name, 'price': i.price} for i in combo] for combo in combos],
                'more': more}
    c = job['constraints']
    est = base_estimate(c)
    # Skip an impossible search without dropping user prices from the base estimate.
    for color in job['skip']:
        c['avgs'][color] = None
    boost = boost_analyze(est, model()['catalog'], ITEMS, constraints=c)
    if not fit_total(est, c, boost):
        return None
    return build_boost_table(boost, est)


# Some C++ searches can be combinatorially expensive. Bound them outside the server.
@lru_cache(maxsize=64)
def run_worker(payload):
    if not SLOTS.acquire(timeout=1):
        raise TimeoutError
    try:
        result = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(Path(__file__).resolve()), '--worker'],
                                input=payload, capture_output=True, encoding='utf8', timeout=4,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError from exc
    finally:
        SLOTS.release()
    if result.returncode:
        print(result.stderr, file=sys.stderr)
        raise SolverUnavailable('组合求解器不可用，请使用项目自带的启动脚本。')
    return json.loads(result.stdout)


def valid_counts(table, c):
    if table is None or (c['total_count'] is not None and abs(table['total_count'] - c['total_count']) > 1e-6):
        return False
    total = 0
    for row in table['rows']:
        color, n = row['color'], row['count']
        low, high = c['counts'][color]
        if n < (low or 0) - 1e-6 or (high is not None and n > high + 1e-6):
            return False
        if color in PGR_COLORS:
            total += n
    return c['pgr'] is None or abs(c['pgr'] - total) < 1e-6


def predict(data):
    # Old clients use total_count + ranges. Never interpret these as occupied cells.
    if 'total_cells' in data:
        return youyun_result(json.dumps(data, sort_keys=True))
    c = constraints(data)
    sizes = c.pop('sizes')
    bounds, lower, upper = size_limits(sizes, c['total_count'])
    if sizes and c['total_count'] is None:
        prior = estimate_from_model(model(), c)['total_count']
        if not lower <= prior <= upper or lower == upper:
            c['total_count'] = min(max(prior, lower), upper)
            if c['pgr'] is not None and c['pgr'] > c['total_count']:
                raise ValueError('各尺寸的总件数不能少于紫金红总件数。')
    est = base_estimate(c)
    basic = build_boost_table({'colors': {}}, est)
    table = basic
    notes = []
    if data.get('boost', True) and any(c['avgs'].values()):
        try:
            skip = []
            for color, avg in c['avgs'].items():
                prices = model()['catalog'][color]
                if avg and (avg * 1.02 < prices['min'] or avg * .98 > prices['max']):
                    notes.append(LABELS[color] + '均价超出物品表范围，沿用输入值。')
                    skip.append(color)
            if any(avg and color not in skip for color, avg in c['avgs'].items()):
                enhanced = run_worker(json.dumps({'kind': 'boost', 'constraints': c, 'skip': skip}))
                if valid_counts(enhanced, c):
                    table = enhanced
                    for row in table['rows']:
                        color = row['color']
                        if row['status'] == 'infeasible':
                            notes.append(LABELS[color] + '未匹配到组合，采用基础估价。')
                        if not sizes and row['status'] == 'ok' and row['unit_price'] != c['avgs'][color]:
                            notes.append(f"{LABELS[color]}按接近的组合均价 {row['unit_price']:,} 估算。")
                else:
                    notes.append('组合推算与已知件数冲突，已优先使用基础估价。')
        except TimeoutError:
            notes.append('组合校验超时，已显示基础估价。')
        except SolverUnavailable as exc:
            notes.append(str(exc) + ' 已显示基础估价。')
    try:
        table = reconcile(table, sizes, bounds, c['avgs'], ITEMS)
    except ValueError:
        if table is basic:
            raise
        table = reconcile(basic, sizes, bounds, c['avgs'], ITEMS)
        notes.append('组合推算与尺寸线索冲突，已改用基础件数。')
    return {**table, 'notes': notes, 'base': basic['total_value'], 'samples': len(model()['obs']),
            'effective': est['effective_n'], 'fallback': est['fell_back']}


def guess(data):
    color = data.get('color')
    avg = number(data.get('avg'), '均价', 99_999_999, 1)
    count = number(data.get('count'), '件数', 30, 1)
    if color not in COLORS or not avg:
        raise ValueError('请选择品质并填写物品均价。')
    try:
        return run_worker(json.dumps({'kind': 'guess', 'args': [color, avg, count]}))
    except TimeoutError as exc:
        raise ValueError('搜索超时，请指定更小的件数后重试。') from exc


@lru_cache(maxsize=128)
def youyun_result(payload):
    from predictor.youyun import estimate
    if not SLOTS.acquire(timeout=2):
        raise TimeoutError('上一组情报仍在计算，请稍后重试。')
    try:
        return estimate(json.loads(payload))
    finally:
        SLOTS.release()


class Handler(BaseHTTPRequestHandler):
    def send_data(self, body, status=200, mime='application/json'):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False, allow_nan=False).encode('utf8')
        self.send_response(status)
        self.send_header('Content-Type', mime + '; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def local(self):
        host = f'127.0.0.1:{self.server.server_port}'
        return self.headers.get('Host') == host and self.headers.get('Origin') in (None, 'http://' + host)

    def do_GET(self):
        if not self.local():
            return self.send_data({}, 403)
        if self.path in ASSETS:
            filename, mime = ASSETS[self.path]
            return self.send_data((ROOT / 'web' / filename).read_bytes(), mime=mime)
        if self.path == '/api/items':
            return self.send_data(load_catalog(ITEMS))
        if self.path == '/api/health':
            return self.send_data({'app': 'bbb-local-estimator'})
        self.send_data({}, 404)

    def do_POST(self):
        if not self.local() or self.headers.get_content_type() != 'application/json':
            return self.send_data({}, 403)
        if self.path not in ('/api/youyun', '/api/estimate', '/api/guess', '/api/stop'):
            return self.send_data({}, 404)
        try:
            size = int(self.headers.get('Content-Length', 0))
            if not 0 < size <= 8192:
                raise ValueError('请求长度不正确。')
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError('请检查输入格式。')
            if self.path == '/api/stop':
                if not self.headers.get('Origin') or data.get('confirm') is not True:
                    return self.send_data({}, 403)
                self.send_data({'stopped': True})
                self.server.shutdown()
                return
            if self.path == '/api/youyun':
                return self.send_data(youyun_result(json.dumps(data, sort_keys=True)))
            self.send_data(predict(data) if self.path == '/api/estimate' else guess(data))
        except TimeoutError as exc:
            self.send_data({'error': str(exc)}, 503)
        except (ValueError, SolverUnavailable) as exc:
            self.send_data({'error': str(exc)}, 400)
        except Exception:
            import traceback
            traceback.print_exc()
            self.send_data({'error': '计算失败，请检查线索后重试。'}, 500)

    def log_message(self, *args):
        pass


class LocalServer(ThreadingHTTPServer):
    # On Windows SO_REUSEADDR permits two app versions to listen on one port.
    allow_reuse_address = sys.platform != 'win32'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--worker', action='store_true')
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--port', type=int, default=18763)
    args = parser.parse_args()
    if args.worker:
        print(json.dumps(solve(json.load(sys.stdin))))
        return
    url = f'http://127.0.0.1:{args.port}/'
    try:
        server = LocalServer(('127.0.0.1', args.port), Handler)
    except OSError:
        with urlopen(url + 'api/health', timeout=2) as response:
            if json.load(response).get('app') != 'bbb-local-estimator':
                raise RuntimeError('本地端口被占用，请换用其他端口。')
        if not args.no_browser:
            webbrowser.open(url)
        return
    with server:
        from predictor.youyun import history
        history()
        print(f'竞拍助手已启动：{url}\n使用时请保留此窗口，退出请按 Ctrl+C 或关闭窗口。', flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
