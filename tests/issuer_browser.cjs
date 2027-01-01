// Run from the checkout with Playwright available. Intercept every request locally.
const {chromium}=require("playwright"), fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict");
const dir=require("../data/company-directory-v1.json"),root=path.resolve(__dirname,"..");
const origin="https://stocks.nordl.dev/";
// node tests/issuer_browser.cjs --company-review <isolated --review-companies output>
function checkCompanyReview(folder){
 const test=require("node:test");
 const pages=[
   ["company-equinor.html","Equinor","ref:XOSL:EQNR","2024-12-23","historical disclosure"],
   ["company-1x.html","1X Technologies","unlisted:1x","2024-08-30","current availability"]
 ];
 let browser;
 test.before(async()=>{
   assert.ok(folder && path.resolve(folder)!==root);
   browser=await chromium.launch({executablePath:process.env.CHROMIUM || undefined});
 });
 test.after(async()=>{await browser?.close()});
 for(const width of [320,375,1300])for(const js of [false,true]){
   test("company review "+width+" JS "+js,async()=>{
     const context=await browser.newContext({viewport:{width,height:800},javaScriptEnabled:js,serviceWorkers:"block"});
     try{
       const page=await context.newPage();
       await context.route("**/*",route=>{
         const url=new URL(route.request().url()),file=url.pathname.slice(1);
         if(url.origin+"/"===origin && pages.some(([name])=>name===file))
           return route.fulfill({path:path.join(folder,file)});
         return route.fulfill({status:404,body:""});
       });
       for(const [file,name,id,date,limit] of pages){
         const res=await page.goto(origin+file+"?id=other");
         assert.equal(res.status(),200);
         assert.equal(await page.locator("h1").innerText(),name);
         assert.equal(await page.locator('link[rel="canonical"]').getAttribute("href"),origin+file);
         assert.equal(await page.locator("time").innerText(),date);
         assert.ok((await page.locator("article").innerText()).includes(limit));
         assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1 &&
           [...document.querySelectorAll("h1,h2,p,time,a")].every(el=>{
             const box=el.getBoundingClientRect();
             return box.width>0 && box.height>0 && box.left>=0 && box.right<=innerWidth+1 &&
               parseFloat(getComputedStyle(el).fontSize)>=16;
           })));
         const links=page.locator("a");
         assert.equal(await links.count(),2);
         assert.equal(await links.last().getAttribute("href"),"company-preview.html?id="+encodeURIComponent(id));
         for(const link of [links.first(),links.last()]){
           await page.keyboard.press("Tab");
           assert.ok(await link.evaluate(a=>a===document.activeElement && getComputedStyle(a).outlineStyle!=="none"));
         }
       }
     }finally{await context.close()}
   });
 }
}

if(process.argv[2]==="--company-review")checkCompanyReview(process.argv[3]);
else (async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM || undefined,
   args:['--disable-background-networking','--host-resolver-rules=MAP * ~NOTFOUND']});
 try{
 const context=await browser.newContext({viewport:{width:1300,height:840},offline:true,serviceWorkers:'block'});
 const page=await context.newPage(),errors=[];
 page.setDefaultTimeout(7500);
 page.on("pageerror",e=>errors.push(e.message));
 page.on("console",m=>{if(m.type()==="error"&&!m.text().includes("Failed to load resource"))errors.push(m.text().slice(0,120))});
 await context.route("**/*",route=>{
   const url=route.request().url(),local=path.resolve(root,new URL(url).pathname.slice(1));
   if(url.startsWith(origin)&&local.startsWith(root+path.sep)&&fs.existsSync(local)&&fs.statSync(local).isFile())return route.fulfill({path:local});
   return route.fulfill({status:404,body:""});
 });
 const visit=async url=>page.goto(origin+url,{waitUntil:"networkidle"});
 // Use a synthetic two-session window so market holidays and thin scans do
 // not decide whether the regression can exercise a peer comparison.
 const screening=async()=>{
   const company=dir.companies.find(c=>c.id==="INVE-B.ST"), [a,b]=company.listingIds;
   const privateId=dir.companies.find(c=>c.kind==="unlisted").id;
   const ids=[a,b,"NVDA",privateId], now=new Date(), date=n=>new Date(now-864e5*n).toISOString().slice(0,10);
   const stock=(ticker,currency,move)=>({ticker,name:ticker,currency,priceStatus:"reported",sessionComplete:true,
      previous:{close:100,date:date(2)},close:100+move,changePct:move,date:date(1)});
   const signals={generated:now.toISOString(),companies:[stock(a,"SEK",0),stock("NVDA","USD",4)]};
   const other={listingId:b,date:date(3),currency:"SEK",close:37,priceStatus:"retained"};
   const routes=[
     ["**/data/signals.json",signals],["**/data/context.json",{}],
     [/\/data\/[a-z-]+-closes-v1\.json$/, {rows:[]}],
     ["**/data/nordic-closes-v1.json",{rows:[other]}],
     ["**/data/fundamentals-sec-v1.json",{companies:[{listingIds:["NVDA"],periodEnd:"2025-12-31",currency:"USD",metrics:{revenue:"0"}}]}]
   ];
   for(const [pattern,json] of routes) await page.route(pattern,r=>r.fulfill({json}));
   const selection=()=>page.locator("#st-selected [data-drop]").evaluateAll(els=>els.map(el=>el.dataset.drop));
   const terminal=()=>page.locator("#tm-co-chips [data-rm]").evaluateAll(els=>els.map(el=>el.dataset.rm));
   const fit=async()=>assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),page.url());
   try{
     for(const width of [320,390,1440]){
       await page.setViewportSize({width,height:840});
       const start=new URLSearchParams({c:ids.slice(0,3).join(","),q:privateId,sort:"name",dir:"asc"});
       await visit("stocks-v2.html?"+start);
       const pick=page.locator('[data-compare="'+privateId+'"]');
       await pick.press("Space");
       assert.deepEqual(await selection(),ids);
       await fit();
       await page.locator("#st-q").fill("");
       await page.waitForFunction(()=>!new URL(location.href).searchParams.has("q"));
       await page.locator("#st-cov").selectOption("scan");
       await page.locator('#st-quick [data-q="move3"]').press("Enter");
       const restored=new URL(page.url()).searchParams;
       assert.deepEqual(["cov","quick","sort","dir"].map(k=>restored.get(k)),["scan","move3","name","asc"]);
       await page.reload({waitUntil:"networkidle"});
       assert.deepEqual(await selection(),ids);
       assert.equal(await page.locator("#st-cov").inputValue(),"scan");
       assert.equal(await page.locator('[data-q="move3"]').getAttribute("aria-pressed"),"true");
       await page.locator("#st-open").press("Enter");
       await page.locator("#tm-co-rows tr").first().waitFor();
       assert.deepEqual(await terminal(),ids);
       await fit();
       const rows=page.locator("#tm-co-rows tr");
       assert.match(await rows.nth(0).locator("td").nth(2).textContent(),/0\.00%/);
       const alternate=await rows.nth(1).locator("td").nth(1).textContent();
       for(const word of [date(3),"SEK","EODHD","Retained"])assert.ok(alternate.includes(word),alternate);
       assert.ok((await rows.nth(2).locator("td").nth(1).textContent()).includes("USD"));
       assert.match(await rows.nth(2).locator("td").last().textContent(),/^0/);
       assert.match(await rows.nth(3).locator("td").nth(1).textContent(),/N\/A/);
       assert.equal(await page.locator("#tm-co-chart svg").count(),0);
       const picker=page.locator("#tm-co-add");
       await picker.fill("Equinor");
       await picker.press("Enter");
       assert.deepEqual(await terminal(),ids);
       assert.match(await page.locator("#tm-co-note").innerText(),/Remove/);
       for(const id of [privateId,b])await page.locator('[data-rm="'+id+'"]').press("Enter");
       assert.deepEqual(await terminal(),[a,"NVDA"]);
       assert.equal(await page.locator("#tm-co-chart .ml").count(),2);
       await page.locator("#tm-back").press("Enter");
       await page.locator("#st-selected button").first().waitFor();
       assert.deepEqual(await selection(),[a,"NVDA"]);
       for(const key of ["cov","quick","sort","dir"])assert.equal(new URL(page.url()).searchParams.get(key),restored.get(key));
       await page.locator("#st-selected button").first().press("Enter");
       assert.equal(await page.locator("#st-open").getAttribute("href"),null);
       await visit("terminal-v2.html?tab=co&c=unknown-id");
       assert.deepEqual(await terminal(),[]);
       await page.reload({waitUntil:"networkidle"});
       assert.deepEqual(await terminal(),[]);
     }
     signals.companies[1].previous.date=date(4);
     await visit("terminal-v2.html?tab=co&c="+encodeURIComponent([a,"NVDA"].join(",")));
     assert.equal(await page.locator("#tm-co-chart svg").count(),0);
   } finally {
     for(const [pattern] of routes)await page.unroute(pattern);
     await page.setViewportSize({width:1300,height:840});
   }
   assert.deepEqual(errors,[]);
   console.log("SCREEN1 passed at 320, 390 and 1440 including class identity, filters, dates and unavailable quotes");
 };
 if(!process.argv.includes("--history-only")&&!process.argv.includes("--design4-only"))await screening();
 if(process.argv.includes("--screen1-only"))return;
 const profiles=async()=>{
   const eod=/\/data\/[a-z-]+-closes-v1\.json$/;
   const pattern="**/data/signals.json", feed="**/data/news-latest.json";
   const tickers=["HAUTO.OL","ODF.OL","CMBTO.OL","KCC.OL","OET.OL"];
   const now=new Date(), day=n=>new Date(now.getTime()-864e5*n).toISOString().slice(0,10);
   const records=tickers.map((ticker,i)=>({
     ticker,name:ticker,sector:"Shipping & offshore",exchange:"Oslo",currency:"NOK",
     priceStatus:"reported",sessionComplete:true,comparisonEligible:true,priceObservedAt:now.toISOString(),
     volume:200,thin:false,previous:{date:day(2),close:100},date:day(1),close:100+i-1,changePct:i-1,
     spark:[1,5,99]
   }));
   const sample={generated:now.toISOString(),companies:records};
   const headline={ticker:tickers[0],publisher:"Test issuer",type:"disclosure",published:now.toISOString()};
   const news={items:[
     {...headline,headline:"Review the report",url:"https://example.org/filing",identityTier:"issuer_verified"},
     {...headline,headline:"Named only",url:"https://example.org/mention",identityTier:"named_reference"}
   ]};
   const show=async (rows=records,id=tickers[0],hash="")=>{
     sample.companies=rows;
     await visit("company-preview.html?id="+encodeURIComponent(id)+(hash?"&focus="+hash.slice(1):"")+hash);
     await page.locator("#cp-price-detail").waitFor();
   };
   await page.route(eod,r=>r.fulfill({status:404,body:""}));
   await page.route(pattern,r=>r.fulfill({json:sample}));
   await page.route(feed,r=>r.fulfill({json:news}));
   const chart=page.locator(".cp-pair"), peer=page.locator(".cp-relative");
   try{
     for(const width of [320,390,720,1024,1440,2560]){
       await page.setViewportSize({width,height:840});
       await show();
       assert.deepEqual(await chart.locator("time").evaluateAll(es=>es.map(e=>e.dateTime)),[day(2),day(1)]);
       assert.match(await chart.innerText(),/NOK/);
       assert.match(await page.locator("#cp-price-detail").innerText(),/Stockwatch scan/);
       assert.equal(await page.locator(".cp-spark").count(),0);
       assert.match(await peer.locator("h2").innerText(),/2\.50 percentage points below/);
       assert.match(await peer.locator("summary").innerText(),/4 peers/);
       const chips=await page.locator(".cp-newslist li").evaluateAll(els=>els.slice(0,2).map(e=>e.textContent));
       assert.match(chips.join(" "),/Issuer disclosure/);
       assert.match(chips.join(" "),/Named reference/);
       await peer.locator("summary").press("Enter");
       assert.equal(await peer.locator("li a").count(),4);
       assert.deepEqual((await peer.locator("li a").evaluateAll(links=>links.map(a=>new URL(a.href).searchParams.get("id")))).sort(),tickers.slice(1).sort());
       for(const theme of ["light","dark"]){
         if(await page.locator("html").getAttribute("data-theme")!==theme)await page.locator(".market-mode").click();
         assert.equal(await page.locator("html").getAttribute("data-theme"),theme);
         assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1&&
           [...document.querySelectorAll(".cp-opening svg,.cp-opening a,.cp-opening summary")].every(el=>{
             const r=el.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth+1&&r.height>0;
           })),width+" "+theme);
       }
     }
     for(const patch of [{priceStatus:"retained"},{sessionComplete:false},{stale:true},{comparisonEligible:false},
       {date:day(9),previous:{close:100,date:day(10)}},{previous:{date:day(2),close:100,currency:"USD"}},
       {previous:{date:day(2),close:100,ticker:tickers[1]}},{volume:0},{changePct:4},{listingId:tickers[1]}]){
       await show([{...records[0],...patch},...records.slice(1)]);
       assert.equal(await chart.count(),0,JSON.stringify(patch));
       assert.equal(await peer.count(),0);
       if(patch.priceStatus)assert.match(await page.locator("#cp-price-detail").innerText(),/Retained price/i);
     }
     const precise={...records[0],close:Math.fround(176.9),previous:{date:day(2),close:176.7},changePct:0.11};
     await show([precise,...records.slice(1)]);
     const details=page.locator('#company-brief a[href="#cp-price-detail"]');
     assert.equal(await details.textContent(),"176.9 NOK · Price details");
     assert.equal(await page.locator("#cp-price-detail .nk-value").textContent(),"176.9 NOK");
     const classes=dir.companies.find(r=>r.id==="INVE-B.ST").listingIds;
     await show([...records,...classes.map(ticker=>({...records[1],ticker}))]);
     assert.equal(await peer.locator("li").count(),4);
     await show([...records,records[0]]);
     assert.equal(await chart.count(),0);
     await show([records[0],{...records[1],previous:{date:day(3),close:100}},
       {...records[2],exchange:"Stockholm"},...records.slice(3)]);
     assert.match(await peer.innerText(),/Fewer than three/);
     assert.equal(await peer.locator("svg").count(),0);
     for(const [id,re] of [["unlisted:1x",/Unlisted/i],["registry:XOSL:BBG000QBN055",/Delisted/i],
                          [tickers[0],/No eligible price/]]){
       await show([],id);
       assert.match(await page.locator("#cp-price-detail").innerText(),re);
       assert.equal(await chart.count(),0);
     }
     const endpoint="**/data/euronext-closes-v1.json";
     const row={listingId:tickers[0],currency:"NOK",close:99,changePct:-1,date:day(1),previous:{date:day(2),close:100}};
     const endOfDay={generated:now.toISOString(),rows:[row]};
     await page.route(endpoint,r=>r.fulfill({json:endOfDay}));
     await show([]);
     assert.equal(await chart.count(),1);
     assert.equal(await peer.count(),0);
     assert.match(await page.locator("#cp-price-detail").innerText(),/Euronext/);
     for(const patch of [{priceStatus:"retained"},{previous:{date:day(2),close:100,src:"Other"}},{changePct:1}]){
       endOfDay.rows=[{...row,...patch}];
       await show([]);
       assert.equal(await chart.count(),0);
     }
     await page.unroute(endpoint);
     await show([{...records[0],ticker:"INVE-B.ST",exchange:"Stockholm",currency:"SEK"}],"INVE-B.ST");
     assert.equal(await chart.count(),1);
     const nav=page.getByRole("navigation",{name:"Company tools"});
     await nav.getByText("Class A",{exact:false}).click();
     await page.locator('a[aria-current="page"][href^="?id=registry"]').waitFor();
     assert.equal(await chart.count(),0);
     for(const hash of ["#company-brief","#cp-ownership","#intelligence-map"]){
       await show(records,tickers[0],hash);
       assert.equal(await page.locator(hash).count(),1);
       assert.equal(await page.evaluate(()=>location.hash),hash);
       assert.equal(await page.evaluate(()=>document.activeElement.id),hash.slice(1));
     }
   }finally{
     await page.unroute(eod);
     await page.unroute(pattern);
     await page.unroute(feed);
   }
   assert.deepEqual(errors,[]);
   console.log("DESIGN4 dated closes, independent peers, disclosures, held states and anchors passed");
 };
 if(!process.argv.includes("--history-only"))await profiles();
 if(process.argv.includes("--design4-only"))return;
 for(const width of [320,390,1440]){
   await page.setViewportSize({width,height:840});
   for(const id of ["unlisted:china-merchants-heavy-industry-jiangsu","NVDA"]){
     const company=dir.companies.find(c=>c.id===id);
     await visit("company-preview.html?id="+encodeURIComponent(id));
     const news=page.locator(".cp-news .sw2-head .sw2-more");
     await news.waitFor();
     assert.equal(await news.textContent(),"All news for "+company.name+" →");
     const href=id.startsWith("unlisted:")?"unlisted-v2.html?company="+id.slice(9):"news-preview.html?company="+id;
     assert.equal(await news.getAttribute("href"),href);
     await news.focus();
     assert.ok(await news.evaluate(a=>{
       const box=a.getBoundingClientRect();
       return document.activeElement===a && box.width>0 && box.left>=0 && box.right<=innerWidth+1
         && a.scrollWidth<=a.clientWidth+1 && a.scrollHeight<=a.clientHeight+1
         && document.documentElement.scrollWidth<=innerWidth+1;
     }),id+" news link at "+width);
   }
 }
 for(const width of [320,1440]){
   await page.setViewportSize({width,height:840});
   await visit("company-preview.html?id=NVDA");
   const host=page.locator("#cp-filings");
   await host.locator("summary").click();
   await host.locator("tbody tr").first().waitFor();
   assert.match(await host.locator("tbody a").first().getAttribute("href"),/^https:\/\/www\.sec\.gov\/Archives\/edgar\/data\/1045810\//);
   const annual=await host.locator("tbody").innerText();
   await host.locator("select").selectOption("quarter");
   assert.notEqual(await host.locator("tbody").innerText(),annual);
   assert.ok(await host.locator("tbody tr").count()>0);
   assert.ok(await host.evaluate(n=>n.getBoundingClientRect().right<=innerWidth+1));
   await visit("company-preview.html?id="+encodeURIComponent(dir.companies.find(c=>c.kind==="unlisted").id));
   assert.match(await host.innerText(),/No verified US filing history/);
 }
 // Missing results leave the existing annual card intact. Other profiles never fetch these inputs.
 const reportPaths=["grid-financial-evidence-n55c","grid-company-updates-n57d","fundamentals"].map(k=>"**/data/"+k+".json");
 const missing=[];
 for(const path of reportPaths)await page.route(path,r=>{
   missing.push(path);
   return r.fulfill({status:404,body:""});
 });
 for(const id of ["NVDA","unlisted:1x","registry:XSTO:BBG000BCH127"]){
   await visit("company-preview.html?id="+encodeURIComponent(id));
   assert.equal(await page.locator("#cp-save").count(),1);
   assert.equal(await page.locator("#cp-reported").count(),0);
 }
 assert.deepEqual(missing,[]);
 await visit("company-preview.html?id=grid%3AXNYS%3ACLF");
 assert.deepEqual(missing.sort(),reportPaths.slice().sort());
 assert.equal(await page.locator("#cp-reported").count(),0);
 assert.equal(await page.locator("#cp-annual").count(),1);
 for(const path of reportPaths)await page.unroute(path);
 const docUrl="**/data/sec-companyfacts/0001045810.json";
 await page.route(docUrl,r=>r.fulfill({json:{...require("../data/sec-companyfacts/0001045810.json"),cik:"0000000000"}}));
 await visit("company-preview.html?id=NVDA");
 await page.locator("#cp-filings summary").click();
 await page.locator("#cp-filings [role=status]").filter({hasText:"unavailable"}).waitFor();
 assert.equal(await page.locator("#cp-filings select,#cp-filings table").count(),0);
 await page.unroute(docUrl);
 const auditURL="**/data/history-coverage.json";
 const capability=page.locator('[data-capability="Price history"]');
 const series={ticker:"NVDA",mic:"XNAS",isin:"US67066G1040",source:"Fixture",sourceUrl:"https://example.org",licenseReference:"https://example.org/terms",
  currency:"USD",adjustmentBasis:"raw",adjusted:false,first:"2025-11-03",last:"2025-11-04",observations:2};
 for(const width of [320,1440]){
   await page.setViewportSize({width,height:840});
   for(const ticker of ["NVDA","OTHER"]){
     await page.route(auditURL,r=>r.fulfill({json:{generated:new Date().toISOString(),
       licensedEquityHistory:{series:1,status:"available",details:[{...series,ticker}]}}}));
     await visit("company-preview.html?id=NVDA");
     assert.equal(await capability.evaluate(n=>n.classList.contains("yes")),ticker==="NVDA");
     const note=await page.locator("#cp-series").innerText();
     if(ticker==="NVDA")assert.match(note,/2025-11-03.+2025-11-04/);
     else assert.match(note,/No verified/);
     assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
     await page.unroute(auditURL);
   }
   await visit("company-preview.html?id=unlisted%3A1x");
   assert.match(await capability.innerText(),/N\/A/);
   assert.equal(await page.locator("#cp-series").count(),0);
 }
 assert.deepEqual(errors,[]);
 console.log("Financial history desktop and phone passed");
 if(process.argv.includes("--history-only"))return;
 await page.setViewportSize({width:1300,height:840});
 await visit("company-preview.html");
 const anchors=await page.locator("#cp-rows a:not(.cp-map-link)").evaluateAll(els=>els.map(a=>new URL(a.href).searchParams.get("id")));
 assert.deepEqual(anchors.sort(),dir.companies.map(c=>c.id).sort(),JSON.stringify(errors));
 assert.equal(await page.locator('#cp-rows .cp-map-link').count(),dir.companies.length);
 await page.selectOption('#cp-group','connected');
 const linkedCount=await page.locator('#cp-rows tr').count();
 await page.selectOption('#cp-group','open');
 assert.equal(linkedCount+await page.locator('#cp-rows tr').count(),dir.companies.length);
 await page.selectOption('#cp-group','');
 const first=dir.companies.find(c=>c.kind==="unlisted"),last=dir.companies.find(c=>c.members.length&&c.kind==="listed");
 await page.locator('#cp-lists [data-view="new"]').click();
 const dated=await page.locator('#cp-rows tr').count();
 if(dated){
   const star=page.locator('#cp-rows [data-follow]').first();
   const id=await star.getAttribute('data-follow');
   await star.click();
   await page.locator('#cp-lists [data-view="saved"]').click();
   assert.equal(await page.locator('#cp-rows tr').count(),1);
   assert.equal(await star.getAttribute("data-follow"),id);
   await star.click();
   assert.equal(await page.locator('#cp-rows tr').count(),0);
 }
 await page.locator('#cp-lists [data-view="all"]').click();
 assert.equal(await page.locator('#cp-rows tr').count(),dir.coverage.total);
 await visit('stocks-v2.html');
 const more=page.locator("#st-more");
 while(await more.isVisible()){
   const n=await page.locator("#st-rows tr").count();
   await more.click();
   assert.ok(await page.locator("#st-rows tr").count()>n,"Show more must be hidden after the last row");
 }
 const stocks=await page.locator('#st-rows [data-fav]').evaluateAll(els=>els.map(e=>e.dataset.fav));
 assert.deepEqual(stocks.sort(),dir.companies.flatMap(c=>c.listingIds.length?c.listingIds:[c.id]).sort());
 if(dated){
   await page.locator('#st-quick [data-q="new"]').click();
   assert.ok((await page.locator('#st-rows [data-fav]').count())>=Math.min(dated,150));
 }
 await visit('stocks-v2.html?q='+encodeURIComponent(first.id));
 assert.ok((await page.locator('#st-rows').textContent()).includes('N/A'));
 await visit(first.profile);
 assert.equal(await page.locator("#cp-title").textContent(),first.name);
 for(const id of ["ref:XOSL:EQNR","unlisted:1x"]){
   await visit("company-preview.html?id="+encodeURIComponent(id));
   assert.ok(await page.locator(".cp-spot").isVisible());
   assert.equal(new URL(await page.locator(".cp-globe").evaluate(a=>a.href)).searchParams.get("company"),id);
   assert.ok(await page.locator("#cp-ownership").count());
   assert.ok(await page.locator("#cp-price-detail").count());
 }
 await visit(first.profile);
 const version=await page.evaluate(()=>{
   const scriptVersion=name=>new URL(document.querySelector('script[src*="'+name+'"]').src).searchParams.get("v");
   const entry=scriptVersion("sw2/company-v2.js");
   return [entry,scriptVersion("company-network-v84.js"),
     performance.getEntriesByType("resource").filter(e=>new URL(e.name).pathname==="/sw2/company-intelligence.js")
       .map(e=>new URL(e.name).searchParams.get("v"))];
 });
 const [asset]=version;
 assert.ok(asset);
 assert.deepEqual(version,[asset,asset,[asset]]);
 const blocked=await page.evaluate(async({asset,owners,target})=>{
   const {intelligence,holderRows,connectionIndex}=await import("./sw2/company-intelligence.js?v="+asset);
   const issuer={id:"A",kind:"listed",name:"Control",listingIds:["A"]}, u={id:"A",issuer};
   const url="https://example.org/update";
   const extra={links:[],ops:[{date:"2025-02-01",title:"Period only",url}],events:[]};
   const news=[{identityTier:"issuer_verified",headline:"Verified",published:"2025-01-01",url},
     {identityTier:"reviewed",headline:"Later private",published:"2025-03-01",url,private:true}];
   const {highlight}=intelligence(u,[u],{},extra,news);
   const item=owners.owners.flatMap(o=>o.investments).find(i=>i.targetTicker===target.id);
   const links=()=>connectionIndex([target],{owners},null).get(target.id);
   const allowed=holderRows(links()).length;
   item.reviewOnly=true;
   return [highlight.includes("Verified"),!highlight.includes("Later private"),!highlight.includes("Period only"),allowed,links().length];
 },{asset,owners:require("../data/issuer-investments.json"),target:dir.companies.find(c=>c.id==="WAWI.OL")});
 assert.deepEqual(blocked,[true,true,true,1,0]);
 const group=page.locator('.cp-groups a').last();
 const destination=await group.getAttribute('href');
 await visit(destination);
 assert.ok((await page.locator('#cp-rows a').evaluateAll(nodes=>nodes.map(a=>new URL(a.href).searchParams.get("id")))).includes(first.id));
 await visit(first.profile);
 await page.locator("#cp-save").click();
 await visit("workspace-v2.html");
 assert.equal(await page.locator("#ws-watch a").first().textContent(),first.name);
 await visit("terminal-v2.html?tab=co&c="+encodeURIComponent([last.id,first.id].join(",")));
 assert.equal(await page.locator("#tm-co-rows tr").count(),2,JSON.stringify(errors));
 await visit("unlisted-v2.html?company="+first.id.slice(9));
 assert.equal(await page.locator(".ul-company a[href^='company-preview']").count(),dir.coverage.unlisted);
 assert.equal(Number(await page.locator("#ul-company-total").textContent()),dir.coverage.unlisted);
 assert.equal(await page.locator("#ul-news-company").inputValue(),first.id.slice(9));
 await visit("search-v2.html?kind=Company&q="+encodeURIComponent(first.id));
 assert.equal(await page.locator("#sr-results a").first().getAttribute("href"),first.profile);
 await visit("stocks-v2.html?q="+encodeURIComponent(last.id));
 assert.ok((await page.locator('a[href="'+last.profile+'"]').count())>0,"new listed company on Stocks");
 await visit("briefings-v2.html");
 assert.match(await page.locator("main").textContent(),new RegExp("= "+dir.coverage.total+" companies"));
 await visit("intelligence-v2.html?ticker=000660.KS");
 assert.equal(await page.locator('#ig-company').inputValue(),'sk-hynix');
 assert.equal(await page.locator('#ig-network .ig-center a').getAttribute('href'),'company-preview.html?id=000660.KS#intelligence-map');
 await page.selectOption('#ig-company','mistral-ai');
 assert.equal(await page.locator('#ig-network .ig-center a').getAttribute('href'),'company-preview.html?id=unlisted%3Amistral#intelligence-map');
 await visit('company-preview.html?id=000660.KS#intelligence-map');
 assert.equal(await page.evaluate(()=>document.activeElement.id),'intelligence-map');
 const hop=page.locator('.cp-next summary');
 await hop.focus();await page.keyboard.press('Enter');
 assert.ok(await page.locator('.cp-next[open]').isVisible());
 await page.locator('.cp-branch a[href*="NVDA"]').first().click();
 await page.waitForSelector('#intelligence-map .cp-hub');
 assert.match(await page.locator('.cp-hub').textContent(),/NVIDIA/);
 await page.setViewportSize({width:320,height:760});
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false);
 await page.setViewportSize({width:375,height:760});
 await visit(last.profile);
 assert.equal(await page.locator("#cp-title").textContent(),last.name);
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false);
 // Repeat the real route initializer for every company and extra class, reusing local data in memory.
 const annualRows=require('../data/fundamentals-esef-v1.json').companies;
 const expected=new Map(annualRows.flatMap(r=>r.listingIds.map(id=>[id,r])));
 for(const width of [320,1440]){
   await page.setViewportSize({width,height:840});
   const card=page.locator('#cp-annual');
   await visit('company-preview.html?id=ref%3AXHEL%3ASTE%20A#cp-annual');
   assert.equal(await page.evaluate(()=>document.activeElement.id),'cp-annual-status');
   assert.match(await page.locator('#cp-annual-status').innerText(),/another share class/i);
   assert.equal(await card.count(),0);
   await page.locator('a[href$="#cp-annual"]').click();
   await card.waitFor();
   assert.equal(await page.evaluate(()=>document.activeElement.id),'cp-annual');
   assert.ok(await card.evaluate(el=>el.getBoundingClientRect().top>=0 && el.getBoundingClientRect().top<innerHeight));
   const mapLink=new URL(await page.locator('#cp-annual + a[href^="intelligence-map/"]').evaluate(a=>a.href));
   assert.equal(mapLink.searchParams.get('company'),dir.companies.find(c=>c.listingIds.includes('ref:XHEL:STERV')).id);
   assert.equal(new URL(page.url()).searchParams.get('id'),'ref:XHEL:STERV');
   const two=annualRows.find(r=>r.filings.length>1&&r.filings.every(x=>x.published==null));
   if(two){
     await visit('company-preview.html?id='+encodeURIComponent(two.listingIds[0]));
     assert.match(await card.innerText(),/Published unknown/);
     assert.deepEqual(await card.locator('a').evaluateAll(links=>links.map(a=>a.href)),two.filings.map(x=>x.url));
   }
 }
 const duplicate=structuredClone(annualRows[0]);
 await page.route('**/data/fundamentals-esef-v1.json',r=>r.fulfill({json:{
   ...require('../data/fundamentals-esef-v1.json'),companies:[...annualRows,duplicate]}}));
 await visit('company-preview.html?id='+encodeURIComponent(duplicate.listingIds[0])+'#cp-annual');
 assert.match(await page.locator('#cp-annual-status').innerText(),/unavailable/i);
 assert.equal(await page.evaluate(()=>document.activeElement.id),'cp-annual-status');
 assert.equal(await page.locator('#cp-annual').count(),0);
 assert.equal(await page.locator('[data-capability="Financial statements"].yes').count(),0);
 await page.unroute('**/data/fundamentals-esef-v1.json');
 const releases=[
   ...require('../data/grid-financial-evidence-n55c.json').rows,
   ...require('../data/grid-company-updates-n57d.json').additionalFinancials,
   ...Object.entries(require('../data/fundamentals.json').companies).map(([listingId,r])=>
     ({listingId,period:r.period,end:r.asOf,published:r.published,source:r.sourceUrl,
       metrics:Object.entries(r.metrics).map(([key,v])=>[key,v,r.currency+(['eps','dividendPerShare'].includes(key)?'/share':'')])}))
 ];
 assert.equal(releases.length,12);
 const auditProfiles=()=>page.evaluate(async ({rows,reports,releases})=>{
  const annual=new Map(reports.flatMap(report=>report.listingIds.map(key=>[key,report])));
  const cache=new Map(),request=window.fetch.bind(window);
  window.fetch=async (url,options)=>{
   if(!cache.has(url))cache.set(url,request(url,options).then(async r=>({ok:r.ok,json:async()=>r.ok?JSON.parse(await r.clone().text()):null})));
   const r=await cache.get(url);
   if(!r.ready){const obj=await r.json();r.json=async()=>obj;r.ready=true}
   return r;
  };
  const out=[];
  for(const row of rows)for(const id of row.listingIds.length?row.listingIds:[row.id]){
    history.replaceState(null,"","?id="+encodeURIComponent(id));
    document.querySelector("#cp-view").replaceChildren();
    const profile=await import("./sw2/company-v2.js?case="+encodeURIComponent(id));
    await profile.profileReady;
    const q=s=>document.querySelector(s),caps=[...document.querySelectorAll("[data-capability]")],button=q("#cp-save");
    const filing=annual.get(id),card=q('#cp-annual');
    const result=releases.find(r=>r.listingId===id),panel=q('#cp-reported');
    if(!!result!==!!panel)throw Error('reported listing '+id);
    if(result){
      const text=panel.textContent,amounts=[...panel.querySelectorAll('dd')].map(el=>el.textContent);
      if(panel.querySelector('a')?.href!==result.source||!text.includes(result.period)||!text.includes(result.end)||
         !text.includes('Published '+(result.published??'unknown'))||!text.includes(result.scope??'consolidation scope unspecified')||
         (id==='grid:XKRX:267260'&&!text.includes('Yonhap · secondary source'))||
         result.metrics.length!==amounts.length||result.metrics.some(([,v,unit],i)=>
           amounts[i]!==v.toLocaleString('en-US',{maximumSignificantDigits:17})+' '+unit)||
         panel.scrollWidth>panel.clientWidth+1||!!card!==(id==='grid:XNYS:CLF'))throw Error('reported figures '+id);
    }
    if(filing){
      if(!card||!card.textContent.includes(filing.issuerLei)||!card.textContent.includes(filing.currency)||
         !card.textContent.includes(filing.periodStart+' to '+filing.periodEnd)||
         card.scrollWidth>card.clientWidth+1)throw Error('report identity or overflow '+id);
      const ratioCard=card.querySelector('[aria-label="Calculated ratios"]');
      const m=filing.metrics, expectedRatios=[];
      for(const [label,num,den] of [["Total equity / assets",m.equity,m.assets],["Cash / assets",m.cash,m.assets],
        ["Operating profit / revenue",m.operatingIncome,m.insuranceRevenue==null&&m.revenueFromContracts==null?m.revenue:null]]){
        if(num!=null&&Number(den)>0)expectedRatios.push(label,(num/den*100).toLocaleString("en-US",{maximumFractionDigits:2})+"%");
      }
      const actualRatios=[...(ratioCard?.querySelectorAll("dt,dd")||[])].map(x=>x.textContent);
      if(JSON.stringify(actualRatios)!==JSON.stringify(expectedRatios)||
         !card.textContent.includes("Consolidation is unverified")||!card.textContent.includes("not been manually reviewed"))
        throw Error("calculated financial context "+id);
      const links=[...card.querySelectorAll('a')];
      if(links.length!==filing.filings.length||filing.filings.some((f,i)=>links[i].href!==f.url||
         !links[i].parentNode.textContent.includes('Published '+(f.published??'unknown')+' · Available '+f.available)))throw Error('report source '+id);
      const labels=[...card.querySelectorAll('dt')].map(n=>n.textContent);
      for(const [key,label] of [['netIncome','Net profit · total'],['parentNetIncome','Net profit · parent shareholders'],
          ['equity','Equity · total'],['parentEquity','Equity · parent shareholders'],['liabilities','Total liabilities']]){
        if((key in filing.metrics)!==labels.includes(label))throw Error('report scope '+key+' '+id);
      }
    }else if(row.listingIds.some(k=>annual.has(k))){
      const other=q('a[href$="#cp-annual"]');
      if(card||!other||!annual.has(new URL(other.href).searchParams.get('id')))throw Error('cross-class report '+id);
    }
    const mapLink=q(".cp-globe");
    if(!mapLink||new URL(mapLink.href).searchParams.get("company")!==row.id)throw Error("wrong issuer map "+id);
    if(row.kind==="unlisted"&&q("#company-brief").textContent.includes("across share classes"))throw Error("unlisted share classes");
    if(q(".cp-spot time")&&!(Date.parse(q(".cp-spot time").dateTime)<=Date.now()))throw Error("invalid date "+id);
    if(!q("#company-brief")||!q("#intelligence-map")||!q(".cp-groups a")||!q('#cp-view a[href="#company-brief"]')||
       !q('#cp-view a[href="#intelligence-map"]')||!q(".cp-hub").textContent.includes(row.name))throw Error("map or brief "+id);
    if(q(".cp-lanes a")===null||!q("#cp-direct")||!q("#cp-sources")||!q("#cp-comparisons"))throw Error("map navigation "+id);
    if(!button||caps.length!==13||!q(".cp-news")||!q(".cp-actions a[href^='terminal-v2']")||!q("a[href='briefings-v2.html']")||
       (row.id===id&&q("#cp-title").textContent!==row.name))throw Error("profile "+id);
    const saved=button.getAttribute("aria-pressed");button.click();
    if(button.getAttribute("aria-pressed")===saved)throw Error("save "+id);
    button.click();
    const na=caps.filter(x=>x.textContent.includes("N/A")).length;
    if(na!==(row.kind==="listed"?0:4))throw Error("applicability "+id);
    out.push({id,primary:id===row.id,connected:!!q(".cp-branch li"),shared:!!q(".cp-shared li"),leads:!!q(".cp-leads li"),topics:!!q(".cp-topics span"),withBriefSource:!!q('#company-brief a[target="_blank"]'),available:caps.map(x=>x.classList.contains("yes")),na});
  }
  return out;
 },{rows:dir.companies,reports:annualRows,releases});
 const audit=await auditProfiles();
 await page.setViewportSize({width:320,height:840});
 // A new document resets both the module registry and the replay's fetch cache.
 await visit(last.profile);
 const phone=await auditProfiles();
 assert.deepEqual(phone,audit,'Different issuer evidence at phone and desktop widths');
 console.log("ESEF reports",expected.size,"listing routes",audit.length,"phone and desktop passed");
 const primary=audit.filter(r=>r.primary);
 assert.equal(primary.length,dir.coverage.total);
 assert.equal(linkedCount,primary.filter(r=>r.connected).length);
 // The same disclosed percentages must appear once on either issuer class.
 for(const width of [1440,390,320]){
   await page.setViewportSize({width,height:900});
   const profile=async id=>visit('company-preview.html?id='+encodeURIComponent(id)+'#cp-ownership');
   const section=page.locator('#cp-ownership'),cards=section.locator('.cp-stake');
   const checkLayout=async()=>{
     assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false);
     assert.equal(await section.evaluate(el=>el.scrollWidth>el.clientWidth+1),false);
   };
   for(const id of ['ref:XSTO:ERIC B','ref:XSTO:ERIC A']){
     await profile(id);
     assert.equal(await cards.count(),2);
     assert.doesNotMatch(await section.innerText(),/Ownership sources incomplete/);
     assert.match(await section.innerText(),/Individual classes and voting rights may differ/);
     assert.doesNotMatch(await section.innerText(),/held by others|[0-9]% retail|fund ownership/i);
     assert.deepEqual(await cards.locator('svg text').allTextContents(),['9.9%','2.6%']);
     assert.match(await cards.first().innerText(),/2026-09-30/);
     assert.match(await cards.first().innerText(),/2026-10-16/);
     assert.match(await cards.first().innerText(),/role unspecified/);
     await checkLayout();
   }
   if(process.env.MAP5_SHOTS)await section.screenshot({path:path.join(process.env.MAP5_SHOTS,'ericsson-'+width+'.png')});
   await cards.first().locator('.cp-holder').click();
   await page.waitForURL(/INVE-B.ST#cp-ownership/);
   await section.locator('.cp-portfolio summary').press('Enter');
   const abb=section.locator('.cp-portfolio li').filter({hasText:'ABB'});
   assert.match(await abb.innerText(),/14.6% of issuer share capital/);
   await checkLayout();
   await abb.locator('.cp-holder').click();
   await page.waitForURL(/ABB#cp-ownership/);
   await cards.first().waitFor();
   assert.match(await cards.first().innerText(),/Investor AB/);
   await profile('WAWI.OL');
   assert.match(await section.innerText(),/37.04% reported interest/);
   assert.equal(await section.locator('time').textContent(),'2026-10');
   assert.doesNotMatch(await section.innerText(),/37.9%|2026-10-01/);
   const compare=async()=>{
     const details=section.locator('.cp-position-history');
     assert.equal(await details.count(),1);
     assert.equal(await details.evaluate(node=>node.open),false);
     await details.locator('summary').press('Enter');
     assert.match(await details.innerText(),/37\.9%[\s\S]*2026-09-30[\s\S]*37\.04%[\s\S]*basis is unspecified/);
     assert.equal(await details.locator('a').count(),2);
     await checkLayout();
   };
   await compare();
   await profile('WWI.OL');
   await section.locator('.cp-portfolio > summary').press('Enter');
   await compare();
   const unmatched=section.locator('.cp-portfolio li').filter({hasText:'Hyundai Glovis'});
   assert.equal(await unmatched.locator('.cp-holder').count(),0);
   assert.match(await unmatched.innerText(),/Profile match unavailable/);
   await checkLayout();
   for(const id of ['unlisted:1x','unlisted:reetec']){
     await profile(id);
     assert.equal(await section.locator('svg').count(),0);
     assert.match(await section.innerText(),/No verified shareholder percentage/);
     await section.locator('.cp-holder-guide summary').press('Enter');
     assert.match(await section.innerText(),/Nominees and custodians/);
     await checkLayout();
   }
   console.log('MAP5 ownership',width,'ok');
 }
 // With OWN1 installed, reproduce a cached pre-OWN1 graph with intact raw counts.
 if(typeof require("../company-network-v84.js").graph(require("../data/company-relationships.json")).verified==="function"){
   const graphUrl=origin+"company-network-v84.js?v="+asset;
   const source=fs.readFileSync(path.join(root,"company-network-v84.js"),"utf8");
   await page.route(graphUrl,r=>r.fulfill({contentType:"application/javascript",body:source+
     "\n;{const api=window.StockwatchRelationships,build=api.graph;api.graph=data=>{const {nodes,edges}=build(data);return {nodes,edges}}}"}));
   await visit("company-preview.html");
   assert.equal(await page.locator('#cp-group option[value="open"]').count(),0);
   assert.match(await page.locator("body").innerText(),/Connection totals are partial/);
   await visit("company-preview.html?id=ref%3AXSTO%3AABB");
   assert.match(await page.locator("#cp-ownership").innerText(),/Ownership sources incomplete/);
   assert.match(await page.locator("body").innerText(),/Connections may be missing/);
   await page.unroute(graphUrl);
 }
 await page.route(/(company-relationships|issuer-investments|company-history-v1|grid-evidence-registry-v1|ownership-pilot-v1)\.json/,r=>r.fulfill({status:503,body:""}));
 await visit("company-preview.html?id=NVDA#intelligence-map");
 assert.equal(await page.locator(".cp-branch li,.cp-shared li").count(),0);
 assert.match(await page.locator('#cp-direct').textContent(),/unavailable/);
 assert.equal(await page.locator("#cp-comparisons a").count()>0,true);
 assert.equal(await page.locator('#cp-ownership svg').count(),0);
 assert.match(await page.locator('#cp-ownership').innerText(),/Ownership sources incomplete/);
 assert.deepEqual(errors,[]);
 console.log(JSON.stringify({profileRoutes:audit.length,unique:primary.length,capabilities:13*primary.length,na:primary.reduce((n,r)=>n+r.na,0),
    linkedCompanies:linkedCount,shared:primary.filter(r=>r.shared).length,topics:primary.filter(r=>r.topics).length,sourceLeads:primary.filter(r=>r.leads).length,briefsWithExternalSources:primary.filter(r=>r.withBriefSource).length,
    available:primary[0].available.map((_,i)=>primary.filter(r=>r.available[i]).length),errors}));
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
