// Performance harness for web3/app.html.
//   node perf.js [--data real|3x] [--renderer gl|canvas] [--device desktop|phone] [--file app.html] [--json out.json]
// Serves nothing itself: start `python3 -m http.server 8771` in web3/ first. The 3x data file comes from synth.py
// and is injected by intercepting the data.json request, so web3/data.json is never touched.
const {chromium} = require('playwright');
const fs = require('fs');
const arg = (k, d) => { const i = process.argv.indexOf('--' + k); return i > 0 ? process.argv[i + 1] : d; };
const data = arg('data', 'real'), rend = arg('renderer', 'gl'), dev = arg('device', 'desktop'), file = arg('file', 'app.html');
const synth = arg('synth', '/tmp/claude-0/s/604653066988/scratchpad/ui-graph/data3x.json');
const base = arg('base', 'http://localhost:8771/');
const out = arg('json', '');
const stats = a => { const s = [...a].sort((x, y) => x - y); const n = s.length; return n ? {n, mean: +(s.reduce((x, y) => x + y, 0) / n).toFixed(1), p50: +s[n >> 1].toFixed(1), p95: +s[Math.min(n - 1, Math.floor(n * .95))].toFixed(1), max: +s[n - 1].toFixed(1)} : {n: 0}; };

(async () => {
  const browser = await chromium.launch({args: ['--enable-precise-memory-info', '--js-flags=--expose-gc']});
  const phone = dev === 'phone';
  const ctx = await browser.newContext(phone ? {viewport: {width: 390, height: 844}, deviceScaleFactor: 2, isMobile: true, hasTouch: true} : {viewport: {width: 1440, height: 900}});
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(String(e)));
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
  if (data !== 'real') await page.route('**/data.json', r => r.fulfill({path: synth, contentType: 'application/json'}));
  const res = {data, renderer: rend, device: dev, file};
  const t0 = Date.now();
  await page.goto(base + file + (rend === 'canvas' ? '?renderer=canvas' : ''), {waitUntil: 'commit'});
  await page.waitForFunction(() => window.__tree, null, {timeout: 120000});
  res.loadMs = await page.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(Math.round(performance.now()))))));
  res.wallLoadMs = Date.now() - t0;
  res.renderer_kind = await page.evaluate(() => document.documentElement.dataset.renderer);
  res.nodes = await page.evaluate(() => window.__tree.nodes);
  if (phone) await page.evaluate(() => { const o = document.getElementById('overview'); if (o && !o.hidden) document.getElementById('ovAll').click(); });
  await page.waitForTimeout(400);
  const cdp = await ctx.newCDPSession(page);
  await cdp.send('Performance.enable');
  const heap = async () => { await cdp.send('HeapProfiler.collectGarbage'); const m = (await cdp.send('Performance.getMetrics')).metrics; return +(m.find(x => x.name === 'JSHeapUsedSize').value / 1048576).toFixed(1); };
  res.heapMB = await heap();

  // rAF sampler
  await page.evaluate(() => { window.__fr = []; let l = performance.now(); const f = t => { window.__fr.push(t - l); l = t; window.__frq = requestAnimationFrame(f); }; window.__frStart = () => { window.__fr = []; l = performance.now(); cancelAnimationFrame(window.__frq); window.__frq = requestAnimationFrame(f); }; window.__frStop = () => { cancelAnimationFrame(window.__frq); return window.__fr.slice(1); }; });
  const vp = page.viewportSize(), cx = vp.width / 2, cy = vp.height / 2 + 30;
  const view = () => page.evaluate(() => { const v = window.__tree.view; return {k: +v.k.toFixed(3)}; });
  const setK = async target => { // wheel to a zoom level
    for (let i = 0; i < 40; i++) { const k = (await view()).k; if (Math.abs(Math.log(k / target)) < 0.12) break; await page.mouse.move(cx, cy); await page.mouse.wheel(0, k > target ? 120 : -120); await page.waitForTimeout(40); }
  };
  const pan = async () => { await page.mouse.move(cx, cy); await page.mouse.down(); for (let i = 0; i < 60; i++) { await page.mouse.move(cx + (i % 30) * 6 * (i < 30 ? 1 : -1), cy + (i % 30) * 3 * (i < 30 ? 1 : -1)); } await page.mouse.up(); };
  const zoom = async () => { await page.mouse.move(cx, cy); for (let i = 0; i < 12; i++) await page.mouse.wheel(0, -100); for (let i = 0; i < 12; i++) await page.mouse.wheel(0, 100); };
  res.frames = {};
  for (const [label, kk] of [['fit', 0], ['mid', 0.35], ['in', 1.4]]) {
    if (kk === 0) await page.keyboard.press('0'); else await setK(kk);
    await page.waitForTimeout(250);
    await page.evaluate(() => window.__frStart());
    await pan(); await zoom();
    await page.waitForTimeout(150);
    res.frames[label] = stats(await page.evaluate(() => window.__frStop()));
  }
  await page.keyboard.press('0'); await page.waitForTimeout(200);

  // search latency: input event to suggestions visible
  const lat = [];
  for (const s of ['deb', 'ubu', 'windows', 'bsd', 'linux', 'x', 'plan 9', '1995']) {
    lat.push(await page.evaluate(s => new Promise(res => {
      const q = document.getElementById('q'), sg = document.getElementById('sugg');
      sg.hidden = true; q.value = ''; const t = performance.now();
      const mo = new MutationObserver(() => { if (!sg.hidden && sg.children.length) { mo.disconnect(); res(performance.now() - t); } });
      mo.observe(sg, {childList: true, attributes: true});
      q.value = s; q.dispatchEvent(new Event('input'));
      setTimeout(() => { mo.disconnect(); res(-1); }, 8000);
    }), s));
    await page.evaluate(() => { const q = document.getElementById('q'); q.value = ''; document.getElementById('sugg').hidden = true; });
  }
  res.searchMs = stats(lat.filter(x => x >= 0));
  // typing burst: 8 keystrokes without waiting
  res.searchBurstMs = await page.evaluate(async () => {
    const q = document.getElementById('q'), sg = document.getElementById('sugg'); q.value = '';
    const t = performance.now(); let s = '', last = t;
    const mo = new MutationObserver(() => { last = performance.now(); }); mo.observe(sg, {childList: true});
    for (const c of 'slackware') { s += c; q.value = s; q.dispatchEvent(new Event('input')); await new Promise(r => setTimeout(r, 0)); }
    const ty = performance.now() - t;
    await new Promise(r => setTimeout(r, 700)); mo.disconnect();
    q.value = ''; sg.hidden = true; return {typingMs: Math.round(ty), lastResultMs: Math.round(last - t)};
  });

  // filter toggles: click to the frame after the repaint
  await page.click('#filtersBtn');
  await page.waitForTimeout(200);
  const fl = [];
  for (const sel of ['[data-status="dormant"]', '[data-status="dormant"]', '[data-fam="linux"]', '[data-fam="linux"]', '#crossBtn', '#crossBtn', '[data-kind="eco"]', '[data-kind="eco"]']) {
    fl.push(await page.evaluate(sel => new Promise(res => {
      const b = document.querySelector(sel); if (!b) return res(-1);
      const t = performance.now(); b.click();
      requestAnimationFrame(() => requestAnimationFrame(() => res(performance.now() - t)));
    }), sel));
    await page.waitForTimeout(80);
  }
  res.filterMs = stats(fl.filter(x => x >= 0));
  await page.keyboard.press('Escape');
  res.heapEndMB = await heap();
  res.errors = errors;
  console.log(JSON.stringify(res));
  if (out) fs.writeFileSync(out, JSON.stringify(res, null, 1));
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
