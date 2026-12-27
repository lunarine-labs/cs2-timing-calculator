export const byId = (id) => document.getElementById(id);
export function forwardVelocity(yaw, speed) {
  const rad = (yaw * Math.PI) / 180;
  const vel = [Math.cos(rad) * speed, Math.sin(rad) * speed, 0].map((x) => (Math.abs(x) < 1e-12 ? 0 : x));
  // At the exact V1 boundary, Python and JS hypot can round in opposite
  // directions. Keep only these trig-generated components a few ULPs inside.
  if (speed === 250 && vel[0] && vel[1]) return vel.map((u) => u * (1 - 2 * Number.EPSILON));
  return vel;
}
export const esc = (s) =>
  String(s ?? '').replace(
    /[<>&"']/g,
    (c) => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;', "'": '&#39;' })[c]
  );
export const num = (v, d = 3) => (v == null ? '—' : Number(v).toFixed(d));
export const sec = (v) => (v == null ? '—' : num(v) + ' s');
export const xyz = (p) => p.map((n) => Number(n.toFixed(2))).join(', ');
export const display = (name) => locations[name] || (name || '').replace(/([a-z])([A-Z])/g, '$1 $2');
export const maps = {
  de_mirage: ['Mirage', '荒漠迷城', 'TSpawn', 'Catwalk'],
  de_inferno: ['Inferno', '炼狱小镇', 'Apartments', 'BombsiteA'],
  de_dust2: ['Dust II', '炙热沙城 II', 'ARamp', 'Hole'],
  de_ancient: ['Ancient', '远古遗迹', 'BombsiteA', 'Outside'],
  de_nuke: ['Nuke', '核子危机', 'LockerRoom', 'Lobby'],
  de_anubis: ['Anubis', '阿努比斯', 'Fountain', 'BombsiteB'],
  de_overpass: ['Overpass', '死亡游乐园', 'Alley', 'Connector'],
};
export const weapons = {
  ak47: 'AK-47',
  m4a1_silencer: 'M4A1-S',
  m4a4: 'M4A4',
  awp: 'AWP',
  ssg08: 'SSG 08',
  galilar: 'Galil AR',
  famas: 'FAMAS',
  mac10: 'MAC-10',
  mp9: 'MP9',
  deagle: 'Desert Eagle',
  usp_silencer: 'USP-S',
  glock: 'Glock-18',
  knife: '匕首',
};
export const locations = {
  TSpawn: 'T 出生点',
  CTSpawn: 'CT 出生点',
  BombsiteA: 'A 包点',
  BombsiteB: 'B 包点',
  TopofMid: '中路远端',
  Catwalk: '小道',
  Connector: '连接',
  PalaceInterior: '宫殿内',
  TRamp: 'T 斜坡',
  Stairs: '楼梯',
  Jungle: '丛林',
  BackAlley: '后巷',
  PalaceAlley: '宫殿小巷',
  Apartments: '公寓',
  House: '房屋',
  Alley: '小巷',
  SideAlley: '侧巷',
  SnipersNest: '狙击位',
  Middle: '中路',
  Underpass: '地下通道',
  Shop: '超市',
  Scaffolding: '脚手架',
  Truck: '卡车',
  Ladder: '梯子间',
  Outside: '外场',
  ARamp: 'A 斜坡',
  Fountain: '喷泉',
  Hole: '洞口',
  Lobby: '大厅',
  LockerRoom: '更衣室',
  Mid: '中路',
  LongA: 'A 大道',
  LongDoors: 'A 门',
  MidDoors: '中门',
  BDoors: 'B 门',
  Bridge: '桥',
  Water: '水下',
  UpperTunnel: '上层隧道',
  LowerTunnel: '下层隧道',
  OpenArea: '开放区',
  Banana: '香蕉道',
  Canal: '运河',
  Pit: '大坑',
  Arch: '拱门',
  Roof: '屋顶',
  Garage: '车库',
  Control: '控制室',
  Secret: '秘密通道',
  Admin: '办公室',
  Heaven: '高台',
  Vents: '通风管',
  Ramp: '斜坡',
  Balcony: '阳台',
  Library: '图书馆',
  Kitchen: '厨房',
  Main: '正门',
  Street: '街道',
  LowerPark: '下层公园',
  UpperPark: '上层公园',
  Restroom: '厕所',
  Construction: '工地',
  Pipe: '水管',
  Playground: '游乐场',
  Ruins: '废墟',
  Long: '长廊',
  Tunnels: '隧道',
  MainHall: '大厅',
  SideHall: '侧厅',
};
export function place(level, name) {
  const local = {
    de_mirage: {
      PalaceInterior: 'A 宫',
      PalaceAlley: 'A 二楼外',
      Catwalk: 'B 小道',
      SnipersNest: '中路窗口',
      Apartments: 'B 二楼',
      TRamp: 'A 坡',
      Underpass: '下水道',
      Connector: '拱门',
      Shop: '超市',
    },
    de_dust2: { Catwalk: 'A 小道', Hole: 'B 狗洞', UpperTunnel: 'B 洞', LowerTunnel: 'B 洞下层' },
    de_inferno: { Apartments: 'A 二楼' },
  };
  return local[level]?.[name] || display(name);
}

const paths = {
  help: 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M9 9a3 3 0 0 1 6 0c0 2.5-3 2.5-3 5m0 3h.02',
  download: 'M12 3v12m-5-5 5 5 5-5M4 15v4q0 2 2 2h12q2 0 2-2v-4',
  down: 'm6 9 6 6 6-6',
  right: 'm9 5 7 7-7 7',
  arrow: 'M4 12h16m-7-7 7 7-7 7',
  focus: 'M20.2 12a8.2 8.2 0 1 1-16.4 0 8.2 8.2 0 0 1 16.4 0ZM2 12h5m10 0h5M12 2v5m0 10v5m0-10h.01',
  flag: 'M5 21V4c5-4 9 4 15 0v10c-6 4-10-4-15 0',
  swap: 'M7 20V4M3 8l4-4 4 4m6-4v16m-4-4 4 4 4-4',
  sliders:
    'M4 7h4m5 0h7M4 17h8m5 0h3M13 7a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0Zm4 10a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0Z',
  reset: 'M3 5v6h6M3 11a9 9 0 1 1 2.3 7',
  compass: 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM17 7l-3 7-7 3 3-7Z',
  pointer: 'm3 10 18-7-7 18-2-9Z',
  north: 'M12 2 3 22l9-5 9 5ZM12 2v15',
  motion:
    'm13 3 .1 0m2.9 1a1.7 1.7 0 1 1-3.4 0 1.7 1.7 0 0 1 3.4 0ZM7 10l3-3 4 1 2 4 4 1m-7-4-3 6 5 2 1 5m-6-7-2 4-5 2',
  settings: 'M5 3v6m0 4v8M12 3v10m0 4v4m7-18v2m0 4v12M3 9h4v4H3zM10 13h4v4h-4zm7-8h4v4h-4z',
  play: 'm6 4 13 8-13 8Z',
  pin: 'M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0ZM15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z',
  layers: 'm12 3 10 5-10 5L2 8Zm-10 9 10 5 10-5M2 16l10 5 10-5',
  plus: 'M5 12h14M12 5v14',
  minus: 'M5 12h14',
  fit: 'M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5M12 12h.01',
  x: 'M6 6l12 12m0-12L6 18',
  map: 'M3 5l6-2 6 2 6-2v16l-6 2-6-2-6 2ZM9 3v16M15 5v16',
  chart: 'M3 4v16h18M7 16v-5m5 5V6m5 10V9',
  eye: 'M2 12q10-15 20 0-10 15-20 0ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z',
  clock: 'M21 13a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 8v5l3 2M9 1h6m4 4 2-2',
  info: 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM12 11v6m0-10h.01',
  bolt: 'm14 2-10 12h7l-1 8 10-12h-7z',
  timeline: 'M3 5h12v3H3zm4 6h14v3H7zm7 6h6v3h-6Z',
  route:
    'M7 6a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0Zm15 12a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0ZM7 6h9a3 3 0 0 1 0 6H8a3 3 0 0 0 0 6h9',
  expand: 'M9 4H4v5m0-5 6 6m5 10h5v-5m0 5-6-6M20 9V4h-5M4 15v5h5',
  check: 'm4 12 5 5L20 6',
  shield: 'm12 2 8 3v6c0 7-8 11-8 11s-8-4-8-11V5Zm-4 10 3 3 5-6',
  target: 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0ZM12 12h.01',
  rifle: 'M1 5h4L6 6h6V5h1v1h3v1h4V5h1v2h2v1h-7L14 9h-2q0 3 3 5l-1.5 1q-3-2-3-6H9l-1 4H6l1-4-2-1-4 2Z',
  pistol: 'M3 5h18v4h-6l-2 3H9l-2 6H3l3-9H3Z',
  knife: 'M2 16 19 4l3-1-2 5-9 7-2-1-6 5Z',
  book: 'M12 6q-5-4-10-2v15q5-2 10 1 5-3 10-1V4q-5-2-10 2v14',
};
export function icon(key) {
  const fill = ['play', 'pointer', 'rifle', 'pistol', 'knife'].includes(key);
  return `<svg class="ico i-${key}" viewBox="0 0 24 24" aria-hidden="true" fill="${fill ? 'currentColor' : 'none'}" stroke="currentColor" stroke-width="${fill ? 1.1 : 1.8}" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[key] || ''}"/></svg>`;
}
export function setIcons(root = document) {
  root.querySelectorAll('i[data-i]').forEach((el) => (el.innerHTML = icon(el.dataset.i)));
}
export function toggleGroup(id, key) {
  for (const b of byId(id).querySelectorAll('button')) {
    b.classList.toggle('on', b.dataset.key === key);
    b.setAttribute('aria-pressed', b.dataset.key === key);
  }
}
let toastTimeout;
export function toast(message) {
  const el = byId('toast');
  el.textContent = message;
  el.hidden = false;
  clearTimeout(toastTimeout);
  toastTimeout = setTimeout(() => (el.hidden = true), 3200);
}
export function modal(title, body) {
  byId('dialogTitle').textContent = title;
  byId('dialogBody').innerHTML = body;
  byId('dialogBody').scrollTop = 0;
  if (!byId('dialog').open) byId('dialog').showModal();
}
