function editorialReview(d,asOf){
 const day=x=>typeof x==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x;
 const held=x=>x&&x.publicationAuthorized===false&&x.executionAuthorized===false;
 const auth={publicationAuthorized:false,executionAuthorized:false};
 const index=(a,k="id")=>{if(!Array.isArray(a))throw Error("array required");const m=new Map();for(const x of a){if(typeof x[k]!=="string"||!x[k]||m.has(x[k]))throw Error("duplicate/absent "+k);m.set(x[k],x)}return m};
 const url=x=>typeof x==="string"&&/^https:\/\/[^/\s@?#]+(?:\/|$)/.test(x);
 if(!day(asOf))throw Error("cutoff");
 for(const k of ["register","agent","pressure","market"])if(!held(d[k])||!day(d[k].asOf)||d[k].asOf>asOf)throw Error("input authority/date "+k);
 const records=index(d.register.records),groups=index(d.register.eventGroups,"eventKey"),events=index(d.agent.events),findings=index(d.agent.findings),sources=index(d.agent.sources),obs=index(d.agent.observations),used=new Set(),cases=new Map(),dispositions=[];
 function add(id,section,subject,priority,kind,refs,metrics,limitations){
  if(cases.has(id)||!refs.length||!limitations.length)throw Error("case schema");
  const c={id,section,subject,priority,kind,refs,metrics,limitations,reviewState:"pending_editorial_and_source_acceptance",briefingEligible:false,novelty:"retained_research_bootstrap_not_new_real_world_event",...auth};
  cases.set(id,c);return c;
 }
 const exactGroupMap={
 "backlog_divergence|grk|2026-09-30":"finance:grk:2026-9M",
 "cash_conversion_deterioration|grk|2026-09-30":"finance:grk:2026-9M",
 "cash_conversion_deterioration|peab|2026-09-30":"finance:peab:2026-9M",
 "orders_sales_imbalance|ht|2026-09-30":"finance:ht:2026-9M",
 "transport_yoy|lorry|NO_lorries_international|freight_work|million_tonne_km|year|2025":"transport:NO:international_lorries:2025",
 "transport_yoy|lorry|NO_lorries_international|vehicle_distance|million_vehicle_km|year|2025":"transport:NO:international_lorries:2025"
 };
 for(const g of groups.values()){
  if(!held(g)||!Array.isArray(g.memberIds)||!g.memberIds.length)throw Error("group");
  const members=g.memberIds.map(id=>{const x=records.get(id);if(!held(x)||used.has(id)||x.eventKey!==g.eventKey||!day(x.knownFrom)||x.knownFrom>d.register.asOf||!Array.isArray(x.urls)||!x.urls.length||!x.urls.every(url))throw Error("membership/evidence");used.add(id);return x});
  const key=exactGroupMap[g.eventKey]??g.eventKey;
  const section=g.eventKey.startsWith("tariff|")?"Medicine":g.eventKey.startsWith("transport_yoy|")?"Transport":g.eventKey.startsWith("same_season_robust_deviation|")?"Housing & construction":g.eventKey.startsWith("contract|")?"Commercial contracts":"Company financials";
  const refs=members.map(x=>({dataset:"register",id:x.id,sourceUrls:x.urls,knownFrom:x.knownFrom}));
  const metrics=members.map(x=>({findingId:x.id,metric:x.metric}));
  const limits=members.flatMap(x=>x.limitations??[]);
  if(cases.has(key)){const c=cases.get(key);c.refs.push(...refs);c.metrics.push(...metrics);c.limitations.push(...limits)}
  else add(key,section,members[0].subject,section==="Medicine"||section==="Transport"?"P2":"P1","retained_algorithm_research",refs,metrics,limits);
 }
 if(used.size!==records.size)throw Error("orphan member");
 function agentEvidence(e){if(!held(e)||!day(e.observedOn)||e.observedOn>d.agent.asOf||e.knownFrom!==null&&(!day(e.knownFrom)||e.knownFrom>e.observedOn)||!Array.isArray(e.sourceIds)||!e.sourceIds.length||!e.limitations||!e.counterEvidence)throw Error("agent event");return e.sourceIds.map(id=>{const s=sources.get(id);if(!held(s)||!url(s.url)||!day(s.observedOn)||s.observedOn>d.agent.asOf)throw Error("agent source");return {dataset:"agent",id:e.id,sourceId:id,url:s.url,knownFrom:e.knownFrom,observedOn:e.observedOn}})}
 // Attach corroboration and counter-evidence to the exact existing anomaly, not a second story.
 for(const [eid,key] of [["macro:CZ:permits:2026-Q2","same_season_robust_deviation|CZ|2026-Q2"],["macro:HR:permits:2026-Q3","same_season_robust_deviation|HR|2026-Q3"]]){
  const e=events.get(eid),c=cases.get(key);if(!e||!c||!c.refs.some(x=>x.id===e.leadFindingId))throw Error("anomaly identity");
  c.refs.push(...agentEvidence(e));c.counterEvidence=e.counterEvidence;c.agentContext=e.detail;c.limitations.push(e.limitations);c.priority="P1";
 }
 const u=events.get("contract:svk:uppsala:dlkv"),den=obs.get(u.materialityDenominator);
 if(!held(den)||den.entity!=="dlkv"||den.metric!=="sales_revenue"||den.period!=="2025-FY"||den.scope!=="consolidated"||den.unit!=="EUR"||!Number.isFinite(den.value)||den.value<=0||u.issuerCurrency!=="EUR"||u.issuerAmountQualifier!=="strict_lower_bound"||u.contractShare!==null||!day(u.issuerReportKnownFrom)||u.issuerReportKnownFrom>d.agent.asOf||!Number.isFinite(u.issuerAmount)||u.issuerAmount<=0)throw Error("Uppsala denominator");
 const denSrc=sources.get(den.source);if(!held(denSrc)||!url(denSrc.url)||!day(den.knownFrom)||den.knownFrom>u.issuerReportKnownFrom||!day(den.observedOn)||den.observedOn>d.agent.asOf)throw Error("Uppsala source date");
 const uc=add("contract|"+u.id,"Commercial contracts","Dalekovod","P0","gross_contract_scale_research", [...agentEvidence(u),{dataset:"agent",id:den.id,sourceId:den.source,url:denSrc.url,knownFrom:den.knownFrom}],{grossLowerBoundEUR:u.issuerAmount,fySalesEUR:den.value,ratioStrictLowerBoundPct:100*u.issuerAmount/den.value,amountDisclosureDay:u.issuerReportKnownFrom,attributableRevenue:null},[u.limitations,"Gross value compared with consolidated revenue; not supplier share, future sales or expected return."]);
 uc.counterEvidence=u.counterEvidence;
 // Recalculate the financial finding from its actual financial observations; the agent F2 links to a different KPT construction event.
 const ks=sources.get("koei");if(!held(ks)||!url(ks.url))throw Error("KONCAR source");
 const kr=[],kg={};
 for(const m of ["sales_revenue","order_intake","backlog","operating_cash_flow","net_profit"]){
  const a=obs.get(`koei|${m}|2025-9M|consolidated|koei`),b=obs.get(`koei|${m}|2026-9M|consolidated|koei`);
  for(const x of [a,b]){if(!held(x)||x.entity!=="koei"||x.metric!==m||x.unit!=="EUR"||x.scope!=="consolidated"||x.source!=="koei"||x.comparisonHeld===true||!Number.isFinite(x.value)||x.value<=0||!day(x.knownFrom)||!day(x.observedOn)||x.knownFrom>x.observedOn||x.observedOn>d.agent.asOf)throw Error("KONCAR row");kr.push({dataset:"agent",id:x.id,sourceId:x.source,url:ks.url,knownFrom:x.knownFrom})}
  if(a.definition!==b.definition||a.period!=="2025-9M"||b.period!=="2026-9M"||a.knownFrom!==b.knownFrom)throw Error("KONCAR comparison");
  kg[m]={prior:a.value,current:b.value,yoyPct:(b.value/a.value-1)*100};
 }
 const kc=add("finance:koei:2026-9M","Company financials","KONČAR","P0","reported_financial_comparison",kr,{...kg,orderSalesGrowthSpreadPP:kg.order_intake.yoyPct-kg.sales_revenue.yoyPct},["Reported consolidated comparisons; group perimeter and working capital require review. Operating cash flow locator was text-only in agent report. No claim of organic growth."]);
 kc.counterEvidence="Cash flow declined despite order intake and net profit growth.";
 const other=[["capacity:skoda:2025","Supply chain","Škoda Group","P1"],["medicine:NO:reference-pricing","Medicine","Norwegian reference pricing","P1"]];
 for(const [id,section,subject,p] of other){const e=events.get(id);const c=add("agent|"+id,section,subject,p,"context_research",agentEvidence(e),{detail:e.detail},[e.limitations]);c.counterEvidence=e.counterEvidence}
 for(const f of findings.values()){
  if(!held(f)||!events.has(f.eventId)||!["investigate","downgrade","reject","held"].includes(f.disposition))throw Error("agent disposition");
  // Preserve all dispositions; don't turn rejected claims into positive headlines.
  dispositions.push({findingId:f.id,eventId:f.eventId,subject:f.subject,claim:f.claim,disposition:f.disposition,priority:f.priority,reviewedByLead:false,evidenceLinkNote:f.id==="A01-20-F2"?"Financial claim independently recalculated above from actual financial rows; linked KPT event is not its financial denominator.":null,...auth});
 }
 for(const f of index(d.pressure.findings).values()){
  if(!held(f)||f.kind!=="planning_scale_context"||f.metrics.notShortage!==true||!Array.isArray(f.sourceUrls)||!f.sourceUrls.every(url))throw Error("pressure classification");
 }
 if(d.pressure.shortageAssessment.compatibleDemandSupplyPairs!==0||d.pressure.shortageAssessment.quantifiedShortage!==null||d.market.eligible!==0||d.market.events.some(e=>e.returns!==null))throw Error("changed eligibility: review required");
 const context={planningIndicators:d.pressure.findings.map(x=>({id:x.id,subject:x.subject,region:x.region,metrics:x.metrics,sourceUrls:x.sourceUrls})),quantifiedShortage:null,marketEventCandidates:d.market.events.filter(e=>e.eventStudyCandidate).length,eligibleMarketReturns:0,notice:"Planning context not shortage proof; event studies unavailable; no investment forecasts."};
 const list=[...cases.values()].map(c=>({...c,limitations:[...new Set(c.limitations)]})).sort((a,b)=>a.priority.localeCompare(b.priority)||a.id.localeCompare(b.id));
 return {schemaVersion:1,version:"D06-review-v1",asOf,editionKey:`D06-review-v1|bootstrap|${asOf}`,editionType:"research_bootstrap_not_daily_or_weekly_public_edition",cases:list,agentDispositions:dispositions.sort((a,b)=>a.findingId.localeCompare(b.findingId)),context,approvedDaily:[],approvedWeekly:[],...auth};
}
module.exports={editorialReview};
