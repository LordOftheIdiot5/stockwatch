// Read the public provider's UI to discover the actual daily file, not guessed CDN paths.
const {chromium}=require("playwright"),fs=require("node:fs");
const URL="https://www.cboe.com/markets/eu/equities/transparency-data/";
(async()=>{
 const browser=await chromium.launch();
 try{
 const page=await browser.newPage({acceptDownloads:false});
 await page.goto(URL,{waitUntil:"domcontentloaded",timeout:30000});
 const boxes=page.getByRole("combobox");
 await boxes.first().waitFor({timeout:20000});
 if(await boxes.count()!==4)throw Error("unexpected provider filter count");
 async function choose(index,pattern){
  const box=boxes.nth(index);
  await box.click();
  const options=page.getByRole("option");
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
 const date=new Date(Date.now()-86400000).toISOString().slice(0,10);
 const days=date.replaceAll("-","");
 await boxes.nth(3).click();
 const opts=page.getByRole("option"),labels=await opts.allTextContents();
 console.log("CBOE_DATE_OPTIONS "+JSON.stringify(labels));
 const found=labels.filter(x=>x.includes(date)||x.replace(/[^0-9]/g,"")===days);
 if(found.length===1)await opts.filter({hasText:found[0]}).click();
 else {await page.keyboard.press("Escape");}
 const links=page.locator('a[href*="cdn.cboe.com/data/europe/equities/delayed_data/"]');
 await links.first().waitFor({timeout:15000});
 const all=await links.evaluateAll(xs=>xs.map(x=>x.href));
 const eligible=[...new Set(all.filter(s=>{const u=new globalThis.URL(s);return u.protocol==="https:"&&u.hostname==="cdn.cboe.com"&&/^\/data\/europe\/equities\/delayed_data\/.*\/eqt_(?:trade|posttrade)_CEUX_\d{8}\.csv$/i.test(u.pathname)}))];
 console.log("CBOE_DAILY_DISCOVERY "+JSON.stringify({eligible,linkCount:all.length}));
 if(eligible.length!==1)throw Error("no unique full-day EU trade file");
 fs.writeFileSync(process.argv[2],eligible[0]);
 }finally{await browser.close()}
})().catch(e=>{console.error(e.message);process.exit(1)});
