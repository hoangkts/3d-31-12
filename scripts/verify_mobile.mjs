import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';

const require = createRequire('/Volumes/Hoangnt/DEV/3Dapartment/web/package.json');
const { chromium } = require('playwright-core');

const args = process.argv.slice(2);
const urlIdx = args.indexOf('--url');
const baseUrl = urlIdx !== -1 ? args[urlIdx + 1] : 'http://127.0.0.1:4176';
const outDir = path.resolve('/Volumes/Hoangnt/DEV/3Dapartment/renders/d5');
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

function rectsOverlap(a, b) {
  return !(a.right <= b.left + 1 || a.left >= b.right - 1 || a.bottom <= b.top + 1 || a.top >= b.bottom - 1);
}

async function runDesktopCheck() {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  const errors = [];
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
  page.on('pageerror', (e) => errors.push(e.message));

  await page.goto(`${baseUrl}/?shot=0&mood=day&hud=1`, { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => window.__VARDA_READY__ === true, { timeout: 60000 });
  await page.waitForTimeout(350);

  const info = await page.evaluate(() => ({
    dbg: window.__VARDA_DEBUG__(),
    joyMoveDisplay: getComputedStyle(document.getElementById('joy-move')).display,
    joyLookDisplay: getComputedStyle(document.getElementById('joy-look')).display,
    hintDisplay: getComputedStyle(document.querySelector('.controls-hint')).display,
  }));
  const wallEnd = await page.evaluate(() => window.__VARDA_TEST_WALK__(4.5, 2.5, 2.0, 2.5, 60));
  const passWall = wallEnd[0] >= 3.65;
  const beforeMux = await page.evaluate(() => window.__VARDA_DEBUG__().muxarabiYawDeg);
  await page.keyboard.press('KeyM');
  await page.waitForTimeout(750);
  const afterMux = await page.evaluate(() => window.__VARDA_DEBUG__().muxarabiYawDeg);
  const passMux = JSON.stringify(beforeMux) !== JSON.stringify(afterMux);

  console.log(`DESKTOP: errors=${errors.length} isTouch=${info.dbg.isTouch} joyMove=${info.joyMoveDisplay} joyLook=${info.joyLookDisplay} hint=${info.hintDisplay} wallPASS=${passWall} muxPASS=${passMux}`);
  if (errors.length) console.log('DESKTOP_ERRORS:', errors.join('\n'));
  await ctx.close();
}

async function getCenter(page, selector) {
  return page.evaluate((sel) => {
    const r = document.querySelector(sel).getBoundingClientRect();
    return { x: r.left + r.width / 2, y: r.top + r.height / 2, rect: r.toJSON() };
  }, selector);
}

async function runMobilePortraitCheck() {
  const ctx = await browser.newContext({
    viewport: { width: 390, height: 844 },
    deviceScaleFactor: 2,
    isMobile: true,
    hasTouch: true,
  });
  const page = await ctx.newPage();
  const cdp = await ctx.newCDPSession(page);
  const errors = [];
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
  page.on('pageerror', (e) => errors.push(e.message));

  await page.goto(`${baseUrl}/?shot=0&mood=day&hud=1`, { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => window.__VARDA_READY__ === true, { timeout: 60000 });
  await page.waitForTimeout(450);

  const layout = await page.evaluate(() => {
    const tl = document.querySelector('.hud-top-left').getBoundingClientRect().toJSON();
    const tr = document.querySelector('.hud-top-right').getBoundingClientRect().toJSON();
    const jm = document.getElementById('joy-move').getBoundingClientRect().toJSON();
    const jl = document.getElementById('joy-look').getBoundingClientRect().toJSON();
    const sb = document.getElementById('shot-bar').getBoundingClientRect().toJSON();
    const ch = document.querySelector('.controls-hint');
    return {
      dbg: window.__VARDA_DEBUG__(),
      hasTouchHint: Boolean(document.getElementById('touch-hint')),
      controlsHintDisplay: ch ? getComputedStyle(ch).display : 'none',
      joyMoveDisplay: getComputedStyle(document.getElementById('joy-move')).display,
      joyLookDisplay: getComputedStyle(document.getElementById('joy-look')).display,
      tl, tr, jm, jl, sb,
    };
  });

  const topOverlap = rectsOverlap(layout.tl, layout.tr);
  const joyOverlap = rectsOverlap(layout.jm, layout.jl);
  const jmShotOverlap = rectsOverlap(layout.jm, layout.sb);
  const jlShotOverlap = rectsOverlap(layout.jl, layout.sb);

  await page.screenshot({ path: path.join(outDir, 'mobile_portrait.png') });
  console.log(`MOBILE_PORTRAIT: errors=${errors.length} isTouch=${layout.dbg.isTouch} fov=${layout.dbg.fov} hasTouchHint=${layout.hasTouchHint} hint=${layout.controlsHintDisplay} joyMove=${layout.joyMoveDisplay} joyLook=${layout.joyLookDisplay} topOverlap=${topOverlap} joyOverlap=${joyOverlap} jmShotOverlap=${jmShotOverlap} jlShotOverlap=${jlShotOverlap}`);

  // Test 1: Left joystick UP -> moves forward
  const jm = await getCenter(page, '#joy-move');
  const jl = await getCenter(page, '#joy-look');
  const p0 = await page.evaluate(() => window.__VARDA_DEBUG__());
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: jm.x, y: jm.y, id: 1 }] });
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x: jm.x, y: jm.y - 36, id: 1 }] });
  await page.waitForTimeout(450);
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
  await page.waitForTimeout(80);
  const p1 = await page.evaluate(() => window.__VARDA_DEBUG__());
  const movedDist = Math.hypot(p1.camBlenderXY[0] - p0.camBlenderXY[0], p1.camBlenderXY[1] - p0.camBlenderXY[1]);
  console.log(`TEST JOY_MOVE: moved=${movedDist.toFixed(3)}m | PASS=${movedDist > 0.15}`);

  // Test 2: Right joystick RIGHT -> yaw decreases (turn right)
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: jl.x, y: jl.y, id: 2 }] });
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x: jl.x + 36, y: jl.y, id: 2 }] });
  await page.waitForTimeout(450);
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
  await page.waitForTimeout(80);
  const p2 = await page.evaluate(() => window.__VARDA_DEBUG__());
  const dyawR = p2.yaw - p1.yaw;
  console.log(`TEST JOY_LOOK_RIGHT: dyaw=${dyawR.toFixed(3)}rad | PASS=${dyawR < -0.2}`);

  // Test 3: Right joystick UP -> pitch increases (look up)
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: jl.x, y: jl.y, id: 3 }] });
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x: jl.x, y: jl.y - 32, id: 3 }] });
  await page.waitForTimeout(350);
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
  await page.waitForTimeout(80);
  const p3 = await page.evaluate(() => window.__VARDA_DEBUG__());
  const dpitchU = p3.pitch - p2.pitch;
  console.log(`TEST JOY_LOOK_UP: dpitch=${dpitchU.toFixed(3)}rad | PASS=${dpitchU > 0.1}`);

  // Test 4: Simultaneous dual-thumb multi-touch (move forward + look left)
  await cdp.send('Input.dispatchTouchEvent', {
    type: 'touchStart',
    touchPoints: [{ x: jm.x, y: jm.y, id: 10 }, { x: jl.x, y: jl.y, id: 20 }],
  });
  await cdp.send('Input.dispatchTouchEvent', {
    type: 'touchMove',
    touchPoints: [{ x: jm.x, y: jm.y - 36, id: 10 }, { x: jl.x - 36, y: jl.y, id: 20 }],
  });
  await page.waitForTimeout(450);
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
  await page.waitForTimeout(80);
  const p4 = await page.evaluate(() => window.__VARDA_DEBUG__());
  const dualMove = Math.hypot(p4.camBlenderXY[0] - p3.camBlenderXY[0], p4.camBlenderXY[1] - p3.camBlenderXY[1]);
  const dualYaw = p4.yaw - p3.yaw;
  console.log(`TEST DUAL_THUMB: moved=${dualMove.toFixed(3)}m dyaw=${dualYaw.toFixed(3)}rad | PASS=${dualMove > 0.15 && dualYaw > 0.2}`);

  // Menu + Muxarabi + Minimap
  await page.tap('#btn-mobile-menu');
  await page.waitForTimeout(200);
  await page.screenshot({ path: path.join(outDir, 'mobile_menu.png') });
  const beforeMux = await page.evaluate(() => window.__VARDA_DEBUG__().muxarabiYawDeg);
  await page.tap('#btn-muxarabi');
  await page.waitForTimeout(750);
  const afterMux = await page.evaluate(() => window.__VARDA_DEBUG__().muxarabiYawDeg);
  console.log(`TEST MOBILE_MUXARABI: before=${JSON.stringify(beforeMux)} after=${JSON.stringify(afterMux)} | PASS=${JSON.stringify(beforeMux) !== JSON.stringify(afterMux)}`);

  await page.tap('#btn-minimap');
  await page.waitForTimeout(180);
  const mmCheck = await page.evaluate(() => {
    const mm = document.querySelector('.hud-bottom-right').getBoundingClientRect().toJSON();
    const jmR = document.getElementById('joy-move').getBoundingClientRect().toJSON();
    const jlR = document.getElementById('joy-look').getBoundingClientRect().toJSON();
    return { mm, jmR, jlR, collapsed: document.querySelector('.hud-bottom-right').classList.contains('mobile-collapsed') };
  });
  console.log(`TEST MOBILE_MINIMAP: collapsed=${mmCheck.collapsed} ovMove=${rectsOverlap(mmCheck.mm, mmCheck.jmR)} ovLook=${rectsOverlap(mmCheck.mm, mmCheck.jlR)}`);

  if (errors.length) console.log('MOBILE_PORTRAIT_ERRORS:', errors.join('\n'));
  await ctx.close();
}

async function runMobileLandscapeCheck() {
  const ctx = await browser.newContext({
    viewport: { width: 844, height: 390 },
    deviceScaleFactor: 2,
    isMobile: true,
    hasTouch: true,
  });
  const page = await ctx.newPage();
  const errors = [];
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
  page.on('pageerror', (e) => errors.push(e.message));

  await page.goto(`${baseUrl}/?shot=0&mood=day&hud=1`, { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => window.__VARDA_READY__ === true, { timeout: 60000 });
  await page.waitForTimeout(450);

  const l = await page.evaluate(() => ({
    tl: document.querySelector('.hud-top-left').getBoundingClientRect().toJSON(),
    tr: document.querySelector('.hud-top-right').getBoundingClientRect().toJSON(),
    jm: document.getElementById('joy-move').getBoundingClientRect().toJSON(),
    jl: document.getElementById('joy-look').getBoundingClientRect().toJSON(),
    sb: document.getElementById('shot-bar').getBoundingClientRect().toJSON(),
  }));
  await page.screenshot({ path: path.join(outDir, 'mobile_landscape.png') });
  console.log(`MOBILE_LANDSCAPE: errors=${errors.length} topOverlap=${rectsOverlap(l.tl, l.tr)} joyOverlap=${rectsOverlap(l.jm, l.jl)} jmShotOverlap=${rectsOverlap(l.jm, l.sb)} jlShotOverlap=${rectsOverlap(l.jl, l.sb)}`);
  if (errors.length) console.log('MOBILE_LANDSCAPE_ERRORS:', errors.join('\n'));
  await ctx.close();
}

await runDesktopCheck();
await runMobilePortraitCheck();
await runMobileLandscapeCheck();
await browser.close();
