function materiality(d,m,asOf){
 const day=x=>typeof x==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x;
 const held=x=>x&&x.publicationAuthorized===false&&x.executionAuthorized===false, positive=x=>Number.isFinite(x)&&x>0, url=x=>typeof x==="string"&&/^https:\/\/[^/\s@?#]+(?:\/|$)/.test(x);
 const index=a=>{const out=new Map();for(const x of a){if(!x||typeof x.id!=="string"||!x.id||out.has(x.id))throw Error("duplicate or absent ID");out.set(x.id,x)}return out};
 if(!day(asOf)||[d.finance,d.europe,d.norway,m].some(x=>!held(x)||!day(x.asOf)||x.asOf>asOf))throw Error("availability/authority");
 const f=d.finance,sources=index(f.sources),companies=index(f.companies),events=index(f.contractEvidence),links=index(m.links),observations=index(f.observations),groups=new Map(),findings=[],context=[],skips=[],catalogue=[];
 for(const k of ["europe","norway"]){index(d[k].procurement);for(const p of d[k].procurement){if(!held(p))throw Error("procurement authority");const id=p.contractKey?`${k}:${p.contractKey}`:p.id;if(!groups.has(id))groups.set(id,[]);groups.get(id).push({dataset:k,row:p})}}
 for(const [id,g] of groups){const p=g[0].row, conflict=g.some(({row:q})=>JSON.stringify(p.amount)!==JSON.stringify(q.amount)||JSON.stringify(p.contractorReported)!==JSON.stringify(q.contractorReported)||p.projectId!==q.projectId);
 const disposition=conflict?"conflicting_versions":!p.amount?"amount_unavailable":!["contract_value","contract_value_not_revenue"].includes(p.amount.classification)?"non_attributable_value_type":events.has(id)?"issuer_enrichment_same_event":"issuer_financial_link_unavailable";
 catalogue.push({id,versions:g.map(({dataset,row})=>({dataset,id:row.id,status:row.status})),disposition,publicationAuthorized:false,executionAuthorized:false})}
 function denom(company,anchor){
 const rows=[...observations.values()].filter(o=>{const s=sources.get(o.source);return held(o)&&o.actual===true&&o.company===company.id&&o.currency===company.currency&&o.unit==="million"&&positive(o.value)&&o.basis==="issuer_group_reported"&&o.definitionVersion==="as_reported"&&held(s)&&day(s.observedOn)&&s.observedOn<=f.asOf&&s.published<=s.observedOn&&url(s.url)&&day(s.published)&&day(o.periodEnd)&&o.periodEnd<=s.published&&s.published<=anchor&&o.periodEnd<anchor});
 const interim=rows.filter(o=>o.metric==="revenue"&&["Q1","H1","9M"].includes(o.periodKind)).sort((a,b)=>b.periodEnd.localeCompare(a.periodEnd)||sources.get(b.source).published.localeCompare(sources.get(a.source).published)||a.id.localeCompare(b.id));
 if(!interim.length)return null;const cur=interim[0],y=Number(cur.periodEnd.slice(0,4)),p=String(y-1),suffix=cur.periodEnd.slice(5);
 if(cur.periodStart!==`${y}-01-01`||({Q1:"03-31",H1:"06-30","9M":"09-30"})[cur.periodKind]!==suffix||interim.filter(o=>o.source===cur.source&&o.periodEnd===cur.periodEnd).length!==1)return null;
 const get=(metric,end,kind,start)=>{const a=rows.filter(o=>o.source===cur.source&&o.metric===metric&&o.periodEnd===end&&o.periodKind===kind&&o.periodStart===start);return a.length===1?a[0]:null};
 const prior=get("revenue",`${p}-${suffix}`,cur.periodKind,`${p}-01-01`),fy=get("revenue",`${p}-12-31`,"FY",`${p}-01-01`),back=get("backlog",cur.periodEnd,"point_in_time",null);
 if(!prior||!fy||!back||fy.value<prior.value||!positive(fy.value-prior.value+cur.value))return null;
 return {ltm:fy.value-prior.value+cur.value,backlog:back.value,periodEnd:cur.periodEnd,published:sources.get(cur.source).published,url:sources.get(cur.source).url,rows:[fy.id,prior.id,cur.id,back.id]};
 }
 for(const l of links.values()){
 if(!held(l)||!events.has(l.id)||!companies.has(l.company)||!["issuer_order","issuer_bundle"].includes(l.amountScope)||l.identityBasis!=="retained direct GRK issuer disclosure; reporting group only")throw Error("mapping invalid");
 const e=events.get(l.id),c=companies.get(l.company),s=sources.get(e.source);
 const fail=reason=>skips.push({id:e.id,reason});
 if(!held(e)||!held(c)||!held(s)||!day(s.observedOn)||s.observedOn>f.asOf||s.published>s.observedOn||!["expected_Q4_not_verified_recorded","issuer_reports_recorded_Q4","unknown"].includes(e.backlogState)||!url(s.url)||l.source!==e.source||c.currency!=="EUR"||!positive(e.valueEURm)||!day(s.published)||s.published>asOf||!["approximate","approximate_preliminary","close_to"].includes(e.precision)){fail("invalid source/amount");continue}
 const buyer=catalogue.find(x=>x.id===e.id);
 if(buyer){const p=groups.get(e.id)[0].row;if(buyer.versions.length!==1||buyer.disposition!=="issuer_enrichment_same_event"||p.status!=="signed"||p.eventDate!==e.signature||p.alternateAmount?.classification!=="same_contract_issuer_translation"||p.alternateAmount?.currency!=="EUR"||p.alternateAmount?.value!==e.valueEURm*1e6){fail("conflicting buyer/issuer evidence");continue}}
 if(e.signature!==null&&!day(e.signature)){fail("invalid signature date");continue}
 const anchor=e.signature||s.published;if(anchor>s.published){fail("invalid chronology");continue}
 const den=denom(c,anchor);if(!den){fail("missing compatible pre-event financials");continue}
 const row={id:`D02-v1|${e.id}`,eventId:e.id,company:c.id,amountEURm:e.valueEURm,precision:e.precision,amountScope:l.amountScope,signature:e.signature,announced:s.published,backlogState:e.backlogState,ltmRevenueEURm:den.ltm,backlogEURm:den.backlog,denominatorPeriodEnd:den.periodEnd,denominatorPublished:den.published,revenueScalePct:100*e.valueEURm/den.ltm,backlogScalePct:100*e.valueEURm/den.backlog,evidence:{issuerEvent:e.id,financialRows:den.rows,buyerVersions:buyer?.versions||[],urls:[s.url,den.url]},knownFrom:[d.finance.asOf,d.norway.asOf,d.europe.asOf,m.asOf].sort().at(-1),limitation:"Approximate gross order scale only; no revenue recognition, profit, or projected backlog. No allocation across years.",publicationAuthorized:false,executionAuthorized:false};
 if(!e.signature||l.amountScope!=="issuer_order")context.push({...row,classification:"context_only_signature_or_bundle"});else if(row.revenueScalePct>=3||row.backlogScalePct>=2)findings.push({...row,classification:"materiality_research_lead"});else context.push({...row,classification:"below_threshold"});
 }
 for(const e of events.values())if(!links.has(e.id))skips.push({id:e.id,reason:"no explicit issuer link"});
 return {schemaVersion:1,version:"D02-v1",asOf,thresholds:{revenuePct:3,backlogPct:2},catalogue:catalogue.sort((a,b)=>a.id.localeCompare(b.id)),findings:findings.sort((a,b)=>a.id.localeCompare(b.id)),context:context.sort((a,b)=>a.id.localeCompare(b.id)),skips,publicationAuthorized:false,executionAuthorized:false};
}
module.exports={materiality};
