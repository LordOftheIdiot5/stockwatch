function detectFinancialSignals(packet, observedBlob){
  // The caller-supplied blob identifier is not a proof of byte authenticity.
  const version="b04-signal-research-v1";
  const expectedBlob="57868ce03757b018b22b20b4f227030d8433f5d4";
  const fail=(m)=>{throw Error(m)};
  const check=(b,m)=>{if(!b)fail(m)};
  const validDate=s=>typeof s==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
  const days=(s,e)=>(Date.parse(e)-Date.parse(s))/86400000+1;
  const money=x=>Number.isSafeInteger(x);
  const pct=(a,b)=>a!==null&&b!==null&&b>0?100*(a/b-1):null;
  const ratio=(a,b)=>a!==null&&b!==null&&b>0?100*a/b:null;
  const diff=(a,b)=>a!==null&&b!==null?a-b:null;
  const round=x=>x===null?null:Math.round(x*100)/100;
  const cohort={NVDA:["0001045810","0001045810-26-000101","78bcdf2153a5672d33fdce460ec1d00108fdf8f4",34],DELL:["0001571996","0001571996-26-000054","6ad5db577a414892ad15e00732d8b3cd6f292213",32],WMT:["0000104169","0000104169-26-000174","ca76b8a770a25d3548b301cf8ad4459ee4bb6fe3",39]};
  check(observedBlob===expectedBlob,"input blob identifier mismatch");
  check(packet&&packet.schemaVersion===1&&packet.kind==="retained_as_filed_performance_research"&&packet.asOf==="2026-12-10"&&packet.stage==="0c88057b604086e90361027256cc36366e0a1926"&&packet.taxonomy==="us-gaap"&&packet.currency==="USD","packet identity");
  check(["productionAuthorized","publicationAuthorized","valuationAuthorized"].every(k=>packet[k]===false),"authority flags");
  check(Array.isArray(packet.companies)&&packet.companies.length===3&&new Set(packet.companies.map(c=>c.ticker)).size===3,"cohort");
  const results=[];
  for(const c of [...packet.companies].sort((a,b)=>a.ticker.localeCompare(b.ticker,"en"))){
    const p=Object.hasOwn(cohort,c.ticker)?cohort[c.ticker]:null;
    check(p&&c.cik===p[0]&&c.accession===p[1]&&c.source?.blob===p[2]&&c.source?.path===`data/sec-companyfacts/${c.cik}.json`&&Array.isArray(c.facts)&&c.facts.length===p[3],"issuer identity");
    check(validDate(c.source.filed)&&c.source.filed<=packet.asOf&&c.source.sourceClock==="2026-12-10T00:15:49Z"&&c.source.filed<=c.source.sourceClock.slice(0,10),"source clock");
    const url=`https://www.sec.gov/Archives/edgar/data/${Number(c.cik)}/${c.accession.replaceAll("-","")}/${c.accession}-index.htm`;
    check(c.source.sourceUrl===url,"source url");
    const keys=new Set();
    for(const f of c.facts){
      check(f&&typeof f.tag==="string"&&["USD","USD/shares","shares"].includes(f.unit)&&Number.isFinite(f.value)&&f.accession===c.accession&&f.form==="10-Q"&&f.filed===c.source.filed&&f.sourceUrl===url&&validDate(f.end)&&f.end<=f.filed&&(f.start===null||(validDate(f.start)&&f.start<=f.end)),"fact metadata");
      const key=JSON.stringify([f.tag,f.unit,f.start,f.end]);
      check(!keys.has(key),"duplicate fact");keys.add(key);
    }
    for(const k of ["q","pq","y","py"]){
      const a=c[k];check(a&&validDate(a.start)&&validDate(a.end)&&a.start<=a.end&&a.end<=c.source.filed,"period");
      const n=days(a.start,a.end);check(k.length===1&&k==="q"||k==="pq"?n>=80&&n<=100:n>=250&&n<=290,"period duration");
    }
    check(c.q.end===c.y.end&&c.pq.end===c.py.end&&c.y.start<c.q.start&&c.py.start<c.pq.start&&days(c.pq.end,c.q.end)>=350&&days(c.pq.end,c.q.end)<=380&&Math.abs(days(c.q.start,c.q.end)-days(c.pq.start,c.pq.end))<=7&&Math.abs(days(c.y.start,c.y.end)-days(c.py.start,c.py.end))<=7,"period alignment");
    check(c.balance?.end===c.q.end&&validDate(c.priorBalance?.end)&&days(c.priorBalance.end,c.y.start)===2,"balance alignment");
    const get=(tag,start,end)=>{
      const a=c.facts.filter(f=>f.tag===tag&&f.unit==="USD"&&f.start===start&&f.end===end);
      check(a.length<=1,"ambiguous monetary fact");
      if(!a.length)return null;
      check(money(a[0].value),"invalid monetary value");return a[0].value;
    };
    const flow=(a)=>{
      const revenue=get("Revenues",a.start,a.end),op=get("OperatingIncomeLoss",a.start,a.end),net=get("NetIncomeLoss",a.start,a.end),ocf=get("NetCashProvidedByUsedInOperatingActivities",a.start,a.end),cap=get("PaymentsToAcquirePropertyPlantAndEquipment",a.start,a.end);
      check(revenue===null||revenue>=0,"negative revenue");check(cap===null||cap>=0,"negative capex");
      const fcf=diff(ocf,cap);check(fcf===null||money(fcf),"unsafe cash arithmetic");
      const vals={revenue,operatingIncome:op,netIncome:net,operatingCashFlow:ocf,ppePayments:cap,simpleFreeCashFlow:fcf,operatingMarginPct:ratio(op,revenue)};
      for(const [k,v] of Object.entries(vals))check(v===a[k],"derived flow mismatch "+k);
      return {revenue,op,net,ocf,cap,fcf,margin:vals.operatingMarginPct,conversion:ratio(ocf,net)};
    };
    const bal=(a)=>{
      const cash=get("CashAndCashEquivalentsAtCarryingValue",null,a.end),cur=get("LongTermDebtCurrent",null,a.end),non=get("LongTermDebtNoncurrent",null,a.end),equity=get("StockholdersEquity",null,a.end);
      for(const n of [cash,cur,non])check(n===null||n>=0,"negative balance component");
      const debt=cur!==null&&non!==null?cur+non:null;check(debt===null||money(debt),"unsafe debt arithmetic");
      for(const [k,v] of Object.entries({cash,currentLongTermDebt:cur,noncurrentLongTermDebt:non,combinedLongTermDebt:debt,equity}))check(v===a[k],"derived balance mismatch "+k);
      return {cash,cur,non,debt,equity};
    };
    const q=flow(c.q),pq=flow(c.pq),y=flow(c.y),py=flow(c.py),b=bal(c.balance),pb=bal(c.priorBalance);
    const revenue=pct(q.revenue,pq.revenue),op=pct(q.op,pq.op),net=pct(q.net,pq.net),margin=diff(q.margin,pq.margin),ocf=pct(y.ocf,py.ocf),fcf=pct(y.fcf,py.fcf),conversion=diff(y.conversion,py.conversion),debt=pct(b.debt,pb.debt),noncurrent=pct(b.non,pb.non);
    const signals=[];
    function emit(id,values,unit,period,rule,trigger,missingReason="required value or positive comparison base unavailable"){
      const missing=values.some(x=>x===null);
      signals.push({id,status:missing?"unavailable":trigger?"triggered":"not_triggered",values:values.map(round),unit,period,rule,reason:missing?missingReason:null});
    }
    emit("revenue_growth",[revenue],"percent","quarter_year_on_year","reported revenue change >= 20%",revenue>=20);
    emit("margin_expansion",[margin],"percentage_points","quarter_year_on_year","operating margin change >= 1 pp",margin>=1);
    emit("margin_contraction",[margin],"percentage_points","quarter_year_on_year","operating margin change <= -1 pp",margin<=-1);
    emit("operating_profit_net_income_divergence",[op,net],"percent","quarter_year_on_year","operating profit rises and net income falls",op>0&&net<0);
    emit("cash_conversion_deterioration",[conversion],"percentage_points","nine_month_year_on_year","OCF/net income ratio falls >= 10 pp",conversion<=-10);
    emit("cash_flow_earnings_divergence",[ocf,pct(y.net,py.net)],"percent","nine_month_year_on_year","OCF falls while net income rises, or reverse",ocf*pct(y.net,py.net)<0);
    emit("free_cash_flow_decline",[fcf],"percent","nine_month_year_on_year","simple FCF change <= -15%",fcf<=-15);
    emit("free_cash_flow_growth",[fcf],"percent","nine_month_year_on_year","simple FCF change >= 20%",fcf>=20);
    emit("capital_expenditure_pressure",[pct(y.cap,py.cap),fcf],"percent","nine_month_year_on_year","PPE payments rise >= 15% while simple FCF falls",pct(y.cap,py.cap)>=15&&fcf<0);
    emit("long_term_debt_component_growth",[debt],"percent","fiscal_year_start_to_period_end","sum of current and noncurrent long-term debt rises >= 15%",debt>=15,"one or more debt components missing or prior sum nonpositive");
    emit("noncurrent_long_term_debt_growth",[noncurrent],"percent","fiscal_year_start_to_period_end","noncurrent long-term debt rises >= 15%",noncurrent>=15);
    emit("negative_book_equity",[b.equity],"USD","period_end","reported stockholders equity below zero",b.equity<0);
    emit("revenue_acceleration",[null],"percentage_points","sequential_year_on_year_growth","requires earlier quarterly year-on-year growth observation",false,"earlier quarter pair not supplied");
    results.push({ticker:c.ticker,cik:c.cik,accession:c.accession,source:c.source,periods:{q:[c.q.start,c.q.end],pq:[c.pq.start,c.pq.end],y:[c.y.start,c.y.end],py:[c.py.start,c.py.end],balance:[c.priorBalance.end,c.balance.end]},metrics:{quarterRevenueGrowthPct:round(revenue),quarterOperatingMarginChangePp:round(margin),quarterOperatingIncomeGrowthPct:round(op),quarterNetIncomeGrowthPct:round(net),nineMonthOcfGrowthPct:round(ocf),nineMonthSimpleFcfGrowthPct:round(fcf),nineMonthOcfNetIncomeRatioPct:round(y.conversion),priorNineMonthOcfNetIncomeRatioPct:round(py.conversion),nineMonthCashConversionChangePp:round(conversion),longTermDebtComponentGrowthPct:round(debt),noncurrentLongTermDebtGrowthPct:round(noncurrent)},signals});
  }
  const all=results.flatMap(x=>x.signals);
  return {schemaVersion:1,kind:"financial_signal_research",ruleVersion:version,asOf:packet.asOf,inputBlobIdentifier:observedBlob,results,counts:{issuers:results.length,evaluations:all.length,triggered:all.filter(x=>x.status==="triggered").length,notTriggered:all.filter(x=>x.status==="not_triggered").length,unavailable:all.filter(x=>x.status==="unavailable").length},limitations:["Fixed three-issuer pilot and heuristic thresholds selected for research, not calibrated or recommendations.","Only same-filing reported-period arithmetic; no accounting-certified comparable growth or causal inference.","No independent proof of the source byte digest, completeness, actual reporting scope or US GAAP readiness.","OCF/net income is a descriptive cash conversion proxy, only positive net income base; simple FCF subtracts tagged PPE payments only.","Debt components are not total indebtedness; missing inputs unavailable, not zero; noncurrent and combined debt signals overlap.","No valuation, EPS adjustment, market timing, organic growth or publication authorization."],productionAuthorized:false,publicationAuthorized:false,valuationAuthorized:false};
}

export { detectFinancialSignals };
