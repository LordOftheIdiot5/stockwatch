import test from 'node:test';
import assert from 'node:assert/strict';
import {normalizeNorwegianAccounts} from '../scripts/shared-brreg-accounts.mjs';

function fixture(){
 const headers=["id","journalnummer","regnskapstype","virksomhet.organisasjonsnummer","virksomhet.organisasjonsform","tidsperiode.fraDato","tidsperiode.tilDato","valuta","regnskapsprinsipper.regnskapsregler","eiendeler.sumEiendeler","egenkapitalGjeld.egenkapital.sumEgenkapital","egenkapitalGjeld.gjeldOversikt.sumGjeld","eiendeler.sumBankinnskuddOgKontanter","resultatregnskapsResultat.driftsresultat.driftsinntekter.sumDriftsinntekter","resultatregnskapsResultat.driftsresultat.driftsresultat","resultatregnskapsResultat.aarsresultat"];
 const rows=[["101","202500001","KONSERN","923609016","ASA","2024-01-01","2024-12-31","USD","IFRS","1000.00","500.00","500.00","","2000.00","-15.00","0.00"],["102","202500001","SELSKAP","923609016","ASA","2024-01-01","2024-12-31","USD","FORENKLET_ANVENDELSE_IFRS","800.00","300.00","500.00","10.00","900.00","-5.00","900719925474099312345.00"]];
 const encode=(header,records)=>[header,...records].map(r=>r.map(v=>'"'+v.replaceAll('"','""')+'"').join(";")).join("\n")+"\n";
 return {headers,rows,encode};
}

function checks(assert,normalize){
 const run=(edit=()=>{})=>{const f=fixture();edit(f);return normalize(f.encode(f.headers,f.rows),"923609016")};
 return [
 ["scopes separate and source IDs retained",()=>{const r=run();assert.equal(r.accounts.length,2);assert.equal(r.accounts[0].scope,"KONSERN");assert.equal(r.accounts[1].scope,"SELSKAP");assert.equal(r.accounts[0].journalNumber,"202500001");assert.equal(r.accounts[0].sourceUrl,"https://data.brreg.no/regnskapsregisteret/regnskap/923609016/101")}],
 ["missing, zero and negative values distinct",()=>{const o=run().accounts[0].observations;assert.equal(o.find(x=>x.metric==="cashAndBankDeposits").value,null);assert.equal(o.find(x=>x.metric==="annualResult").value,"0.00");assert.equal(o.find(x=>x.metric==="operatingResult").value,"-15.00")}],
 ["large decimals are exact strings",()=>assert.equal(run().accounts[1].observations.find(x=>x.metric==="annualResult").value,"900719925474099312345.00")],
 ["wrong identity or invalid checksum rejected",()=>{assert.throws(()=>run(f=>f.rows[0][3]="923609017"),/invalid_account_identity/);const f=fixture();assert.throws(()=>normalize(f.encode(f.headers,f.rows),"923609017"),/invalid_orgnr_checksum/)}],
 ["duplicate account IDs rejected",()=>assert.throws(()=>run(f=>f.rows[1][0]="101"),/invalid_account_identity/)],
 ["header drift and duplicate headers rejected",()=>{assert.throws(()=>run(f=>f.headers[9]="unknown"),/missing_required_header/);assert.throws(()=>run(f=>f.headers.push(f.headers[0])),/duplicate_header/)}],
 ["bad period or currency rejected",()=>{assert.throws(()=>run(f=>f.rows[0][5]="2024-02-30"),/invalid_account_identity/);assert.throws(()=>run(f=>f.rows[0][7]="usd"),/invalid_account_identity/)}],
 ["wrong column count or malformed decimals rejected",()=>{assert.throws(()=>run(f=>f.rows[0].pop()),/column_count_mismatch/);assert.throws(()=>run(f=>f.rows[0][9]="1e12"),/invalid_decimal/)}],
 ["no filing date inferred from journal number",()=>assert.equal(Object.hasOwn(run().accounts[0],"filed"),false)],
 ["UTF8 BOM and CRLF supported",()=>{const f=fixture();assert.equal(normalize("\uFEFF"+f.encode(f.headers,f.rows).replaceAll("\n","\r\n"),"923609016").accounts.length,2)}],
 ["empty response not mistaken for financial coverage",()=>{const f=fixture();assert.equal(normalize(f.encode(f.headers,[]),"923609016").accounts.length,0)}]
 ];
}

for(const [name,run] of checks(assert,normalizeNorwegianAccounts))test(name,run);
