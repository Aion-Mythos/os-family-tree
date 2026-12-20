// Screenshots: node shots.js <file> <tag> [--data real|3x]
// Writes <scratch>/<tag>-<device>-<theme>-<renderer>-<zoom>.png for fit / mid / in around the Debian family.
const {chromium} = require('playwright');
const SC = '/tmp/claude-0/s/604653066988/scratchpad/ui-graph';
const file = process.argv[2], tag = process.argv[3];
const only = process.argv.includes('--only') ? process.argv[process.argv.indexOf('--only') + 1] : '';
(async () => {
  const browser = await chromium.launch();
  for (const dev of ['desktop', 'phone']) for (const theme of ['dark', 'light']) for (const rend of ['gl', 'canvas']) {
    if (only && !(dev + '-' + theme + '-' + rend).includes(only)) continue;
    const ctx = await browser.newContext(dev === 'phone' ? {viewport: {width: 390, height: 844}, deviceScaleFactor: 2, isMobile: true, hasTouch: true, colorScheme: theme} : {viewport: {width: 1440, height: 900}, colorScheme: theme});
    const page = await ctx.newPage(); const errs = [];
    page.on('pageerror', e => errs.push(String(e)));
    await page.addInitScript(t => { try { localStorage.setItem('osft-theme', t); localStorage.setItem('osft.hintClosed', '1'); } catch {} }, theme);
    await page.goto(`http://localhost:8771/${file}${rend === 'canvas' ? '?renderer=canvas' : ''}`);
    await page.waitForFunction(() => window.__tree);
    await page.evaluate(() => { const o = document.getElementById('overview'); if (o && !o.hidden) document.getElementById('ovAll').click(); });
    await page.waitForTimeout(500);
    const shot = async z => { await page.waitForTimeout(450); await page.screenshot({path: `${SC}/${tag}-${dev}-${theme}-${rend}-${z}.png`}); };
    await page.keyboard.press('0'); await shot('fit');
    const vp = page.viewportSize();
    const target = async (kt, wx, wy) => {
      for (let i = 0; i < 60; i++) {
        const v = await page.evaluate(() => window.__tree.view);
        const sx = (wx - v.vx) * v.k, sy = (wy - v.vy) * v.k;
        if (Math.abs(Math.log(v.k / kt)) < 0.1) break;
        await page.mouse.move(Math.max(5, Math.min(vp.width - 5, sx)), Math.max(70, Math.min(vp.height - 5, sy)));
        await page.mouse.wheel(0, v.k > kt ? 60 : -60); await page.waitForTimeout(30);
      }
    };
    // fixed views (world centre + zoom) so before and after match: the Debian/Ubuntu area at three zooms
    const go = async (x, y, kz) => { await page.evaluate(([x, y, kz]) => window.__tree.go ? window.__tree.go(x, y, kz) : 0, [x, y, kz]); };
    const hasGo = await page.evaluate(() => !!window.__tree.go);
    if (hasGo) {
      const kk = dev === 'phone' ? [0.05, 0.14, 0.45, 1.0] : [0.045, 0.12, 0.4, 0.9];
      await go(12900, 17000, kk[0]); await shot('mid');
      await go(12900, 15000, kk[1]); await shot('mid2');
      await go(13200, 15500, kk[2]); await shot('in');
      await go(13200, 15500, kk[3]); await shot('deep');
    } else {
      const target = async (kt, wx, wy) => {
        for (let i = 0; i < 80; i++) {
          const v = await page.evaluate(() => window.__tree.view);
          const sx = (wx - v.vx) * v.k, sy = (wy - v.vy) * v.k;
          if (Math.abs(Math.log(v.k / kt)) < 0.1) break;
          await page.mouse.move(Math.max(5, Math.min(vp.width - 5, sx)), Math.max(70, Math.min(vp.height - 5, sy)));
          await page.mouse.wheel(0, v.k > kt ? 60 : -60); await page.waitForTimeout(30);
        }
      };
      const kk = dev === 'phone' ? [0.05, 0.14, 0.45, 1.0] : [0.045, 0.12, 0.4, 0.9];
      await target(kk[0], 12900, 17000); await shot('mid'); await target(kk[1], 12900, 15000); await shot('mid2');
      await target(kk[2], 13200, 15500); await shot('in'); await target(kk[3], 13200, 15500); await shot('deep');
    }
    console.log(dev, theme, rend, errs.length ? errs : 'ok');
    await ctx.close();
  }
  await browser.close();
})();
