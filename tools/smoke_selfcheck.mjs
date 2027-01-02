import { createRequire } from 'module';
const require = createRequire(import.meta.url);
const { chromium } = require('playwright');
import { execSync } from 'child_process';
const cwd = process.cwd();
const b = await chromium.launch({ headless: true, executablePath: '/usr/local/bin/chromium', args: ['--no-sandbox','--disable-gpu','--allow-file-access-from-files'] });
const p = await b.newPage(); const errs = []; p.on('pageerror', e => errs.push(String(e)));
await p.goto('file://' + cwd + '/霜迹.html');
try { await p.waitForFunction(() => !!window.__SHUANGJI_ONE_BIG_MODEL__ || (window.__SHUANGJI_HEADLESS_STATUS__ && window.__SHUANGJI_HEADLESS_STATUS__().models > 0), null, { timeout: 120000 }); } catch(e) { await p.waitForTimeout(2500); }
await p.waitForTimeout(800);
await p.click('#offlineSelfCheckBtn');
try { await p.waitForFunction(() => /(\d+)\/(\d+) 通过/.test((document.querySelector('#offlineSelfCheckResult') && document.querySelector('#offlineSelfCheckResult').textContent) || ''), null, { timeout: 60000 }); } catch(e) { await p.waitForTimeout(8500); }
const out = await p.locator('#offlineSelfCheckResult').innerText();
console.log(out); console.log('pageerrors', errs.length);
await b.close();
process.exit(/8\/8 通过/.test(out) && errs.length === 0 ? 0 : 1);
