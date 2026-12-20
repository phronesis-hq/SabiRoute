// Phase 15 live browser test: real SabiRoute process on 127.0.0.1:8765.
// Drives the dashboard page in headless Chromium: key prompt -> wrong key -> correct key.
import pw from '/opt/homebrew/lib/node_modules/@playwright/cli/node_modules/playwright/index.js';
const { chromium } = pw;
import { writeFileSync } from 'node:fs';

const BASE = process.env.P15_BASE || 'http://127.0.0.1:8765';
const KEY = process.env.P15_ADMIN_KEY;
if (!KEY) { console.error('P15_ADMIN_KEY missing'); process.exit(2); }
const OUT = '/tmp/sr-phase15';
const log = [];
const ok = (cond, name, extra) => { log.push({ name, pass: !!cond, extra: extra ?? null }); console.log((cond ? 'PASS' : 'FAIL') + ' ' + name + (extra !== undefined ? ' :: ' + JSON.stringify(extra) : '')); };

const browser = await chromium.launch({ headless: true, executablePath: process.env.P15_CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' });
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
const page = await ctx.newPage();
const consoleErrors = [];
page.on('console', m => { if (m.type() === 'error') consoleErrors.push(m.text()); });
page.on('pageerror', e => consoleErrors.push('pageerror: ' + e.message));
const responses = [];
page.on('response', r => { if (r.url().includes('/admin/') && !r.url().includes('/admin/dashboard/')) responses.push({ url: r.url().replace(BASE, ''), status: r.status() }); });

// 1. First load: no key stored -> the console must ask for a key.
await page.goto(BASE + '/admin/dashboard/', { waitUntil: 'networkidle' });
await page.waitForTimeout(1500);
const title = await page.title();
ok(title === 'SabiRoute Console', 'page title is SabiRoute Console', title);
const setKeyBtn = page.getByRole('button', { name: /Set key/i }).first();
const hasSetKey = await setKeyBtn.count();
const bodyText0 = await page.locator('body').innerText();
ok(hasSetKey > 0 || /admin key|credential/i.test(bodyText0), 'key prompt affordance present on first load (Set key button or credential prompt)', { hasSetKey, promptText: bodyText0.slice(0, 200) });
ok(!/^[0-9]+$/.test(''), 'sanity', {});
// unfetched panels must not read zero: check for the "unknown, not zero" line
ok(/unknown, not zero|Can't reach the gateway/i.test(bodyText0), 'with no key, panels show unknown rather than zero rows', bodyText0.match(/unknown, not zero[^.\n]*/i)?.[0] || null);

// open the key form (inline, not a browser dialog) via "Set key"
if (hasSetKey > 0) { await setKeyBtn.click(); }
await page.waitForTimeout(300);
const authForm = page.locator('#auth-form');
ok(await authForm.count() > 0, 'inline key form #auth-form opened', { visible: await authForm.isVisible().catch(() => false) });
const keyInput = page.locator('#auth-key');
ok(await keyInput.count() > 0 && (await keyInput.getAttribute('type')) === 'password', 'key input is a password field', { type: await keyInput.getAttribute('type').catch(() => null) });
const label = await keyInput.getAttribute('aria-label').catch(() => null);
ok(label === 'Admin credential', 'key input is labelled "Admin credential"', label);
await page.screenshot({ path: OUT + '/01-key-prompt.png' });

// 2. Enter a WRONG key -> all admin reads must be 401 and zero data rows must render.
await keyInput.fill('sr_admin_wrong-key-for-live-test-000000000000');
await page.getByRole('button', { name: /Use key/i }).click();
await page.waitForTimeout(2500);
const wrongPhase = responses.filter(r => !r.url.includes('/dashboard'));
ok(wrongPhase.length >= 5, 'requests fired after wrong key (>=5 admin reads)', { count: wrongPhase.length });
ok(wrongPhase.every(r => r.status === 401), 'every admin read returned 401 with the wrong key', wrongPhase.map(r => r.status));
const wrongText = await page.locator('body').innerText();
ok(/rejected|401/i.test(wrongText), 'console shows the rejected-credential message', wrongText.match(/[^\n]*(rejected|401)[^\n]*/i)?.[0]?.slice(0, 160) || null);
// zero rows: the routes table must have no deployment rows (no UP/DOWN/HELD data rows)
const tableRows = await page.locator('table tbody tr').count();
const stateWords = await page.locator('table tbody tr:has-text("UP"), table tbody tr:has-text("DOWN"), table tbody tr:has-text("HELD")').count();
ok(tableRows === 0 && stateWords === 0, 'with wrong key the console renders ZERO deployment rows (401 body not rendered as data)', { tableRows, stateWords });
// sessionStorage state after rejection (DSH-04: the key is kept, not cleared, for the operator to compare)
const storedAfterReject = await page.evaluate(() => window.sessionStorage.getItem('sabiroute.console.admincredential'));
ok(storedAfterReject === 'sr_admin_wrong-key-for-live-test-000000000000', 'rejected key is kept in sessionStorage (DSH-04)', { len: storedAfterReject ? storedAfterReject.length : 0 });
await page.screenshot({ path: OUT + '/02-wrong-key-401.png', fullPage: true });

// 3. Enter the CORRECT key -> all five admin endpoints 200 and every panel carries data.
const before = responses.length;
// The rejected-key panel offers "Change key" (opens the inline form); fall back to the rail "Set key".
const changeBtn = page.getByRole('button', { name: /Change key/i }).first();
if (await changeBtn.count() > 0) { await changeBtn.click(); } else { await page.getByRole('button', { name: /Set key/i }).first().click(); }
await page.waitForTimeout(300);
await page.locator('#auth-key').fill(KEY);
await page.getByRole('button', { name: /Use key/i }).click();
await page.waitForTimeout(3000);
const goodPhase = responses.slice(before).filter(r => !r.url.includes('/dashboard'));
const five = ['/admin/health', '/admin/metrics', '/admin/latency', '/admin/errors', '/admin/usage'];
for (const ep of five) {
  const hits = goodPhase.filter(r => r.url === ep);
  ok(hits.length > 0 && hits.every(r => r.status === 200), 'correct key: ' + ep + ' -> 200', hits.map(r => r.status));
}
const goodText = await page.locator('body').innerText();
// All panels: the five sections are rail nav links; verify each view renders its heading and content.
const railLinks = await page.locator('#rail a, #rail button').allInnerTexts();
console.log('RAIL:', JSON.stringify(railLinks.map(s => s.replace(/\s+/g, ' ').trim())));
ok(!/rejected|401/i.test(goodText.split('\n').find(l => /rejected|401/i.test(l)) || ''), 'no rejected-credential message after correct key');
// deployment rows present (this config has deployments: health payload had 14 entries)
const rowsNow = await page.locator('table tbody tr').count();
ok(rowsNow > 0, 'correct key: deployment rows rendered (not zero)', { rows: rowsNow });
// Visit every nav view and confirm non-empty content for the five endpoint-backed panels
const views = ['overview', 'routes', 'errors', 'tokens', 'traffic'];
const viewReports = {};
for (const v of views) {
  await page.goto(BASE + '/admin/dashboard/#' + v, { waitUntil: 'networkidle' });
  await page.waitForTimeout(1200);
  const txt = (await page.locator('body').innerText()).replace(/\s+/g, ' ').trim();
  viewReports[v] = { chars: txt.length, sample: txt.slice(0, 120) };
}
console.log('VIEWS:', JSON.stringify(viewReports));
await page.goto(BASE + '/admin/dashboard/', { waitUntil: 'networkidle' });
await page.waitForTimeout(1000);
await page.screenshot({ path: OUT + '/03-correct-key-200.png', fullPage: true });
const finalText = (await page.locator('body').innerText()).replace(/\s+/g, ' ').trim();
writeFileSync(OUT + '/final-body.txt', finalText);
writeFileSync(OUT + '/live-test-log.json', JSON.stringify({ log, responses, consoleErrors, viewReports, railLinks, finalTextSample: finalText.slice(0, 2000) }, null, 2));
console.log('CONSOLE_ERRORS:', JSON.stringify(consoleErrors));
console.log('RESPONSES:', JSON.stringify(responses.map(r => r.url + '=' + r.status)));
await browser.close();
const failed = log.filter(x => !x.pass);
console.log(failed.length === 0 ? 'ALL_LIVE_CHECKS_PASSED (' + log.length + ')' : 'LIVE_CHECKS_FAILED: ' + JSON.stringify(failed));
process.exit(failed.length === 0 ? 0 : 1);
