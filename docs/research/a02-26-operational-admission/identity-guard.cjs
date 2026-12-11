'use strict';
// Reviewed hold overlay: no approval inferred from the corrected identifier.
const fs=require('node:fs'),path=require('node:path');
const {blob}=require('../a02-22-real-economy/retained-runner.cjs');
const raw=fs.readFileSync(path.join(__dirname,'identity-policy.json'));
if(blob(raw)!=='09325a6d625bd3baaf03443936cec88ca788512c')throw Error('identity policy pin');
const policy=JSON.parse(raw);
const norm=x=>String(x??'').normalize('NFKD').replace(/\p{M}/gu,'').toUpperCase().replace(/[^\p{L}\p{N}]/gu,'');
function guard(request,review){
 const c=request?.candidate??{},v=review??{};
 const matches=[...policy.rows,...policy.additionalExistingRows].filter(([key,name,aliases,entity,mic,symbol,isin,existing])=>{
  const names=[name,...aliases].map(norm);
  return [c.name,v.legalName].some(n=>names.includes(norm(n)))||
   Boolean(entity&&(entity===v.entityId||entity===`entity:${c.country}:${c.registrationNumber}`))||
   Boolean(mic&&symbol&&[mic,...(policy.additionalVenueMatches[key]??[])].map(norm).includes(norm(c.mic))&&norm(symbol)===norm(c.symbol))||
   Boolean(isin&&(isin===c.isin||isin===v.security?.isin))||
   Boolean(policy.additionalLeiHolds[key]&&[c.lei,v.lei].includes(policy.additionalLeiHolds[key]))||
   (Array.isArray(request?.possibleExistingListingIds)&&existing.some(id=>request.possibleExistingListingIds.includes(id)));
 });
 if(matches.some(r=>r[0]==='lnza')&&[c.isin,v.security?.isin,v.listing?.isin].includes(policy.rejected[1]))throw Error('superseded LanzaTech security association');
 if(matches.length)throw Error(matches.some(r=>r[7].length)?'existing listing enrichment only':'identity overlay admission held');
 return true;
}
module.exports={guard};
