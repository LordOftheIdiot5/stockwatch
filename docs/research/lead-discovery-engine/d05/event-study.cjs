function inventory(d,asOf){
 const day=x=>typeof x==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x;
 const held=x=>x&&x.publicationAuthorized===false&&x.executionAuthorized===false;
 const auth={publicationAuthorized:false,executionAuthorized:false,admissionAuthorized:false};
 const unique=a=>{const m=new Map();for(const x of a){if(!x.id||m.has(x.id))throw Error("duplicate id");m.set(x.id,x)}return m};
 if(!day(asOf)||!held(d.financial)||!held(d.a01)||!day(d.financial.asOf)||!day(d.a01.asOf)||d.financial.asOf>asOf||d.a01.asOf>asOf||!day(d.history.generated.slice(0,10))||d.history.generated.slice(0,10)>asOf)throw Error("availability");
 const h=d.history.licensedEquityHistory;
 if(h.series!==0||h.observations!==0||d.coverage.summary.licensedHistory!==0)throw Error("coverage changed: require explicit licensed price packet review");
 const a=unique(d.a01.events),sources=unique(d.a01.sources),companies=unique(d.a01.candidates),f=unique(d.financial.sources),rows=[];
 for(const e of a.values()){
 if(!held(e)||!day(e.observedOn)||e.observedOn>asOf||e.knownFrom!==null&&(!day(e.knownFrom)||e.knownFrom>e.observedOn)||!e.sourceIds.every(id=>sources.has(id)))throw Error("invalid a01 event");
 const c=companies.get(e.subject);
 const applicable=!!c?.isin&&["signed_contract","issuer_reported_contract"].includes(e.kind);
 const sourceRefs=e.sourceIds.map(id=>({id,url:sources.get(id).url}));
 rows.push({id:e.id,subject:e.subject,kind:e.kind,publicationDay:e.knownFrom,disclosureInstant:null,observedOn:e.observedOn,listingCandidate:c?.listing??null,isinCandidate:c?.isin??null,sourceRefs,eventStudyCandidate:applicable,disposition:applicable?"held_missing_licensed_history_and_exact_disclosure_session":"not_direct_listed_issuer_event",returns:null,limitations:[e.limitations,e.counterEvidence].filter(Boolean),...auth});
 }
 for(const e of unique(d.financial.contractEvidence).values()){
 const s=f.get(e.source);if(!held(e)||!s||!day(s.published)||s.published>asOf||!day(s.observedOn)||s.observedOn>asOf)throw Error("financial event evidence");
 rows.push({id:e.id,subject:"grk",kind:e.kind,publicationDay:s.published,disclosureInstant:null,observedOn:s.observedOn,listingCandidate:"GRK (Helsinki candidate)",isinCandidate:"FI4000517966",sourceRefs:[{id:s.id,url:s.url}],eventStudyCandidate:true,disposition:"held_missing_licensed_history_and_exact_disclosure_session",returns:null,limitations:["Issuer-disclosure research link; not authenticated listing admission. Signature date is not disclosure time."],...auth});
 }
 for(const [subject,id] of [["grk","grk9m"],["ht","ht9m"],["peab","peab9m"]]){
 const s=f.get(id);if(!s||!day(s.published)||s.published>asOf||!day(s.observedOn)||s.observedOn>asOf)throw Error("report");
 rows.push({id:`report:${subject}:${s.published}`,subject,kind:"financial_report",publicationDay:s.published,disclosureInstant:null,observedOn:s.observedOn,listingCandidate:subject==="grk"?"GRK (Helsinki candidate)":null,isinCandidate:subject==="grk"?"FI4000517966":null,sourceRefs:[{id:s.id,url:s.url}],eventStudyCandidate:true,disposition:"held_missing_licensed_history_and_exact_disclosure_session",returns:null,limitations:["Report date only; issuer/listing linkage and market-session mapping need independent review."],...auth});
 }
 unique(rows);
 return {schemaVersion:1,asOf,coverage:{licensedEquitySeries:h.series,licensedEquityObservations:h.observations,legacyBenchmark:d.coverage.summary.listings,legacyDatedPrices:d.coverage.summary.datedPrice,legacyLicensedHistory:d.coverage.summary.licensedHistory,ABRatioObservations:d.history.dailyABIndicators.observations},events:rows.sort((a,b)=>a.id.localeCompare(b.id)),eligible:0,publicationAuthorized:false,executionAuthorized:false};
}
function eventStudy(p){
 // Private review prototype only. Caller must authenticate actual grant and input bytes.
 const instant=x=>typeof x==="string"&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString()===x;
 const day=x=>typeof x==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x;
 const held=reason=>({status:"held",reason,returns:null,publicationAuthorized:false,executionAuthorized:false});
 const positive=x=>Number.isFinite(x)&&x>0;
 if(!p||p.publicationAuthorized!==false||p.executionAuthorized!==false||!instant(p.asOf))return held("authority_or_cutoff");
 const e=p.event,g=p.reviewGrant,cal=p.calendar,s=p.security,b=p.benchmark;
 if(!g||g.reviewedForRetention!==true||g.reviewedForDerivedAnalytics!==true||g.scope!=="private_event_study"||!instant(g.reviewedAt)||g.reviewedAt>p.asOf)return held("rights_review_required");
 if(!e||!instant(e.disclosureAt)||!instant(e.observedAt)||e.disclosureAt>e.observedAt||e.observedAt>p.asOf||e.identityReviewed!==true||!e.sourceId||!e.listingId||!e.isin||!e.mic||!e.currency)return held("event_identity_or_time");
 if(!cal||cal.mic!==e.mic||cal.reviewed!==true||!cal.sourceId||!Array.isArray(cal.sessions)||!cal.sessions.length||!instant(cal.observedAt)||cal.observedAt>p.asOf)return held("calendar_required");
 const sessions=cal.sessions;for(let i=0;i<sessions.length;i++){const x=sessions[i];if(!day(x.date)||!instant(x.closeAt)||i&&(x.date<=sessions[i-1].date||x.closeAt<=sessions[i-1].closeAt))return held("calendar_order")}
 // First close strictly after publication. Exact equality to a close is ambiguous and held.
 if(sessions.some(x=>x.closeAt===e.disclosureAt))return held("disclosure_at_close_ambiguous");
 const start=sessions.findIndex(x=>x.closeAt>e.disclosureAt);
 if(start<1)return held("no_pre_event_session");
 if(!s||!b||s.listingId!==e.listingId||s.isin!==e.isin||s.mic!==e.mic||s.currency!==e.currency||b.mic!==e.mic||b.currency!==e.currency||!b.listingId||b.listingId===s.listingId||b.benchmarkReviewed!==true)return held("series_identity");
 const normalize=x=>{if(x.grantId!==g.id||x.priceBasis!=="reviewed_total_return_index"||x.corporateActionReviewed!==true||x.sourceId!==g.sourceId||!Array.isArray(x.observations))return null;
 const m=new Map();for(const row of x.observations){if(!day(row.date)||!positive(row.value)||!instant(row.observedAt)||row.observedAt>p.asOf||row.observedAt.slice(0,10)<row.date||m.has(row.date)||row.final!==true)return null;m.set(row.date,row)}return m};
 const sm=normalize(s),bm=normalize(b);if(!sm||!bm)return held("price_or_corporate_action_review");
 const windows=[1,5,20].map(n=>{
 const last=start+n-1;if(last>=sessions.length||sessions[last].closeAt>p.asOf)return {sessions:n,status:"pending_window",returns:null};
 const required=sessions.slice(start-1,last+1);if(required.some(x=>!sm.has(x.date)||!bm.has(x.date)||sm.get(x.date).observedAt<x.closeAt||bm.get(x.date).observedAt<x.closeAt))return {sessions:n,status:"missing_session_observation",returns:null};
 const a=required[0].date,z=required.at(-1).date,sr=100*(sm.get(z).value/sm.get(a).value-1),br=100*(bm.get(z).value/bm.get(a).value-1);
 return {sessions:n,status:"review_only",baseDate:a,endDate:z,securityReturnPct:sr,benchmarkReturnPct:br,excessReturnPP:sr-br,evidenceDates:required.map(x=>x.date)};
 });
 return {status:"research_only",eventId:e.id,firstReactionSession:sessions[start].date,windows,limitations:["Close-to-close descriptive benchmark-adjusted return, not a causal abnormal return or predictive test. Uses retained reviewed total-return indices; no trading-cost or confounder model. External grant, identity, calendar, raw bytes and executable authentication remain required."],publicationAuthorized:false,executionAuthorized:false};
}
module.exports={inventory,eventStudy};
