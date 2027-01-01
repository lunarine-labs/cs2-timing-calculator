import { byId as $, esc, num, place, toast, toggleGroup } from './shared.js';
import { Surface } from './surface.js';

const mint = '#095e8d',
  amber = '#9b5f05',
  violet = '#167c76';
const face = '"MiSans","Segoe UI","Microsoft YaHei UI",sans-serif';
const between = (n, a, b) => Math.max(a, Math.min(b, n));
const plus = (a, b) => [a[0] + b[0], a[1] + b[1]];
const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const intersects = (a, b) => a[0] < b[2] && a[2] > b[0] && a[1] < b[3] && a[3] > b[1];
const priority = [
  'BombsiteA',
  'BombsiteB',
  'TSpawn',
  'CTSpawn',
  'Middle',
  'Outside',
  'Lobby',
  'Connector',
  'LongA',
  'Banana',
  'Shop',
  'Apartments',
  'PalaceInterior',
  'Water',
  'Garage',
  'TopofMid',
  'Underpass',
];
const important = (name) => (priority.includes(name) ? priority.indexOf(name) : 50);
const labels = ['labels', 'showPath', 'showRay', 'showYaw', 'mesh'];
const tag = { start: '选起点', end: '选目标', yaw: '设置起始朝向' };

export class Radar {
  constructor(onPoint, onYaw) {
    this.onPoint = onPoint;
    this.onYaw = onYaw;
    this.canvas = $('radar');
    this.tools = $('board').querySelectorAll('#mode, #heightBox, #layers, .compass, .zoom, .map-foot');
    this.ctx = this.canvas.getContext('2d');
    this.mode = 'start';
    this.yaw = 0;
    this.points = {};
    this.zoom = 1;
    this.pan = [0, 0];
    this.pending = new Map();
    this.raf = null;
    this.arrive = false;
    new ResizeObserver(() => this.resize()).observe(this.canvas);
    this.input();
  }
  load(payload) {
    this.surface = new Surface(payload);
    this.names = [...this.surface.end]
      .filter((p) => p.callout !== 'OpenArea')
      .sort((a, b) => important(a.callout) - important(b.callout) || b.num_nav_areas - a.num_nav_areas);
    $('heightBox').hidden = !this.surface.slices.length;
    $('height').innerHTML =
      '<option value="">全部高度</option>' +
      this.surface.slices
        .map(([name, lo, hi], i) => `<option value="${i}" title="${lo} ≤ Z &lt; ${hi}">${name}</option>`)
        .join('');
    $('height').onchange = () => {
      const key = $('height').value;
      this.surface.slice(key === '' ? null : Number(key));
      this.hideMenus();
      this.queue();
    };
    this.fit();
  }
  resize() {
    const { width, height } = this.canvas.getBoundingClientRect();
    if (!width || !height) return;
    const prevK = this.k;
    this.w = width;
    this.h = height;
    // Preserve the world-space center for a manually positioned view.
    if (prevK > 0 && this.k > 0) this.pan = this.pan.map((v) => (v * this.k) / prevK);
    this.dpr = between(window.devicePixelRatio || 1, 1, 3);
    this.canvas.width = Math.round(width * this.dpr);
    this.canvas.height = Math.round(height * this.dpr);
    this.ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    this.hideMenus();
    if (this.focused && height >= 190) return this.focusRoute();
    this.shift();
    this.queue();
  }
  fit() {
    this.focused = false;
    this.pan = [0, 0];
    this.zoom = 1;
    this.hideMenus();
    this.resize();
  }
  focusRoute() {
    if (!this.surface || !this.points.start || !this.points.end || !this.w || this.h < 190) return;
    this.focused = true;
    // Frame the current preview, including its target even when the path stops at first sight.
    const points = [this.points.start.p, this.points.end.p, ...(this.route?.path || [])];
    if (this.route?.ray) points.push(this.route.ray);
    const bounds = (i) => {
      const values = points.map((p) => p[i]);
      const a = Math.min(...values), b = Math.max(...values);
      return [(a + b) / 2, Math.max(1, b - a)];
    };
    const [x, dx] = bounds(0), [y, dy] = bounds(1);
    const scale = Math.min((this.w - 128) / dx, (this.h - 186) / dy);
    this.zoom = 1;
    this.zoom = between(scale / this.k, 1, 8);
    this.pan = [0, 0];
    const [cx, cy] = this.project([x, y]);
    this.shift(this.w / 2 - cx, this.h / 2 - cy);
    this.hideMenus();
    this.queue();
  }
  get k() {
    if (!this.surface) return 1;
    return this.zoom * Math.min((this.w - 54) / this.surface.width, (this.h - 124) / this.surface.height);
  }
  project = (p) => {
    const m = this.surface.center;
    return [
      this.w / 2 + this.pan[0] + (p[0] - m[0]) * this.k,
      this.h / 2 + 3 + this.pan[1] - (p[1] - m[1]) * this.k,
    ];
  };
  world(p) {
    const m = this.surface.center;
    return [
      m[0] + (p[0] - this.w / 2 - this.pan[0]) / this.k,
      m[1] - (p[1] - this.h / 2 - 3 - this.pan[1]) / this.k,
    ];
  }
  shift(x = 0, y = 0) {
    if (!this.surface || !this.w) return;
    const mx = this.surface.width * this.k * 0.5,
      my = this.surface.height * this.k * 0.5;
    this.pan = [between(this.pan[0] + x, -mx, mx), between(this.pan[1] + y, -my, my)];
  }
  zoomAt(p, amount) {
    if (!this.surface) return;
    this.focused = false;
    const q = this.world(p);
    this.zoom = between(this.zoom * amount, 0.65, 9);
    const q2 = this.project(q);
    this.shift(p[0] - q2[0], p[1] - q2[1]);
    this.hideMenus();
    this.queue();
  }
  setMode(mode, hint = true) {
    this.mode = mode;
    toggleGroup('mode', mode);
    this.hideMenus();
    $('hint').hidden = !hint;
    $('hint').textContent =
      mode === 'yaw'
        ? '从起点指向鼠标，单击确认方向'
        : mode === 'start'
          ? '单击可行走区域选起点'
          : '单击可行走区域选' + (this.arrive ? '终点' : '目标');
    this.guide = null;
    this.queue();
  }
  show(points, yaw, arrive, route) {
    this.points = points;
    this.yaw = yaw;
    this.arrive = arrive;
    this.route = route;
    $('pickEnd').textContent = arrive ? '选终点' : '选目标';
    this.hideMenus();
    this.legend();
    if (this.focused && route) this.focusRoute();
    this.queue();
  }
  legend() {
    const r = this.route;
    let s = [];
    if ($('showPath').checked && r?.path?.length > 1)
      s.push([
        r.measured ? 'control' : r.preview ? 'alt' : 'path',
        r.measured ? '控制航点' : r.preview ? '预览路线' : '移动路线',
      ]);
    if ($('showRay').checked && r?.ray) {
      s.push(['ray', r.measured ? '首枪连线' : '目标枪线'], ['spot', r.measured ? '首枪位置' : '首见点']);
    }
    $('legend').innerHTML = s.map(([k, l]) => `<span><b class="${k}"></b>${l}</span>`).join('');
    $('legend').hidden = s.length === 0;
  }
  hideMenus() {
    $('floor').hidden = true;
    $('hover').hidden = true;
  }
  pinAt(p) {
    // Two different floors can project to the exact same pixel. Prefer the
    // displayed floor, then the closest marker, then the active picking tool.
    return ['start', 'end']
      .map((key) => {
        const point = this.points[key].p;
        return { key, gap: dist(this.project(point), p), visible: this.surface.inSlice(point[2]) };
      })
      .filter((a) => a.gap < 15)
      .sort((a, b) => b.visible - a.visible || a.gap - b.gap || (b.key === this.mode) - (a.key === this.mode))[0]
      ?.key;
  }
  input() {
    const canvas = this.canvas;
    const pos = (e) => {
      const r = canvas.getBoundingClientRect();
      return [e.clientX - r.left, e.clientY - r.top];
    };
    const center = () => [this.w / 2, this.h / 2];
    $('mode').addEventListener('click', (e) => {
      const b = e.target.closest('button');
      if (b) this.setMode(b.dataset.key);
    });
    $('zoomIn').onclick = () => this.zoomAt(center(), 1.28);
    $('zoomOut').onclick = () => this.zoomAt(center(), 1 / 1.28);
    $('focusRoute').onclick = () => this.focusRoute();
    $('fit').onclick = () => this.fit();
    $('layers').onclick = () => {
      $('layerMenu').hidden = !$('layerMenu').hidden;
      $('layers').setAttribute('aria-expanded', !$('layerMenu').hidden);
    };
    for (const key of labels)
      $(key).onchange = () => {
        this.legend();
        this.queue();
      };
    document.addEventListener('pointerdown', (e) => {
      if (!e.target.closest('.layer-box')) {
        $('layerMenu').hidden = true;
        $('layers').setAttribute('aria-expanded', 'false');
      }
      if (!e.target.closest('#floor')) $('floor').hidden = true;
    });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        this.hideMenus();
        this.setMode('start', false);
        $('layerMenu').hidden = true;
        $('layers').setAttribute('aria-expanded', 'false');
      }
    });
    canvas.addEventListener('keydown', (e) => {
      if (['+', '=', '-', '0'].includes(e.key)) {
        e.preventDefault();
        if (e.key === '0') this.fit();
        else this.zoomAt(center(), e.key === '-' ? 0.8 : 1.25);
      }
    });
    canvas.addEventListener(
      'wheel',
      (e) => {
        e.preventDefault();
        this.zoomAt(pos(e), Math.exp(between(-e.deltaY * 0.0016, -0.5, 0.5)));
      },
      { passive: false }
    );
    canvas.addEventListener('contextmenu', (e) => e.preventDefault());
    canvas.addEventListener('pointerdown', (e) => {
      if (!this.surface || !this.points.start) return;
      const p = pos(e);
      canvas.setPointerCapture(e.pointerId);
      this.hideMenus();
      this.pending.set(e.pointerId, p);
      this.drag = {
        origin: p,
        moved: false,
        button: e.button,
        pin: e.button === 0 && this.mode !== 'yaw' ? this.pinAt(p) : null,
      };
      if (this.pending.size >= 2) {
        this.drag.moved = true;
        this.drag.pin = null;
        this.spread = dist(...this.pending.values());
      }
    });
    canvas.addEventListener('pointermove', (e) => {
      if (!this.surface || !this.points.start) return;
      const p = pos(e);
      if (!this.pending.has(e.pointerId)) {
        if (e.pointerType !== 'touch') this.hover(p, this.mode);
        return;
      }
      const d = this.drag,
        prior = this.pending.get(e.pointerId);
      this.pending.set(e.pointerId, p);
      if (this.pending.size > 1) {
        const [a, b] = this.pending.values(),
          gap = dist(a, b);
        if (this.spread > 0) this.zoomAt([(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], gap / this.spread);
        this.spread = gap;
        return;
      }
      if (dist(p, d.origin) > 4) d.moved = true;
      if (!d.moved) return;
      if (d.pin) this.hover(p, d.pin);
      else {
        canvas.style.cursor = 'grabbing';
        this.guide = null;
        this.focused = false;
        this.shift(p[0] - prior[0], p[1] - prior[1]);
        this.queue();
      }
    });
    const up = (e, cancel) => {
      if (!this.pending.delete(e.pointerId)) return;
      this.canvas.style.cursor = '';
      if (this.pending.size || cancel) return;
      const d = this.drag;
      this.drag = null;
      if (d.moved && !d.pin) return;
      this.guide = null;
      this.pick(pos(e), d.moved ? d.pin : d.button === 2 ? 'end' : this.mode, d.moved);
    };
    canvas.addEventListener('pointerup', (e) => up(e, false));
    canvas.addEventListener('pointercancel', (e) => up(e, true));
    canvas.addEventListener('pointerleave', () => {
      $('hover').hidden = true;
      this.guide = null;
      this.coords();
      this.queue();
    });
  }
  bearing(p) {
    const [x, y] = this.world(p),
      s = this.points.start.p;
    return Math.round((Math.atan2(y - s[1], x - s[0]) * 180) / Math.PI);
  }
  hover(p, role) {
    if (!$('floor').hidden) return;
    const [x, y] = this.world(p),
      list = this.surface.at(x, y, role),
      yaw = role === 'yaw';
    const tip = $('hover');
    this.coords(list.length ? list[0].p : [x, y]);
    this.canvas.style.cursor = yaw || list.length ? 'crosshair' : 'grab';
    if (yaw) {
      this.guide = p;
      this.queue();
    }
    if (!list.length && !yaw) {
      tip.hidden = true;
      return;
    }
    tip.textContent = yaw
      ? `${this.bearing(p)}°`
      : `${place(this.surface.level, list[0].name)}${list.length > 1 ? ' · ' + list.length + ' 层' : ''}`;
    tip.hidden = false;
    tip.style.left = between(p[0] + 15, 6, this.w - tip.offsetWidth - 8) + 'px';
    tip.style.top = (p[1] > 58 ? p[1] - 42 : p[1] + 21) + 'px';
  }
  pick(p, role, dragged) {
    this.hideMenus();
    if (role === 'yaw') {
      this.onYaw(this.bearing(p));
      this.setMode('start', false);
      return;
    }
    const [x, y] = this.world(p);
    const options = this.surface.at(x, y, role);
    if (!options.length) {
      toast(
        role === 'end' && this.surface.at(x, y, 'start').length
          ? '该位置只支持作为起点'
          : '请在地图的蓝色或浅黄色区域内选点'
      );
      return;
    }
    const choose = (k) => {
      this.hideMenus();
      this.onPoint(role, options[k], dragged);
      this.setMode(role === 'start' && !dragged ? 'end' : 'start', role === 'start' && !dragged);
    };
    if (options.length === 1) {
      choose(0);
      return;
    }
    const box = $('floor');
    box.innerHTML =
      `<b>${role === 'end' && this.arrive ? '选终点' : tag[role]} · 选择高度</b>` +
      options
        .map(
          (o, i) =>
            `<button data-floor="${i}"><span>${esc(place(this.surface.level, o.name))}</span><code>Z ${num(o.p[2], 1)}</code></button>`
        )
        .join('');
    box.hidden = false;
    box.style.left = between(p[0] - 75, 6, this.w - box.offsetWidth - 6) + 'px';
    box.style.top = between(p[1] + 8, 6, this.h - box.offsetHeight - 6) + 'px';
    box.onclick = (e) => {
      const b = e.target.closest('button');
      if (b) choose(Number(b.dataset.floor));
    };
  }
  coords(p) {
    $('coords').textContent = p
      ? p.map((v, i) => 'XYZ'[i] + ' ' + num(v, 1)).join('   ')
      : matchMedia('(pointer:coarse)').matches || this.w < 460
        ? '双指缩放  ·  拖动平移'
        : '滚轮缩放  ·  拖动平移  ·  右键选' + (this.arrive ? '终点' : '目标');
  }
  queue() {
    if (this.raf == null)
      this.raf = requestAnimationFrame(() => {
        this.raf = null;
        this.draw();
      });
  }
  controls(markers) {
    // Reserve the actual screen area occupied by the controls. Layout changes
    // with window size, visible layers and the length of the legend.
    const origin = this.canvas.getBoundingClientRect();
    const boxes = [];
    for (const el of this.tools) {
      const r = el.getBoundingClientRect();
      if (r.width && r.height)
        boxes.push([r.left - origin.left, r.top - origin.top, r.right - origin.left, r.bottom - origin.top]);
    }
    for (const el of [$('hint'), $('legend')]) {
      const { width, height, top } = el.getBoundingClientRect();
      if (!width || !height) continue;
      const y = top - origin.top;
      const candidates = [this.w / 2, width / 2 + 12, this.w - width / 2 - 12];
      const cx = candidates.find((x) => {
        const box = [x - width / 2, y, x + width / 2, y + height];
        if (boxes.some((b) => intersects(b, box))) return false;
        if (markers.some(([u, v]) => intersects([u - 18, v - 18, u + 18, v + 18], box))) return false;
        boxes.push(box);
        return true;
      });
      el.style.left = cx == null || cx === this.w / 2 ? '' : cx + 'px';
      el.style.visibility = cx == null ? 'hidden' : '';
    }
    return boxes;
  }
  reticle(c, size, k, w, h) {
    // Registration crosses and coordinate ticks are world-locked during panning.
    const [u,v] = this.project([0,0]);
    const step = size*k;
    c.save();
    c.strokeStyle = '#42667650';
    c.lineWidth = 0.85;
    c.fillStyle = '#42667698';
    c.font = '9px Consolas, monospace';
    c.beginPath();
    for(let i=Math.ceil((14-u)/step); u+i*step<w-13; i++){
      const x=Math.round(u+i*step)+.5;
      for(let j=Math.ceil((15-v)/step); v+j*step<h-15; j++){
        const y=Math.round(v+j*step)+.5;
        c.moveTo(x-2.6,y); c.lineTo(x+2.6,y);
        c.moveTo(x,y-2.6); c.lineTo(x,y+2.6);
        if(this.zoom>1.75 && i%3===0 && j%3===0) c.fillText(i*size+' / '+(-j*size),x+6,y-5);
      }
    }
    c.stroke();
    c.restore();
  }
  draw() {
    const c = this.ctx,
      m = this.surface,
      k = this.k,
      w = this.w,
      h = this.h;
    if (!w || !m || !this.points.start || k <= 0 || !Number.isFinite(k)) return;
    // Keep line caps and fonts from earlier routes out of the next frame.
    c.save();
    c.clearRect(0, 0, w, h);
    const size = [50, 100, 200, 500, 1000, 2000].find((a) => a * k >= 46) || 2000;
    $('scale').style.width = size * k + 'px';
    $('scale').textContent = size + ' hu';
    if ($('hover').hidden) this.coords();
    this.reticle(c, size, k, w, h);
    m.draw(c, this.project, k, $('mesh').checked);
    const path = this.route?.path?.map(this.project) || [];
    const start = this.project(this.points.start.p),
      end = this.project(this.points.end.p);
    const ray = $('showRay').checked && this.route?.ray ? this.project(this.route.ray) : null;
    const controls = this.controls([start, end, ray].filter(Boolean));
    const blocked = [...controls];
    const color = this.route?.preview ? violet : mint;

    const dot = (p, r, fill, stroke, width = 1.5) => {
      c.beginPath();
      c.arc(...p, r, 0, Math.PI * 2);
      if (fill) {
        c.fillStyle = fill;
        c.fill();
      }
      if (stroke) {
        c.strokeStyle = stroke;
        c.lineWidth = width;
        c.stroke();
      }
    };
    const line = (points, width, stroke, dash = []) => {
      c.beginPath();
      points.forEach((p) => c.lineTo(...p));
      c.lineJoin = 'round';
      c.lineCap = 'round';
      c.strokeStyle = stroke;
      c.lineWidth = width;
      c.setLineDash(dash);
      c.stroke();
      c.setLineDash([]);
    };
    const ring = (p, n) => [p[0] - n, p[1] - n, p[0] + n, p[1] + n];
    const avoidLine = (a, b, gap) => {
      const n = Math.max(1, Math.ceil(dist(a, b) / gap));
      for (let i = 0; i <= n; i++)
        blocked.push(ring([a[0] + ((b[0] - a[0]) * i) / n, a[1] + ((b[1] - a[1]) * i) / n], gap * 0.65));
    };
    const drawRoute = $('showPath').checked && path.length > 1;
    if (drawRoute) {
      const dash = this.route.measured ? [8, 4] : [];
      line(path, 6, '#fffef5ed', dash);
      line(path, 3.2, color, dash);
      let last = path[0];
      for (let i=1; i<path.length; i++) {
        const p = path[i];
        avoidLine(path[i-1], p, 9);
        if (!this.route.measured && dist(last,p)>20 && dist(p,path.at(-1))>16) {
          dot(p, 3.6, color, '#fffef6', 1.4);
          last=p;
        }
      }
    }
    if (ray) {
      line([ray, end], 5, '#fffdf3f5', [7, 6]);
      line([ray, end], 2.6, '#b5700c', [7, 6]);
      avoidLine(ray, end, 9);
    }
    if ($('showYaw').checked || this.guide) {
      const rad = (-(this.guide ? this.bearing(this.guide) : this.yaw) * Math.PI) / 180;
      c.save();
      c.translate(...start);
      c.rotate(rad);
      const grad = c.createRadialGradient(0, 0, 10, 0, 0, 54);
      grad.addColorStop(0, '#0b68957d');
      grad.addColorStop(1, '#1694be00');
      c.beginPath();
      c.lineTo(0, 0);
      c.arc(0, 0, 54, -0.55, 0.55);
      c.closePath();
      c.fillStyle = grad;
      c.fill();
      c.beginPath();
      c.moveTo(12, -5.6);
      c.lineTo(21, 0);
      c.lineTo(12, 5.6);
      c.closePath();
      c.fillStyle = mint;
      c.strokeStyle = '#fffef5';
      c.lineWidth = 1.7;
      c.stroke();
      c.fill();
      c.restore();
      blocked.push(ring(plus(start, [17 * Math.cos(rad), 17 * Math.sin(rad)]), 5));
      if (this.guide) line([start, this.guide], 1.8, mint, [4, 5]);
    }
    blocked.push(ring(start, 13), ring(end, 13));
    if (ray) blocked.push(ring(ray, 12));
    const tagAt = (p, text, stroke, bright, prefer) => {
      if (p[0] < -2 || p[0] > w + 2 || p[1] < -2 || p[1] > h + 2) return;
      c.font = '600 12px ' + face;
      const u = Math.ceil(c.measureText(text).width / 2 + 9),
        v = 12;
      const options = [
        [0, -31],
        [0, 31],
        [u + 18, 0],
        [-u - 18, 0],
        [-u - 10, -26],
        [u + 10, -26],
        [-u - 10, 26],
        [u + 10, 26],
      ];
      const deltas = prefer.map((i) => options[i]).concat(options);
      let best = null;
      for (const [dx, dy] of deltas) {
        const x = p[0] + dx,
          y = p[1] + dy,
          r = [x - u - 2, y - v - 2, x + u + 2, y + v + 2];
        if (r[0] < 3 || r[2] > w - 3 || r[1] < 3 || r[3] > h - 3 || controls.some((b) => intersects(b, r)))
          continue;
        const cost = blocked.filter((b) => intersects(b, r)).length;
        if (best === null || cost < best.cost) best = { cost, x, y, r };
        if (!cost) break;
      }
      if (!best) return;
      const { x, y, r } = best;
      blocked.push(r);
      c.save();
      c.fillStyle = bright ? (stroke === amber ? '#ffda72' : stroke) : '#fffdf5fc';
      c.beginPath();
      c.roundRect(x - u, y - v, u * 2, v * 2, 5);
      c.shadowColor = '#1b394e35';
      c.shadowBlur = 4;
      c.shadowOffsetY = 2;
      c.fill();
      c.shadowBlur = c.shadowOffsetY = 0;
      if (!bright) {
        c.lineWidth = 1;
        c.strokeStyle = stroke + 'aa';
        c.stroke();
      }
      c.fillStyle = bright ? (stroke === amber ? '#4d3308' : '#ffffff') : stroke;
      c.textAlign = 'center';
      c.textBaseline = 'middle';
      c.fillText(text, x, y + 0.5);
      c.restore();
    };
    if (ray && dist(start, ray) > 15 && dist(end, ray) > 15) {
      dot(ray, 10, '#fffef5', amber, 2);
      dot(ray, 3.7, '#db9714');
      for (let i = 0; i < 4; i++) {
        const a = (i * Math.PI) / 2,
          delta = (r) => [r * Math.cos(a), r * Math.sin(a)];
        line([plus(ray, delta(7)), plus(ray, delta(13))], 2, amber);
      }
    }
    if (dist(start, end) < 21) {
      dot(end, 14, '#fffef5', amber, 2.5);
    } else {
      dot(end, 16, amber + '2a', amber + '88', 1);
      dot(end, 10, '#fffbef', amber, 2.7);
      dot(end, 5, '#edae26', amber, 1);
    }
    dot(start, 15, mint + '26', mint + '69', 1);
    dot(start, 10.5, '#fffdf5', mint, 2);
    dot(start, 6, mint);
    const floorMark = (p) => (m.inSlice(p[2]) ? '' : p[2] >= m.active[2] ? ' ↑' : ' ↓');
    tagAt(start, '起点' + floorMark(this.points.start.p), mint, true, [0, 3, 1]);
    tagAt(end, (this.arrive ? '终点' : '目标') + floorMark(this.points.end.p), amber, true, [0, 2, 1]);
    if (ray && this.route.time != null) {
      const label = this.route.measured ? '首枪' : this.route.preview ? '预览首见' : '首见';
      tagAt(
        ray,
        label + ' ' + num(this.route.time) + ' s' + floorMark(this.route.ray),
        amber,
        false,
        [1, 2, 3]
      );
    }
    if ($('labels').checked)
      for (const ref of this.names) {
        if (!m.inSlice(ref.pos[2])) continue;
        let [x, y] = this.project(ref.pos);
        const site = ['BombsiteA', 'BombsiteB'].includes(ref.callout);
        if (x < 15 || y < 12 || x > w - 15 || y > h - 12) continue;
        if (
          !site &&
          ((this.zoom < 1.18 && important(ref.callout) === 50) ||
            (this.zoom < 0.88 && important(ref.callout) > 8))
        )
          continue;
        let txt = site ? ref.callout.at(-1) : place(m.level, ref.callout);
        const fs = site ? (w < 555 ? 21 : 25) : this.zoom > 1.4 ? 14 : 12;
        c.font = (site ? '800 ' : '600 ') + fs + 'px ' + face;
        const half = c.measureText(txt).width / 2;
        const box = (x, y) => [x - half - 3, y - fs * 0.58 - 2, x + half + 3, y + fs * 0.58 + 2];
        let r = box(x, y);
        if (blocked.some((b) => intersects(b, r))) {
          if (!site) continue;
          // Keep the site letter within its own area when the first sightline covers the representative.
          let best = null;
          for (const f of m.visible) {
            if (f.name !== ref.callout || !m.inSlice(f.z)) continue;
            const [u, v] = this.project([(f.x0 + f.x1) / 2, (f.y0 + f.y1) / 2]);
            const alt = box(u, v);
            if (
              alt[0] < 4 ||
              alt[1] < 4 ||
              alt[2] > w - 4 ||
              alt[3] > h - 4 ||
              blocked.some((b) => intersects(b, alt))
            )
              continue;
            const score = Math.hypot(u - x, v - y) - Math.min(14, (f.x1 - f.x0 + f.y1 - f.y0) * k * 0.12);
            if (!best || best.score > score) best = { u, v, alt, score };
          }
          if (!best) continue;
          x = best.u;
          y = best.v;
          r = best.alt;
        }
        blocked.push(r);
        c.save();
        c.textAlign = 'center';
        c.textBaseline = 'middle';
        c.lineJoin = 'round';
        c.strokeStyle = site ? '#fff1c1f5' : '#f2f8f6dc';
        c.lineWidth = site ? 4 : 3.5;
        c.strokeText(txt, x, y);
        c.fillStyle = site ? '#63480e' : '#27495c';
        c.fillText(txt, x, y);
        c.restore();
      }
    c.restore();
  }
}
