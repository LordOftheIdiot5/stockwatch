// Offline corporate annual-account CSV adapter. No network, publication or person-level ingestion.
function normalizeNorwegianAccounts(csv,orgnr){
  // Strict subset of the observed quoted, semicolon-separated BRREG CSV dialect.
  if(typeof orgnr!=="string"||!/^\d{9}$/.test(orgnr)||orgnr==="000000000")throw Error("invalid_orgnr");
  const weights=[3,2,7,6,5,4,3,2];
  const check=(11-weights.reduce((n,w,i)=>n+w*Number(orgnr[i]),0)%11)%11;
  if(check!==Number(orgnr[8]))throw Error("invalid_orgnr_checksum");
  if(typeof csv!=="string"||!csv.length||csv.length>2000000)throw Error("invalid_csv");
  const lines=csv.replace(/^\uFEFF/,"").replace(/\r\n/g,"\n").split("\n");
  if(lines[lines.length-1]==="")lines.pop();
  if(lines.length<1||lines.length>101)throw Error("invalid_row_count");
  function fields(line){
    if(!/^"(?:[^"\r\n]|"")*"(?:;"(?:[^"\r\n]|"")*")*$/.test(line))throw Error("unsupported_csv_dialect");
    return [...line.matchAll(/"((?:[^"\r\n]|"")*)"(?:;|$)/g)].map(m=>m[1].replace(/""/g,'"'));
  }
  const headers=fields(lines[0]);
  if(new Set(headers).size!==headers.length)throw Error("duplicate_header");
  const identity=["id","journalnummer","regnskapstype","virksomhet.organisasjonsnummer","virksomhet.organisasjonsform","tidsperiode.fraDato","tidsperiode.tilDato","valuta","regnskapsprinsipper.regnskapsregler"];
  const metrics={
    totalAssets:"eiendeler.sumEiendeler",
    totalEquity:"egenkapitalGjeld.egenkapital.sumEgenkapital",
    totalLiabilities:"egenkapitalGjeld.gjeldOversikt.sumGjeld",
    cashAndBankDeposits:"eiendeler.sumBankinnskuddOgKontanter",
    operatingRevenue:"resultatregnskapsResultat.driftsresultat.driftsinntekter.sumDriftsinntekter",
    operatingResult:"resultatregnskapsResultat.driftsresultat.driftsresultat",
    annualResult:"resultatregnskapsResultat.aarsresultat"
  };
  if([...identity,...Object.values(metrics)].some(k=>!headers.includes(k)))throw Error("missing_required_header");
  const validDay=x=>/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x+"T00:00:00Z"))&&new Date(x+"T00:00:00Z").toISOString().slice(0,10)===x;
  const seen=new Set(),accounts=[];
  for(const line of lines.slice(1)){
    const cells=fields(line);if(cells.length!==headers.length)throw Error("column_count_mismatch");
    const r=Object.fromEntries(headers.map((k,i)=>[k,cells[i]]));
    const id=r.id,journal=r.journalnummer,scope=r.regnskapstype,start=r["tidsperiode.fraDato"],end=r["tidsperiode.tilDato"],currency=r.valuta,standard=r["regnskapsprinsipper.regnskapsregler"],legalForm=r["virksomhet.organisasjonsform"];
    if(!/^[1-9]\d{0,19}$/.test(id)||seen.has(id)||!/^\d{6,20}$/.test(journal)||r["virksomhet.organisasjonsnummer"]!==orgnr||!["KONSERN","SELSKAP"].includes(scope)||!validDay(start)||!validDay(end)||start>end||!/^[A-Z]{3}$/.test(currency)||!/^[A-Z0-9_]{1,80}$/.test(standard)||!["AS","ASA"].includes(legalForm))throw Error("invalid_account_identity");
    seen.add(id);
    const sourceUrl=`https://data.brreg.no/regnskapsregisteret/regnskap/${orgnr}/${id}`;
    const observations=Object.entries(metrics).map(([metric,sourceField])=>{
      const value=r[sourceField];
      if(value!==""&&!/^-?(?:0|[1-9]\d{0,29})(?:\.\d{1,12})?$/.test(value))throw Error("invalid_decimal");
      return {metric,sourceField,value:value===""?null:value,currency};
    });
    accounts.push({accountId:id,journalNumber:journal,orgnr,legalForm,scope,start,end,currency,accountingStandard:standard,sourceUrl,observations});
  }
  accounts.sort((a,b)=>a.end.localeCompare(b.end)||a.start.localeCompare(b.start)||a.scope.localeCompare(b.scope)||a.accountId.localeCompare(b.accountId));
  return {schemaVersion:1,source:"BRREG annual accounts",orgnr,sourceUrl:`https://data.brreg.no/regnskapsregisteret/regnskap/${orgnr}/csv`,accounts,notice:"Reported decimal strings; scope, currency and journal preserved. No inferred publication dates, conversion, completeness or accounting-equivalence claims."};
}

export {normalizeNorwegianAccounts};
