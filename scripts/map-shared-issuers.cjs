// node scripts/map-shared-issuers.cjs — local assets only, no server or source calls.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {chromium}=require('playwright');
const root=path.resolve(__dirname,'..'), origin='http://127.0.0.1:8768';
const mime={'.js':'text/javascript','.mjs':'text/javascript','.css':'text/css','.html':'text/html',
  '.json':'application/json','.svg':'image/svg+xml','.png':'image/png','.webp':'image/webp','.woff2':'font/woff2'};
const graph=JSON.parse(fs.readFileSync(path.join(root,'data/company-relationships.json'),'utf8'));

// Only the response body in this offline browser receives the fixture. Never
// place a synthetic claim on a real map record, even during the rehearsal.
function injectFixture(file) {
  const base={company:'fixture:issuer-1',mic:'XOSL',kind:'listed',sector:'Unclassified',venue:'Oslo'};
  const a={...base,id:'fixture:map-1',listing:'listing:XOSL:FIXTUREA',shareClass:'A',
    isin:'XX0000000010',name:'Mock Lantern Alpha'};
  const b={...base,id:'fixture:map-2',listing:'listing:XOSL:FIXTUREB',shareClass:'B',
    isin:'XX0000000028',name:'Mock Lantern Beta'};
  const facts={investorId:'fixture:group-1',holderId:'fixture:holder-1',role:'reporting_manager',
    companyId:a.company,listingId:a.listing,mapId:a.id,isin:a.isin,shareClass:a.shareClass,mic:a.mic,
    asOf:'2026-03-31',filedOn:'2026-04-03',source:'fixture:document-7',page:3};
  const dates={validFrom:'2026-01-01',validUntil:'2026-07-01'};
  const packet={day:'2026-04-10',claims:[{...facts,status:'original'}],
    reviews:[{...facts,...dates,status:'reviewed',verifiedOn:'2026-04-08'}],
    grants:[{...dates,source:facts.source,status:'active',previewAllowed:true}]};
  const {source,page,holderId,listingId,asOf}=facts;
  packet.activity={source,page,holderId,listingId,kind:'position',shares:1200,on:asOf};
  packet.activityReview={...packet.activity,status:'reviewed'};
  const script=fs.readFileSync(file,'utf8');
  assert.ok(script.includes('const investorMapFixture = null;'));
  return script.replace('const investorMapFixture = null;','const investorMapFixture = '+JSON.stringify(packet)+';')
    .replace('const directory = DATA.directory;', 'const directory = DATA.directory;'+
      'for(const r of '+JSON.stringify([a,b])+'){records.push(r); directory.ids.set(r.listing,r.id);}');
}

async function check(browser,width){
  let preview=false, delay=false, release;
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
    if(delay && relative==='/sw2/investor-model.mjs' && url.search==='?fixture=map23'){
      return new Promise(resolve=>{
        release=()=>resolve(route.fulfill({path:file,contentType:type}));
      });
    }
    if(preview && relative==='/intelligence-map/map.js')
      return route.fulfill({body:injectFixture(file),contentType:type});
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
    const panel=page.locator('#investorEvidencePreview');
    assert.equal(await panel.count(),0);
    await page.goto(origin+'/intelligence-map/?company=registry%3AXOSL%3ABBG006FCV2Q6&investor=INV001&preview=1');
    await page.waitForFunction(()=>window.NORDL_MAP_READY===true);
    await page.locator('#investorStatus').waitFor({state:'attached',timeout:5000});
    assert.equal(await panel.count(),0);
    preview=true;
    await page.goto(origin+'/intelligence-map/?company=fixture:map-1');
    await page.waitForFunction(()=>window.NORDL_MAP_READY===true);
    const title=panel.locator('summary');
    await title.waitFor({timeout:5000});
    await title.scrollIntoViewIfNeeded();
    await title.press('Enter');
    await visibleFocus(title);
    assert.match(await title.innerText(),/Class A.*2026-03-31/);
    assert.match(await panel.innerText(),/Mock Lantern Alpha.*Reported position.*1,200 shares/);
    assert.match(await panel.innerText(),/do not confirm a purchase or sale/);
    await title.press('Escape');
    await visibleFocus(title);
    assert.equal(await panel.getAttribute('open'),null);
    await title.press('Enter');
    assert.match(await panel.innerText(),/Reporting manager.*holder-1/);
    assert.match(await panel.innerText(),/document-7, p\. 3/);
    assert.equal(await panel.locator('time').getAttribute('datetime'),'2026-04-03');
    assert.ok(await panel.evaluate(e=>e.clientWidth>=180&&e.scrollWidth<=e.clientWidth+1));
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    await title.press('Space');
    assert.equal(await panel.getAttribute('open'),null);
    const search=page.locator('#search');
    await search.fill('Mock Lantern Beta');
    await page.locator('#results button[data-select="fixture:map-2"]').press('Enter');
    await page.waitForFunction(()=>document.querySelector('#investorCoverage')?.href.includes('FIXTUREB'));
    assert.equal(await panel.count(),0);
    delay=true;
    await page.goto(origin+'/intelligence-map/?company=fixture:map-1',{waitUntil:'domcontentloaded'});
    await page.waitForFunction(()=>window.NORDL_MAP_READY===true);
    for(let i=0;!release&&i<100;i++)await page.waitForTimeout(30);
    assert.ok(release,'preview module was intercepted');
    await search.fill('Mock Lantern Beta');
    await page.locator('#results button[data-select="fixture:map-2"]').press('Enter');
    await page.waitForFunction(()=>document.querySelector('#investorCoverage')?.href.includes('FIXTUREB'));
    delay=false;
    release();
    await page.evaluate(async()=>{
      await import('/sw2/investor-model.mjs?fixture=map23');
      await new Promise(requestAnimationFrame);
    });
    assert.equal(await panel.count(),0,'late class A evidence must stay off class B');
    await search.fill('Mock Lantern Alpha');
    await page.locator('#results button[data-select="fixture:map-1"]').press('Enter');
    await title.waitFor({timeout:5000});
    console.log('PASS isolated synthetic manager evidence, dates, keyboard and delayed sibling selection',width);
    assert.deepEqual(errors,[]);
    console.log('PASS shared issuers, dates, sources, filters and keyboard return',width);
  }finally{await page.close();}
}
(async()=>{
  const browser=await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM?{executablePath:process.env.PLAYWRIGHT_CHROMIUM}:{});
  try{for(const width of [320,390,1440])await check(browser,width);}
  finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
