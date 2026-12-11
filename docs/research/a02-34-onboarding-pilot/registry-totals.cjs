'use strict';
// Read-only projection of one independently witnessed, already verified registry generation.
// No counter persistence, registry mutation, publication or new scheduler.
const {digest}=require('../a02-23-platform-acceptance/scratch-store.cjs');
const {build}=require('../../../scripts/listing_enrichment_queue.cjs');
const {EXTRA}=require('../a02-22-real-economy/canonical-routes.cjs');
const fail=m=>{throw Error(m)},hex=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
const states=new Set(['active','held','pending','delisted','revoked','unknown']);
const metadata={identity:'evidence_present',price:'dated_observation_present',historical_prices:'licensed_history_present',news:'archive_matches_present',financials:'observations_present',sector:'classification_present',description:'description_present',operating:'observations_present'};
function index(rows){if(!Array.isArray(rows)||rows.length>100000)fail('registry bound');const m=new Map();for(const x of rows){if(typeof x.id!=='string'||!x.id||x.id.length>500||m.has(x.id))fail('canonical duplicate');m.set(x.id,x);}return m;}
function readTotals(readVerified,witness){
 if(typeof readVerified!=='function'||!Number.isSafeInteger(witness?.generation)||witness.generation<0||!hex(witness.digest))fail('trusted witness');
 const {h,s}=readVerified(witness);if(h.generation!==witness.generation||h.digest!==witness.digest||s.generation!==h.generation)fail('stale or split generation');
 const r=s.registry;if(!r||!Number.isSafeInteger(r.generation)||r.generation<0||r.generation>h.generation||s.admissionAuthorized!==false||s.executionAuthorized!==false||s.publicationAuthorized!==false)fail('scratch scope');
 const listings=index(r.listings),entities=index(r.entities),securities=index(r.securities),unlisted=index(r.unlisted);
 const count={active:0,held:0,pending:0,delisted:0,revoked:0,unknown:0,test:0};const included=[],eligible=[];
 function status(x){if(x.testRecord===true)return 'test';const v=x.membershipStatus??'unknown';if(!states.has(v))fail('membership status');return v;}
 for(const row of listings.values()){const v=status(row);count[v]++;if(v==='test')continue;included.push(row);if(v==='active'||v==='unknown')eligible.push(row);}
 const listedEntityIds=new Set([...listings.values()].map(x=>x.entityId).filter(Boolean));
 const unlistedCounts={...count};for(const k of Object.keys(unlistedCounts))unlistedCounts[k]=0;
 for(const u of unlisted.values()){if(listings.has(u.id)||listedEntityIds.has(u.id))fail('listed/unlisted overlap');unlistedCounts[status(u)]++;}
 const linkedIssuers=new Set(),linkedSecurities=new Set();let unresolvedIssuer=0,unresolvedSecurity=0;
 for(const x of eligible){const e=entities.get(x.entityId),q=securities.get(x.securityId);if(!e||e.identityVerified!==true)unresolvedIssuer++;else linkedIssuers.add(e.id);if(!e||e.identityVerified!==true||!q||q.identityVerified!==true||q.entityId!==e.id||q.isin!==x.isin)unresolvedSecurity++;else linkedSecurities.add(q.id);}
 const context=s.totalsContext??null;if(context!==null&&(!/^[a-f0-9]{40}$/.test(context.sourceRevision)||typeof context.asOf!=='string'||!Number.isFinite(Date.parse(context.asOf))||new Date(context.asOf).toISOString()!==context.asOf||context.registryDigest!==digest(r)))fail('unbound count context');
 const q=eligible.length?build({generated:context?.asOf??null,summary:{listings:eligible.length},records:eligible}):{records:[]};
 const coverage=[...Object.keys(metadata),...Object.keys(EXTRA)].map(cap=>({capability:cap,denominator:eligible.length,denominatorType:'registered_nonexcluded_listing_ids',metadataPresent:Object.hasOwn(metadata,cap)?q.records.filter(x=>x.tasks[cap]===metadata[cap]).length:null,verifiedSourceCoverage:null}));
 return {schemaVersion:1,scope:'scratch_registry_totals_review',generation:h.generation,registryGeneration:r.generation,registryDigest:digest(r),witnessDigest:h.digest,sourceRevision:context?.sourceRevision??null,asOf:context?.asOf??null,registeredListingIds:included.length,activeListingCount:count.unknown?null:count.active,listingMembership:count,verifiedIssuerCount:unresolvedIssuer||count.unknown?null:linkedIssuers.size,verifiedLinkedIssuerCount:linkedIssuers.size,unresolvedIssuerListings:unresolvedIssuer,verifiedSecurityCount:unresolvedSecurity||count.unknown?null:linkedSecurities.size,verifiedLinkedSecurityCount:linkedSecurities.size,unresolvedSecurityListings:unresolvedSecurity,unlistedActiveCount:unlistedCounts.unknown?null:unlistedCounts.active,unlistedMembership:unlistedCounts,coverage,publicationAuthorized:false,executionAuthorized:false};
}
module.exports={readTotals};
