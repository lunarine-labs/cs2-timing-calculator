import { byId as $, icon, esc, num, sec, modal, place, xyz } from './shared.js';

const actionNames = {
  turn_react: '起步转向',
  turn_followthrough: '继续转向',
  disengage: '起身 / 解除状态',
  move_primary_leg: '持枪移动',
  move_knife_leg: '持刀移动',
  move_deploy_leg: '掏枪时移动',
  deploy_primary: '切回主武器',
  switch_to_knife: '切换匕首',
  weapon_ready_init: '完成换弹或掏枪',
  decel_stop: '减速达标',
  aim_settle: '瞄准稳定',
  terrain_ladder: '攀爬梯子',
  terrain_jump: '跳跃',
  terrain_crouch: '低矮通道',
  terrain_drop: '落地恢复',
  terrain_turn: '转弯损耗',
  terrain_ramp: '斜坡',
  ok: '无需动作',
};
const state = {
  unreachable: '导航未找到可达路径',
  no_los: '当前条件下没有可用枪线',
  no_executable_candidate: '没有通过验证的可执行候选',
  no_flash: '缺少闪光弹',
};
const warnings = {
  unconfirmed_step: '未确认台阶',
  unconfirmed_vertical_link: '未确认垂直通道',
  sharp_turn: '急转弯',
  jump_up: '跳跃',
  drop_down: '落差',
  ladder_climb: '梯子',
  crouch_tunnel: '低矮通道',
  short_los_window: '可见窗口很短，制动可能丢失枪线',
  previously_blocked_approach: '相同接近方向有受阻记录',
  initial_velocity_projected_along_first_segment: '初速度按首段投影',
  stands_before_moving: '蹲姿起步后起身移动',
  no_repeatable_server_reference: '未通过重复验证',
  legacy_controller_protocol: '早期测试采用原有开枪判据',
  failed_perturbations: '部分扰动未通过',
  coordinates_snapped: '起点或终点已吸附',
  assumed_full_reload: '换弹按完整时长估算',
  shot_requires_continued_visibility_and_ground_contact: '首枪机会要求持续通视、保持低速且接地。',
};
const support = {
  insufficient_data: '缺少足够的同类样本',
  coarse_only: '只有跨图或宽类别样本',
  not_applicable: '无可校准的移动段',
  outside_sample_range: '超出经验样本范围',
  mean_only: '样本较少，仅给出均值',
  modelled_distribution: '同图同类移动估算',
};
const marks = { first_los: '首次可见', arrival: '到达终点', ready: '射击就绪', shot: '首枪' };
const rejects = {
  navigation_failed: '导航失败',
  at_start: '与起点重合',
  no_ready_window: '没有就绪窗口',
  controller_failed_all: '控制器全部失败',
  ...state,
};
const color = ['mint', 'blue', 'gold', 'lilac'];
const labels = ['移动', '转向 / 地形', '制动', '武器 / 瞄准'];
const lane = (id) =>
  id.startsWith('move_') ? 0 : id === 'decel_stop' ? 2 : /^(turn|terrain|disengage)/.test(id) ? 1 : 3;
const group = (node) => color[lane(node.node_id)];
const label = (d, n) =>
  n === 'move_primary_leg'
    ? d.action === 'shift_walk_move'
      ? '静步移动'
      : d.weapon === 'knife'
        ? '持刀移动'
        : '持枪移动'
    : n === 'decel_stop'
      ? d.stop_mode === 'natural_release'
        ? '松键减速'
        : '反向急停'
      : n === 'aim_settle' && d.timeline.find((x) => x.node_id === n)?.duration_s > 0.1
        ? '开镜与瞄准'
        : actionNames[n] || n;
const via = (d, v) => esc(v === 'direct' ? '直达' : v === 'stationary' ? '原地' : place(d.map_name, v));
const note = (text) => `<p class="note">${icon('info')}<span>${text}</span></p>`;
const row = (name, value) => `<div class="split kv"><span>${name}</span><b>${value}</b></div>`;
const links = (d, ids) => ids.map((k) => esc(label(d, k))).join('、') || '—';
const timeOf = (c) => c.predicted_arrival_s ?? c.predicted_los_s;
const levelOf = (a) => (a.observation && !a.model ? 'server' : 'model');

function routeFor(d, selection) {
  const a = d.answer,
    o = a.observation,
    f = a.fastest_los;
  if (selection === 'server' && o)
    return {
      measured: true,
      path: o.waypoints,
      ray: o.shot_point,
      time: o.shot_s,
      via: o.via,
    };
  if (selection === 'forecast' && f)
    return {
      preview: true,
      path: f.waypoints,
      ray: f.point,
      time: f.first_los_s,
      via: f.via,
      forecast: true,
    };
  if (typeof selection === 'number') {
    const c = d.candidates[selection];
    return {
      preview: true,
      path: c.waypoints,
      ray: c.predicted_los_s != null ? c.goal_point : null,
      time: timeOf(c),
      via: c.via,
      candidate: c,
    };
  }
  if (!a.model) return null;
  return {
    path: d.waypoints,
    ray: a.model.first_los_s != null ? d.goal_point : null,
    time: a.model.arrival_s ?? a.model.first_los_s,
    via: d.route_via,
  };
}

function eventRow(k, name, time, shade, sub = '') {
  if (time == null) return '';
  return `<div class="event ${shade}"><span>${icon(k)}</span><div>${name}${sub ? '<small>' + sub + '</small>' : ''}</div><strong>${num(time)}<small> s</small></strong></div>`;
}
function events(a, measured) {
  const o = measured ? a.observation : a.model;
  if (!o) return '';
  return (
    eventRow('flag', '到达终点', o.arrival_s, 'mint') +
    eventRow('eye', '首次可见', o.first_los_s, 'mint') +
    (o.speed_ready_s != null && o.speed_ready_s !== o.ready_s
      ? eventRow('motion', '速度达标', o.speed_ready_s, 'blue')
      : '') +
    eventRow('focus', measured ? '首次就绪' : '射击就绪', o.ready_s, 'blue') +
    eventRow('target', '瞄准完成', o.aim_complete_s, 'lilac') +
    eventRow('bolt', measured ? '实际首枪' : '首枪机会', o.shot_s, 'gold')
  );
}
function detailEvents(o) {
  let s =
    row('试验编号', esc(o.trial)) +
    row('固定起点', o.successes + ' / ' + o.attempts) +
    row('地图版本', esc(o.build));
  if (o.shot_point) s += row('首枪坐标', xyz(o.shot_point));
  if (o.prediction) {
    s +=
      '<h3>同一控制方案对照</h3><table><thead><tr><th>事件</th><th>预测</th><th>实测</th><th>实测减预测</th></tr></thead><tbody>';
    for (const k of ['first_los', 'ready', 'shot']) {
      const key = k + '_s',
        t = o.measured_minus_prediction?.[key];
      s += `<tr><td>${marks[k]}</td><td>${sec(o.prediction[key])}</td><td>${sec(o[key])}</td><td>${t == null ? '—' : (t > 0 ? '+' : '') + num(t * 1000, 2) + ' ms'}</td></tr>`;
    }
    s += '</tbody></table>';
  }
  const h = o.perturbations;
  if (h) {
    s +=
      '<h3>独立扰动实验</h3>' +
      row('开枪成功', h.successes + ' / ' + h.attempts) +
      row('重复通过', h.repeatable + ' / ' + h.conditions) +
      row('九成条件完成时间', h.time_for_90pct_s == null ? '未达到' : sec(h.time_for_90pct_s)) +
      row('成功试次均值', sec(h.successful_mean_s)) +
      row('成功试次 P50 / P90', sec(h.successful_p50_s) + ' / ' + sec(h.successful_p90_s));
    for (const [k, v] of Object.entries(h.failures)) s += row(esc(k), v + ' 次');
  }
  return s + note('实际首枪依据原专服的扣弹记录，不代表命中。与固定起点匹配的实测不能推及任意起点。');
}
function deadline(d) {
  const t = d.answer.deadline;
  if (!t) return '';
  let s = `<div class="deadline ${t.meets_deadline ? 'mint' : 'gold'}"><div class="split"><b>${marks[t.event]} · ${sec(t.deadline_s)} 内</b>
    <strong>${t.slack_s == null ? '无法判断' : (t.meets_deadline ? '余 ' : '晚 ') + sec(Math.abs(t.slack_s))}</strong></div>`;
  if (t.time_s != null)
    s += `<p>${t.basis === 'server_reference' ? '专服实测' : '模拟预测'} · ${via(d, t.via)} · ${sec(t.time_s)}</p>`;
  if (t.conditions) s += `<p>按时重复完成 ${t.repeatable_conditions_by_deadline} / ${t.conditions} 组扰动</p>`;
  return s + '</div>';
}
function candidates(d) {
  return d.candidates
    .map((c, i) => ({ ...c, i }))
    .filter((c) => c.status !== 'rejected' && !c.equivalent_to && timeOf(c) != null)
    .sort((a, b) => timeOf(a) - timeOf(b));
}
function routeList(d, select, full = false) {
  const list = candidates(d);
  const first = d.answer.fastest_los;
  if (first && first.source !== 'dag')
    list.push({ via: first.via, i: 'forecast', predicted_los_s: first.first_los_s, origin: true });
  list.sort((a, b) => timeOf(a) - timeOf(b));
  const best = timeOf(list[0] || {});
  let rows = '';
  for (const item of list.slice(0, full ? Infinity : 3)) {
    const t = timeOf(item);
    const key = item.selected ? 'model' : String(item.i),
      active = key === String(select);
    const delta = Number((t - best).toFixed(6));
    const sub = item.origin
      ? '连续模拟'
      : item.selected
        ? '推荐路线'
        : delta === 0
          ? '并列最快'
          : `+${num(delta)} s`;
    rows += `<button class="route-row ${active ? 'current' : ''}" data-view="${key}" aria-pressed="${active}">
      <span class="rank">${icon(active ? 'check' : 'route')}</span>
      <span class="route-title">${via(d, item.via)}<small>${sub}</small></span>
      <strong>${num(t)} <small>s</small></strong>${icon('right')}</button>`;
  }
  if (full) {
    const rejected = d.candidates.filter((c) => c.status === 'rejected');
    rows =
      note(
        '按' +
          (d.goal_mode === 'first_los' ? '预计首见' : '预计到达') +
          '排序。点击路线可在地图预览。原推荐会综合动作耗时和受阻风险。'
      ) + rows;
    if (rejected.length) {
      rows += `<details class="more"><summary>未采纳的候选（${rejected.length}）${icon('down')}</summary>`;
      for (const c of rejected) rows += row(via(d, c.via), esc(rejects[c.reason] || c.reason || '未通过'));
      rows += '</details>';
    }
    return rows;
  }
  const which = d.goal_mode === 'first_los' ? '首见' : '到点';
  return `<section class="part routes">
    <div class="split"><h3>${icon('route')}路线对比</h3><button class="link" data-do="all">全部 ${list.length} 条 ${icon('right')}</button></div>
    <div class="split route-note"><span>候选方向</span><span>预计${which}</span></div>
    <div>${rows || '<p class="muted">无可预览的模拟候选</p>'}</div></section>`;
}
function empirical(d) {
  const a = d.answer;
  return `<details class="part data"><summary>${icon('chart')}经验时间<span>${d.empirical_mean_s == null ? '暂无估算' : sec(d.empirical_mean_s)}</span>${icon('down')}</summary>
    ${row('样本支持', support[a.empirical_status] || '暂无')}
    ${d.empirical_mean_s != null ? row('同类样本', d.calibration.sample_n + ' 条') + row('动作估算均值', sec(d.empirical_mean_s)) + row('P50 / P90', sec(d.empirical_median_s) + ' / ' + sec(d.empirical_p90_s)) : ''}
    ${note('按历史同类移动样本估算动作耗时。仅在地图、动作、距离等条件匹配时提供，至少 5 条给出均值，至少 25 条给出分位数。')}
    </details>`;
}
function jumpReference(u) {
  if (!u) return '';
  const t = u.timing;
  const times = t
    ? note(
        `Mirage 专服，持 AK-47 站姿持续前进。对比 ${num(t.conditions, 0)} 种再跳时机，每种 ${num(t.repeats, 0)} 次。下表为相对各距离最快样本多用的时间。`
      ) +
      t.crossings
        .map((c) => row(`落地后前进 ${num(c.distance_hu, 0)} hu`, `0–${num(c.extra_s[1] * 1000, 1)} ms`))
        .join('')
    : note('当前装备或移动方式缺少对应的再跳耗时样本。');
  return `<details class="part data jump"><summary>${icon('info')}可能误差<span>若落地后再跳</span>${icon('down')}</summary>
    ${times}
    ${note(t ? '各行从同一落点起算，不能累加。整条路线的误差未知，未计入总时间或截止判断。' : '路线有跳跃或落差，是否再跳取决于操作。保速率未计入总时间或截止判断。')}
    <button class="link" data-do="jump">查看落速与输入间隔的影响 ${icon('right')}</button></details>`;
}
function jumpStudy(u) {
  const s = u.study;
  const pct = (v) => v.map((x) => num(x, 1)).join('–') + '%';
  const setting = (b) =>
    b.points.map(Number).join(' / ') +
    (b.last_two_hu_ms
      ? `<small class="fall-time">末段 ${b.last_two_hu_ms.map((v) => num(v, 1)).join('–')} ms</small>`
      : '');
  const rates = (title, key, bands) =>
    `<h3>${title}</h3><table class="jump-rates"><thead><tr><th>${key}</th><th>完美连跳</th><th>保速（含恢复）</th></tr></thead>
      <tbody>${bands.map((b) => `<tr><td>${setting(b)}</td><td>${pct(b.perfect_pct)}</td><td>${pct(b.retained_pct)}</td></tr>`).join('')}</tbody></table>`;
  return (
    `<p class="muted">zer0k-z 平地实验，水平速度 ${Number(s.horizontal_hu_s)} hu/s。比例取所列档位的实测范围。末段为落地前最后 2 hu 的理论用时，不代表额外延迟。</p>` +
    rates(
      `固定输入间隔 ${Number(s.fixed_gap_ms)} ms · 每档 ${Number(s.n_per_fall)} 次`,
      '落速 (hu/s)',
      s.by_fall_hu_s
    ) +
    rates(
      `固定落速约 ${Number(s.approx_fall_hu_s)} hu/s · 每档 ${Number(s.n_per_gap)} 次`,
      '跳跃输入间隔 (ms)',
      s.by_gap_ms
    ) +
    note(
      '保速包含完美连跳和恢复水平速度两种情况。后者可能损失跳高。保速率无法换算成路线成功率或时间误差。'
    ) +
    (u.timing
      ? note(
          `耗时差取自 Mirage 专服 Build ${esc(u.timing.build)}，每秒 ${Number(u.timing.tick_hz)} Tick。第二跳指令在接地后 ${u.timing.delay_ticks.map(Number).join('–')} Tick 发出。`
        )
      : '')
  );
}
function header(type) {
  const [tone, title] = {
    model: ['blue', '模拟预测'],
    server: ['mint', '专服实测'],
    preview: ['lilac', '路线预览'],
    missing: ['gold', '未完成'],
  }[type];
  return `<div class="split"><h2>计算结果</h2><span class="status ${tone}"><b></b>${title}</span></div>`;
}
function content(d, s, r) {
  const a = d.answer,
    o = a.observation,
    m = a.model;
  if (!r)
    return (
      header('missing') + deadline(d) + note(state[a.status] || '当前输入没有可用时间。') + routeList(d, s)
    );
  const measured = r.measured,
    preview = r.preview;
  const arrival = d.goal_mode === 'arrive_point';
  const which = arrival ? '到达终点' : measured ? '实际首枪' : '首次可见';
  const ts = measured ? o.shot_s : r.time;
  const type = measured ? 'server' : preview ? 'preview' : 'model';
  const duration = preview ? r.candidate?.predicted_completion_s : d.theoretical_min_s;
  let out = header(type);
  if (m && o && !preview) {
    out += `<div class="seg sources"><button data-view="model" class="${measured ? '' : 'on'}">模拟路线</button><button data-view="server" class="${measured ? 'on' : ''}">专服记录 ${o.successes}/${o.attempts}</button></div>`;
  }
  out += `<div class="hero ${measured ? 'gold' : preview ? 'lilac' : 'mint'}">
    <div class="reading">
      <div><div class="hero-title">${which}</div>
        <div class="bigtime">${num(ts)}<small>s</small>
          <svg class="inkline" aria-hidden="true" viewBox="0 0 164 16" preserveAspectRatio="none"><path d="M3 11 Q52 2 159 6 M13 14 Q84 5 131 10"/></svg>
        </div>
      </div>
      <img src="scribe.webp" alt="" class="scribe">
    </div>
    <div class="metas">
      ${
        measured
          ? `<span>固定起点<b>${o.successes} / ${o.attempts}</b></span><span>控制方向<b>${via(d, r.via)}</b></span>`
          : `<span>${preview ? '候选方向' : '移动距离'}<b>${preview ? via(d, r.via) : num(d.distance_to_goal_hu, 1) + ' <small>hu</small>'}</b></span>
         <span>理论动作耗时<b>${duration != null ? num(duration) + ' <small>s</small>' : '—'}</b></span>`
      }
    </div>
  </div>`;
  if (preview) {
    out +=
      `<button data-view="${levelOf(a)}" class="soft return">${icon('reset')}返回计算结果</button>` +
      note(
        r.forecast
          ? '这是连续模拟的预估时间。地图只显示控制航点，原记录未提供首见坐标。'
          : '当前预览只显示这条候选的路线和时间，完整动作分解属于原推荐。'
      );
    if (r.candidate?.constraints?.length)
      out += note(r.candidate.constraints.map((x) => esc(warnings[x] || x)).join('、'));
  } else {
    out += deadline(d);
    out += `<section class="part moments"><div class="split"><h3>${icon('clock')}关键时刻</h3><small>从起步计时</small></div>
      <div class="events">${events(a, measured)}</div></section>`;
    if (measured) {
      out += `<section class="part"><div class="split"><h3>${icon('shield')}实测依据</h3><button class="link" data-do="evidence">查看详情 ${icon('right')}</button></div>`;
      if (!m) out += note('原控制器没有通过验证。这里显示的是已重复完成的替代走法。');
      out += note(
        o.shot_point
          ? '图上以虚线连接控制航点，不代表逐帧轨迹。金色连线从实际首枪位置指向目标。'
          : '此记录只提供控制航点，没有首枪坐标。图上不推断开枪位置。'
      );
      if (o.perturbations)
        out += row('扰动条件重复通过', o.perturbations.repeatable + ' / ' + o.perturbations.conditions);
      out += row('专服版本', 'Build ' + o.build) + '</section>';
    } else if (o) {
      out += `<button class="evidence-button" data-view="server">${icon('shield')}<span>实测首枪 · ${via(d, o.via)}</span><strong>${sec(o.shot_s)}</strong>${icon('right')}</button>`;
    }
  }
  if (!measured || !m) out += routeList(d, s);
  if (!preview) {
    if (!measured) out += empirical(d) + jumpReference(a.jump_uncertainty);
    const alerts = a.warnings.filter(
      (w) =>
        w !== 'shot_requires_continued_visibility_and_ground_contact' &&
        ['failed_perturbations', 'legacy_controller_protocol'].includes(w) === !!measured
    );
    const terrain = alerts.filter((w) =>
      [
        'drop_down',
        'sharp_turn',
        'jump_up',
        'ladder_climb',
        'crouch_tunnel',
        'unconfirmed_step',
        'unconfirmed_vertical_link',
      ].includes(w)
    );
    const hint = alerts.filter((w) => !terrain.includes(w)).map((w) => esc(warnings[w] || w));
    if (terrain.length) hint.unshift('途经' + terrain.map((w) => esc(warnings[w])).join('、'));
    if (!measured && m.shot_s != null) hint.push('首枪需持续通视、低速且接地');
    if (hint.length) out += note(hint.join('。') + '。');
    if (measured) out += note('记录的是专服扣弹事件，未验证命中。');
  }
  return out;
}

function timeTable(d) {
  let s = `<div class="time-totals">${row('动作时长相加', sec(d.sum_subactions_s))}${row('并行节省', sec(d.parallel_time_saved_s))}${row('理论动作耗时', sec(d.theoretical_min_s))}</div>
    <table><thead><tr><th>动作</th><th>起止时刻 (s)</th><th>时长 (s)</th><th>并行项</th></tr></thead><tbody>`;
  for (const t of d.timeline) {
    s += `<tr><td class="${group(t)}"><b>${esc(label(d, t.node_id))}</b>${t.is_critical_path ? ' *' : ''}</td>
      <td>${num(t.start_s, 4)} – ${num(t.end_s, 4)}</td><td>${num(t.duration_s, 4)}</td><td>${links(d, t.parallel_with)}</td></tr>`;
  }
  return (
    s +
    '</tbody></table>' +
    note(
      '星号表示影响总耗时的关键动作。时间重叠的动作可以同时完成。动作图以动作完成为止，首枪机会还可能需要等待持续就绪。'
    )
  );
}
function timeline(d, r, tail = false) {
  const panel = $('timeline');
  panel.classList.remove('simple');
  if (!d || !r || r.preview || r.measured) {
    panel.classList.add('simple');
    if (r?.measured) {
      const o = d.answer.observation;
      panel.innerHTML = `<div class="split"><h3>${icon('timeline')}专服事件</h3><button class="link" data-do="evidence">实测详情 ${icon('expand')}</button></div>
        <div class="measured-line">${events(d.answer, true)}</div>`;
    } else {
      panel.innerHTML = `<h3>${icon('timeline')}动作时间线</h3><p class="muted">${r?.preview ? '当前处于候选预览。返回计算结果查看推荐路线的动作分解。' : d ? '没有可计算的动作时间线。' : '已修改输入。确认选点后，点击“计算时间”查看动作分解。'}</p>`;
    }
    return;
  }
  const max = Math.max(0.0001, ...d.timeline.map((n) => n.end_s));
  const low = tail ? Math.max(0, max - 0.5) : 0,
    range = max - low;
  const rows = labels
    .map((name, i) => {
      const all = d.timeline.filter((n) => lane(n.node_id) === i && n.duration_s > 0);
      if (!all.length) return '';
      const items = all.filter((n) => n.end_s > low);
      const shown = (n) => (tail ? n.end_s - Math.max(low, n.start_s) : n.duration_s);
      return `<div class="lane ${color[i]}"><span>${name}</span><div class="track">${items
        .map((n) => {
          const start = (100 * Math.max(0, n.start_s - low)) / range,
            width = (100 * shown(n)) / range,
            t = esc(label(d, n.node_id));
          const hint = `${t}  ${num(n.start_s, 4)} – ${num(n.end_s, 4)} s  ·  ${num(n.duration_s, 4)} s`;
          return `<button class="bar" data-do="time" style="--at:${start}%;--len:${width}%" title="${hint}" aria-label="${hint}">${width > 25 ? t + ' · ' + sec(shown(n)) : width > 12 ? t : ''}</button>`;
        })
        .join('')}</div><code>${num(items.reduce((s, n) => s + shown(n), 0))} s</code></div>`;
    })
    .join('');
  panel.innerHTML = `<div class="split"><h3>${icon('timeline')}动作时间线</h3>
       <div class="t-actions"><span>${tail ? '仅统计末段' : '并行节省 <b>' + sec(d.parallel_time_saved_s) + '</b>'}</span>
       ${max > 0.5 ? '<button class="link tail" aria-pressed="' + tail + '">' + (tail ? '返回全程' : '查看末段 0.5 s') + '</button>' : ''}
       <button data-do="time" aria-label="展开动作明细" class="link">明细 ${icon('expand')}</button></div></div>
       ${rows ? `<div class="tracks"><div class="axis">${Array.from({ length: 5 }, (_, i) => `<span>${i || low ? num(low + (range * i) / 4, range < 1 ? 3 : 2) : '0'}${i === 4 ? ' s' : ''}</span>`).join('')}</div>${rows}</div>` : '<p class="muted">已在指定位置，无需移动。</p>'}`;
  const change = panel.querySelector('.tail');
  if (change) change.onclick = () => timeline(d, r, !tail);
}

export class Report {
  constructor(onView) {
    this.onView = onView;
    for (const root of [$('report'), $('timeline'), $('dialogBody')])
      root.addEventListener('click', (e) => {
        const b = e.target.closest('button'),
          d = this.data;
        if (!b || !d) return;
        const key = b.dataset.view;
        if (key != null) {
          $('dialog').close();
          this.render(d, /^\d+$/.test(key) ? Number(key) : key);
        }
        if (b.dataset.do === 'all') modal('全部候选路线', routeList(d, this.selected, true));
        if (b.dataset.do === 'time') modal('动作分解', timeTable(d));
        if (b.dataset.do === 'evidence') modal('专服实测记录', detailEvents(d.answer.observation));
        if (b.dataset.do === 'jump') modal('落地再跳的保速率', jumpStudy(d.answer.jump_uncertainty));
      });
  }
  render(d, select = levelOf(d.answer)) {
    this.data = d;
    this.selected = select;
    const r = routeFor(d, select),
      el = $('report');
    el.innerHTML = content(d, select, r);
    el.scrollTop = 0;
    timeline(d, r);
    $('export').disabled = false;
    $('mobileResult').textContent = r
      ? (r.measured ? '实测首枪 ' : d.goal_mode === 'first_los' ? '首见 ' : '到点 ') + sec(r.time)
      : '查看结果';
    this.onView(r);
  }
  clear(msg = '已修改输入，计算后查看新结果。') {
    this.data = null;
    $('report').innerHTML = `<h2>计算结果</h2><div class="empty"><img src="scribe.webp" alt=""><p>${esc(msg)}</p></div>`;
    $('mobileResult').textContent = '查看结果';
    $('export').disabled = true;
    timeline(null, null);
    this.onView(null);
  }
}
