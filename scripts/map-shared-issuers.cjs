// node scripts/map-shared-issuers.cjs — local assets only, no server or source calls.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {chromium}=require('playwright');
const root=path.resolve(__dirname,'..'), origin='http://127.0.0.1:8768';
const mime={'.js':'text/javascript','.mjs':'text/javascript','.css':'text/css','.html':'text/html',
  '.json':'application/json','.svg':'image/svg+xml','.png':'image/png','.webp':'image/webp','.woff2':'font/woff2'};
const graph=JSON.parse(fs.readFileSync(path.join(root,'data/company-relationships.json'),'utf8'));

async function check(browser,width){
  const page=await browser.newPage({viewport:{width,height:800},serviceWorkers:'block',reducedMotion:'reduce'});
  const errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  await page.route('**/*',route=>{
    const url=new URL(route.request().url());
    if(url.origin!==origin)return route.abort();
    const relative=url.pathname.replace(/\/$/,'/index.html');
    const type=mime[path.extname(relative)];
    if(!type||!/^\/(?:data|intelligence-map|sw2|kit)\/[\w./-]+$/.test(relative)||relative.includes('..'))
      return route.fulfill({status:404});
    const file=path.join(root,relative);
    return fs.existsSync(file)?route.fulfill({path:file,contentType:type}):route.fulfill({status:404});
  });
  try{
    const shared=page.locator('.cn-shared'),summary=shared.locator('summary');
    async function visit(id){
      await page.goto(origin+'/intelligence-map/?company=graph:'+id);
      await page.waitForFunction(()=>window.NORDL_MAP_READY===true);
      await page.locator('#cnOpen').press('Enter');
      await page.locator('#cnTitle').waitFor();
    }
    async function visibleFocus(locator){
      assert.ok(await locator.evaluate(el=>{
        const r=el.getBoundingClientRect();
        return el===document.activeElement&&r.top>=0&&r.bottom<=innerHeight&&
          el.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2));
      }),'keyboard target is visible at '+width);
    }
    await visit('investor');
    assert.equal(await summary.innerText(),'Shared issuers · 2');
    await summary.press('Enter');
    const cards=shared.locator('article');
    assert.equal(await cards.count(),2);
    const ericsson=cards.filter({hasText:'Ericsson'}), husqvarna=cards.filter({hasText:'Husqvarna'});
    assert.equal(await ericsson.locator('.cn-timing').innerText(),'Same reporting date');
    assert.deepEqual(await ericsson.locator('strong').allTextContents(),['9.9%','2.6%']);
    assert.deepEqual(await ericsson.locator('time').allTextContents(),['2026-09-30','2026-09-30']);
    assert.equal(await husqvarna.locator('.cn-timing').innerText(),'Different reporting dates');
    assert.deepEqual(await husqvarna.locator('time').allTextContents(),['2026-09-30','2026-11-23']);
    assert.doesNotMatch(await shared.innerText(),/12\.5%|24\.6%|bought|sold|Wallenberg|Fredrik Lundberg/i);
    for(const card of [ericsson,husqvarna]){
      assert.equal(await card.locator('a').count(),2);
      for(const link of await card.locator('a').all()){
        const id=await link.getAttribute('data-shared-source');
        const row=graph.relationships.find(e=>e.id===id);
        assert.equal(await link.getAttribute('href'),row.sourceUrl);
        assert.equal(await link.innerText(),'Published '+row.disclosedOn+' ↗');
      }
    }
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    const open=husqvarna.locator('button');
    await open.press('Enter');
    const back=page.locator('#cnHolderBack');
    await visibleFocus(back);
    assert.match(await page.locator('#cnTitle').innerText(),/Husqvarna/i);
    await back.press('Enter');
    await visibleFocus(open);
    await page.keyboard.press('Escape');
    await visibleFocus(summary);
    await page.selectOption('#cnDirection','incoming');
    assert.equal(await shared.count(),0);
    await page.selectOption('#cnDirection','outgoing');
    assert.equal(await cards.count(),2);
    await page.selectOption('#cnRole','suppliers');
    assert.equal(await shared.count(),0);
    await page.selectOption('#cnRole','equity');
    assert.equal(await cards.count(),2);
    if(!await page.locator('#edgeKind').isVisible())await page.locator('button.map-options').press('Enter');
    await page.selectOption('#edgeKind','services');
    assert.equal(await shared.count(),0);
    await visit('lkab');
    assert.equal(await shared.count(),0);
    assert.deepEqual(errors,[]);
    console.log('PASS shared issuers, dates, sources, filters and keyboard return',width);
  }finally{await page.close();}
}
(async()=>{
  const browser=await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM?{executablePath:process.env.PLAYWRIGHT_CHROMIUM}:{});
  try{for(const width of [320,390,1440])await check(browser,width);}
  finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
