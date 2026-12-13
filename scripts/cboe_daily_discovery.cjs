// Read the public provider's UI to discover the actual daily file, not guessed CDN paths.
const {chromium}=require("playwright"),fs=require("node:fs");
const URL="https://www.cboe.com/markets/eu/equities/transparency-data/";
(async()=>{
 const browser=await chromium.launch();
 try{
 const page=await browser.newPage({acceptDownloads:false});
 await page.goto(URL,{waitUntil:"domcontentloaded",timeout:30000});
 async function dismissConsent(){
  const reject=page.locator("#onetrust-reject-all-handler");
  if(await reject.isVisible())await reject.click();
  const confirm=page.getByRole("button",{name:/^Confirm My Choices$|^Reject All(?: Cookies)?$/i});
  if(await confirm.count()===1&&await confirm.isVisible())await confirm.click();
 }
 await dismissConsent();
 const boxes=page.getByRole("combobox");
 await boxes.first().waitFor({timeout:20000});
 // Cboe offered a date filter (4 boxes) until Dec 2026; the page now lists the latest session only (3 boxes).
 const boxCount=await boxes.count();
 if(boxCount!==4&&boxCount!==3)throw Error("unexpected provider filter count");
 const hasDates=boxCount===4;
 async function choose(index,pattern){
  await dismissConsent();
  const box=boxes.nth(index);
  try{await box.click({timeout:5000})}catch(e){await dismissConsent();await box.click({timeout:10000})}
  const options=page.getByRole("option");
  // The new page renders a list only after the click settles; retry once if none appear.
  try{await options.first().waitFor({timeout:5000})}catch(e){await dismissConsent();await box.click({timeout:10000});await options.first().waitFor({timeout:10000})}
  const labels=await options.allTextContents();
  console.log("CBOE_FILTER "+JSON.stringify({index,labels}));
  const match=options.filter({hasText:pattern});
  if(await match.count()!==1)throw Error("provider filter label not unique");
  await match.click();
 }
 await choose(0,/^Equit(?:ies|y)(?:\s*(?:\/|&|and)\s*ETFs)?$/i);
 await choose(1,/DXE|CEUX/i);
 await choose(2,/post.?trade|^trade$/i);
 // Latest completed UTC date; no fabricated date selection.
 const now=Date.now(); const today=new Date(now).toISOString().slice(0,10);
 let prior=[],days;
 if(hasDates){
  await boxes.nth(3).click();
  const opts=page.getByRole("option"),labels=await opts.allTextContents();
  console.log("CBOE_DATE_OPTIONS "+JSON.stringify(labels));
  prior=labels.map(label=>({label,date:label.match(/\d{4}-\d{2}-\d{2}/)?.[0]})).filter(x=>x.date&&x.date<today&&now-Date.parse(x.date)<=5*86400000).sort((a,b)=>b.date.localeCompare(a.date));
  if(!prior.length)throw Error("no prior trading day offered");
  days=prior[0].date.replaceAll("-","");
  await opts.filter({hasText:prior[0].label}).click();
 }else{
  // Only the latest session is offered: take its date from the single daily link the page shows.
  const shown=page.locator('a[href*="cdn.cboe.com/data/europe/equities/delayed_data/"][href$="_daily.csv"]');
  await shown.first().waitFor({timeout:15000});
  const dates=[...new Set((await shown.evaluateAll(xs=>xs.map(x=>x.href))).map(h=>(h.match(/_CEUX_(\d{8})_daily\.csv$/i)||[])[1]).filter(Boolean))];
  if(dates.length!==1)throw Error("no unique daily session offered");
  const iso=dates[0].slice(0,4)+"-"+dates[0].slice(4,6)+"-"+dates[0].slice(6,8);
  if(!(iso<today&&now-Date.parse(iso)<=5*86400000))throw Error("no prior trading day offered");
  days=dates[0];
  console.log("CBOE_DATE_OPTIONS "+JSON.stringify({latestOnly:iso}));
 }
 const links=page.locator('a[href*="cdn.cboe.com/data/europe/equities/delayed_data/"]');
 await links.first().waitFor({timeout:15000});
 const all=await links.evaluateAll(xs=>xs.map(x=>x.href));
 console.log("CBOE_LINK_SHAPES "+JSON.stringify({first:all.slice(0,3),last:all.slice(-3),daily:all.filter(s=>/\/daily\/|\/full.day\/|\d{8}\.csv(?:\.gz)?$|\.zip$|\.csv\.gz$/i.test(s)).slice(0,12)}));
 const eligible=[...new Set(all.filter(s=>{const u=new globalThis.URL(s);return u.protocol==="https:"&&u.hostname==="cdn.cboe.com"&&/^\/data\/europe\/equities\/delayed_data\/.*\/eqt_(?:trade|posttrade)_CEUX_\d{8}_daily\.csv$/i.test(u.pathname)&&u.pathname.endsWith("_"+days+"_daily.csv")}))];
 console.log("CBOE_DAILY_DISCOVERY "+JSON.stringify({eligible,linkCount:all.length}));
 if(eligible.length!==1)throw Error("no unique full-day EU trade file");
 fs.writeFileSync(process.argv[2],eligible[0]);
 // Optional review-only second completed session. Never invent a CDN path.
 if(process.argv[3]){
  fs.writeFileSync(process.argv[3],"");
  const second=prior.find(x=>x.date<prior[0].date&&Math.floor((Date.parse(today)-Date.parse(x.date))/86400000)<=4);
  if(second){
   await boxes.nth(3).click();
   const option=page.getByRole("option").filter({hasText:second.label});
   if(await option.count()!==1)throw Error("prior session option not unique");
   await option.click();
   const suffix="_"+second.date.replaceAll("-","")+"_daily.csv";
   const priorLinks=page.locator('a[href$="'+suffix+'"]');
   try{await priorLinks.first().waitFor({timeout:10000})}catch{}
   const candidates=[...new Set((await priorLinks.evaluateAll(xs=>xs.map(x=>x.href))).filter(s=>{const u=new globalThis.URL(s);return u.protocol==="https:"&&u.hostname==="cdn.cboe.com"&&!u.search&&!u.hash&&u.pathname.startsWith("/data/europe/equities/delayed_data/")&&u.pathname.endsWith(suffix)&&/eqt_(?:trade|posttrade)_CEUX_/i.test(u.pathname)}))];
   if(candidates.length>1)throw Error("ambiguous previous daily file");
   if(candidates.length===1)fs.writeFileSync(process.argv[3],candidates[0]);
   console.log("CBOE_PRIOR_DISCOVERY "+JSON.stringify({date:second.date,available:candidates.length===1}));
  }else console.log("CBOE_PRIOR_DISCOVERY "+JSON.stringify({available:false,reason:"No second completed date offered within existing four-day window"}));
 }
 }finally{await browser.close()}
})().catch(e=>{console.error(e.message);process.exit(1)});
