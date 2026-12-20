// Takes desktop and mobile screenshots of key pages and checks for horizontal overflow on mobile.
// Usage: node scripts/screenshots.mjs http://localhost:4321 out-dir
import { chromium } from 'playwright';
const base = process.argv[2] || 'http://localhost:4321';
const out = process.argv[3] || 'screenshots';
const paths = ['/', '/latest/', '/opportunities/', '/category/critical-minerals/', '/editorial-policy/', '/search/'];
const article = process.argv[4];
if (article) paths.push(article);
const browser = await chromium.launch();
let failed = 0;
for (const [name, viewport] of [['desktop', { width: 1366, height: 900 }], ['mobile', { width: 390, height: 844 }]]) {
  const page = await browser.newPage({ viewport });
  for (const p of paths) {
    const res = await page.goto(base + p, { waitUntil: 'networkidle' });
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    const file = `${out}/${name}${p.replace(/\//g, '_') || '_home'}.png`;
    await page.screenshot({ path: file, fullPage: true });
    const ok = res && res.status() === 200 && overflow <= 1;
    if (!ok) failed++;
    console.log(`${name} ${p} status=${res?.status()} overflow=${overflow}px ${ok ? 'ok' : 'FAIL'}`);
  }
  await page.close();
}
await browser.close();
process.exit(failed ? 1 : 0);
