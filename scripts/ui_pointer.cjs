// Reproduce actual 1366x768 clicks. Inspect the drawn label and submitted
// positions, never use geometry APIs or form setters to place the pins.
const { chromium } = require('playwright-core');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const [base, dir] = process.argv.slice(2);
assert.match(base, /^http:\/\/127\.0\.0\.1:\d+$/);
const checks = {};
async function main() {
  const executablePath =
    process.env.UI_BROWSER || 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe';
  const browser = await chromium.launch({
    headless: true,
    executablePath,
    args: ['--disable-background-networking'],
  });
  try {
    const p = await browser.newPage({ viewport: { width: 1366, height: 768 }, locale: 'zh-CN' });
    const jsErrors = [];
    p.on('pageerror', (e) => jsErrors.push(String(e)));
    p.setDefaultTimeout(15000);
    await p.addInitScript(() => {
      const c = CanvasRenderingContext2D.prototype;
      const original = c.fillText,
        clear = c.clearRect;
      c.clearRect = function (...args) {
        if (this.canvas.id === 'radar') window.losTag = null;
        return clear.apply(this, args);
      };
      c.fillText = function (s, x, y, ...args) {
        if (this.canvas.id === 'radar' && s.startsWith('首见 ')) {
          const r = this.canvas.getBoundingClientRect(),
            half = Math.ceil(this.measureText(s).width / 2 + 9);
          window.losTag = [r.x + x - half, r.y + y - 12.5, r.x + x + half, r.y + y + 11.5];
        }
        return original.call(this, s, x, y, ...args);
      };
    });
    const frame = () =>
      p.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
    const q = (selector) => p.locator(selector);
    const click = (x, y) => p.mouse.click(x, y);
    const run = async (action) => {
      const response = p.waitForResponse((r) => r.url() === base + '/api/calculate');
      await action();
      const r = await response;
      assert.equal(r.status(), 200);
      await q('#export:enabled').waitFor({ state: 'attached' });
      await frame();
      return r.json();
    };
    const snap = async (name) => {
      if (dir) await p.screenshot({ path: path.join(dir, name + '.png'), animations: 'disabled' });
    };
    await run(() => p.goto(base));
    await click(600, 133);
    await frame();
    const hint = await q('#hint').boundingBox();
    checks.hintClear =
      !!hint && (hint.x > 616 || hint.x + hint.width < 584 || hint.y > 149 || hint.y + hint.height < 117);
    await snap('hint');
    await q('#mode [data-key=start]').click();
    await click(525, 311);
    const pair = await run(() => click(844, 494));
    assert.equal(pair.inputs.weapon, 'ak47');
    assert.equal(pair.answer.model.first_los_s, 16.9039);
    const tag = await p.evaluate(() => window.losTag);
    const legend = await q('#legend').boundingBox();
    checks.labelClear =
      !!tag &&
      !!legend &&
      (tag[2] < legend.x ||
        tag[0] > legend.x + legend.width ||
        tag[3] < legend.y ||
        tag[1] > legend.y + legend.height);
    await snap('legend');
    await q('#start').click();
    await q('#search').fill('超市');
    await q('#search').press('Enter');
    await frame();
    checks.enterOnUnique = !(await q('#dialog').isVisible());
    if (!checks.enterOnUnique) await q('#close').click();
    await q('#export:enabled').waitFor({ state: 'attached' });
    await q('#start').click();
    await q('#search').fill('A');
    assert.ok((await q('#choices button').count()) > 1);
    await q('#search').press('Enter');
    checks.ambiguousStaysOpen = await q('#dialog').isVisible();
    await q('#close').click();
    const nuke = () => run(() => q('#level').selectOption('de_nuke'));
    await nuke();
    const stack = async () => {
      await click(714, 355);
      await q('#floor button').first().click();
      await click(714, 355);
      const pair = await run(() => q('#floor button').last().click());
      assert.deepEqual(pair.start_pos.slice(0, 2), pair.end_pos.slice(0, 2));
      assert.ok(pair.start_pos[2] > -520 && pair.end_pos[2] < -520);
      return pair;
    };
    const drag = () =>
      run(async () => {
        await p.mouse.move(714, 355);
        await p.mouse.down();
        await p.mouse.move(707, 277, { steps: 7 });
        await p.mouse.up();
      });
    for (const mode of ['end', 'floor', 'both']) {
      if (mode !== 'end') await run(() => q('#resetExample').click());
      const original = await stack();
      if (mode !== 'end') await q('#height').selectOption('0');
      if (mode !== 'floor') await q('#mode [data-key=end]').click();
      if (mode === 'end') {
        await p.mouse.move(714, 355);
        await p.mouse.down();
        await p.mouse.move(707, 277, { steps: 7 });
        await p.mouse.up();
      }
      let updated;
      if (mode === 'end') {
        updated = await run(() => q('#floor button').last().click());
      } else {
        updated = await drag();
      }
      checks['drag_' + mode] =
        JSON.stringify(updated.start_pos) === JSON.stringify(original.start_pos) &&
        updated.end_pos[2] < -520 &&
        Math.abs(updated.end_pos[1] - original.end_pos[1]) > 600;
      if (mode === 'both') await snap('drag');
    }
    const picked = {};
    // Points chosen visually in the five other maps. Read the UI's hover
    // coordinates before clicking to verify the same points reach V1.
    const pick = async ([x, y]) => {
      await p.mouse.move(x, y);
      const text = await q('#coords').textContent();
      const xyz = Array.from(text.matchAll(/[XYZ] (-?\d+(?:\.\d+)?)/g), (m) => Number(m[1]));
      assert.equal(xyz.length, 3, [x, y, text].join(' '));
      await click(x, y);
      if (await q('#floor').isVisible()) await q('#floor button').first().click();
      return xyz;
    };
    for (const [level, a, b] of [
      ['de_inferno', [644, 318], [642, 208]],
      ['de_dust2', [519, 403], [656, 382]],
      ['de_overpass', [520, 382], [766, 264]],
      ['de_anubis', [629, 210], [642, 300]],
      ['de_ancient', [661, 496], [584, 221]],
    ]) {
      await run(() => q('#level').selectOption(level));
      const src = await pick(a);
      let dst;
      const result = await run(async () => {
        dst = await pick(b);
      });
      const same = (u, v) => u.every((n, i) => Math.abs(n - v[i]) <= 0.050001);
      checks[level] = result.map_name === level && same(src, result.start_pos) && same(dst, result.end_pos);
      const arrival = await run(() => q('#goal [data-key=arrive_point]').click());
      assert.deepEqual(arrival.start_pos, result.start_pos);
      assert.deepEqual(arrival.end_pos, result.end_pos);
      assert.equal(arrival.first_los_s, null);
      assert.ok(arrival.answer.model.arrival_s > 0);
      picked[level] = { src, dst, los: result.first_los_s, arrival: arrival.answer.model.arrival_s };
      await run(() => q('#goal [data-key=first_los]').click());
    }
    checks.noScriptErrors = jsErrors.length === 0;
    const report = { browser: browser.version(), checks, tag, legend, picked, jsErrors };
    if (dir) fs.writeFileSync(path.join(dir, 'pointer.json'), JSON.stringify(report, null, 2) + '\n');
    console.log(JSON.stringify(report));
    await p.goto('about:blank');
    assert.ok(Object.values(checks).every(Boolean), 'Pointer or label regression');
  } finally {
    await browser.close();
  }
}
main().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
