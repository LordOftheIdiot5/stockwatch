// INVEST2B publishes a reviewed projection of the research roster only.
// Do not admit observations until a separate evidence and rights review.
// Keep the older identity rehearsals bounded to their original cohort.
export const INVESTOR_ID = /^INV(?:00[1-9]|0[12][0-9]|030)$/;
export const countries = {NO: "Norway", SE: "Sweden", DK: "Denmark", US: "United States", CA: "Canada"};
// The original roster is immutable. A separate, reviewed release must
// approve the digest of the complete ordered projection, including additions.
const original = "51f55d5947ff44d199f7aa53697b121108fe767eadee3f3be97b61fc98cd8cd9";
const projection = original;
const exact = (row, keys) => row && typeof row === "object" && !Array.isArray(row) &&
  Object.keys(row).length === keys.length && keys.every(key => Object.hasOwn(row, key));

export async function rosterDigest(investors) {
  const rows = investors.map(r => [r.id, r.name, r.country]);
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(JSON.stringify(rows)));
  return Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, "0")).join("");
}

export async function validatePublicSnapshot(data) {
  if (!exact(data, ["schemaVersion", "generatedAt", "investors", "observations"]) ||
      data.schemaVersion !== 1 || data.generatedAt !== null ||
      !Array.isArray(data.observations) || data.observations.length !== 0 ||
      !Array.isArray(data.investors) || data.investors.length < 30 || data.investors.length > 999 ||
      !data.investors.every((r,i) => exact(r, ["id", "name", "country"]) &&
        r.id === "INV" + String(i+1).padStart(3,"0") &&
        typeof r.name === "string" && r.name.trim() && typeof r.country === "string" && Object.hasOwn(countries,r.country))) {
    throw new Error("Invalid directory");
  }
  const rows = data.investors.map(({id,name,country})=>({id,name,country}));
  if (await rosterDigest(rows.slice(0,30)) !== original || await rosterDigest(rows) !== projection) {
    throw new Error("Unreviewed roster");
  }
  return {schemaVersion:1,generatedAt:null,investors:rows,observations:[]};
}

const fold = s => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().replaceAll("ø","o").replaceAll("æ","ae");
export function filterInvestors(snapshot, {query="", country=""} = {}) {
  const q = fold(query.trim());
  return snapshot.investors.filter(r => (!country || r.country === country) &&
    (!q || fold(r.name).includes(q) || fold(r.id).includes(q)));
}

// Offline crosswalk rehearsal only. There is no route from this helper to
// the directory renderer or an authorization to publish a position.
const isoDay = day => typeof day === "string" && /^\d{4}-\d{2}-\d{2}$/.test(day) &&
  Number.isFinite(Date.parse(day)) && new Date(day).toISOString().slice(0,10) === day;

export function matchInvestorKeys(row, bindings, asOf) {
  const keys = ["investorId","holderId","companyId","listingId","shareClass","mapId","role"];
  if (!exact(row, [...keys, "asOf"]) || !isoDay(asOf) || !isoDay(row.asOf) || row.asOf > asOf ||
      !Array.isArray(bindings) || !INVESTOR_ID.test(row.investorId) ||
      !["beneficial_owner","direct_registered"].includes(row.role) ||
      !keys.every(k => typeof row[k] === "string" && /^[A-Za-z0-9_.:-]{1,120}$/.test(row[k]))) return false;
  // A second mapping for the same holder and instrument, even if it
  // points to another issuer or class, requires independent review.
  const matches = bindings.filter(b => b?.holderId === row.holderId &&
    (b.listingId === row.listingId || b.mapId === row.mapId));
  if (matches.length !== 1) return false;
  const binding = matches[0];
  return exact(binding,[...keys,"validFrom","validUntil"]) && keys.every(k => row[k] === binding[k]) &&
    isoDay(binding.validFrom) && isoDay(binding.validUntil) &&
    binding.validFrom <= row.asOf && asOf <= binding.validUntil;
}

// Offline rehearsal. A matching set of synthetic identities establishes no
// position, current ownership, permission to publish, or inferred transaction.
const held = reason => ({status:"held",reason,publicationAllowed:false});
const identifier = value => typeof value === "string" && /^[A-Za-z0-9_.:-]{1,120}$/.test(value);
const synthetic = value => identifier(value) && /^fixture:[A-Za-z0-9]/.test(value);
const group = ["investorId","groupName"];
const manager = ["investorId","managerId","legalName"];
const vehicle = ["managerId","vehicleId","holderId","role"];
const security = ["companyId","listingId","shareClass","isin","mic","mapId"];

export function reviewInvestorIdentity(row, evidence, reviewDay) {
  const fields = [...new Set([...group,...manager,...vehicle,...security])];
  if (!isoDay(reviewDay) || !exact(row,[...fields,"asOf","filedOn","accession","amendment"]) ||
      !synthetic(row.accession) || !isoDay(row.asOf) || !isoDay(row.filedOn) ||
      row.asOf > row.filedOn || row.filedOn > reviewDay) return held("filing");
  if (row.amendment !== "original") return held("amendment");
  if (!fields.filter(k => !["legalName","groupName"].includes(k)).every(k => identifier(row[k])) ||
      !INVESTOR_ID.test(row.investorId) || ![row.groupName,row.legalName].every(n =>
        typeof n === "string" && n.length && n === n.trim() && !/[\u0000-\u001f]/.test(n)) ||
      !/^([A-Z]{2})[A-Z0-9]{9}[0-9]$/.test(row.isin) || !/^[A-Z0-9]{4}$/.test(row.mic) ||
      !["direct_registered","beneficial_owner"].includes(row.role)) return held("identity");
  if (!exact(evidence,["groups","managers","vehicles","securities","filings"])) return held("evidence");

  // Resolve independently. Competing bindings cannot be filtered away by
  // asking for the same class, role or name as the proposed row.
  const checks = [
    ["groups",group,b => b.investorId === row.investorId || b.groupName === row.groupName],
    ["managers",manager,b => b.managerId === row.managerId || b.legalName === row.legalName],
    ["vehicles",vehicle,b => b.vehicleId === row.vehicleId || b.holderId === row.holderId],
    ["securities",security,b => b.listingId === row.listingId || b.mapId === row.mapId ||
                              (b.isin === row.isin && b.mic === row.mic)],
    ["filings",[...fields,"accession","asOf","filedOn","amendment"],b => b.accession === row.accession]
  ];
  for (const [kind,keys,candidate] of checks) {
    const rows = evidence[kind];
    if (Array.isArray(rows) && rows.some(b => b?.withdrawn === true && candidate(b))) return held(kind+"-withdrawn");
    if (!Array.isArray(rows) || !rows.every(b => exact(b,[...keys,"source","validFrom","validUntil","verifiedOn","verified"]) &&
        synthetic(b.source) && b.verified === true && isoDay(b.validFrom) && isoDay(b.validUntil) &&
        b.validFrom <= b.validUntil && isoDay(b.verifiedOn) && b.validFrom <= b.verifiedOn &&
        b.verifiedOn <= reviewDay)) return held(kind+"-unverified");
    const matches = rows.filter(candidate);
    if (!matches.length) return held(kind+"-missing");
    const active = matches.filter(b => b.validFrom <= reviewDay && row.asOf <= b.validUntil);
    if (!active.length) return held(kind+"-stale");
    if (active.length !== 1) return held(kind+(active.every(b => keys.every(k => b[k] === row[k])) ? "-overlap" : "-ambiguous"));
    const binding = active[0];
    if (binding.validFrom > row.asOf || binding.validUntil < reviewDay) return held(kind+"-stale");
    if (kind === "filings" && binding.amendment !== "original") return held("amendment");
    if (kind === "filings" && binding.verifiedOn < row.filedOn) return held("filings-unverified");
    if (!keys.every(k => binding[k] === row[k])) return held(kind+"-mismatch");
  }
  return {status:"matched",reason:"synthetic-identities-only",publicationAllowed:false};
}

// Isolated MAP23 rehearsal. One synthetic claim, one independent review and
// one explicit fixture-only grant. Never consume or alter the public roster.
export function reviewInvestorMapFixture(selected, packet) {
  // Activity needs independent evidence for this specific filing and row.
  if (exact(packet,["day","claims","reviews","grants","activity","activityReview"])) {
    const {activity:a,activityReview:r,...base}=packet;
    const verified=reviewInvestorMapFixture(selected,base);
    const keys=["source","page","holderId","listingId","kind","shares","on"];
    if(!verified || !exact(a,keys) || !exact(r,[...keys,"status"]) || r.status!=="reviewed" ||
       !keys.every(k=>r[k]===a[k]) || !keys.slice(0,4).every(k=>a[k]===base.claims[0][k]) ||
       !isoDay(a.on) || a.on!==verified.asOf || !Number.isSafeInteger(a.shares))return null;
    if(a.kind==="position"){
      if(a.shares<0)return null;
    } else if(!["buy","sell"].includes(a.kind) || a.shares<1 || verified.role!=="direct_registered")return null;
    return {...verified,activity:{kind:a.kind,shares:a.shares,on:a.on}};
  }
  const identity=["investorId","holderId","role",...security];
  const facts=[...identity,"asOf","filedOn","source","page"];
  if (!exact(packet,["day","claims","reviews","grants"]) || !isoDay(packet.day) ||
      !["claims","reviews","grants"].every(k=>Array.isArray(packet[k]) && packet[k].length===1)) return null;
  const [claim]=packet.claims, [review]=packet.reviews, [grant]=packet.grants;
  if (!exact(claim,[...facts,"status"]) || claim.status!=="original" ||
      !exact(review,[...facts,"status","validFrom","validUntil","verifiedOn"]) ||
      review.status!=="reviewed" || !facts.every(k=>claim[k]===review[k]) ||
      !exact(grant,["source","previewAllowed","validFrom","validUntil","status"]) ||
      grant.source!==claim.source || grant.previewAllowed!==true || grant.status!=="active") return null;

  const handle=(value,prefix)=>typeof value==="string" && new RegExp("^fixture:"+prefix+"-[1-9][0-9]{0,6}$").test(value);
  if (!handle(claim.investorId,"group") || !handle(claim.holderId,"holder") ||
      !handle(claim.companyId,"issuer") || !handle(claim.mapId,"map") || !handle(claim.source,"document") ||
      !["direct_registered","reporting_manager"].includes(claim.role) ||
      !Number.isInteger(claim.page) || claim.page<1 || claim.page>999 ||
      !["A","B"].includes(claim.shareClass) || claim.mic!=="XOSL" ||
      claim.listingId!=="listing:"+claim.mic+":FIXTURE"+claim.shareClass ||
      typeof claim.isin!=="string" || !/^XX[0-9]{10}$/.test(claim.isin) || /^XX0+$/.test(claim.isin)) return null;

  if (!selected || selected.kind!=="listed" || selected.id!==claim.mapId ||
      selected.company!==claim.companyId || selected.listing!==claim.listingId ||
      !["shareClass","isin","mic"].every(k=>selected[k]===claim[k])) return null;
  if (![claim.asOf,claim.filedOn,review.verifiedOn,review.validFrom,review.validUntil,
        grant.validFrom,grant.validUntil].every(d=>isoDay(d) && !d.startsWith("0000")) ||
      !(review.validFrom<=claim.asOf && claim.asOf<=claim.filedOn && claim.filedOn<=review.verifiedOn &&
        review.verifiedOn<=packet.day && packet.day<review.validUntil &&
        grant.validFrom<=claim.filedOn && packet.day<grant.validUntil)) return null;
  return {role:claim.role,holder:claim.holderId.slice(8),shareClass:claim.shareClass,
    asOf:claim.asOf,filedOn:claim.filedOn,source:claim.source.slice(8),page:claim.page,
    publicationAllowed:false};
}
