const {test, expect} = require('@playwright/test');
const fs = require('fs');
const {startDesk} = require('./helpers/capital-server.cjs');
let server, base;
test.beforeEach(async () => {
 server = await startDesk();
 base = server.base;
});
test.afterEach(async () => {
 await server?.stop();
 server = null;
});
async function open(page,role){
 await page.addInitScript(value=>sessionStorage.setItem('kix-capital-role',value),role);
 await page.goto(base+'/?case=sim-unbound#desk');
 await expect(page.locator('#role')).toBeEnabled();
 await expect(page.locator('#desk-dossier')).toBeEnabled();
}
for(const role of ['organizer','auditor'])for(const width of [1280,375])test(`dossier download for ${role} at ${width}px`,async({page})=>{
 await page.setViewportSize({width,height:900});
 const errors=[];page.on('pageerror',e=>errors.push(String(e)));
 await open(page,role);
 const posts=[];page.on('request',r=>{if(r.method()==='POST')posts.push(r.url());});
 const download=page.waitForEvent('download');
 await page.locator('#desk-dossier').click();
 const file=await download;
 expect(file.suggestedFilename()).toBe('capital-dossier-sim-unbound.json');
 const body=JSON.parse(fs.readFileSync(await file.path(),'utf8'));
 expect(body.format).toBe('KIX_CAPITAL_CASE_DOSSIER_V1');
 expect(body.advance_id).toBe('sim-unbound');expect(body.funds_executed).toBe(false);
 await expect(page.locator('#desk-dossier-note')).toContainText(body.dossier_digest);
 expect(posts).toEqual([]);expect(errors).toEqual([]);
 await expect(page.locator('#desk img')).toHaveCount(0);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 await page.screenshot({path:`test-results/dossier-${role}-${width}.png`,fullPage:true});
 await page.locator('#role').selectOption('observer');
 await expect(page.locator('#desk-forbidden')).toBeVisible();
 await expect(page.locator('#desk-dossier')).toBeHidden();
});
test('dossier reasons and download fallback use literal text under CSP',async({page})=>{
 const hostile='<img src=x onerror=alert(1)>';
 await page.route('**/api/cases/*/dossier?*',async route=>{
  const response=await route.fetch(),body=await response.json();
  body.terms_reason=hostile;await route.fulfill({json:body});
 });
 await open(page,'auditor');
 await page.evaluate(()=>{URL.createObjectURL=()=>{throw Error('SIMULATED download fallback');};});
 await page.locator('#desk-dossier').click();
 await expect(page.locator('#desk-dossier-note')).toContainText(hostile);
 await expect(page.locator('#desk-dossier-result')).toContainText(hostile);
 await expect(page.locator('#desk img')).toHaveCount(0);
});
test('dossier is independent of evidence desk manifest compatibility',async({page})=>{
 await page.route('**/api/export/manifest',route=>route.fulfill({status:503,json:{error:'SIMULATED_TEST_FAILURE'}}));
 await open(page,'auditor');
 await expect(page.locator('#desk-audit-content')).toBeHidden();
 const download=page.waitForEvent('download');
 await page.locator('#desk-dossier').click();
 expect((await download).suggestedFilename()).toBe('capital-dossier-sim-unbound.json');
});
test('incompatible dossier responses are withheld',async({page})=>{
 await page.route('**/api/cases/*/dossier?*',async route=>{
  const response=await route.fetch(),body=await response.json();body.advance_id='wrong-case';await route.fulfill({json:body});
 });
 await open(page,'organizer');
 await page.locator('#desk-dossier').click();
 await expect(page.locator('#desk-dossier-note')).toContainText('INVALID_DOSSIER');
 await expect(page.locator('#desk-dossier-result')).toBeHidden();
});
