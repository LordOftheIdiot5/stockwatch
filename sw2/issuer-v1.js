import {companyIndex} from "./common-v2.js?v=2h10";

function validLei(value){
  if(typeof value!=="string"||!/^[A-Z0-9]{18}\d{2}$/.test(value))return false;
  const digits=[...value].map(c=>parseInt(c,36)).join("");
  return BigInt(digits)%97n===1n;
}
function day(s){
  return typeof s==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&
    new Date(s).toISOString().slice(0,10)===s;
}
const cleared=x=>x&&!x.private&&!x.restricted&&!x.reviewOnly&&!x.revoked&&!x.held&&!x.reviewRequired;
function annualSource(kind,doc,r){
  const end=r.periodEnd, days=1+(Date.parse(end)-Date.parse(r.periodStart))/86400000;
  const esef=kind==="esef", asOf=esef?doc.asOf:doc.generated?.slice?.(0,10);
  if(!cleared(doc)||!cleared(r)||doc.schemaVersion!==1||doc.dataset!==kind+"-annual-fundamentals"||
     !day(asOf)||Date.parse(asOf)>Date.now()||!day(r.periodStart)||!day(end)||end>asOf||days<350||days>380||
     typeof r.currency!=="string"||!/^[A-Z]{3}$/.test(r.currency)||!Array.isArray(r.filings)||!r.filings.length)return false;
  const m=r.metrics;
  if(!m||m.assets===undefined||(m.netIncome===undefined&&m.parentNetIncome===undefined)||
     Object.values(m).some(v=>typeof v!=="string"||!/^-?\d+(?:\.\d+)?$/.test(v)||!Number.isFinite(Number(v))))return false;
  if(!esef){
    const f=r.filings[0], a=f?.accession;
    return r.currency==="USD"&&r.filings.length===1&&cleared(f)&&typeof r.issuerCik==="string"&&
      /^\d{10}$/.test(r.issuerCik)&&typeof a==="string"&&/^\d{10}-\d{2}-\d{6}$/.test(a)&&
      f.url==="https://www.sec.gov/Archives/edgar/data/"+Number(r.issuerCik)+"/"+a.replaceAll("-","")+"/"+a+"-index.htm"&&
      day(f.published)&&end<=f.published&&f.published<=asOf;
  }
  if(!validLei(r.issuerLei)||m.equity===undefined||r.consolidationVerified!==false||
     r.identityMatch!=="exact_isin_mic_figi_to_lei_unreviewed")return false;
  const prefix="https://filings.xbrl.org/filing/"+r.issuerLei+"-"+end+"-ESEF-";
  const links=new Set();
  for(const f of r.filings){
    if(!cleared(f)||typeof f.url!=="string"||!f.url.startsWith(prefix)||!/^[A-Z]{2}-\d+$/.test(f.url.slice(prefix.length))||
       links.has(f.url)||!day(f.available)||f.available<end||f.available>asOf||
       (f.published!=null&&(!day(f.published)||f.published<end||f.published>f.available)))return false;
    links.add(f.url);
  }
  return true;
}

// Only the v1 ESEF projection guarantees one period and currency and agreement
// across filing versions. New unit, scope or conflict metadata needs review.
function annualRatios(doc,row){
  const known=(obj,keys)=>Object.keys(obj).every(key=>keys.includes(key));
  if(doc.source!=="https://filings.xbrl.org/"||
     !known(doc,["schemaVersion","dataset","asOf","generated","source","sourceTerms","notice","companies","coverage"])||
     !known(row,["listingIds","issuerLei","periodStart","periodEnd","currency","metrics","filings","consolidationVerified","identityMatch"])||
     !row.filings.every(f=>known(f,["url","published","available"]))||
     !["EUR","DKK","SEK","NOK","USD","CAD"].includes(row.currency))return [];
  const m=row.metrics, ratios=[];
  if(!known(m,["assets","cash","equity","parentEquity","liabilities","operatingCashFlow","ppePurchases",
      "netIncome","parentNetIncome","operatingIncome","revenue","revenueFromContracts","insuranceRevenue"]))return [];
  function add(label,numerator,denominator){
    if(numerator===undefined||!(Number(denominator)>0))return;
    const percent=Number(numerator)/Number(denominator)*100;
    if(Number.isFinite(percent))ratios.push({label,percent});
  }
  add("Total equity / assets",m.equity,m.assets);
  add("Cash / assets",m.cash,m.assets);
  // Neither contract nor insurance revenue is a substitute for total revenue.
  if(m.revenueFromContracts===undefined&&m.insuranceRevenue===undefined)
    add("Operating profit / revenue",m.operatingIncome,m.revenue);
  return ratios;
}

// Count all claims before validation so a conflicting record cannot be silently overwritten.
export function annualReports(d){
  const directory=companyIndex(d), out=new Map();
  if(!directory||d.onboard.signed!==true||!Number.isSafeInteger(d.onboard.generation)||
     !/^[a-f0-9]{64}$/.test(d.onboard.payloadHash))return out;
  const owner=new Map(), claims=new Map(), identities=new Map(), records=[];
  for(const issuer of directory)for(const id of issuer.listingIds)owner.set(id,issuer.id);
  for(const [kind,doc] of [["esef",d.fund],["sec",d.sec]]){
    if(!Array.isArray(doc?.companies))continue;
    for(const row of doc.companies){
      const ids=row?.listingIds;
      if(!Array.isArray(ids)||!ids.length)continue;
      const identity=kind==="esef"?row.issuerLei:row.issuerCik;
      identities.set(identity,(identities.get(identity)||0)+1);
      const issuers=new Set(ids.map(id=>owner.get(id)));
      for(const issuer of issuers)claims.set(issuer,(claims.get(issuer)||0)+1);
      if(issuers.size===1&&!issuers.has(undefined)&&new Set(ids).size===ids.length)
        records.push({kind,doc,row,identity,issuer:owner.get(ids[0])});
    }
  }
  for(const {kind,doc,row,identity,issuer} of records){
    if(claims.get(issuer)!==1||identities.get(identity)!==1||!annualSource(kind,doc,row))continue;
    const ratios=kind==="esef"?annualRatios(doc,row):[];
    for(const id of row.listingIds)out.set(id,{...row,kind,ratios});
  }
  return out;
}

// These reviewed releases are distinct from annual statements. Listing, source,
// scope and units must be reviewed together if a feed changes its report.
const releases=new Map([
  ["grid:XZAG:KOEI",{feed:"gridResults",mic:"XZAG",isin:"HRKOEIRA0009",name:"KONČAR",
    url:"https://koncar.hr/en/news/revenue-exceeds-eur-1-billion-first-nine-months-eur-175-billion-new-orders-secured",
    period:"9M 2026",end:"2026-09-30",published:"2026-10-29",scope:"Consolidated group",
    units:{"Revenue":"EURm","Revenue YoY":"%","EBITDA margin":"%","New orders":"EURm","Order backlog":"EURm","Export share":"%"}}],
  ["grid:XETR:ENR",{feed:"gridResults",mic:"XETR",isin:"DE000ENER6Y0",name:"Siemens Energy",
    url:"https://www.siemens-energy.com/content/siemensenergy-aem/global/en/home/press-releases/earnings-release-q4-fy-2026--siemens-energy-reports-a-record-yea.html",
    period:"FY 2026",end:"2026-09-30",published:"2026-11-11",scope:"Grid Technologies segment",
    units:{"Comparable revenue growth":"%","Profit margin before special items":"%","New orders":"EURm"}}],
  ["NKT.CO",{feed:"gridResults",mic:"XCSE",isin:null,name:"NKT A/S",
    url:"https://investors.nkt.com/financial-reports/nkt-as-interim-report-q1-q3-2026-continued-solid-financial-and-operational-execution/",
    period:"9M 2026",end:"2026-09-30",published:"2026-11-19",scope:"Consolidated group; backlog = Transmission segment",
    units:{"Revenue":"EURm","Revenue at standard metal prices":"EURm","Operational EBITDA margin (standard metal prices)":"%","Transmission backlog":"EURm","Free cash flow (issuer definition)":"EURm"}}],
  ["grid:XSWX:RSGN",{feed:"gridResults",mic:"XSWX",isin:"CH1107979838",name:"R&S Group Holding",
    url:"https://ir.the-rsgroup.com/key-financial-figures",
    period:"H1 2026",end:"2026-06-30",published:"2026-09-16",scope:"Consolidated group",
    units:{"Net sales":"CHFm","Sales YoY":"%","EBITDA margin":"%","Order backlog":"CHFm","Backlog YoY":"%"}}],
  ["grid:XTSE:HPS.A",{feed:"gridResults",mic:"XTSE",isin:"CA4085491039",name:"Hammond Power Solutions",
    url:"https://emea.hammondpowersolutions.com/news/2026/october/Quarter-3-2026-Financial-Results",
    period:"Q3 2026",end:"2026-09-30",published:"2026-10-29",scope:"Consolidated group; backlog growth = Power Magnetics",
    units:{"Revenue":"CADm","Sales YoY":"%","Adjusted EBITDA margin":"%","Power Magnetics backlog YoY":"%"}}],
  ["grid:XKRX:267260",{feed:"gridResults",mic:"XKRX",isin:"KR7267260008",name:"HD Hyundai Electric",
    url:"https://en.yna.co.kr/view/AEN20261027006451320",
    period:"Q3 2026",end:"2026-09-30",published:"2026-10-27",scope:"Consolidated group",
    units:{"Revenue YoY":"%","Operating profit":"KRWm","Operating profit YoY":"%","Order backlog":"USDm"}}],
  ["grid:XKRX:298040",{feed:"gridResults",mic:"XKRX",isin:"KR7298040007",name:"Hyosung Heavy Industries",
    url:"https://www.hyosungheavyindustries.com/en/company/ir/financial/income-statement",
    period:"FY 2025",end:"2025-12-31",published:null,scope:"Consolidated group",
    units:{"Revenue":"KRWm","Operating profit":"KRWm","Net income":"KRWm"}}],
  ["grid:XNYS:CLF",{feed:"extraResults",mic:"XNYS",isin:"US1858991011",name:"Cleveland-Cliffs",
    url:"https://www.sec.gov/Archives/edgar/data/764065/000076406526000112/clf-202609308xkex991.htm",
    period:"Q3 2026",end:"2026-09-30",published:"2026-10-19",scope:"Consolidated group",
    units:{"Revenue":"USDm","Net income":"USDm","Adjusted EBITDA":"USDm","Liquidity":"USDm"}}],
  ["grid:XIST:ASTOR",{feed:"extraResults",mic:"XIST",isin:"TREASTR00013",name:"Astor Enerji",
    url:"https://www.kap.org.tr/en/Bildirim/1696065",
    period:"9M 2026",end:"2026-09-30",published:"2026-11-09",scope:"Consolidated; reported TRY",
    units:{"Revenue":"TRYm","Gross profit":"TRYm","Q3 revenue":"TRYm"}}],
  ["NOVO-B.CO",{feed:"quarterResults",mic:"XCSE",isin:null,name:"Novo Nordisk",
    url:"https://www.novonordisk.com/news-and-media/news-and-ir-materials/news-details.html?id=919765",
    period:"Q3 2026 (three months)",end:"2026-09-30",published:"2026-11-04",scope:"Novo Nordisk company announcement 65/2026",
    units:{"revenue":"DKK","operatingIncome":"DKK","adjustedOperatingIncome":"DKK"}}],
  ["VOLV-B.ST",{feed:"quarterResults",mic:"XSTO",isin:null,name:"Volvo B",
    url:"https://www.volvogroup.com/en/news-and-media/news/2026/oct/volvo-group--the-third-quarter-2026.html",
    period:"Q3 2026 (three months)",end:"2026-09-30",published:"2026-10-23",scope:"AB Volvo regulated Q3 announcement",
    units:{"revenue":"SEK","operatingIncome":"SEK","adjustedOperatingIncome":"SEK","eps":"SEK/share"}}],
  ["ref:XOSL:EQNR",{feed:"quarterResults",mic:"XOSL",isin:"NO0010096985",name:"Equinor",
    url:"https://www.equinor.com/news/equinor-third-quarter-2026-results",
    period:"Q3 2026 (three months)",end:"2026-09-30",published:null,scope:"Equinor Q3 results release",
    units:{"netIncome":"USD","operatingIncome":"USD","adjustedOperatingIncome":"USD","dividendPerShare":"USD/share"}}]
]);
export const hasReportedRelease=id=>releases.has(id);
const quarterLabels={revenue:"Revenue",operatingIncome:"Operating income",adjustedOperatingIncome:"Adjusted operating income",
  netIncome:"Net income",eps:"Earnings per share",dividendPerShare:"Dividend per share"};
function publicRelease(r){
  return cleared(r)&&!r.privateOnly&&!r.blocked&&!r.unverified&&!r.pendingReview&&!r.evaluationOnly&&
    r.publicDisplay!==false&&r.approved!==false&&r.publishable!==false;
}
export function reportedFigures(d,id){
  const rule=releases.get(id);
  if(!rule||d.onboard?.signed!==true||!Number.isSafeInteger(d.onboard.generation)||
     !/^[a-f0-9]{64}$/.test(d.onboard.payloadHash))return null;
  const issuer=companyIndex(d)?.find(row=>row.id===id);
  if(issuer?.kind!=="listed"||issuer.mic!==rule.mic||issuer.isin!==rule.isin||issuer.name!==rule.name)return null;

  // Count competing claims across all three feeds before checking any one row.
  const claims=[];
  for(const [feed,key] of [["gridResults","rows"],["extraResults","additionalFinancials"]]){
    const rows=d[feed]?.[key];
    if(Array.isArray(rows))for(const r of rows)if(r?.listingId===id)claims.push([feed,r]);
  }
  const quarters=d.quarterResults?.companies;
  if(quarters&&Object.hasOwn(quarters,id))claims.push(["quarterResults",quarters[id]]);
  if(claims.length!==1||claims[0][0]!==rule.feed)return null;
  const doc=d[rule.feed], r=claims[0][1], quarter=rule.feed==="quarterResults";
  if(!publicRelease(doc)||doc.schemaVersion!==1||!publicRelease(r)||!r.metrics||
     (r.listingId!=null&&r.listingId!==id)||(r.ticker!=null&&r.ticker!==id)||
     (quarter?r.sourceUrl:r.source)!==rule.url||(quarter?r.sourceName:r.scope)!==rule.scope||
     (quarter?r.asOf:r.end)!==rule.end||r.period!==rule.period||(r.published??null)!==rule.published||
     !day(rule.end)||Date.parse(rule.end)>Date.now()||
     (rule.published&&(!day(rule.published)||rule.published<rule.end||Date.parse(rule.published)>Date.now())))return null;
  if(quarter?(typeof r.metrics!=="object"||Array.isArray(r.metrics)):
     (!Array.isArray(r.metrics)||typeof r.note!=="string"||!r.note.trim()))return null;
  const raw=quarter?Object.entries(r.metrics).map(([key,value])=>
    [key,value,["eps","dividendPerShare"].includes(key)?r.currency+"/share":r.currency]):r.metrics;
  const seen=new Set(), metrics=[];
  for(const item of raw){
    if(!Array.isArray(item)||item.length!==3)return null;
    const [key,value,unit]=item;
    if(typeof key!=="string"||!Object.hasOwn(rule.units,key)||unit!==rule.units[key]||seen.has(key)||
       (value!==null&&!Number.isFinite(value)))return null;
    seen.add(key);
    metrics.push({label:quarter?quarterLabels[key]:key,value,unit});
  }
  if(!metrics.some(m=>m.value!==null))return null;
  return {metrics,url:rule.url,period:rule.period,end:rule.end,published:rule.published,
    scope:quarter?"Issuer results · consolidation scope unspecified":rule.scope,note:quarter?null:r.note,
    source:quarter?r.sourceName:id==="grid:XKRX:267260"?"Yonhap · secondary source":"Original release"};
}

// Retained Stockwatch evidence. Market values stay attached to their own listing.
export function unlistedNews(d) {
  const out=[];
  for(const [doc,reviewed] of [[d.cards,true],[d.unlisted,false]]) for(const x of doc?.items || []){
    if(!x.company || !x.title || !Number.isFinite(Date.parse(x.date)))continue;
    try{
      const url=new URL(x.url);
      if(url.protocol!=="https:"||url.username||url.password||(!reviewed && (x.tier!=="named reference"||
          url.hostname!=="news.google.com"||!url.pathname.startsWith("/rss/articles/"))))continue;
    }catch{continue}
    out.push({...x,ticker:"unlisted:"+x.company,headline:x.title,published:x.date,identityTier:reviewed?"reviewed":"named_reference"});
  }
  return out;
}

// Use the published coverage audit, never quote pairs or undated chart points.
function priceSeries(u,audit){
  const generated=audit?.generated;
  if(typeof generated!=="string"||!/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|\+00:00)$/.test(generated))return null;
  const stamp=Date.parse(generated);
  const day=s=>typeof s==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&
    Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
  if(u.issuer?.kind!=="listed"||!Array.isArray(u.issuer.listingIds)||!u.issuer.listingIds.includes(u.id)||
     !day(generated.slice(0,10))||!Number.isFinite(stamp)||stamp>Date.now())return null;
  const quote=u.c||u.ms;
  if(quote?.date&&(!day(quote.date)||quote.date>generated.slice(0,10)))return null;
  const hits=[];
  for(const [group,key] of [[audit.licensedEquityHistory,"ticker"],[audit.licensedReferenceHistory,"listingId"]]){
    if(!Array.isArray(group?.details))continue;
    for(const row of group.details)if(row?.[key]===u.id)hits.push({group,row});
  }
  if(hits.length!==1)return null;
  const [{group,row}]=hits;
  const excluded=r=>r.private||r.privateOnly||r.restricted||r.revoked||r.reviewOnly||r.reviewRequired||
    r.held||r.unverified||r.pendingReview||r.evaluationOnly||r.blocked||r.displayOnly||r.stale||
    (r.status!==undefined&&!["available","partial"].includes(r.status))||
    ["publicDisplay","historicalStorage","identityReviewed","redistributionPermitted","publicRawRedistribution",
      "rawRedistributionPermitted","public","approved","publishable"].some(k=>k in r&&r[k]!==true);
  if(!["available","partial"].includes(group.status)||group.series!==group.details.length||
     [audit,group,row].some(excluded)||
     !Number.isSafeInteger(row.observations)||row.observations<2||!day(row.first)||!day(row.last)||
     row.first>=row.last||Date.parse(row.last)>stamp||row.observations>1+(Date.parse(row.last)-Date.parse(row.first))/86400000||
     typeof row.source!=="string"||!row.source.trim()||typeof row.currency!=="string"||!/^[A-Z]{3}$/.test(row.currency)||
     !["raw","split_only","dividend_inclusive"].includes(row.adjustmentBasis)||row.adjusted!==(row.adjustmentBasis!=="raw"))return null;
  if(group===audit.licensedEquityHistory){
    for(const address of [row.sourceUrl,row.licenseReference]){
      try{
        if(typeof address!=="string")return null;
        const url=new URL(address);
        if(url.protocol!=="https:"||url.username||url.password)return null;
      }catch{return null;}
    }
  }
  if((row.listingId!=null&&row.listingId!==u.id)||(row.ticker!=null&&row.ticker!==u.id)||
     (row.mic!=null&&row.mic!==u.mic)||(row.isin!=null&&row.isin!==u.isin)||
     (quote?.currency&&quote.currency!==row.currency))return null;
  return row;
}

export function evidence(u,d){
  const company=u.issuer, keys=new Set(company?.listingIds?.length?company.listingIds:[u.id]);
  const periods=d.history?.payloadHash===d.onboard?.payloadHash && d.history?.generation===d.onboard?.generation
    ? d.history?.periods?.[company?.id || u.id] : null;
  const ops=(d.metrics?.companies||[]).filter(r=>keys.has(r.ticker)).flatMap(c=>c.series.flatMap(s=>
    s.observations.filter(v=>Number.isFinite(v.value)&&v.sourceUrl).map(v=>({date:v.periodEnd,title:s.label+" · "+v.value+" "+s.unit,url:v.sourceUrl}))));
  const links=d.network?.get(company.id)||[];
  const research=periods?d.history?.research?.[company.id]:null;
  const events=(d.events?.items||[]).filter(e=>e.ticker===u.id && e.sourceUrl && e.date);
  return {periods,ops,links,research,events,priceSeries:priceSeries(u,d.priceCoverage)};
}

// True = observed here, false = unavailable, null = outside the company's scope.
export function coverageRows(u,news,e){
  const listed=u.kind!=="unlisted", market=v=>listed?!!v:null;
  return [
    ["Company profile",!!u.name],["Price",market(u.c||u.ms)],["Price history",market(e.priceSeries)],
    ["News and filings",!!news.length||!!Object.keys(e.periods||{}).length],["Financial statements",!!u.fund],
    ["Sector",!!u.sector],["Description",!!u.description],["Operating metrics",!!e.ops?.length],
    ["Issuer identifiers",!!(u.issuer?.members.length || u.isin || u.figi)],
    ["Corporate actions",market(e.events?.some(a=>a.type==="corporate_action"))],
    ["Earnings and dividends",market(e.events?.some(a=>["earnings","dividend"].includes(a.type)))],
    ["Contracts and capacity",!!e.links?.some(a=>["supply_contract","service_contract","supplies"].includes(a.kind))],
    ["Briefing archive access",true]
  ];
}
