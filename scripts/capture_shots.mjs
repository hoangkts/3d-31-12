import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';

const require = createRequire('/Volumes/Hoangnt/DEV/3Dapartment/web/package.json');
const { chromium } = require('playwright-core');

const args = process.argv.slice(2);
const outArgIdx = args.indexOf('--out');
const outDir = outArgIdx !== -1 ? path.resolve(args[outArgIdx + 1]) : path.resolve('/Volumes/Hoangnt/DEV/3Dapartment/renders/final');
const urlArgIdx = args.indexOf('--url');
const baseUrl = urlArgIdx !== -1 ? args[urlArgIdx + 1] : 'http://localhost:5173';
const doTests = args.includes('--verify');

fs.mkdirSync(outDir, { recursive: true });

const browser = await chromium.launch({
  executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  headless: true,
  args: [
    '--use-gl=angle',
    '--use-angle=metal',
    '--enable-unsafe-swiftshader',
    '--ignore-gpu-blocklist',
    '--no-sandbox',
    '--disable-dev-shm-usage',
  ],
});

const context = await browser.newContext({ viewport: { width: 1200, height: 800 }, deviceScaleFactor: 1 });
const page = await context.newPage();

const errors = [];
page.on('console', (msg) => {
  if (msg.type() === 'error') errors.push(msg.text());
});
page.on('pageerror', (err) => errors.push(err.message));

await page.goto(`${baseUrl}/?shot=0&mood=day&hud=0`, { waitUntil: 'domcontentloaded' });
await page.waitForFunction(() => window.__VARDA_READY__ === true, { timeout: 60000 });
await page.waitForTimeout(700);

// 1. All 7 photo-matching shots in DAY mode
for (let i = 0; i < 7; i++) {
  await page.evaluate((s) => window.__VARDA_SET_STATE__(s, 'day'), i);
  await page.waitForTimeout(250);
  const fpath = path.join(outDir, `shot${i}.png`);
  await page.screenshot({ path: fpath });
  console.log(`CAPTURED shot${i}.png (${(fs.statSync(fpath).size / 1024).toFixed(1)} KB)`);
}

// 2. Dusk & Night showcase captures on hero shots 0, 1, 4
for (const mood of ['dusk', 'night']) {
  for (const s of [0, 1, 4]) {
    await page.evaluate(({ s, m }) => window.__VARDA_SET_STATE__(s, m), { s, m: mood });
    await page.waitForTimeout(280);
    const fname = `shot${s}_${mood}.png`;
    const fpath = path.join(outDir, fname);
    await page.screenshot({ path: fpath });
    console.log(`CAPTURED ${fname} (${(fs.statSync(fpath).size / 1024).toFixed(1)} KB)`);
  }
}

// 3. HUD preview (Day mode, shot 0)
await page.goto(`${baseUrl}/?shot=0&mood=day&hud=1`, { waitUntil: 'domcontentloaded' });
await page.waitForFunction(() => window.__VARDA_READY__ === true, { timeout: 60000 });
await page.waitForTimeout(450);
await page.screenshot({ path: path.join(outDir, 'hud_preview.png') });
console.log('CAPTURED hud_preview.png');

// 4. Interactive verification: wall collision, muxarabi [M] toggle, render frame time
if (doTests) {
  const wallEnd = await page.evaluate(() => window.__VARDA_TEST_WALK__(4.5, 2.5, 2.0, 2.5, 60));
  const passWall = wallEnd[0] >= 3.65;
  console.log(`TEST WALL_COLLISION: start=(4.5,2.5) -> end=(${wallEnd[0].toFixed(2)},${wallEnd[1].toFixed(2)}) | PASS=${passWall}`);

  const beforeMux = await page.evaluate(() => window.__VARDA_DEBUG__().muxarabiYawDeg);
  await page.keyboard.press('KeyM');
  await page.waitForTimeout(750);
  const afterMux = await page.evaluate(() => window.__VARDA_DEBUG__().muxarabiYawDeg);
  const passMux = JSON.stringify(beforeMux) !== JSON.stringify(afterMux);
  console.log(`TEST MUXARABI_TOGGLE: before=${JSON.stringify(beforeMux)} -> after=${JSON.stringify(afterMux)} | PASS=${passMux}`);

  const fpsInfo = await page.evaluate(() => new Promise((res) => {
    let n = 0; const t0 = performance.now();
    function tick() {
      n++;
      if (n >= 20) {
        const ms = (performance.now() - t0) / n;
        res({ avgFrameMs: ms.toFixed(1), estFps: (1000 / ms).toFixed(0) });
      } else requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
  }));
  console.log(`PERF: avgFrameMs=${fpsInfo.avgFrameMs}ms (~${fpsInfo.estFps} FPS)`);
}

await browser.close();
console.log(`CONSOLE_ERRORS=${errors.length}`);
if (errors.length) console.log(errors.join('\n'));
