import { Radar } from './map.js';
import { Report } from './report.js';
import { skyline } from './scenes.js';
import {
  byId as $,
  esc,
  forwardVelocity,
  icon,
  maps,
  weapons,
  modal,
  place,
  toast,
  toggleGroup,
  xyz,
  setIcons,
} from './shared.js';

setIcons();
const state = { config: null, level: null, points: {}, goal: 'first_los', busy: false, loading: false };
const onSmall = () => matchMedia('(max-width:960px)').matches;
let requestNo = 0,
  levelNo = 0;
const radar = new Radar(placePoint, setBearing);
const report = new Report((route) => updateBoard(route));
const form = $('form');
const val = (k) => $(k).value;
const number = (k) => $(k).valueAsNumber;
const isArrival = () => state.goal === 'arrive_point';
const endName = () => (isArrival() ? '终点' : '目标');

function page(id) {
  $('work').dataset.page = id;
  document.querySelectorAll('.mobile-nav button').forEach((b) => {
    b.classList.toggle('on', b.dataset.page === id);
    b.setAttribute('aria-pressed', b.dataset.page === id);
  });
  if (id === 'board') requestAnimationFrame(() => radar.resize());
}

function errorText(e) {
  if (e instanceof TypeError && e.message.includes('fetch')) return '本地服务没有响应，请重新启动计算器。';
  const text = e.message || '请检查当前输入。';
  if (text.includes('outside') || text.includes('coordinate'))
    return '坐标超出可选范围，请选择靠近可行走地面的脚底坐标。';
  if (text.includes('250 hu')) return '水平初速不能超过 250 hu/s。';
  if (text.includes('validation error')) return '输入无效，请检查数值、坐标和朝向。';
  return text;
}
async function api(path, body) {
  const options = body
    ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
    : {};
  const res = await fetch('/api/' + path, options);
  const data = await res.json();
  if (!res.ok) throw new Error(data.message || '本地服务未能完成请求。');
  return data;
}
function notice(text) {
  $('formError').hidden = !text;
  $('formError').textContent = text || '';
  if (onSmall() && text) toast(text);
}
function busy(value) {
  state.busy = value;
  $('calculate').disabled = $('mobileRun').disabled = value || state.loading;
  $('calculate').querySelector('span').textContent = value ? '计算中…' : '计算时间';
  $('mobileRun').textContent = value ? '计算中…' : '计算时间';
}
function updateBoard(route) {
  radar.show(state.points, number('yaw') || 0, isArrival(), route);
}
function invalidate(message) {
  requestNo++;
  busy(false);
  notice('');
  report.clear(message);
}
function changeGoal(value) {
  state.goal = value;
  toggleGroup('goal', value);
  $('endName').textContent = endName();
}
function updateBearing(v) {
  const canonical = ((v + 540) % 360) - 180;
  const n = canonical === -180 && v > 0 ? 180 : canonical;
  $('yawRange').value = n;
  $('yawRange').style.setProperty('--fill', (n + 180) / 3.6 + '%');
  $('yawIcon').firstElementChild.style.transform = 'rotate(' + (45 - n) + 'deg)';
}
function setBearing(v) {
  $('yaw').value = v;
  updateBearing(v);
  invalidate();
}
function fields() {
  const weapon = state.config.weapons[val('weapon')];
  const knife = val('weapon') === 'knife';
  const enable = (id, key, ok, fallback) => {
    const o = $(id).querySelector(`option[value="${key}"]`);
    o.disabled = o.hidden = !ok;
    if (!ok && o.selected) $(id).value = fallback;
  };
  enable('posture', 'scoped', weapon.scope, 'stand');
  enable('visibility', 'connector_open', state.level === 'de_overpass', 'default');
  enable('action', 'hold_angle', !isArrival(), 'rifle_move');
  enable('action', 'knife_switch_move', !knife && val('posture') !== 'walk', 'rifle_move');
  enable('event', 'arrival', isArrival(), 'auto');
  enable('event', 'first_los', !isArrival(), 'auto');
  enable('event', 'ready', !knife && val('stop') !== 'none', 'auto');
  enable('event', 'shot', !knife && !isArrival() && val('stop') !== 'none', 'auto');
  $('action').querySelector('[value=rifle_move]').textContent = knife ? '持刀移动' : '持枪移动';
  if (val('posture') === 'walk' && val('action') !== 'hold_angle') $('action').value = 'shift_walk_move';
  $('weaponIcon').innerHTML = icon(knife ? 'knife' : weapon.slot === 'secondary' ? 'pistol' : 'rifle');
  $('weapon').title = weapons[val('weapon')] + ' · ' + weapon.speed + ' hu/s';
  $('target').disabled = isArrival();
  for (const [id, show] of [
    ['forwardFields', val('speed') === 'forward'],
    ['vectorFields', val('speed') === 'custom'],
    ['reloadBox', !knife],
    ['deployBox', !knife],
  ]) {
    $(id).hidden = !show;
    $(id)
      .querySelectorAll('input')
      .forEach((i) => (i.disabled = !show));
  }
  updateBearing(number('yaw') || 0);
}
function setLocation(role, data) {
  state.points[role] = data;
  const title = place(state.level, data.name);
  $(role).querySelector('b').textContent = title + (data.callout ? '' : ' · 自选');
  $(role).title = `${data.name}  (${xyz(data.p)})`;
}
function placePoint(role, point, dragged) {
  setLocation(role, point);
  invalidate();
  if (role === 'end' || dragged) run();
}
function byName(role, name) {
  const item = radar.surface[role].find((a) => a.callout === name);
  if (!item) throw new Error('未找到报点 ' + name);
  return { p: item.pos, name, callout: name };
}
function swap() {
  const { start, end } = state.points;
  if (!start || !end) return;
  const surface = radar.surface;
  if (
    (start.callout && !surface.end.some((p) => p.callout === start.callout)) ||
    (!start.callout &&
      start.both === 0 &&
      !surface.at(start.p[0], start.p[1], 'end', true).some((o) => Math.abs(o.p[2] - start.p[2]) < 1))
  ) {
    toast('这个起点属于单向可下落区域，无法直接交换为终点。');
    return;
  }
  setLocation('start', end.callout ? byName('start', end.callout) : end);
  setLocation('end', start.callout ? byName('end', start.callout) : start);
  invalidate();
  radar.setMode('start', false);
  run();
}
function reset(filmAction) {
  if (state.loading || !radar.surface) return;
  const level = state.level;
  form.reset();
  $('level').value = level;
  $('weapon').value = 'ak47';
  if (radar.surface.active) {
    $('height').value = '';
    $('height').onchange();
  }
  changeGoal('first_los');
  $('more').open = false;
  example(level, filmAction);
}
async function example(level, filmAction) {
  let [, , start, end] = maps[level];
  if (filmAction) {
    start = 'PalaceInterior';
    end = 'Stairs';
    $('action').value = filmAction;
    $('deadline').value = '5';
    $('showPath').checked = $('showRay').checked = true;
  }
  setLocation('start', byName('start', start));
  setLocation('end', byName('end', end));
  fields();
  radar.setMode('start', false);
  radar.fit();
  document.querySelector('.field-scroll').scrollTop = 0;
  invalidate();
  await run();
  if (filmAction && report.data && state.level === level) radar.focusRoute();
}
async function loadLevel(level, filmAction) {
  const first = !state.level;
  const seq = ++levelNo;
  state.loading = true;
  invalidate('正在载入地图…');
  $('loading').hidden = false;
  $('loading').innerHTML = '<span></span>正在读取本地地图';
  $('level').value = level;
  $('mapTitle').textContent = maps[level][0];
  $('mapSub').textContent = maps[level][1];
  $('landscape').innerHTML = skyline(level);
  form.querySelectorAll('input,select,button').forEach((el) => (el.disabled = el.id !== 'level'));
  try {
    const data = await api('maps/' + level);
    if (seq !== levelNo) return;
    state.level = level;
    radar.load(data);
    $('loading').hidden = true;
    form.querySelectorAll('input,select,button').forEach((el) => (el.disabled = false));
    state.loading = false;
    if (first || filmAction) reset(filmAction);
    else example(level);
  } catch (e) {
    if (seq !== levelNo) return;
    const msg = errorText(e);
    $('loading').innerHTML = `<p>${esc(msg)}</p><button class="soft">重试</button>`;
    $('loading').querySelector('button').onclick = () => loadLevel(level, filmAction);
    report.clear(msg);
  }
}

function readQuery() {
  let vel = [0, 0, 0];
  if (val('speed') === 'custom') vel = [number('vx'), number('vy'), 0];
  if (val('speed') === 'forward') vel = forwardVelocity(number('yaw'), number('velocity'));
  if (Math.hypot(...vel) > 250) throw new Error('X 和 Y 合成的水平速度不能超过 250 hu/s。');
  const input = (k) => state.points[k].callout || state.points[k].p;
  return {
    map_name: state.level,
    start: input('start'),
    end: input('end'),
    weapon: val('weapon'),
    yaw: number('yaw'),
    pitch: number('pitch'),
    posture: val('posture'),
    vel,
    action: val('action'),
    goal_mode: state.goal,
    stop_mode: val('stop'),
    route_mode: val('route'),
    target_crouching: !isArrival() && val('target') === 'crouch',
    visibility_state: val('visibility'),
    reload_remaining_s: $('reload').disabled ? 0 : number('reload'),
    weapon_deploy_remaining_s: $('deploy').disabled ? 0 : number('deploy'),
    deadline_s: val('deadline') === '' ? null : number('deadline'),
    deadline_event: val('event'),
  };
}
async function run(toMap = false) {
  if (!state.level || state.loading || state.busy) return;
  const invalid = form.querySelector(':invalid');
  if (invalid) {
    page('fields');
    if (invalid.closest('details')) $('more').open = true;
    requestAnimationFrame(() => form.reportValidity());
    return;
  }
  const seq = ++requestNo;
  busy(true);
  notice('');
  radar.setMode('start', false);
  try {
    const q = readQuery();
    if (toMap) page('board');
    if (report.data) report.clear('正在计算…');
    const result = await api('calculate', q);
    if (seq !== requestNo) return;
    // Use canonical positions returned by V1, including callout-specific role resolution.
    for (const role of ['start', 'end']) state.points[role].p = result[role + '_pos'];
    report.render(result);
    if (!result.answer.model && !result.answer.observation && onSmall()) page('report');
  } catch (e) {
    if (seq !== requestNo) return;
    console.warn(e.message);
    notice(errorText(e));
    report.clear(errorText(e));
  } finally {
    if (seq === requestNo) busy(false);
  }
}

function locations(role) {
  const current = state.points[role],
    name = role === 'start' ? '起点' : endName();
  if (!current || state.loading) return;
  const options = radar.surface[role];
  modal(
    '设置' + name,
    `<div class="input search"><input type="search" placeholder="查找中文或英文报点" id="search" aria-label="查找报点"></div>
    <div class="callouts" id="choices"></div><h3>脚底坐标 <small>hu</small></h3><form id="manual">
    <div class="coords">${current.p.map((v, i) => `<label class="input"><span>${'XYZ'[i]}</span><input required id="coord${i}" type="number" step="any" value="${v}"></label>`).join('')}</div>
    <p class="error" id="coordError" hidden></p><button type="submit" class="primary coord-ok">使用坐标</button></form>`
  );
  const update = () => {
    const q = val('search').trim().toLowerCase().replaceAll(' ', '');
    $('choices').innerHTML =
      options
        .filter((item) =>
          (item.callout + place(state.level, item.callout)).toLowerCase().replaceAll(' ', '').includes(q)
        )
        .map(
          ({ callout }) =>
            `<button type="button" data-name="${esc(callout)}" class="${callout === current.callout ? 'selected' : ''}"><span>${esc(place(state.level, callout))}</span><small>${esc(callout)}</small></button>`
        )
        .join('') || '<p class="muted">没有匹配的报点</p>';
  };
  const select = (point) => {
    $('dialog').close();
    setLocation(role, point);
    invalidate();
    radar.setMode('start', false);
    radar.fit();
    run();
  };
  update();
  $('search').oninput = update;
  $('search').onkeydown = (e) => {
    if (e.key !== 'Enter' || e.isComposing || !val('search').trim()) return;
    e.preventDefault();
    const matches = $('choices').querySelectorAll('button');
    if (matches.length === 1) matches[0].click();
    else if (matches.length) matches[0].focus();
  };
  $('choices').onclick = (e) => {
    const key = e.target.closest('button')?.dataset.name;
    if (key) select(byName(role, key));
  };
  $('manual').onsubmit = (e) => {
    e.preventDefault();
    const p = [0, 1, 2].map((i) => number('coord' + i));
    const pick = radar.surface.at(p[0], p[1], role, true).find((o) => Math.abs(p[2] - o.p[2]) <= 36);
    if (
      !pick &&
      (Math.abs(p[0] - radar.surface.center[0]) > radar.surface.width / 2 + 24 ||
        Math.abs(p[1] - radar.surface.center[1]) > radar.surface.height / 2 + 24)
    ) {
      $('coordError').hidden = false;
      $('coordError').textContent = '超出当前地图范围，请检查 X 和 Y。';
      return;
    }
    const point = { p, name: pick?.name || '坐标', both: pick?.both };
    select(point);
  };
}
function help(filmOnly = false) {
  const sample = `<div class="guide-head"><img src="referee.webp" alt="">
      <div><b>Mirage · A 宫 → 楼梯</b>
      <p>拿 AK-47 从静止起步，5 秒内有机会开枪吗？</p></div></div>
      <p class="muted">选择一种走法，将重置当前输入并用短片里的条件重新计算。</p>
      <div class="try-film">
        <button class="soft" data-film="rifle_move">跑动试算</button>
        <button class="soft" data-film="shift_walk_move">静步试算</button>
      </div>`;
  modal(
    filmOnly ? '短片里的两种走法' : '使用说明',
    filmOnly ? sample : sample + `<h3>在地图上选点</h3>
    <p class="muted">图纸上的蓝色和浅黄色区域可选点。单击选起点，再点目标自动计算。右键可以直接设目标，拖动标记可以重选。重叠区域按高度选择楼层。滚轮或双指缩放，拖动空白处平移。图层按钮可开关报点、路线和枪线。右下角的路线图标聚焦当前路线，四角图标返回全图。折边与阴影只做装饰，不改变选点或计算。</p>
    <p class="muted">点设置里的起点或目标，可以搜索报点，也可以填脚底坐标。报点使用原定代表点，鼠标选点按导航面插值得到实际点击坐标。只有起点、终点和状态完全匹配时才显示对应实测。</p>
    <p class="muted">Nuke 和 Overpass 可按高度缩小选点范围。分层只过滤背景与鼠标选点，路线仍完整显示。标记上的 ↑ 或 ↓ 表示位于当前高度范围之上或之下。交界处的斜坡可能横跨两层。</p>
    <h3>设置动作</h3><p class="muted">选择“朝向”后，在地图点击面向的方向。0° 朝右，90° 朝上。地面起步速度上限 250 hu/s。蹲姿会先起身再移动，开镜只对支持的武器可选。修改设置后点“计算时间”或按 Enter。只比移动耗时可选“到达终点”和“不制动”。</p>
    <h3>看路线和时间</h3><p class="muted">蓝色实线是模拟移动，金色虚线从几何首见点指向静态目标。候选名称表示搜索方向，可能在抵达报点前就获得枪线。选择候选可预览不同走法。推荐综合动作耗时与受阻风险，预计首见最快的方向可能不同。</p>
    <p class="muted">动作时间线中，重叠的部分可以并行。就绪指武器可用且速度达标。首枪机会还要求瞄准完成并持续通视、低速和接地。AK 按原 6 个指令间隔的条件估算。实际首枪仅依据专服扣弹记录，不保证命中。</p>
    <h3>专服记录</h3><p class="muted">实测视图的蓝色虚线连接控制航点，并非逐帧轨迹。若有实际首枪坐标，将以金色连线指向目标。可用 Mirage 的 Stairs → BombsiteB 查看历史重复测试。截止时间在“更多设置”中填写，优先按匹配的实测事件判断。</p>
    <h3>离线计算</h3><p class="muted">内核 ${esc(state.config?.version)} · 地图 Build ${esc(state.config?.build)}。所有计算都在本机运行。导出包含原始结果、输入、拒绝记录与动作时间线。关闭窗口后本地服务将自动退出。</p>`
  );
  for (const button of $('dialogBody').querySelectorAll('[data-film]')) {
    button.disabled = state.loading;
    button.onclick = () => {
      if (state.loading) return;
      $('dialog').close();
      page('board');
      if (state.level === 'de_mirage') reset(button.dataset.film);
      else loadLevel('de_mirage', button.dataset.film);
    };
  }
}
function download() {
  const d = report.data;
  if (!d) return;
  const file = new Blob([JSON.stringify(d, null, 2) + '\n'], { type: 'application/json' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(file);
  a.download = 'CS2_' + d.map_name + '_' + d.goal_mode + '_' + Date.now() + '.json';
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
}
function events() {
  $('level').onchange = () => loadLevel(val('level'));
  $('goal').onclick = (e) => {
    const b = e.target.closest('button');
    if (!b || state.loading) return;
    changeGoal(b.dataset.key);
    fields();
    invalidate();
    radar.setMode('start', false);
    run();
  };
  for (const k of ['start', 'end']) $(k).onclick = () => locations(k);
  $('resetExample').onclick = () => reset();
  $('film').onclick = () => help(true);
  $('swap').onclick = swap;
  $('export').onclick = download;
  $('help').onclick = () => help();
  $('pickYaw').onclick = () => {
    page('board');
    radar.setMode('yaw');
  };
  form.addEventListener('input', (e) => {
    const id = e.target.id;
    if (id === 'level' || state.loading) return;
    if (id === 'yawRange') $('yaw').value = val(id);
    if (id === 'posture' && val(id) !== 'walk' && val('action') === 'shift_walk_move')
      $('action').value = 'rifle_move';
    if (id === 'action' && val('posture') === 'walk' && val(id) === 'rifle_move') $('posture').value = 'stand';
    fields();
    invalidate();
  });
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    run(true);
  });
  form.addEventListener(
    'invalid',
    (e) => {
      if (e.target.closest('details')) $('more').open = true;
    },
    true
  );
  $('more').ontoggle = () => {
    if ($('more').open) $('more').scrollIntoView({ block: 'nearest' });
  };
  $('close').onclick = () => $('dialog').close();
  $('dialog').addEventListener('click', (e) => {
    if (e.target !== $('dialog')) return;
    const b = $('dialog').getBoundingClientRect();
    if (e.clientX < b.left || e.clientX > b.right || e.clientY < b.top || e.clientY > b.bottom)
      $('dialog').close();
  });
  $('mobileRun').onclick = () => run(true);
  $('toReport').onclick = () => page('report');
  document.addEventListener('click', (e) => {
    if (!onSmall() || !e.target.closest('[data-view]')) return;
    page('board');
  });
  document.querySelectorAll('.mobile-nav button').forEach((b) => (b.onclick = () => page(b.dataset.page)));
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !$('dialog').open && !e.target.closest('button,input,select,summary')) {
      e.preventDefault();
      run(true);
    }
  });
}
async function init() {
  try {
    state.loading = true;
    busy(false);
    const cfg = await api('config');
    state.config = cfg;
    $('version').textContent = '折纸版';
    $('version').title = '界面 1.0.2 · 内核 ' + cfg.version + ' · 地图 Build ' + cfg.build;
    $('level').innerHTML = cfg.maps
      .map((k) => `<option value="${esc(k)}">${maps[k][0]} · ${maps[k][1]}</option>`)
      .join('');
    $('weapon').innerHTML = Object.entries(weapons)
      .filter(([k]) => cfg.weapons[k])
      .map(([k, v]) => `<option value="${k}">${v}</option>`)
      .join('');
    const id = crypto.randomUUID().replaceAll('-', '');
    const heartbeat = async () => {
      try {
        await api('ping?page=' + id);
        $('running').classList.remove('off');
        $('running').innerHTML = '<b></b>本地运行';
      } catch {
        $('running').classList.add('off');
        $('running').innerHTML = '<b></b>服务已断开';
      }
    };
    heartbeat();
    setInterval(heartbeat, 30000);
    window.addEventListener('pageshow', heartbeat);
    window.addEventListener('pagehide', () => navigator.sendBeacon('/api/leave?page=' + id));
    events();
    await loadLevel(cfg.maps[0]);
  } catch (e) {
    $('loading').innerHTML = `<p>${esc(errorText(e))}</p><button class="soft">重新载入</button>`;
    $('loading').querySelector('button').onclick = () => location.reload();
  }
}
init();
