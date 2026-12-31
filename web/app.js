'use strict';
const $ = (id) => document.getElementById(id);
const paths = {
  grid: 'M3 3h18v18H3zM9 3v18m6-18v18M3 9h18M3 15h18',
  chart: 'M3 19V5m0 14h18M8 15v-4m5 4V6m5 9V9',
  box: 'M12 2 2.8 7v10l9.2 5 9.2-5V7L12 2ZM3 7l9 5 9-5m-9 5v10M7.5 4.5l9.1 5',
  book: 'M12 6c-2-2-6-2.5-10-1v14c4-1.5 8-1 10 1 2-2 6-2.5 10-1V5c-4-1.5-8-1-10 1Zm0 0v14',
  history: 'M3 11a9 9 0 1 1 2 7M3 5v6h5m4-4v5l3 2',
  help: 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM9 9a3 3 0 1 1 4.5 2.6c-1 .6-1.5 1-1.5 2.4m0 3h.01',
  moon: 'M19.5 15a8 8 0 0 1-10.6-11A9 9 0 1 0 20 15Zm-3-13v6m-3-3h6m1 4v3m-1.5-1.5h3',
  plus: 'M12 5v14M5 12h14',
  minus: 'M5 12h14',
  close: 'M6 6l12 12M6 18 18 6',
  save: 'M5 3h11l5 5v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2ZM8 3v6h8V3M7 21v-8h10v8',
  sliders:
    'M4 6h3m4 0h9M4 12h9m4 0h3M4 18h3m4 0h9M7 6a2 2 0 1 0 4 0 2 2 0 1 0-4 0m6 6a2 2 0 1 0 4 0 2 2 0 1 0-4 0m-6 6a2 2 0 1 0 4 0 2 2 0 1 0-4 0',
  wand: 'M3 18 15 6l3 3L6 21Zm9-9 3 3M6 3v5M3.5 5.5h5M18 14v6m-3-3h6M20 2v3m-1.5-1.5h3',
  copy: 'M10 8h9q2 0 2 2v9q0 2-2 2h-9q-2 0-2-2v-9q0-2 2-2ZM4.5 16Q3 16 3 14V5q0-2 2-2h9q2 0 2 2',
  pie: 'M10 3a9 9 0 1 0 11 11H10ZM14 2v8h8q-1-7-8-8Z',
  chevron: 'm9 6 6 6-6 6',
  down: 'm6 9 6 6 6-6',
  info: 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM12 11v5m0-9h.01',
  eraser: 'm4 17 11-13q1-1 2 0l5 4q1 1 0 2L13 21H8ZM9 11l8 7M12 21h10',
  database: 'M4 5a8 3 0 1 0 16 0A8 3 0 1 0 4 5Zm0 0v14a8 3 0 0 0 16 0V5M4 12a8 3 0 0 0 16 0',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0Zm-2 5 6 6',
  download: 'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
};
const icon = (name) =>
  `<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[name]}"/></svg>`;
document
  .querySelectorAll('[data-icon]')
  .forEach((el) => el.insertAdjacentHTML('afterbegin', icon(el.dataset.icon)));
const colors = {
  red: ['红色', '#f45b70', '#ff9d91', '#ff505c', '#db2547', '#a91843'],
  golden: ['金色', '#f9af32', '#ffe681', '#ffb11b', '#ef8312', '#cc5912'],
  purple: ['紫色', '#9968ef', '#dfb0ff', '#ac61fa', '#8035dc', '#5a23b7'],
  blue: ['蓝色', '#509bf9', '#91e3ff', '#469eff', '#2865eb', '#164bc2'],
  green: ['绿色', '#35c49b', '#87f9cb', '#32da95', '#0ca985', '#058077'],
};
const keys = Object.keys(colors);
const dot = (key) => `<i class="dot" style="background:${colors[key][1]}"></i>`;
function gem(key) {
  const [, , light, mid, deep, dark] = colors[key];
  return `<svg class="gem" viewBox="0 0 40 36" aria-hidden="true">
   <path fill="${dark}" d="M2 14 10 4h20l8 10-18 20Z"/>
   <path fill="${light}" d="M2 14 10 4h20l8 10Z"/>
   <path fill="${mid}" d="M2 14 10 4l2 10Zm10 0L20 4l8 10Zm16 0 2-10 8 10Z"/>
   <path fill="${deep}" d="M2 14h36L20 34Z"/>
   <path fill="${mid}" d="M12 14h16l-8 20Z"/>
   <path fill="${dark}" d="M28 14h10L20 34Z"/>
   <path fill="white" opacity=".36" d="M2 14h10l8 20Zm10 0 8-10H10Z"/>
   <path fill="white" opacity=".6" d="m2 14 12-1 24 1-24 1Z"/>
   <path fill="white" d="m11 6 1 4 4 1-4 1-1 4-1-4-4-1 4-1Z"/>
  </svg>`;
}
const fmt = (x) => (x == null ? '—' : Math.round(x).toLocaleString('en-US'));
const qty = (x) => (x == null ? '—' : String(+x.toFixed(2)));
const esc = (s) => String(s).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;');
function asNum(el) {
  const text = el.value.normalize('NFKC').replaceAll(/[,\s]/g, '');
  if (!text) return null;
  if (/^\d+$/.test(text)) return Number(text);
  if (el.id.endsWith('Avg') && /^\d+(\.\d{1,4})?[万wW]$/.test(text))
    return Math.round(Number(text.slice(0, -1)) * 10000);
  return -1; // Not valid: let the API report the field instead of changing the number.
}
const get = (key, fallback) => {
  try {
    return JSON.parse(localStorage.getItem(key)) ?? fallback;
  } catch {
    return fallback;
  }
};
function store(key, data) {
  try {
    localStorage.setItem(key, JSON.stringify(data));
    return true;
  } catch {
    notify('浏览器未允许本地存储，无法保存');
    return false;
  }
}
let notification;
function notify(msg) {
  $('toast').textContent = msg;
  $('toast').hidden = false;
  clearTimeout(notification);
  notification = setTimeout(() => ($('toast').hidden = true), 2300);
}
function dialog(title, html) {
  $('modalTitle').textContent = title;
  $('content').innerHTML = html;
  $('modal').showModal();
  $('modal').scrollTop = 0;
}
$('close').onclick = () => $('modal').close();
$('modal').onclick = (e) => {
  const box = $('modal').getBoundingClientRect();
  if (
    e.target === $('modal') &&
    (e.clientX < box.left || e.clientX > box.right || e.clientY < box.top || e.clientY > box.bottom)
  )
    $('modal').close();
};
async function api(path, data) {
  let response;
  try {
    response = await fetch(
      '/api/' + path,
      data
        ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }
        : {},
    );
  } catch {
    throw Error('无法连接本地服务，请重新运行「启动网页版.cmd」并刷新网页。');
  }
  const result = await response.json();
  if (!response.ok)
    throw Object.assign(new Error(result.error || '请重启本地服务，加载游云估价器。'), {
      conflict: response.status === 400,
    });
  return result;
}
$('gems').innerHTML = ['purple', 'golden', 'red'].map(gem).join('');
const shapes = ['1x1', '1x2', '1x3', '2x1', '2x2', '2x3', '3x1', '3x2', '3x3'];
const sizeLabel = (shape) => shape.replace('x', '×');
function shapeButton(shape) {
  const [width, height] = shape.split('x').map(Number);
  const tiles = '<i></i>'.repeat(width * height);
  return `<button class="size-link" data-shape="${shape}" aria-label="查看 ${sizeLabel(shape)} 藏品" title="查看图鉴并计算均价"><span class="tile-grid" style="--columns:${width}" aria-hidden="true">${tiles}</span>${sizeLabel(shape)}</button>`;
}
const qualities = ['purple', 'golden', 'red'];
const fields = [...qualities, ...shapes];
for (const k of keys) $('quality').add(new Option(colors[k][0], k));
for (const k of fields) {
  const isShape = shapes.includes(k);
  const name = isShape ? sizeLabel(k) : colors[k][0];
  $(isShape ? 'sizeRows' : 'rows').insertAdjacentHTML(
    'beforeend',
    `<div class="input-grid row">
    <div class="quality">${isShape ? shapeButton(k) : gem(k) + name}</div>
    <input id="${k}Count" type="text" inputmode="numeric" aria-label="${name}件数" placeholder="未知" maxlength="3" autocomplete="off">
    <input id="${k}Avg" type="text" inputmode="decimal" aria-label="${name}均价" placeholder="输入均价" maxlength="14" autocomplete="off">
    <output id="${k}Value" aria-label="${name}已知总价">—</output>
    </div>`,
  );
}
const inputs = [...document.querySelectorAll('.entry input')];
const snapshot = () => inputs.map((el) => el.value);
const undoStack = [];
let editing;
function remember() {
  undoStack.push(snapshot());
  if (undoStack.length > 40) undoStack.shift();
  $('undo').disabled = false;
}
$('undo').onclick = () => {
  const previous = undoStack.pop();
  inputs.forEach((el, i) => (el.value = previous[i]));
  $('undo').disabled = !undoStack.length;
  schedule(0);
};
function read() {
  const data = { total_cells: asNum($('totalCells')), pgr: asNum($('pgr')), sizes: {} };
  for (const k of fields) {
    const row = { count: asNum($(k + 'Count')), avg: asNum($(k + 'Avg')) };
    if (qualities.includes(k)) data[k] = row;
    else if (hasRow(row)) data.sizes[k] = row;
  }
  return data;
}
function fill(data = {}) {
  $('totalCells').value = data.total_cells ?? '';
  $('pgr').value = data.pgr ?? '';
  for (const k of fields) {
    const row = (qualities.includes(k) ? data[k] : data.sizes?.[k]) || {};
    $(k + 'Count').value = !row.op || row.op === '=' ? (row.count ?? '') : '';
    $(k + 'Avg').value = row.avg ?? '';
  }
  schedule(0);
}
const money = (n) =>
  n == null
    ? '—'
    : n >= 10000
      ? (n / 10000).toLocaleString('zh-CN', { maximumFractionDigits: 2 }) + ' 万'
      : fmt(n);
function coverage(data) {
  const sizes = Object.entries(data.sizes);
  const known = sizes.reduce(
    (sum, [s, r]) => sum + Number(s[0]) * Number(s[2]) * Math.max(0, r.count ?? 0),
    0,
  );
  const complete = shapes.every((s) => data.sizes[s]?.count != null);
  const cells = data.total_cells ?? (complete ? known : null);
  const missing = qualities.filter((k) => data[k].count == null);
  const entered = qualities.reduce((sum, k) => sum + Math.max(0, data[k].count ?? 0), 0);
  const pgr = data.pgr ?? (!missing.length ? entered : null);
  const inferred = missing.length === 1 && pgr != null && pgr >= entered ? missing[0] : null;
  $('derived').hidden = !inferred;
  $('derived').textContent = inferred
    ? `按总数补全：${colors[inferred][0]} ${pgr - entered} 件（未改动输入）`
    : '';
  for (const k of fields) {
    const row = data[k] ?? data.sizes[k] ?? {};
    const n = k === inferred ? pgr - entered : row.count;
    const v = n === 0 ? 0 : n > 0 && row.avg > 0 ? n * row.avg : null;
    const count = $(k + 'Count');
    count.placeholder = k === inferred ? `推算 ${n}` : '未知';
    count.classList.toggle('inferred', k === inferred);
    $(k + 'Value').textContent = v >= 10000000 ? money(v) : fmt(v);
    $(k + 'Value').title = v == null ? '填入件数和均价后计算' : fmt(v);
    $(k + 'Value').classList.toggle('filled', v != null);
  }
  $('covered').textContent = `${known} / ${cells ?? '未知'} 格`;
  $('remaining').textContent =
    cells == null ? '—' : cells < known ? '超出 ' + (known - cells) + ' 格' : cells - known + ' 格';
  $('knownPgr').textContent = `${entered} / ${pgr ?? '未知'} 件`;
  const pct = cells > 0 ? (known / cells) * 100 : cells === 0 && !known ? 100 : null;
  $('coveragePct').textContent = pct == null ? '' : qty(pct) + '%';
  $('cellBar').style.width = Math.min(100, pct || 0) + '%';
  $('cellBar').classList.toggle('over', cells != null && known > cells);
}
let result,
  timer,
  generation = 0;
function render(r, state = '计算中…') {
  result = r;
  $('status').textContent = r?.status ?? state;
  $('total').textContent = fmt(r?.total_value);
  $('total').classList.toggle('compact', r?.total_value >= 10000000);
  $('total').classList.toggle('long', r?.total_value >= 1000000000);
  const certain = r?.status === '价值确定';
  $('low').textContent = certain || r?.low < r?.total_value ? money(r.low) : '—';
  $('high').textContent = certain || r?.high > r?.total_value ? money(r.high) : '—';
  $('copy').disabled = $('save').disabled = $('why').disabled = !r;
  if (r) $('sampleNote').innerHTML = `${icon('database')}参考 ${r.samples} 局奇珍之夜样本`;
  $('bar').innerHTML = $('values').innerHTML = '';
  for (const [i, k] of keys.entries()) {
    const row = r?.rows[i];
    const pct = r?.total_value ? (row.value * 100) / r.total_value : 0;
    if (pct > 0)
      $('bar').insertAdjacentHTML('beforeend', `<i style="flex:${pct};background:${colors[k][1]}"></i>`);
    $('values').insertAdjacentHTML(
      'beforeend',
      `<tr><td>${dot(k)}${colors[k][0]}</td><td>${fmt(row?.count)}</td><td>${fmt(row?.unit_price)}</td><td>${fmt(row?.value)}</td><td>${row ? pct.toFixed(1) + '%' : '—'}</td></tr>`,
    );
  }
  const clues = read();
  const allQualityPrices = qualities.every((k) => {
    const n = clues[k].count ?? r?.derived[k];
    return n === 0 || (n > 0 && clues[k].avg > 0);
  });
  const subtotal = r?.rows.slice(0, 3).reduce((sum, row) => sum + row.value, 0);
  $('basis').textContent = !r
    ? ''
    : certain
      ? '图鉴中所有可行组合的总价相同，具体物品可能不同。'
      : allQualityPrices
        ? `紫金红合计 ${fmt(subtotal)}，蓝绿预估 ${fmt(r.total_value - subtotal)}。`
        : !hasClues(clues)
          ? '尚未录入情报，当前显示历史样本参考估价。'
          : '表中为一组可行估计，品质和尺寸不重复计价。';
}
function notice(msg) {
  $('notice').hidden = !msg;
  $('notice').textContent = msg;
}
function schedule(delay = 250) {
  const id = ++generation;
  clearTimeout(timer);
  const data = read();
  coverage(data);
  render(null);
  notice('');
  timer = setTimeout(async () => {
    try {
      const r = await api('youyun', data);
      if (id !== generation) return;
      render(r);
      store('auction.youyun.current', data);
    } catch (err) {
      if (id !== generation) return;
      render(null, err.conflict ? '情报冲突' : '未能估价');
      notice(err.message);
    }
  }, delay);
}
const entry = document.querySelector('.entry');
entry.addEventListener('beforeinput', (e) => {
  if (editing !== e.target) {
    remember();
    editing = e.target;
  }
});
entry.addEventListener('focusout', () => (editing = null));
entry.addEventListener('input', (e) => {
  if (!e.isComposing) {
    if (/[,，]/.test(e.target.value)) e.target.value = e.target.value.replaceAll(/[,，]/g, '');
    schedule();
  }
});
entry.addEventListener('compositionend', () => schedule());
entry.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && !e.isComposing && inputs.includes(e.target)) {
    e.preventDefault();
    inputs[inputs.indexOf(e.target) + 1]?.focus();
  }
});
for (const [button, field, n] of [
  ['minus', 'pgr', -1],
  ['plus', 'pgr', 1],
  ['cellsMinus', 'totalCells', -1],
  ['cellsPlus', 'totalCells', 1],
]) {
  $(button).onclick = () => {
    remember();
    $(field).value = Math.min(field === 'pgr' ? 999 : 9999, Math.max(0, (asNum($(field)) || 0) + n));
    schedule(100);
  };
}
function hasRow(r) {
  return r?.count != null || r?.avg != null;
}
function hasClues(d) {
  return (
    d.total_cells != null ||
    d.pgr != null ||
    qualities.some((k) => hasRow(d[k])) ||
    Object.values(d.sizes || {}).some(hasRow)
  );
}
function replaceClues(data, msg) {
  remember();
  fill(data);
  notify(msg);
}
$('example').onclick = () =>
  replaceClues(
    {
      pgr: 12,
      total_cells: 108,
      purple: { count: 7, avg: 72000 },
      golden: { count: 3, avg: 240000 },
      red: { count: 2, avg: 896000 },
      sizes: {
        '3x1': { count: 4, avg: 29100 },
        '3x2': { count: 1, avg: 76000 },
        '3x3': { count: 3, avg: 704000 },
      },
    },
    '已填入示例',
  );
$('clear').onclick = () => replaceClues({}, '已清空情报');
$('copy').onclick = async () => {
  try {
    await navigator.clipboard.writeText(String(Math.round(result.total_value)));
    notify('已复制总价值');
  } catch {
    notify('复制失败，请手动选择估价数字');
  }
};
function saveRound() {
  const records = get('auction.history', []);
  const data = read();
  if (!hasClues(data)) {
    notify('请先填入本局线索');
    return false;
  }
  if (JSON.stringify(records[0]?.data) !== JSON.stringify(data)) {
    records.unshift({ time: Date.now(), data, total: result.total_value });
    if (!store('auction.history', records.slice(0, 50))) return false;
  }
  notify('本局已保存至历史记录');
  return true;
}
$('save').onclick = saveRound;
$('new').onclick = () => {
  const filled = hasClues(read());
  if (filled && $('save').disabled) return notify('请等待估价完成或修正线索，也可直接清空线索');
  if (filled && !saveRound()) return;
  remember();
  fill();
  $('pgr').focus();
  notify(filled ? '已保存上一局，开始新一局' : '已开始新一局');
};
function historyDialog() {
  const records = get('auction.history', []);
  dialog(
    '历史记录',
    `<p class="muted">仅保存在此浏览器中，最多保留最近 50 局。</p>` +
      (records.length
        ? records
            .map(
              (r, i) =>
                `<div class="record"><div><b>${fmt(r.total)}</b><small>${new Date(r.time).toLocaleString('zh-CN', { hour12: false })} · 占格 ${esc(r.data.total_cells ?? '未知')} · 紫金红 ${esc(r.data.pgr ?? '未知')}${Object.keys(r.data.sizes || {}).length ? ' · 尺寸 ' + Object.keys(r.data.sizes).length + ' 项' : ''}</small></div><button class="link" data-load="${i}">恢复</button><button class="subtle" aria-label="删除记录" data-delete="${i}">${icon('close')}</button></div>`,
            )
            .join('')
        : '<p class="empty">暂无记录，点击「保存本局」即可留存估价。</p>'),
  );
  $('content')
    .querySelectorAll('[data-load]')
    .forEach(
      (b) =>
        (b.onclick = () => {
          const data = records[b.dataset.load].data;
          replaceClues(data, '已恢复本局');
          if (!('total_cells' in data)) notify('旧版仅恢复紫金红和尺寸的确切件数、均价，不转换总件数。');
          $('modal').close();
          location.hash = 'estimate';
        }),
    );
  $('content')
    .querySelectorAll('[data-delete]')
    .forEach(
      (b) =>
        (b.onclick = () => {
          records.splice(+b.dataset.delete, 1);
          store('auction.history', records);
          historyDialog();
        }),
    );
}
$('history').onclick = historyDialog;
$('help').onclick = () => {
  dialog(
    '游云估价 · 使用帮助',
    `<h3>1. 开局与个人情报</h3>
  <p>先填游云播报的紫金红总件数，再填个人情报中的藏品总占格。总占格是所有物品占用的格数，例如 2 件 3×2 占 12 格。</p>
  <h3>2. 逐条填写</h3><p>品质和尺寸的件数、均价可以单独填写。未知留空，确定没有才填 0 件。均价支持 896000、89.6万、89.6w。按回车跳到下一项。点击尺寸可查物品并回填。</p>
  <h3>3. 读懂结果</h3><p>已知总价按件数乘显示均价计算，游戏取整可能产生尾差。求解时以图鉴原价为准，允许物品重复，横竖尺寸分开，均价兼容四舍五入或截断。仅有均价时该组至少有一件。情报冲突时请核对数字和图鉴。</p>
  <p>保守、乐观是符合当前情报的参考情景，不是保底价。未找到不同情景时显示横线。估价依据中可以查看可行组合。</p>
  <h3>4. 保存与重置</h3><p>新一局会保存上一局有效情报。清空不保存，可撤销。刷新网页会恢复上次有效情报。</p>
  <div class="record"><small>仅在本机运行</small><button class="link" id="stop">停止本地服务</button></div>`,
  );
  $('stop').onclick = async () => {
    if (!confirm('停止服务后，所有已打开的估价页面将暂停计算。确定停止？')) return;
    try {
      await api('stop', { confirm: true });
      $('modal').close();
      notice('本地服务已停止。重新运行「启动网页版.cmd」即可继续使用。');
      location.hash = 'estimate';
    } catch (err) {
      $('content').textContent = err.message;
    }
  };
};
$('why').onclick = () => {
  const r = result;
  const [low, high] = r.bounds;
  dialog(
    '估价依据',
    `<h3>图鉴联合估价 · ${fmt(r.total_value)}</h3>
 <p>按同一批物品同时满足件数、占格和均价。均价兼容四舍五入与截断。参考 ${r.samples} 局历史记录，优先选择各品质件数和未填均价接近历史参考值的组合。${r.optimal ? '' : '计算限时内未证实最优，当前仅为可行解。'}</p>
 <h3>估价范围</h3><p>保持紫金红和绿色件数，已有蓝色可增减 1 件。未填的红色均价可上下浮动 35%，其余未填品质均价可浮动 15%。保守和乐观值为在此范围内找到的可行价格，并非置信区间。未找到不同价格时显示横线。</p>
 <p>${r.bounds.length ? `全局最低价：${low == null ? '暂未证实' : fmt(low)}；最高价：${high == null ? '暂未证实' : fmt(high)}。` : '未确定总占格，暂不求全局上下限。'}</p>
 <h3>本次估价对应的一组物品</h3><p>仅供核对，不代表已确定具体物品。</p>
 ${r.items.map((it) => `<div class="record"><span>${dot(it.color)}${esc(it.name)} × ${it.count}</span><small>${sizeLabel(it.shape)}</small><b>${fmt(it.price * it.count)}</b></div>`).join('') || '<p>无藏品</p>'}
 <h3>按尺寸核对</h3>${r.size_rows.map((row) => `<div class="record"><b>${sizeLabel(row.key)}</b><span>${row.count} 件 · ${row.count * row.key[0] * row.key[2]} 格</span><span>${fmt(row.value)}</span></div>`).join('')}`,
  );
};
let guessId = 0;
function resetGuess() {
  ++guessId;
  $('find').disabled = false;
  $('combinations').textContent = '';
}
$('guessForm').oninput = resetGuess;
$('import').onclick = () => {
  const d = read();
  const k =
    keys.find((key) => d[key]?.avg && key === $('quality').value) || keys.find((key) => d[key]?.avg);
  if (!k) return notify('请先在竞拍估价中填写至少一项均价');
  resetGuess();
  $('quality').value = k;
  $('guessAvg').value = d[k].avg;
  $('guessCount').value = d[k].count ?? '';
  notify('已导入' + colors[k][0] + '线索');
};
$('guessForm').onsubmit = async (e) => {
  e.preventDefault();
  const id = ++guessId;
  const color = $('quality').value,
    avg = asNum($('guessAvg')),
    count = asNum($('guessCount'));
  const area = $('combinations');
  if (!Number.isInteger(avg) || avg < 1 || (count !== null && !Number.isInteger(count))) {
    area.textContent = '请输入有效的正整数。';
    return;
  }
  $('find').disabled = true;
  area.textContent = '正在查找组合…';
  try {
    const { combos, more } = await api('guess', { color, avg, count });
    if (id !== guessId) return;
    area.innerHTML = combos.length
      ? `<h2>${more ? '仅展示前 ' : '找到 '}${combos.length} 种组合</h2>`
      : '<p class="empty">没有匹配的组合，请检查均价或调整件数。</p>';
    combos.forEach((combo, i) => {
      const groups = new Map();
      combo.forEach((item) => groups.set(item.name, { ...item, n: (groups.get(item.name)?.n || 0) + 1 }));
      const total = combo.reduce((n, it) => n + it.price, 0);
      area.insertAdjacentHTML(
        'beforeend',
        `<section class="panel combo"><div class="section-head"><h3>${dot(color)}组合 ${i + 1} · ${combo.length} 件</h3><b>合计 ${fmt(total)}</b></div><div class="chips">${Array.from(groups.values(), (it) => `<span>${esc(it.name)} × ${it.n} <small>单价 ${fmt(it.price)}</small></span>`).join('')}</div></section>`,
      );
    });
  } catch (err) {
    if (id === guessId) area.textContent = err.message;
  } finally {
    if (id === guessId) $('find').disabled = false;
  }
};
let items,
  filter = 'all';
function sizeSummary(group, counts) {
  let total = 0,
    count = 0;
  group.forEach((it, i) => {
    const n = counts ? counts[i] : 1;
    total += it.price * n;
    count += n;
  });
  return { total, count, avg: count ? total / count : null };
}
$('sizeRows').onclick = (e) => {
  const button = e.target.closest('button[data-shape]');
  if (!button) return;
  if (!items) return notify('图鉴暂未加载，请稍后再试。');
  const shape = button.dataset.shape;
  const group = items.filter((it) => it.shape === shape);
  dialog(
    `${sizeLabel(shape)} 藏品均价`,
    `
    <div class="size-result" aria-live="polite" id="sizeResult"></div>
    <div class="section-head size-actions"><select id="sizeQuality" aria-label="按品质筛选尺寸均价"><option value="all">全部品质</option>${keys.map((k) => `<option value="${k}">${colors[k][0]}</option>`).join('')}</select><button id="resetSizes" class="link">清空件数</button></div>
    ${group.map((it) => `<label class="size-row"><span>${dot(it.color)}${esc(it.name)}</span><b>${fmt(it.price)}</b><input type="text" maxlength="3" inputmode="numeric" autocomplete="off" placeholder="0" aria-label="${esc(it.name)}件数"></label>`).join('')}
    <p class="muted">未选时显示图鉴均价。填入件数后可将所选藏品的合计件数和均价带回本局，替换该尺寸线索。</p>
    <button class="btn primary" id="applySize">填入本局线索</button>`,
  );
  const fields = [...$('content').querySelectorAll('.size-row input')];
  const picker = $('sizeQuality');
  const apply = $('applySize');
  function refresh() {
    const counts = fields.map((field) => asNum(field) ?? 0);
    const visible = group.filter((it, i) => {
      const hidden = picker.value !== 'all' && picker.value !== it.color;
      fields[i].parentElement.hidden = hidden;
      return !hidden;
    });
    apply.disabled = true;
    if (counts.some((n) => !Number.isInteger(n) || n < 0 || n > 999)) {
      $('sizeResult').textContent = '件数请填 0 到 999 的整数。';
      return;
    }
    const chosen = counts.some((n) => n > 0);
    const { avg, count, total } = chosen ? sizeSummary(group, counts) : sizeSummary(visible);
    $('sizeResult').innerHTML = count
      ? `<span>${chosen ? '所选均价' : '图鉴均价'} <strong>${fmt(avg)}</strong></span><small>总价 ${fmt(total)} ÷ ${count} 件</small>`
      : '该品质没有此尺寸藏品';
    if (count > 999) $('sizeResult').textContent = '所选总件数不能超过 999 件。';
    apply.disabled = !chosen || count > 999;
    apply.onclick = () => {
      remember();
      $(shape + 'Count').value = count;

      $(shape + 'Avg').value = Math.round(avg);
      $('modal').close();

      schedule(0);
    };
  }
  picker.onchange = () => {
    fields.forEach((field) => (field.value = ''));
    refresh();
  };
  fields.forEach((field) => (field.oninput = refresh));
  $('resetSizes').onclick = () => {
    fields.forEach((field) => (field.value = ''));
    refresh();
  };
  refresh();
};
$('filters').innerHTML = ['all', ...keys]
  .map((k) => `<button data-key="${k}">${k === 'all' ? '全部' : dot(k) + colors[k][0]}</button>`)
  .join('');
function showItems() {
  const query = $('search').value.trim().replaceAll(',', '');
  document
    .querySelectorAll('[data-key]')
    .forEach((b) => b.setAttribute('aria-pressed', filter === b.dataset.key));
  if (!items) return;
  const matches = items.filter(
    (it) =>
      (filter === 'all' || filter === it.color) &&
      (it.name.includes(query) || String(it.price).includes(query)),
  );
  $('itemCount').textContent = matches.length + ' 件';
  $('catalog').innerHTML =
    matches
      .map(
        (it) =>
          `<div class="item">${gem(it.color)}<div><b>${esc(it.name)}</b><small>${colors[it.color][0]} · ${esc(it.shape)}</small></div><strong>${fmt(it.price)}</strong></div>`,
      )
      .join('') || '<p class="empty">没有找到匹配的物品</p>';
}
$('search').oninput = showItems;
$('filters').onclick = (e) => {
  const b = e.target.closest('button');
  if (b) {
    filter = b.dataset.key;
    showItems();
  }
};
function navigate() {
  const tab = ['guess', 'items'].includes(location.hash.slice(1)) ? location.hash.slice(1) : 'estimate';
  document.querySelectorAll('main>section').forEach((el) => (el.hidden = el.id !== tab));
  document
    .querySelectorAll('nav a')
    .forEach((a) => a.setAttribute('aria-current', a.hash === '#' + tab ? 'page' : 'false'));
  window.scrollTo(0, 0);
}
async function loadItems() {
  try {
    items = (await api('items')).sort(
      (a, b) => keys.indexOf(a.color) - keys.indexOf(b.color) || b.price - a.price,
    );
    showItems();
  } catch (err) {
    $('catalog').textContent = err.message;
  }
}
loadItems();
window.onhashchange = navigate;
const restored = get('auction.youyun.current', get('auction.current', {}));
fill(restored);
if ('total_count' in restored && !('total_cells' in restored))
  notify('已迁移兼容情报，旧总件数不会作为总占格。');
navigate();
