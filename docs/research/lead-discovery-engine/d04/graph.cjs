function buildGraph(d,asOf){
 const day=x=>typeof x==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x;
 const held=x=>x&&x.publicationAuthorized===false&&x.executionAuthorized===false;
 const url=x=>typeof x==="string"&&/^https:\/\/[^/\s@?#]+(?:\/|$)/.test(x);
 const index=a=>{const m=new Map();for(const x of a){if(!x||typeof x.id!=="string"||!x.id||m.has(x.id))throw Error("duplicate or absent ID");m.set(x.id,x)}return m};
 const nodes=new Map(),edges=new Map(),events=new Map(),skips=[],questions=[];
 const auth={publicationAuthorized:false,executionAuthorized:false,admissionAuthorized:false};
 if(!day(asOf))throw Error("invalid cutoff");
 for(const k of ["rr03","rr04","rr05","med18","med19","d02","register"])if(!held(d[k])||!day(d[k].asOf)||d[k].asOf>asOf)throw Error("unavailable input "+k);
 const legacyNodes=index(d.legacy.entities),legacyEdges=index(d.legacy.relationships);
 if(!day(d.legacy.compiledOn)||d.legacy.compiledOn>asOf||[...legacyEdges.values()].some(e=>!legacyNodes.has(e.from)||!legacyNodes.has(e.to)||e.actualCashFlow!==false||!url(e.sourceUrl)||e.evidenceStatus!=="issuer_disclosed"))throw Error("legacy graph");
 function node(id,kind,label,extra={}){if(typeof label!=="string"||!label.trim())throw Error("missing label");const n={id,kind,label,...extra,...auth};if(nodes.has(id)&&JSON.stringify(nodes.get(id))!==JSON.stringify(n))throw Error("node conflict "+id);nodes.set(id,n);return id}
 function edge(from,to,role,evidence,extra={}){if(!nodes.has(from)||!nodes.has(to)||!Array.isArray(evidence)||!evidence.length||evidence.some(e=>!url(e.url)||!e.id||!e.dataset))throw Error("edge evidence");const id=JSON.stringify([from,to,role]);if(edges.has(id))throw Error("duplicate edge "+id);edges.set(id,{id,from,to,role,evidence,...extra,attributableRevenue:null,...auth});return id}
 const party=name=>node("label:"+name,"reported_party_label",name,{identityStatus:"unresolved_exact_label_not_legal_identity",listingId:null});
 const sourceRefs=(k,ids,rowId)=>{const sources=index(d[k].sources);return [...new Set(ids)].map(id=>{const s=sources.get(id);if(!s||!url(s.url)||!day(s.observedOn)||s.observedOn>asOf||s.publicationAuthorized!==false)throw Error("source reference");if(s.published!==null&&s.published!==undefined&&(!day(s.published)||s.published>asOf))throw Error("source date");return {dataset:k,id:rowId,sourceId:id,url:s.url,published:s.published??null}})};
 function event(id,k,rows,refs,extra={}){if(events.has(id)||rows.some(x=>!held(x)))throw Error("event authority or duplicate");const n=node("event:"+id,"commercial_evidence_event",id);const e={id,node:n,versions:rows.map(x=>({dataset:k,id:x.id,status:x.status??x.stage??x.kind})),sourceRefs:refs,...extra,...auth};events.set(id,e);return e}
 function addParty(e,name,role,refs,extra={}){const p=party(name);return edge(p,e.node,role,refs,extra)}
 const projectMap=new Map();
 for(const k of ["rr03","rr04","med18"]){for(const p of d[k].projects){if(projectMap.has(p.id))throw Error("project duplicate");projectMap.set(p.id,p);node("project:"+p.id,"project_scope",p.name,{scopeId:p.id})}}
 for(const k of ["rr03","rr04"]){
 index(d[k].procurement);const groups=new Map();
 for(const row of d[k].procurement){const key=row.contractKey?`${k}:${row.contractKey}`:row.id;if(!groups.has(key))groups.set(key,[]);groups.get(key).push(row)}
 for(const [id,rows] of groups){
 const p=rows[0];if(rows.some(x=>x.projectId!==p.projectId||JSON.stringify(x.contractorReported)!==JSON.stringify(p.contractorReported)||JSON.stringify(x.amount)!==JSON.stringify(p.amount)))throw Error("conflicting grouped event");
 if(!projectMap.has(p.projectId))throw Error("unmapped project");
 const refs=rows.flatMap(x=>sourceRefs(k,x.sourceIds??[x.sourceId],x.id));
 const e=event(id,k,rows,refs,{projectId:p.projectId,amount:p.amount,amountScope:p.amount?.classification??"unavailable",actualRevenue:null});
 edge(e.node,"project:"+p.projectId,"documented_project_scope",refs);
 const names=Array.isArray(p.contractorReported)?p.contractorReported:p.contractorReported?[p.contractorReported]:[];
 const role=p.status==="volume_agreement_reported"?"framework_participant":p.status.endsWith("_bundle")||names.length>1?"multi_party_contract_participant":p.status==="signed_collaborative"?"collaborative_contract_party":"reported_contractor";
 for(const name of names)addParty(e,name,role,refs,{stageVersions:e.versions.map(x=>x.status),individualAllocation:null});
 if(p.bidders)for(const name of p.bidders)addParty(e,name,"shortlisted_bidder_not_award",refs);
 for(const x of p.relatedParties??[])addParty(e,x.name,"separate_reported_operator",refs,{reportedRole:x.role});
 if(p.consortium){const c=p.consortium,cr=sourceRefs(k,[c.sourceId],p.id);for(const x of c.members)addParty(e,x.name,"consortium_membership_chronology_held",cr,{consortium:c.name,reportedSharePct:x.sharePct,shareIsRevenue:false})}
 if(p.adHocSupplier)addParty(e,p.adHocSupplier,"ad_hoc_supplier_no_guarantee",refs);
 }}
 for(const k of ["med18","med19"]){index(d[k].procurements);for(const p of d[k].procurements){if(!url(p.source)||!p.supplier||!p.buyer)throw Error("medical procurement");const refs=[{dataset:k,id:p.id,url:p.source,published:day(p.disclosed)?p.disclosed:null}];if(refs[0].published&&refs[0].published>asOf)throw Error("future medical evidence");const e=event(p.id,k,[p],refs,{projectId:p.projectId??null,amount:p.amount===null?null:{value:p.amount,currency:p.currency,taxBasis:p.taxBasis??null,classification:"reported_contract_value"},actualRevenue:null,scope:p.scope});addParty(e,p.supplier,"reported_medical_supplier",refs,{stage:p.stage});addParty(e,p.buyer,"reported_medical_buyer",refs);if(p.projectId){if(!projectMap.has(p.projectId))throw Error("medical project");edge(e.node,"project:"+p.projectId,"documented_project_scope",refs)}}}
 const financialEvents=index(d.rr05.contractEvidence),links=index(d.d02.links),company=index(d.rr05.companies);
 for(const l of links.values()){const x=financialEvents.get(l.id),c=company.get(l.company);if(!held(l)||!held(x)||!held(c)||l.source!==x.source||l.identityBasis!=="retained direct GRK issuer disclosure; reporting group only")throw Error("issuer mapping");
 const refs=sourceRefs("rr05",[x.source],x.id),g=node("issuer:"+c.id,"review_issuer_group",c.name,{identityStatus:"explicit_issuer_research_link_not_admission",listingId:null});
 let e=events.get(x.id);if(e){if(e.amount?.classification!=="contract_value"||x.kind!=="existing_contract_enrichment"||!e.versions.some(v=>v.id===x.id))throw Error("enrichment conflict");e.versions.push({dataset:"rr05",id:x.id,status:x.kind});e.sourceRefs.push(...refs)}else e=event(x.id,"rr05",[x],refs,{projectId:null,amount:{value:x.valueEURm,currency:"EUR",unit:"million",precision:x.precision,classification:x.kind},actualRevenue:null});
 edge(g,e.node,"issuer_reported_group_exposure",refs,{amountScope:l.amountScope,backlogState:x.backlogState});
 for(const name of [x.customer,...(x.customers??[])].filter(Boolean))addParty(e,name,"reported_issuer_customer",refs);
 }
 // Explicit reviewed requirement mappings, not inferred supplier awards.
 const themeRules=[
 ["rr03","proc:NO:jessnes-kl-at","traction_power","overhead contact line and autotransformer system"],
 ["rr04","proc:DK:femern-transformer","transformer_substation","transformer station"],
 ["rr05","event:GRK:merus-keminmaa","transformer_substation","110/33 kV substation, civil works, 110 kV cable to Fingrid"],
 ["rr03","proc:NO:aasland-20261203","heavy_vehicle_charging","rest site and charging-enabling civil infrastructure"],
 ["rr04","proc:DE:ratingen-alstom","digital_signalling",null],
 ["rr04","proc:DE:ries-hitachi","digital_signalling",null]
 ];
 for(const [k,id,theme,scope] of themeRules){const e=events.get(id);if(!e)throw Error("theme missing event");const raw=(k==="rr05"?d[k].contractEvidence:d[k].procurement).find(x=>x.id===id);if(!raw||(scope!==null&&raw.scope!==scope))throw Error("theme scope changed");const refs=e.sourceRefs.filter(x=>x.dataset===k);const n=node("theme:"+theme,"documented_work_scope_category",theme);edge(e.node,n,"documented_scope_category_not_manufacturer",refs,{scope:scope??"official ETCS/signalling project call-off",manufacturer:null})}
 const edgeList=[...edges.values()].sort((a,b)=>a.id.localeCompare(b.id)),eventList=[...events.values()].sort((a,b)=>a.id.localeCompare(b.id)),nodeList=[...nodes.values()].sort((a,b)=>a.id.localeCompare(b.id));
 const reviewRoles=new Set(["reported_contractor","reported_medical_supplier","multi_party_contract_participant","issuer_reported_group_exposure"]);
 for(const n of nodeList.filter(x=>["reported_party_label","review_issuer_group"].includes(x.kind))){
 const ee=edgeList.filter(e=>e.from===n.id&&reviewRoles.has(e.role)),ids=[...new Set(ee.map(e=>e.to.slice(6)))].sort();if(ids.length<2)continue;
 const ev=ids.map(id=>events.get(id)),missing=ev.filter(e=>e.amount===null).length;
 const taskId="W02|repeat-party|"+n.id;
 questions.push({id:taskId,kind:"repeated_commercial_exposure",subject:n.label,subjectId:n.id,eventIds:ids,priority:ids.length>=4?"P1":"P2",owner:"A01",assignment:"A01-20",state:"proposed_detail_existing_assignment_not_dispatched",question:`Verify legal identity, distinct order scope, current delivery/backlog status and attributable financial amounts for ${n.label}; investigate repeated exposure without assuming consolidated revenue.`,missingAmountEvents:missing,limitations:["Exact textual labels or explicit issuer reporting links only; no legal entity consolidation. Multi-party participation is not individual order allocation."],...auth});
 }
 for(const n of nodeList.filter(x=>x.kind==="documented_work_scope_category")){
 const ee=edgeList.filter(e=>e.to===n.id),ids=ee.map(e=>e.from.slice(6)).sort();questions.push({id:"W02|scope|"+n.id,kind:"supplier_gap",subject:n.label,subjectId:n.id,eventIds:ids,priority:ids.length>=2?"P1":"P2",owner:"A01",assignment:"A01-20",state:"proposed_detail_existing_assignment_not_dispatched",question:`Find primary equipment tenders, subcontract awards, delivery schedules and capacity evidence for ${n.label}; distinguish contractor from equipment manufacturer.`,limitations:["No manufacturer or quantity inferred."],...auth});
 }
 const register=index(d.register.records);for(const g of d.register.eventGroups.filter(x=>x.eventKey.startsWith("same_season_robust_deviation|"))){if(g.memberIds.some(id=>!register.has(id)))throw Error("register reference");questions.push({id:"W02|anomaly|"+g.eventKey,kind:"anomaly_followup",subject:g.eventKey,subjectId:g.eventKey,eventIds:[],findingIds:g.memberIds,priority:"P1",owner:"A01",assignment:"A01-20",state:"already_in_assignment_do_not_dispatch_again",question:"Reconcile building permits with actual construction, financing and company-level exposure; test alternative explanations.",limitations:["Statistical threshold crossing is not causal evidence."],...auth})}
 return {schemaVersion:1,version:"D04-v1",asOf,legacy:{entityCount:legacyNodes.size,relationshipCount:legacyEdges.size,disposition:"preserved_separate_no_implicit_joins"},nodes:nodeList,edges:edgeList,events:eventList,questions:questions.sort((a,b)=>a.priority.localeCompare(b.priority)||a.id.localeCompare(b.id)),skips,...auth};
}
module.exports={buildGraph};
