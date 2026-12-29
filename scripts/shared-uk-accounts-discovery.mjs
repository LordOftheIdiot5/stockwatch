// Offline catalogue selection. No download or publication.
function selectUkDailyArchives(links,{asOf,lookbackDays=7}={}){
 const day=x=>typeof x==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x+"T00:00:00Z"))&&new Date(x+"T00:00:00Z").toISOString().slice(0,10)===x;
 if(!day(asOf)||asOf<"2026-12-08"||!Number.isInteger(lookbackDays)||lookbackDays<1||lookbackDays>7||!Array.isArray(links)||links.length>1000)throw Error("invalid_catalogue");
 const host="https://download.companieshouse.gov.uk/";
 const entries=[],seen=new Set();let stale=0,future=0,duplicates=0,ignored=0;
 for(const link of links){
   if(typeof link!=="string"||link.length>2048)throw Error("invalid_link");
   const m=/^https:\/\/download\.companieshouse\.gov\.uk\/Accounts_Bulk_Data-(\d{4}-\d{2}-\d{2})\.zip$/.exec(link);
   if(!m){ignored++;continue}
   if(!day(m[1]))throw Error("invalid_archive_date");
   if(seen.has(link)){duplicates++;continue}seen.add(link);
   const age=(Date.parse(asOf+"T00:00:00Z")-Date.parse(m[1]+"T00:00:00Z"))/86400000;
   if(age<0){future++;continue}
   if(age>=lookbackDays){stale++;continue}
   entries.push({archiveDate:m[1],url:link,status:"catalogue-only",downloadVerified:false});
 }
 entries.sort((a,b)=>a.archiveDate.localeCompare(b.archiveDate));
 return {schemaVersion:1,sourceUrl:host+"en_accountsdata.html",asOf,lookbackDays,entries,counts:{candidates:entries.length,stale,future,duplicates,ignored},notice:"Listed links only. Seven-day window is a conservative date-based selection, not a guarantee of availability. No download, financial records, rights approval or publication."};
}

export {selectUkDailyArchives};
