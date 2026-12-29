// Optional release check. Run this against an isolated instance of the local UI.
// No web sites, game processes or user browser profile are involved.
const { chromium } = require('playwright-core');
const path = require('node:path'),
  fs = require('node:fs'),
  assert = require('node:assert/strict');
const root = path.join(__dirname, '..');
const base = process.argv[2];
assert.match(base, /^http:\/\/127\.0\.0\.1:\d+$/);
const screenshots = process.argv[3];
const history = JSON.parse(fs.readFileSync(path.join(root, 'tests/fixtures/after.json'), 'utf8')).queries;
const executablePath =
  process.env.UI_BROWSER ||
  [
    'C:/Program Files/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  ].find((p) => fs.existsSync(p));
async function verify() {
  const browser = await chromium.launch({
    executablePath,
    headless: true,
    args: ['--no-first-run', '--disable-sync', '--disable-background-networking'],
  });
  try {
    const page = await browser.newPage({
      viewport: { width: 1440, height: 900 },
      acceptDownloads: true,
      locale: 'zh-CN',
    });
    page.setDefaultTimeout(20000);
    const errors = [],
      visited = [],
      results = [];
    page.on('pageerror', (e) => errors.push(String(e)));
    page.on('request', (r) => {
      if (r.url().startsWith('http')) visited.push(new URL(r.url()).origin);
    });
    const q = (sel) => page.locator(sel),
      click = (sel) => q(sel).click(),
      change = (sel, value) => q(sel).selectOption(value),
      fill = (sel, value) => q(sel).fill(String(value));
    const settle = () =>
      page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
    const grab = async (name) => {
      if (screenshots) {
        await settle();
        await page.screenshot({ path: path.join(screenshots, name + '.png'), animations: 'disabled' });
      }
    };
    const finish = async (f) => {
      const wait = page.waitForResponse((r) => r.url() === base + '/api/calculate');
      await f();
      const res = await wait,
        d = await res.json();
      assert.equal(res.status(), 200, JSON.stringify(d).slice(0, 260));
      await q('#export:enabled').waitFor({ state: 'attached' });
      await settle();
      return d;
    };
    const go = () => finish(() => click('#calculate'));
    const level = (id) => finish(() => change('#level', id));
    const pick = (role, key) =>
      finish(async () => {
        await click('#' + role);
        await click('#choices button[data-name="' + key + '"]');
      });
    const box = () => q('#radar').boundingBox();
    const pos = async (map, point, zoom = 1) => {
      const data = await (await page.request.get(base + '/api/maps/' + map)).json();
      const pts = data.faces.flatMap((r) => r.slice(2));
      const xs = pts.map((p) => p[0]),
        ys = pts.map((p) => p[1]);
      const l = Math.min(...xs),
        r = Math.max(...xs),
        lo = Math.min(...ys),
        hi = Math.max(...ys);
      const { x, y, width, height } = await box();
      const k = zoom * Math.min((width - 54) / (r - l), (height - 124) / (hi - lo));
      return [
        x + width / 2 + (point[0] - (l + r) / 2) * k,
        y + height / 2 + 3 - (point[1] - (hi + lo) / 2) * k,
      ];
    };
    const raw = await finish(() => page.goto(base));
    assert.equal(raw.map_name, 'de_mirage');
    await grab('mirage');
    const initial = await box();
    await click('.tail');
    await grab('last-half-second');
    assert.equal(await q('.tail').getAttribute('aria-pressed'), 'true');
    await click('[data-do=time].link');
    assert.match(await q('#dialogBody').innerText(), /反向急停/);
    await click('#close');
    await click('#report .route-row >> nth=1');
    assert.match(await q('#report').innerText(), /路线预览/);
    assert.equal(await q('#report .jump').count(), 0);
    assert.deepEqual(await box(), initial);
    await click('.return');
    await change('#weapon', 'awp');
    assert.deepEqual(await box(), initial);
    assert.equal(await q('#export').isDisabled(), true);
    await change('#posture', 'scoped');
    await fill('#yaw', 90);
    await change('#speed', 'forward');
    await fill('#velocity', 164);
    await change('#stop', 'natural_release');
    await click('#more summary');
    await fill('#pitch', 25);
    await fill('#deadline', 17);
    await fill('#reload', 0.8);
    const scoped = await go();
    assert.deepEqual(scoped.inputs.vel, [0, 164, 0]);
    assert.equal(scoped.inputs.pitch, 25);
    assert.equal(scoped.inputs.reload_remaining_s, 0.8);
    assert.equal(scoped.inputs.stop_mode, 'natural_release');
    assert.equal(scoped.inputs.posture, 'scoped');
    assert.equal(scoped.answer.observation, null);
    await fill('#velocity', 250);
    await fill('#yaw', -75);
    const atLimit = await go();
    assert.ok(Math.abs(Math.hypot(...atLimit.inputs.vel) - 250) < 1e-10);
    assert.ok(atLimit.inputs.vel[0] > 0 && atLimit.inputs.vel[1] < 0);
    await finish(() => click('#resetExample'));

    // Choose two real floor points, test drag and right-click after zoom, then change yaw.
    const src = [-1568.9, -1696, -263],
      target = [-424, -695.1, -266];
    const clickOn = async (p) => page.mouse.click(...(await pos('de_mirage', p)));
    await clickOn(src);
    assert.equal(await q('#mode .on').getAttribute('data-key'), 'end');
    const pair = await finish(() => clickOn(target));
    assert.ok(Math.hypot(...pair.start_pos.map((v, i) => v - src[i])) < 12);
    assert.ok(Math.hypot(...pair.end_pos.map((v, i) => v - target[i])) < 12);
    assert.equal(pair.answer.observation, null);
    await click('#zoomIn');
    await settle();
    const a = await pos('de_mirage', pair.start_pos, 1.28);
    const b = await pos('de_mirage', [-2032.7, -595, -164], 1.28);
    const drag = await finish(async () => {
      await page.mouse.move(...a);
      await page.mouse.down();
      await page.mouse.move(...b, { steps: 6 });
      await page.mouse.up();
    });
    assert.ok(Math.abs(drag.start_pos[0] + 2032.7) < 9);
    const right = await finish(async () =>
      page.mouse.click(...(await pos('de_mirage', [-370.8, -1888, -171.6], 1.28)), { button: 'right' })
    );
    assert.ok(Math.abs(right.end_pos[1] + 1888) < 9);
    await click('#fit');
    await click('#pickYaw');
    await settle();
    const [x, y] = await pos('de_mirage', right.start_pos);
    await page.mouse.click(x, y - 97);
    assert.ok(Math.abs(Number(await q('#yaw').inputValue()) - 90) <= 1);
    await click('#layers');
    await click('#mesh');
    await click('#showRay');
    await click('#layers');
    await go();
    assert.ok(!(await q('#legend .ray').count()));
    await click('#layers');
    await click('#mesh');
    await click('#showRay');
    await click('#layers');
    await change('#speed', 'custom');
    await fill('#vx', 200);
    await fill('#vy', 200);
    await click('#calculate');
    assert.match(await q('#formError').innerText(), /250/);
    await fill('#vy', -40);
    const custom = await go();
    assert.deepEqual(custom.inputs.vel, [200, -40, 0]);
    const arrived = await finish(() => click('#goal [data-key=arrive_point]'));
    assert.equal(arrived.first_los_s, null);
    assert.ok(arrived.answer.model.arrival_s > 0);
    assert.equal(await q('#legend .ray').count(), 0);
    const dl = page.waitForEvent('download');
    await click('#export');
    const saved = JSON.parse(fs.readFileSync(await (await dl).path(), 'utf8'));
    assert.deepEqual(saved, arrived);
    const preserved = await level('de_nuke');
    assert.deepEqual(preserved.inputs.vel, [200, -40, 0]);
    assert.equal(preserved.goal_mode, 'arrive_point');
    const nuke = await finish(() => click('#resetExample'));
    assert.equal(nuke.answer.observation.trial, 'J010');
    await click('.sources [data-view=server]');
    assert.equal(await q('#report .jump').count(), 0);
    assert.match(await q('#report .hero').innerText(), /11\.813/);
    const n = await pos('de_nuke', [693.9, -825.6]);
    await page.mouse.click(...n);
    assert.ok((await q('#floor button').count()) >= 2);
    await grab('nuke-layers');
    await click('#floor button >> nth=0');
    const upper = await go();
    assert.ok(upper.start_pos[2] > -520);
    await change('#height', '0');
    await click('#mode [data-key=start]');
    await page.mouse.click(...n);
    if (await q('#floor').isVisible()) await click('#floor button >> nth=0');
    const lower = await go();
    assert.ok(lower.start_pos[2] < -520);
    assert.deepEqual(upper.start_pos.slice(0, 2), lower.start_pos.slice(0, 2));
    await pick('start', 'Silo');
    await click('#swap');
    assert.match(await q('#toast').innerText(), /单向/);
    console.log('Map selection, upper/lower surface Z, camera, flags, velocity and export passed.');

    let selectedLevel = null;
    for (const t of history) {
      if (t.map_name !== selectedLevel) {
        selectedLevel = t.map_name;
        const sample = await level(selectedLevel);
        assert.equal(sample.map_name, selectedLevel);
        console.log('Checking', selectedLevel);
      }
      await pick('start', t.start);
      const d = await pick('end', t.end);
      assert.equal(d.inputs.start, t.start);
      assert.equal(d.inputs.end, t.end);
      assert.equal(d.route_via, t.via);
      assert.equal(d.theoretical_min_s, t.theory);
      assert.equal(d.first_los_s, t.los);
      assert.equal(d.answer.status, t.result);
      assert.equal(d.answer.observation?.trial ?? null, t.trial);
      assert.equal(d.answer.observation?.shot_s ?? null, t.shot);
      const possibleJump = Boolean(d.answer.model && (d.num_jumps || d.num_drops));
      assert.equal(Boolean(d.answer.jump_uncertainty), possibleJump);
      assert.equal(await q('#report .jump').count(), Number(possibleJump));
      const expected = d.answer.model?.first_los_s ?? t.shot;
      assert.equal(await q('.bigtime').evaluate((n) => n.firstChild.nodeValue), expected.toFixed(3));
      assert.deepEqual(await box(), initial);
      const timing = await page.evaluate((url) => {
        const request = performance.getEntriesByName(url).at(-1);
        return {
          http_ms: +request.duration.toFixed(2),
          checked_ms: +(performance.now() - request.startTime).toFixed(2),
        };
      }, base + '/api/calculate');
      results.push({
        level: t.map_name,
        start: t.start,
        end: t.end,
        status: d.answer.status,
        kernel_ms: d.calc_latency_ms,
        ...timing,
      });
    }
    assert.equal(results.length, 42);
    assert.equal(results.filter((r) => r.status === 'measured_alternative').length, 4);
    await level('de_mirage');
    await pick('start', 'Apartments');
    const jump = await pick('end', 'Jungle');
    const jumpData = jump.answer.jump_uncertainty;
    assert.equal(jumpData.included_in_total, false);
    assert.equal(jumpData.route_error_s, null);
    assert.deepEqual(jumpData.timing.crossings[3].extra_s, [0, 7 / 64]);
    await click('.jump summary');
    await q('.jump .link').scrollIntoViewIfNeeded();
    const hint = await q('.jump').innerText();
    assert.match(hint, /64 hu\s+0–109\.4 ms/);
    assert.match(hint, /未计入/);
    assert.equal(await q('.jump .kv').count(), 5);
    await grab('jump-time');
    await click('[data-do=jump]');
    const studyText = await q('#dialogBody').innerText();
    assert.match(studyText, /72\.9–74\.1%/);
    assert.match(studyText, /末段 12\.9–21\.9 ms/);
    assert.equal(await q('#dialogBody .fall-time').count(), 4);
    assert.match(studyText, /0\.0–20\.5%/);
    assert.equal(await q('#dialogBody table tbody tr').count(), 7);
    await grab('jump-study');
    await page.setViewportSize({ width: 390, height: 844 });
    await settle();
    assert.ok(await q('#dialogBody').evaluate((n) => n.scrollWidth === n.clientWidth));
    await grab('jump-narrow');
    await page.setViewportSize({ width: 1440, height: 900 });
    await settle();
    await click('#close');
    const download = page.waitForEvent('download');
    await click('#export');
    assert.deepEqual(JSON.parse(fs.readFileSync(await (await download).path(), 'utf8')), jump);
    await click('#report .route-row >> nth=1');
    assert.equal(await q('#report .jump').count(), 0);
    await click('.return');
    assert.equal(await q('#report .jump').count(), 1);
    await pick('end', 'Ladder');
    assert.equal(await q('#report .jump').count(), 1);
    await click('.sources [data-view=server]');
    assert.equal(await q('#report .jump').count(), 0);
    await click('.sources [data-view=model]');
    assert.equal(await q('#report .jump').count(), 1);
    await pick('end', 'Jungle');
    await change('#weapon', 'm4a1_silencer');
    const other = await go();
    assert.equal(other.answer.jump_uncertainty.timing, null);
    await click('.jump summary');
    assert.match(await q('.jump').innerText(), /缺少对应/);
    assert.equal(await q('.jump .kv').count(), 0);
    await finish(() => click('#resetExample'));
    await pick('start', 'Stairs');
    await pick('end', 'BombsiteB');
    await click('#more summary');
    await fill('#deadline', 17.6);
    const mirror = await go();
    assert.equal(mirror.answer.deadline.slack_s, 0.084375);
    assert.match(await q('#report').innerText(), /30 \/ 48/);
    await grab('stairs-verified');
    await fill('#yaw', 15);
    const none = await go();
    assert.equal(none.answer.observation, null);
    await finish(() => click('#resetExample'));
    await change('#action', 'hold_angle');
    const hold = await go();
    assert.equal(hold.answer.status, 'no_los');
    assert.equal(await q('.bigtime').count(), 0);
    await finish(() => click('#resetExample'));
    await page.setViewportSize({ width: 390, height: 844 });
    await settle();
    await grab('narrow');
    await click('.mobile-nav [data-page=fields]');
    await change('#weapon', 'knife');
    const knife = await go();
    assert.equal(knife.answer.model.shot_s, null);
    await click('#toReport');
    assert.equal(await q('#report').isVisible(), true);
    await click('#help');
    await q('#dialogBody').getByText('在地图上选点').waitFor();
    await click('#close');
    assert.deepEqual([...new Set(visited)], [base]);
    assert.deepEqual(errors, []);
    if (screenshots)
      fs.writeFileSync(
        path.join(screenshots, 'checks.json'),
        JSON.stringify({ browser: browser.version(), pairs: results, errors }, null, 2) + '\n'
      );
    console.log(
      JSON.stringify({
        pairs: results.length,
        origins: [...new Set(visited)],
        jsErrors: errors.length,
        checks: 'passed',
      })
    );
    await page.goto('about:blank');
  } finally {
    await browser.close();
  }
}
verify().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
