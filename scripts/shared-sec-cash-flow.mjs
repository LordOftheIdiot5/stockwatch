// Offline annual cash-flow calculations on previously normalized SEC snapshots.
function annualCashFlow(snapshot,{asOf}={}){
 const day=x=>typeof x==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x+"T00:00:00Z"))&&new Date(x+"T00:00:00Z").toISOString().slice(0,10)===x;
 if(snapshot?.schemaVersion!==1||snapshot.taxonomy!=="us-gaap"||!Array.isArray(snapshot.observations)||snapshot.observations.length>100000||typeof snapshot.cik!=="string"||!/^\d{10}$/.test(snapshot.cik)||!day(asOf)||!day(snapshot.lastSuccess?.slice(0,10))||asOf>snapshot.lastSuccess.slice(0,10))throw Error("invalid_snapshot_or_cutoff");
 const tags={operatingCash:"NetCashProvidedByUsedInOperatingActivities",capex:"PaymentsToAcquirePropertyPlantAndEquipment",netIncome:"NetIncomeLoss"};
 const eligible=snapshot.observations.filter(r=>r&&Object.values(tags).includes(r.tag)&&["10-K","10-K/A","20-F","20-F/A","40-F","40-F/A"].includes(r.form)&&day(r.filed)&&r.filed<=asOf&&day(r.start)&&day(r.end)&&r.start<=r.end&&r.end<=r.filed&&(Date.parse(r.end)-Date.parse(r.start))/86400000+1>=350&&(Date.parse(r.end)-Date.parse(r.start))/86400000+1<=380);
 const endDates=[...new Set(eligible.map(r=>r.end))].sort();
 const periods=[];
 const blank=(end,reason)=>({end,status:"unavailable",reason,freeCashFlowReason:reason,cashConversionReason:reason,operatingCash:null,capex:null,netIncome:null,freeCashFlow:null,cashConversionBasisPoints:null,evidence:[]});
 for(const end of endDates){
  const rows=eligible.filter(r=>r.end===end);
  const starts=[...new Set(rows.map(r=>r.start))];
  if(starts.length!==1){periods.push(blank(end,"ambiguous-period-start"));continue}
  const date=rows.map(r=>r.filed).sort().at(-1);
  const selected=rows.filter(r=>r.filed===date);
  const accessions=[...new Set(selected.map(r=>r.accession))];
  if(accessions.length!==1){periods.push(blank(end,"ambiguous-filing"));continue}
  const accession=accessions[0],url=`https://www.sec.gov/Archives/edgar/data/${Number(snapshot.cik)}/${String(accession).replaceAll("-","")}/${accession}-index.htm`;
  if(!/^\d{10}-\d{2}-\d{6}$/.test(accession)||selected.some(r=>r.cik!==snapshot.cik||r.taxonomy!=="us-gaap"||r.unit!=="USD"||r.sourceUrl!==url||r.id!==`sec:${snapshot.cik}:us-gaap:${[r.tag,r.unit,r.start,r.end,r.accession].join("|")}`||!Number.isSafeInteger(r.value))){periods.push(blank(end,"invalid-selected-facts"));continue}
  const evidence=[],values={},missing=[];
  let conflict=false;
  for(const [k,tag] of Object.entries(tags)){
   const hits=selected.filter(r=>r.tag===tag);
   if(hits.length>1){conflict=true;break}
   if(!hits.length){values[k]=null;missing.push(k);continue}
   values[k]=BigInt(hits[0].value);evidence.push({metric:k,id:hits[0].id,tag,value:String(hits[0].value),sourceUrl:url});
  }
  if(conflict){periods.push(blank(end,"duplicate-selected-concept"));continue}
  const {operatingCash:oc,capex:cx,netIncome:ni}=values;
  const freeCashFlowReason=oc===null||cx===null?"missing-concepts":cx<0n?"negative-capex-review":null;
  const cashConversionReason=oc===null||ni===null?"missing-concepts":ni<=0n?"nonpositive-net-income":null;
  const ratio=(n,d)=>{const a=n<0n?-n:n;return ((n<0n?-1n:1n)*((a*10000n+d/2n)/d)).toString()};
  periods.push({start:starts[0],end,selectedFiled:date,accession,unit:"USD",status:oc!==null&&cx!==null&&cx>=0n?"reported-inputs-calculated":"partial",reason:cx!==null&&cx<0n?"negative-capex-review":missing.length?"missing-concepts":null,missing,freeCashFlowReason,cashConversionReason,operatingCash:oc?.toString()??null,capex:cx?.toString()??null,netIncome:ni?.toString()??null,freeCashFlow:oc!==null&&cx!==null&&cx>=0n?(oc-cx).toString():null,cashConversionBasisPoints:oc!==null&&ni!==null&&ni>0n?ratio(oc,ni):null,evidence});
 }
 return {schemaVersion:1,cik:snapshot.cik,asOf,periods,notice:"Annual reported cash flow only, latest retained relevant annual filing per exact period at cutoff; no cross-filing fill, no quarterly interpolation. Free cash flow is operating cash less reported PP&E payments, not a company-defined measure. Filing cutoff is not proof of historical data availability; no investment or misconduct determination."};
}

export {annualCashFlow};
