// Read one designated current-only snapshot, never list or read historical R2 objects.
const KEY="euronext-current/v1/latest.json";
const TERMS="https://marketdata.euronext.com/data-reporting-service/trades-file";
const CCY={XOSL:"NOK",MERK:"NOK",XOAS:"NOK",XPAR:"EUR",XAMS:"EUR",XBRU:"EUR",XLIS:"EUR",XDUB:"EUR",XMIL:"EUR"};
const KIND="observed_central_order_book_last_trade_not_official_close";
const esc=s=>String(s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const stamp=s=>typeof s==="string"&&/T.*(?:Z|[+-]\d{2}:\d{2})$/.test(s)?Date.parse(s):NaN;
const day=s=>typeof s==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
const zones={XOSL:"Europe/Oslo",MERK:"Europe/Oslo",XOAS:"Europe/Oslo",XPAR:"Europe/Paris",XAMS:"Europe/Amsterdam",XBRU:"Europe/Brussels",XLIS:"Europe/Lisbon",XDUB:"Europe/Dublin",XMIL:"Europe/Rome"};
const localDay=(t,mic)=>{const a=new Intl.DateTimeFormat("en-CA",{timeZone:zones[mic],year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(new Date(t));const v=Object.fromEntries(a.map(x=>[x.type,x.value]));return v.year+"-"+v.month+"-"+v.day};
export function validateEuronext(doc,inventory,now){
 if(!doc||doc.schemaVersion!==1||doc.source!=="Euronext"||doc.sourceTerms!==TERMS||
  doc.scope!=="free_noncommercial_current_display"||doc.maxTradeAgeHours!==48||doc.maxSnapshotAgeHours!==24||
  !Array.isArray(doc.rows)||doc.rows.length>500)return [];
 const checked=stamp(doc.checkedAt);
 if(!Number.isFinite(checked)||checked>now||now-checked>24*3600000)return [];
 const known=new Map(inventory.map(r=>[r.id,r]));
 if(known.size!==inventory.length)return [];
 const seen=new Set(),out=[];
 for(const r of doc.rows){
  if(!r||seen.has(r.listingId))return [];
  seen.add(r.listingId);
  const x=known.get(r.listingId);
  if(!x||!Object.hasOwn(CCY,r.mic)||x.mic!==r.mic||CCY[r.mic]!==r.currency||
   r.kind!==KIND||r.officialClose!==false||!day(r.date)||
   typeof r.price!=="string"||!/^\d{1,12}(?:\.\d{1,12})?$/.test(r.price)||Number(r.price)<=0)continue;
  const trade=stamp(r.tradeTime),pub=stamp(r.publicationTime);
  if(!(trade<=pub&&pub<=checked-900000&&now-trade<=48*3600000))continue;
  if(localDay(trade,r.mic)!==r.date||r.date>=localDay(checked,r.mic))continue;
  out.push({...r,name:x.name||x.id});
 }
 return out;
}
export async function readEuronext(env,inventory,now){
 if(env.EURONEXT_FREE_DISPLAY_DISABLED==="true")return [];
 try{
  const o=await env.REFERENCES.get(KEY);
  if(!o||!Number.isInteger(o.size)||o.size<=0||o.size>512*1024)return [];
  const raw=await o.arrayBuffer();
  if(raw.byteLength!==o.size)return [];
  return validateEuronext(JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(raw)),inventory,now);
 }catch{return []}
}
export function combinedCoverage(inventory,...groups){
 const known=new Set(inventory.map(r=>r.id));
 const existing=new Set(inventory.filter(r=>day(r.priceDate)).map(r=>r.id));
 const additional=new Set(groups.flat().filter(r=>known.has(r.listingId)&&!existing.has(r.listingId)).map(r=>r.listingId));
 return {universe:known.size,baseline:existing.size,additional:additional.size,combined:existing.size+additional.size};
}
export function euronextHtml(rows,coverage){
 return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Stockwatch European daily prices</title><style>body{background:#101722;color:#e5edf5;font:15px system-ui;margin:16px;max-width:1400px}a{color:#8ed8eb}table{width:100%;border-collapse:collapse;white-space:nowrap}td,th{padding:9px;text-align:left;border-bottom:1px solid #2c4054}p{color:#b4c6d9}section{overflow:auto}aside{border:1px solid #56697c;padding:12px;margin:12px 0;line-height:1.55}</style></head><body><nav><a href="https://stocks.nordl.dev/stocks.html">Stocks &amp; sectors</a> · <a href="/">Nasdaq Nordic</a> · <a href="/aquis">Aquis daily</a> · <a href="/cboe">Cboe daily</a></nav><h1>Euronext daily prices</h1><p><strong>Delayed data — previous trading session</strong> · '+rows.length+' eligible dated observations. Observed last central-order-book trade, not official close. UTC timestamps; no historical series.</p><p><strong>Combined dated coverage: '+coverage.combined+' / '+coverage.universe+'</strong> · '+coverage.additional+' unique additional listings from current Nasdaq/Euronext/Aquis/Cboe/LSEG/TRADEcho snapshots beyond '+coverage.baseline+' existing dated listings. Not a completed-session freshness count.</p><aside aria-label="Euronext data disclaimer"><strong>Source: <a href="'+TERMS+'">Euronext delayed post-trade reports</a></strong><p>© 2026 Euronext N.V. All Rights Reserved. The information, data, analysis and delayed (pre- and post-)trade data contained herein (i) include the proprietary information of Euronext and its content providers, (ii) may not be copied or further disseminated, by any media whatsoever, except as specifically authorized by Euronext, (iii) do not constitute investment advice, (iv) are provided solely for informational purposes and (v) are not warranted to be complete, accurate or timely.</p></aside><section><table><thead><tr><th>Company</th><th>Execution venue</th><th>Price</th><th>Session</th><th>Trade time (UTC)</th></tr></thead><tbody>'+rows.map(r=>'<tr><th>'+esc(r.name)+'</th><td>'+esc(r.mic)+'</td><td>'+esc(r.price)+' '+esc(r.currency)+'</td><td>'+esc(r.date)+'</td><td><time>'+esc(r.tradeTime)+'</time></td></tr>').join("")+'</tbody></table></section>'+(!rows.length?'<p role="status">No eligible unexpired Euronext observations available.</p>':'')+'</body></html>';
}

// TRADER8S is a separate, service-binding-only entry point. The public
// current-worker imports only the display helpers above. Never attach public
// routes, workers.dev or preview URLs to this entry point. The URL is a
// protocol check, not authentication. Only the dedicated service gets bindings.
const ARCHIVE = "euronext-last-trade/v1/";
const RECEIPTS = ARCHIVE + "receipts/";
const PAPER_IDS = new Map([
  ["ref:XOSL:EQNR", "NO0010096985"],
  ["ref:XOSL:DNB", "NO0010161896"],
  ["ref:XOSL:MOWI", "NO0003054108"],
  ["ref:XOSL:TEL", "NO0010063308"],
  ["ref:XOSL:ORK", "NO0003733800"],
]);

function requirePaper(ok) {
  if (!ok) throw new Error("Paper input unavailable");
}

function exactKeys(obj, keys) {
  return obj && Object.keys(obj).length === keys.length && keys.every(k => Object.hasOwn(obj, k));
}

// The archive stage reconciles ISIN + MIC to listingId before storing each
// trade. It does not retain ISIN in the object. Require the reviewed mapping
// again in the private grant, and reject any change to the approved universe.
function paperGrant(config, today) {
  const {id, validFrom, validUntil, privatePaper, derivedRetention, listings} = config;
  requirePaper(exactKeys(config, ["id","validFrom","validUntil","privatePaper","derivedRetention","listings"]) &&
    id === "xosl-private-paper-v1" && privatePaper === true && derivedRetention === true &&
    day(validFrom) && day(validUntil) && validFrom <= today && today <= validUntil &&
    Array.isArray(listings) && listings.length === PAPER_IDS.size);
  const unused = new Map(PAPER_IDS);
  for (const pair of listings) {
    requirePaper(exactKeys(pair, ["listingId","isin"]) && unused.has(pair.listingId) &&
      unused.get(pair.listingId) === pair.isin);
    unused.delete(pair.listingId);
  }
  return {id, validFrom, validUntil, privatePaper, derivedRetention};
}

// Reviewed XOSL dates in scripts/price_freshness.py. Never extrapolate the
// holiday table. Future intervals require a separately reviewed binding.
const KNOWN = {id:"cash-dec2026-jan2027-v3", from:"2026-12-01", through:"2027-01-31"};
const CLOSED = new Set(["2026-12-24","2026-12-25","2026-12-31","2027-01-01"]);
function paperSessions(config, today) {
  const {id, from, through} = config === undefined ? KNOWN : config;
  requirePaper(typeof id === "string" && /^[a-z0-9-]{1,64}$/.test(id) && day(from) && day(through) &&
    from < today && today <= through && Date.parse(through) - Date.parse(from) <= 730 * 86400000);
  const sessions = [];
  if (config !== undefined) {
    requirePaper(exactKeys(config, ["id","from","through","sessions","reviewed"]) &&
      config.reviewed === true && id !== KNOWN.id && Array.isArray(config.sessions));
  }
  for (let t = Date.parse(from); t <= Date.parse(through); t += 86400000) {
    const date = new Date(t);
    if (date.getUTCDay() % 6 === 0) continue;
    const d = date.toISOString().slice(0,10);
    const open = config === undefined ? !CLOSED.has(d) : config.sessions[sessions.length] === d;
    if (KNOWN.from <= d && d <= KNOWN.through) requirePaper(open === !CLOSED.has(d));
    if (open) sessions.push(d);
  }
  // Every supplied date must have been consumed, in strict weekday order.
  if (config !== undefined) requirePaper(config.sessions.length === sessions.length);
  const previous = sessions.filter(d => d < today).slice(-30);
  requirePaper(previous.length > 0);
  return {calendar:{id, from, through, sessions}, previous};
}

function utcTime(value) {
  requirePaper(typeof value === "string" &&
    /^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,6})?(?:Z|\+00:00)$/.test(value) &&
    day(value.slice(0, 10)));
  // Python receipts preserve six fractional digits. Date.parse truncates
  // within-millisecond corrections and would make read order significant.
  const fraction = value.slice(19).match(/^\.(\d+)/)?.[1] ?? "";
  return value.slice(0, 19) + "." + fraction.padEnd(6, "0") + "Z";
}

const validDigest = value => typeof value === "string" && /^[a-f0-9]{64}$/.test(value);
async function verifiedJson(bucket, key, digest, limit) {
  const obj = await bucket.get(key);
  requirePaper(obj && obj.size > 0 && obj.size <= limit);
  const bytes = await obj.arrayBuffer();
  requirePaper(bytes.byteLength === obj.size);
  const hash = await crypto.subtle.digest("SHA-256", bytes);
  requirePaper(Array.from(new Uint8Array(hash), n => n.toString(16).padStart(2, "0")).join("") === digest);
  const raw = new TextDecoder("utf-8", {fatal:true, ignoreBOM:true}).decode(bytes);
  const value = JSON.parse(raw);
  // Python writes compact, sorted JSON. Reject duplicate keys and noncanonical input.
  requirePaper(JSON.stringify(value, (_, v) => v && typeof v === "object" && !Array.isArray(v)
      ? Object.fromEntries(Object.keys(v).sort().map(k => [k, v[k]])) : v) === raw);
  return value;
}

// Receipt keys are hashes across all markets. Bound list pages and lookups,
// fail closed on incomplete scans and never fetch another venue's data.
async function recentReceipts(bucket, earliest, now) {
  const keys = new Set();
  let cursor;
  for (let page = 0; page < 16; page++) {
    const result = await bucket.list({prefix:RECEIPTS, limit:1000, cursor});
    for (const {key, uploaded} of result.objects) {
      requirePaper(key.startsWith(RECEIPTS) && key.endsWith(".json") &&
        validDigest(key.slice(RECEIPTS.length, -5)) &&
        uploaded instanceof Date && uploaded.getTime() <= now);
      if (uploaded.getTime() >= Date.parse(earliest)) keys.add(key);
      requirePaper(keys.size <= 640);
    }
    if (result.truncated === false) return keys;
    requirePaper(result.truncated === true && result.cursor && result.cursor !== cursor);
    cursor = result.cursor;
  }
  throw new Error("Incomplete receipt list");
}

async function osloReceipts(bucket, previous, now) {
  const keys = await recentReceipts(bucket, previous[0], now);
  const firstRead = new Map();
  const asOf = utcTime(new Date(now).toISOString());
  const queue = keys.values();
  async function scan() {
    for (const key of queue) {
      const receipt = await verifiedJson(bucket, key, key.slice(RECEIPTS.length, -5), 2048);
      if (receipt.market !== "OSL") continue;
      const {retrievedAt, objectKey, objectSha256} = receipt;
      requirePaper(exactKeys(receipt, ["schemaVersion","market","objectKey","objectSha256","retrievedAt",
        "privateRetentionReviewed","publicPublication","readbackVerified"]) &&
        receipt.schemaVersion === 1 && receipt.privateRetentionReviewed === true &&
        receipt.publicPublication === false && receipt.readbackVerified === true &&
        validDigest(objectSha256) && objectKey === ARCHIVE + "OSL/" + objectSha256 + ".json");
      const observed = utcTime(retrievedAt);
      requirePaper(observed <= asOf);
      // Keep the first verified acquisition of each immutable object across
      // the whole window. A later download cannot move it to a new session.
      const prior = firstRead.get(objectSha256);
      const first = prior && utcTime(prior.retrievedAt);
      if (!prior || observed < first || (observed === first && retrievedAt < prior.retrievedAt)) {
        firstRead.set(objectSha256, receipt);
      }
    }
  }
  await Promise.all(Array.from({length:4}, scan));
  const candidates = [];
  for (const receipt of firstRead.values()) {
    const observedDay = localDay(Date.parse(utcTime(receipt.retrievedAt)), "XOSL");
    const date = previous.findLast(d => d < observedDay);
    if (date) candidates.push({date, receipt});
  }
  // At most one distinct archive per reviewed session. Bound object reads
  // even if every receipt points to a different object.
  requirePaper(candidates.length > 0 && candidates.length <= previous.length);
  return candidates;
}

function observation(row, date, sourceSha256, observedAt) {
  const {lastTradePrice, lastTradeAt, lastPublicationAt, observedEligibleTrades} = row;
  requirePaper(exactKeys(row, ["listingId","mic","date","currency","lastTradePrice","lastTradeAt",
    "lastPublicationAt","observedEligibleTrades","classification","officialClose",
    "publicPublicationAllowed","historicalRetentionApproved"]) &&
    row.mic === "XOSL" && row.currency === "NOK" && row.date === date &&
    row.classification === KIND && row.officialClose === false &&
    row.publicPublicationAllowed === false && row.historicalRetentionApproved === false &&
    typeof lastTradePrice === "string" && /^\d{1,12}(?:\.\d{1,12})?$/.test(lastTradePrice) &&
    Number(lastTradePrice) > 0 && Number.isSafeInteger(observedEligibleTrades) && observedEligibleTrades > 0);
  const traded = utcTime(lastTradeAt), published = utcTime(lastPublicationAt);
  requirePaper(localDay(Date.parse(traded), "XOSL") === date && traded <= published && published <= utcTime(observedAt));
  return {date, lastTradePrice, lastTradeAt, observedAt, sourceSha256, observedEligibleTrades};
}

async function paperSnapshot(env, now) {
  const today = localDay(now, "XOSL");
  const grant = paperGrant(env.XOSL_PAPER_GRANT, today);
  const {calendar, previous} = paperSessions(env.XOSL_PAPER_CALENDAR, today);
  const bucket = env.XOSL_PAPER_ARCHIVE;
  const archive = await osloReceipts(bucket, previous, now);
  const byId = new Map(Array.from(PAPER_IDS, ([listingId, isin]) => [listingId, {listingId, isin, observations:[]}]));
  const sources = new Set();
  const sessions = new Map();
  for (const {date, receipt} of archive) {
    const {objectKey, objectSha256, retrievedAt} = receipt;
    const data = await verifiedJson(bucket, objectKey, objectSha256, 512000);
    const {sourceSha256, records} = data;
    requirePaper(exactKeys(data, ["schemaVersion","source","sourceTerms","sourceSha256","sourceWindow",
      "market","classification","officialClose","publicPublicationAllowed","commercialExportAllowed",
      "privateRetentionReviewed","records"]) && data.schemaVersion === 1 && data.market === "OSL" &&
      data.source === "Euronext" && data.sourceTerms === TERMS && data.sourceWindow === "PREVIOUS_TRADING_DAY" &&
      data.classification === KIND && data.officialClose === false && data.publicPublicationAllowed === false &&
      data.commercialExportAllowed === false && data.privateRetentionReviewed === true &&
      validDigest(sourceSha256) &&
      Array.isArray(records) && records.length > 0 && records.length <= 500);
    const batch = new Map();
    for (const row of records) {
      if (!byId.has(row.listingId)) continue;
      requirePaper(!batch.has(row.listingId));
      batch.set(row.listingId, observation(row, date, sourceSha256, retrievedAt));
    }
    // A distinct object for an already verified day is still a revision.
    requirePaper(!sessions.has(date) && !sources.has(sourceSha256));
    sources.add(sourceSha256);
    sessions.set(date, batch);
  }
  for (const date of previous.slice(-sessions.size)) {
    const batch = sessions.get(date);
    requirePaper(batch);
    for (const {listingId, observations} of byId.values()) {
      const value = batch.get(listingId);
      requirePaper(!observations.length || value);
      if (value) observations.push(value);
    }
  }
  return {schemaVersion:1, source:"Euronext", mic:"XOSL", currency:"NOK", classification:KIND,
    sourceWindow:"PREVIOUS_TRADING_DAY", officialClose:false, publicPublicationAllowed:false,
    commercialExportAllowed:false, grant, asOf:new Date(now).toISOString(), calendar, listings:[...byId.values()]};
}

export default {
  async fetch(request, env) {
    const headers = {"Cache-Control":"private, no-store"};
    if (request.method !== "GET" || request.url !== "https://stock.internal/v1/xosl/paper") {
      return new Response(null, {status:404, headers});
    }
    try {
      return Response.json(await paperSnapshot(env, Date.now()), {headers});
    } catch {
      return new Response(null, {status:503, headers});
    }
  }
};
