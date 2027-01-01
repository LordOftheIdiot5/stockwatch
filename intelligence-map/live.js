/* Intelligence map (the same file on Stockwatch and nordl.dev): read Stockwatch's live data, then start the V13 renderer.
   - data/signals.json: the hourly scan's dated closes. A company the last scan did not read again
     ("retained", most of them at night and on weekends) keeps its saved price with its own date.
   - data/onboarding-registry.json: companies admitted through onboarding; new admissions appear after
     the next hourly scan, with no deploy. Placement uses the exchange only; unlisted stay "Unlocated".
   If a file cannot be read or fails its checks, the renderer keeps its snapshot for that part and the
   source notes say so. Built by scripts/prepare_intelligence_map.py. */
(function () {
  "use strict";
  var me = document.currentScript;
  var files = (me && me.dataset.scripts || "").split(/\s+/).filter(Boolean);
  var base = (me && me.dataset.data) || "/data/";
  var ID = /^(listing:[A-Z0-9]{4}:[A-Z0-9.\-]{1,20}|entity:[A-Z]{2}:[A-Z0-9]{1,40})$/;

  // The hyphen is part of a Finnish Business ID. Keep the exact signed
  // member key and validate the check digit before joining the directory.
  function validMember(id) {
    if (typeof id !== "string") return false;
    if (!id.startsWith("entity:FI:")) return ID.test(id);
    const match = /^entity:FI:(\d{7})-(\d)$/.exec(id);
    if (!match || match[1] === "0000000") return false;
    const weights = [7, 9, 10, 5, 8, 4, 2];
    const remainder = weights.reduce((sum, w, i) => sum + w * Number(match[1][i]), 0) % 11;
    return remainder !== 1 && Number(match[2]) === (11 - remainder) % 11;
  }
  var EXTRA_VENUES = { XHKG: "HKSE" };
  var DAY = /^\d{4}-\d{2}-\d{2}$/;
  var OLD_DAYS = 5;   // a close this many days older than the compared session is past; fewer can be a long weekend

  // The scan names a listing by its ticker (NVDA, HOT.DE); a company admitted through onboarding is
  // "listing:<exchange>:<symbol>" on the map (listing:XNAS:NVDA). Ticker ending and currency per exchange:
  var MARKETS = {
    XNAS: ["", "USD"], XNYS: ["", "USD"], XOSL: [".OL", "NOK"], XSTO: [".ST", "SEK"], FNSE: [".ST", "SEK"],
    XNGM: [".ST", "SEK"], XCSE: [".CO", "DKK"], XHEL: [".HE", "EUR"], XETR: [".DE", "EUR"], XPAR: [".PA", "EUR"],
    XAMS: [".AS", "EUR"], XBRU: [".BR", "EUR"], XMAD: [".MC", "EUR"], XMIL: [".MI", "EUR"], XWBO: [".VI", "EUR"],
    XLON: [".L", "GBP", "GBp"], XSWX: [".SW", "CHF"], XPRA: [".PR", "CZK"], XWAR: [".WA", "PLN"],
    XHKG: [".HK", "HKD"], XKRX: [".KS", "KRW"], XTAI: [".TW", "TWD"], XNSE: [".NS", "INR"], XTKS: [".T", "JPY"],
    XTSE: [".TO", "CAD"], XTSX: [".V", "CAD"], NOTC: [".NOTC", "NOK"]
  };
  // One company whose ticker changed after the map's snapshot: the same Oslo listing under its new ticker.
  var RENAMED = { "CDLR.OL": { id: "CADLR.OL", currency: "NOK" } };

  // The map record a price belongs to, or null. has(id) says whether the map has that record. Exchange, ticker ending and
  // currency must all agree: the same ticker on another exchange can be another company, so a ticker alone never matches.
  window.NORDL_PRICE_RECORD = function (ticker, mic, currency, has) {
    if (has(ticker)) return ticker;
    var moved = Object.prototype.hasOwnProperty.call(RENAMED, ticker) ? RENAMED[ticker] : null;
    if (moved) return moved.currency === currency && has(moved.id) ? moved.id : null;
    var m = Object.prototype.hasOwnProperty.call(MARKETS, mic) ? MARKETS[mic] : null;
    if (!m || m.indexOf(currency, 1) < 0) return null;
    var end = ticker.slice(-mic.length - 1) === "." + mic ? "." + mic : m[0], cut = ticker.length - end.length;
    if (end ? cut < 1 || ticker.slice(cut) !== end : ticker.indexOf(".") >= 0) return null;
    var id = "listing:" + mic + ":" + ticker.slice(0, cut);
    return has(id) ? id : null;
  };

  function get(name) {
    return fetch(base + name, { cache: "no-cache",
      signal: typeof AbortSignal !== "undefined" && AbortSignal.timeout ? AbortSignal.timeout(9000) : undefined }).then(function (r) {
      if (!r.ok) throw new Error(name + " " + r.status);
      return r.json();
    });
  }

  // A saved price that was not read again. A finished close from the session the page compares, or a newer one, keeps its
  // change. A price from an earlier day, or saved before the session had finished, is a past price without a change.
  function keep(p, session, complete) {
    p.kept = true;
    p.unfinished = complete === false || (p.date > session && complete !== true);
    if (p.date < session || p.unfinished) { p.past = true; p.change = null; }
  }

  // Any source: a close well before the compared session is a past price without a change.
  function age(p, session) {
    if (DAY.test(session) && (Date.parse(session) - Date.parse(p.date)) / 864e5 >= OLD_DAYS) { p.past = true; p.change = null; }
  }

  function prices(s) {
    var out = {}, n = 0, kept = 0, session = String(s && s.marketComparisonDate || "");
    (s && Array.isArray(s.companies) ? s.companies : []).forEach(function (c) {
      if (!c || (c.priceStatus !== "reported" && c.priceStatus !== "retained") || typeof c.ticker !== "string") return;
      if (typeof c.close !== "number" || !isFinite(c.close) || c.close <= 0) return;
      var change = typeof c.changePct === "number" && isFinite(c.changePct) ? c.changePct : null;
      if (change === null && c.priceStatus === "reported") return;
      if (!DAY.test(String(c.date || ""))) return;
      out[c.ticker] = { close: c.close, change: change, currency: String(c.currency || ""), date: c.date, mic: String(c.mic || "") };
      age(out[c.ticker], session);
      if (c.priceStatus === "retained") { keep(out[c.ticker], session, c.sessionComplete); kept++; }
      n++;
    });
    if (n < 20) throw new Error("too few dated closes");
    return { generated: String(s.generated || ""), date: session, count: n, kept: kept, prices: out, extra: {} };
  }

  // End-of-day closes for listings the hourly scan does not price: Cboe Europe (CEUX order-book close,
  // free to distribute as End of Day Data, Cboe named) and Marketstack (free plan, refreshed every few
  // weeks). The scan always wins; each close keeps its own date and source.
  function fill(p, doc, src) {
    if (!p || !doc || !Array.isArray(doc.rows)) return;
    var n = 0, saved = Array.isArray(doc.retained) ? doc.retained : [];
    doc.rows.concat(saved).forEach(function (r, i) {
      if (!r || typeof r.listingId !== "string") return;
      var have = p.prices[r.listingId];
      if (have && !(have.past && !have.src && String(r.date) > have.date)) return;   // only a newer close replaces a past price
      if (typeof r.close !== "number" || !isFinite(r.close) || r.close <= 0 || !DAY.test(String(r.date || ""))) return;
      var ch = typeof r.changePct === "number" && isFinite(r.changePct) ? r.changePct : null;
      if (ch === null && r.previous && typeof r.previous.close === "number" && r.previous.close > 0 && String(r.previous.date) < r.date)
        ch = Math.round((r.close / r.previous.close - 1) * 10000) / 100;
      p.prices[r.listingId] = { close: r.close, change: ch, currency: String(r.currency || ""), date: r.date, src: src, mic: String(r.mic || "") };
      age(p.prices[r.listingId], p.date);
      if (i >= doc.rows.length) keep(p.prices[r.listingId], p.date, true);
      if (have) { p.kept--; p.count--; }
      n++;
    });
    p.extra[src] = n;
    p.count += n;
  }

  function registry(g) {
    if (!g || g.schema !== 1 || !Array.isArray(g.added)) throw new Error("registry schema");
    var adds = [];
    g.added.forEach(function (c) {
      if (!c || c.status !== "enabled" || !validMember(c.id)) return;
      var unlisted = c.kind === "unlisted", mic = String(c.mic || "").toUpperCase();
      adds.push({
        id: c.id, name: String(c.name || c.id).slice(0, 200),
        venue: unlisted || !mic ? "Unlocated" : (EXTRA_VENUES[mic] || mic),
        sector: String(c.sector || "").slice(0, 80), kind: unlisted ? "unlisted" : "listed"
      });
    });
    return { source: "data/onboarding-registry.json", generation: g.generation, signed: !!g.signed, additions: adds };
  }

  // Match a company by its published identifiers only. Preserve the map key for
  // registered listings so stored deep links and the price matcher keep working.
  function directory(data, d, registry, raw) {
    if (!registry || raw.signed !== true || d?.schema !== 1 || !Number.isSafeInteger(d.generation) ||
        d.generation !== registry.generation || d.coverage?.generation !== d.generation ||
        !/^[a-f0-9]{64}$/.test(d.payloadHash) || raw.payloadHash !== d.payloadHash ||
        !Array.isArray(d.companies) || !d.companies.length || d.companies.length !== d.coverage.total) return;
    const previous = new Map(data.records.map(r => [r.id, r]));
    const active = new Set(registry.additions.map(r => r.id));
    const records = [], ids = new Map(), companies = new Set(), used = new Set();
    const valid = k => typeof k === 'string' && /^[A-Za-z0-9][A-Za-z0-9_:. /&-]{0,150}$/.test(k)
      && !Object.hasOwn(Object.prototype,k);
    let unlisted = 0;
    for (const c of d.companies) {
      if (!valid(c?.id) || companies.has(c.id) || typeof c.name !== 'string' || !c.name.trim() ||
          !Array.isArray(c.members) || !Array.isArray(c.listingIds) ||
          c.members.some(k => !active.has(k) || used.has(k))) return;
      companies.add(c.id);
      for (const key of c.members) used.add(key);
      const privateCompany = c.kind === 'unlisted';
      if (privateCompany) {
        if (c.listingIds.length) return;
        unlisted++;
      } else if (c.kind !== 'listed' || !c.listingIds.includes(c.id)) return;
      for (const listing of privateCompany ? [c.id] : c.listingIds) {
        if (!valid(listing)) return;
        // Multiple share classes may have different venues. Keep each listing
        // key as published instead of assigning the first member's exchange.
        const single = c.listingIds.length <= 1;
        const member = single && listing === c.id && c.members.length === 1 ? c.members[0] : null;
        const key = member || listing;
        const old = previous.get(key) || previous.get(listing === 'CDLR.OL' ? 'CADLR.OL' : listing);
        for (const alias of new Set([key, listing, ...(single && listing === c.id ? c.members : [])])) {
          if (ids.has(alias)) return;
          ids.set(alias, key);
        }
        records.push({id:key, company:c.id, listing, name:listing === c.id ? c.name : old?.name || c.name,
          kind:c.kind, cohort:'published directory', sector:c.sector || old?.sector || 'Unclassified',
          venue:privateCompany ? 'Unlocated' : old?.venue || (c.mic && listing === c.id ? EXTRA_VENUES[c.mic] || c.mic : 'Unlocated')});
      }
    }
    if (used.size !== active.size || unlisted !== d.coverage.unlisted ||
        companies.size - unlisted !== d.coverage.listed) return;
    if (ids.has('CDLR.OL') && !ids.has('CADLR.OL')) ids.set('CADLR.OL', ids.get('CDLR.OL'));
    data.records = records;
    data.directory = {ids, total:companies.size, unlisted, generation:d.generation};
  }

  // Match economic models only after the signed directory and registry agree.
  // Titles can differ from the legal name. These are explicit ID/title pairs,
  // never a general rule that strips legal endings or share-class suffixes.
  function operatingEvidence(data, d, raw, doc) {
    const eligible = o => o && !['private','privateLead','restricted','pending','unverified','candidate',
      'needsReview','reviewRequired','reviewOnly','held'].some(k => o[k]) &&
      o.approved !== false && o.reviewed !== false && o.public !== false &&
      (!o.visibility || o.visibility === 'public') && (!o.reviewStatus || o.reviewStatus === 'approved') &&
      (!o.publicationStatus || o.publicationStatus === 'published');
    if (!data.directory || !eligible(d) || !eligible(raw)) return;
    data.operators ??= new Map(d.companies.filter(eligible).map(c => [c.id, c]));
    // This optional input must not delay the globe or the historical directory.
    const shape = (row, fields) => row && typeof row === 'object' && !Array.isArray(row) &&
      Object.keys(row).length === fields.length && fields.every(k => Object.hasOwn(row,k));
    const text = s => typeof s === 'string' && s.trim() && s.length <= 240;
    if (!shape(doc,['schema','generated','source','notice','energy_link','companies']) ||
        doc.schema !== 'nordl.stockwatch.company-economic-segments.v1' ||
        typeof doc.generated !== 'string' || !DAY.test(doc.generated) || !Number.isFinite(Date.parse(doc.generated)) ||
        new Date(doc.generated).toISOString().slice(0,10) !== doc.generated || Date.parse(doc.generated) > Date.now() ||
        doc.source !== 'Nordl industry mapping, mirrored from energy models/economics/companies.json (schema nordl.economics.companies.v1)' ||
        !doc.companies || typeof doc.companies !== 'object' || Array.isArray(doc.companies)) return;
    const titles = new Map([
      ['registry:XOSL:BBG00K64JXC4',['ELKEM ASA','Elkem']],
      ['registry:XSTO:BBG000BGD8Q1',['SSAB AB - B SHARES','SSAB']]
    ]);
    data.segments = new Map();
    for (const [id, row] of Object.entries(doc.companies)) {
      const company = data.operators.get(id), pair = titles.get(id);
      if (!company || !shape(row,['name','segments','gaps']) ||
          (company.name !== row.name && !(pair && company.name === pair[0] && row.name === pair[1])) ||
          !Array.isArray(row.gaps) || !row.gaps.every(text) || !Array.isArray(row.segments) || !row.segments.length) continue;
      const fields = ['segment','model','label','industry','unit','status'];
      if (!row.segments.every(s => shape(s,fields) && fields.every(k => text(s[k])) &&
          ['ready','partial','blocked'].includes(s.status)) ||
          new Set(row.segments.map(s => s.segment)).size !== row.segments.length) continue;
      data.segments.set(id,{...row, date:doc.generated});
    }
  }

  // This public feed carries reviewed disclosures. Never infer the absence
  // of a holding from a missing row or draw a private lead as a transaction.
  function disclosures(data, graph) {
    const day = value => typeof value === 'string' && DAY.test(value) &&
      Number.isFinite(Date.parse(value)) && new Date(value).toISOString().slice(0,10) === value;
    const safe = row => row && typeof row === 'object' && !Array.isArray(row) &&
      ['private','privateOnly','restricted','pending','unverified','candidate','reviewOnly','reviewRequired',
       'needsReview','requiresReview','privateLead','pendingReview','reviewCandidate','duplicate','blocked',
       'requiresApproval','held','rejected','requiresVerification'].every(k => !(k in row) || row[k] === false) &&
      ['approved','publishable','public','reviewed'].every(k => !(k in row) || row[k] === true) &&
      !('duplicateOf' in row) && (!('visibility' in row) || row.visibility === 'public') &&
      ['reviewState','reviewStatus'].every(k => !(k in row) || row[k] === 'approved') &&
      (!('publicationStatus' in row) || row.publicationStatus === 'published') &&
      !['private','pending','review_only','rejected','unverified'].includes(row.status);
    if (!safe(graph) || graph.schemaVersion !== 1 || !day(graph.compiledOn) ||
        Date.parse(graph.compiledOn) > Date.now() || graph.compiledOn < '2026-11-18' || !Array.isArray(graph.entities) ||
        !Array.isArray(graph.relationships) || !graph.relationships.length) return;
    const ids = data.directory?.ids || new Map(data.records.map(r => [r.id,r.id]));
    const entities = Object.create(null), edges = [], keys = new Set(), seen = new Set();
    for (const row of graph.entities) {
      if (!safe(row) || typeof row.id !== 'string' || !/^[a-z0-9-]+$/.test(row.id) || entities[row.id] ||
          typeof row.name !== 'string' || !row.name.trim()) return;
      const references = [row.memberId, row.profileId, row.listingId];
      // Expand only a complete MIC and listing code. Keep every hit for conflict detection.
      if (typeof row.listingId === 'string' && /^[A-Z0-9]{4}:[A-Z0-9][A-Z0-9._-]*$/.test(row.listingId)) {
        for (const prefix of ['listing:', 'grid:', 'ref:']) references.push(prefix + row.listingId);
      }
      const matches = new Set(references.map(k => ids.get(k)).filter(Boolean));
      if (matches.size > 1) return;
      const listing = [...matches][0] || null;
      if (listing && keys.has(listing)) return;
      if (listing) keys.add(listing);
      entities[row.id] = {id:row.id, name:row.name, listing};
    }
    // Existing spotlights reference these IDs. Reject incomplete graph downloads.
    if (Object.keys(data.entities).some(id => !entities[id])) return;
    const types = new Set(['service_contract','supplies','supply_contract','partnership','acquisition',
      'asset_transfer','equity_investment','financing','debt_repayment','arrangement']);
    // Keep transaction language distinct from publication permission.
    // New disclosure vocabulary must be reviewed before the public map uses it.
    const statuses = new Set([
      'historical','reported_supplier','conditional_commitment','reported_investment','reported_order',
      'reported_financing','reported_repayment','reported_contract','announced_investment','reported_completed_issuance',
      'historical_reported_order','reported_signed_facility','reported_role','historical_holding','signed_pending_close',
      'reported_cooperation','reported_partner','reported_acquisition','alliance_member','signed_at_announcement',
      'project_supply_award','announced_collaboration','announced_extension','historical_formation',
      'reported_joint_ownership','completed','signed_syndicate','reported_ownership','completed_at_disclosure','award_announced'
    ]);
    // One issuer-capital observation per holder, investee and day. Validate
    // against the complete graph before a filter can hide a competing record.
    const stakeKey = row => JSON.stringify([row.from, row.to, row.eventOn]);
    const stakes = new Map();
    for (const row of graph.relationships) {
      if (row?.status !== 'historical_holding') continue;
      const key = stakeKey(row), pct = row.ownershipPercent;
      // Older disclosures express the basis only in this exact dated label.
      // Never extract a number from free text, votes or a class-specific claim.
      const valid = !stakes.has(key) && row.type === 'equity_investment' &&
        day(row.eventOn) && row.eventOn <= row.disclosedOn && row.disclosedOn <= row.reviewedOn &&
        row.reviewedOn <= graph.compiledOn && Number.isFinite(pct) && pct > 0 && pct <= 100 &&
        !['shareClass','classId','stakeBasis','votingRights','asOf','basis'].some(k => k in row) &&
        (!('ownershipBasis' in row) || row.ownershipBasis === 'share_capital') &&
        row.subject === `${pct}% of share capital on ${row.eventOn}`;
      stakes.set(key, valid ? pct : null);
    }
    for (const row of graph.relationships) {
      if (!types.has(row?.type) || !statuses.has(row.status)) return;
      if (!safe(row) || row.evidenceStatus !== 'issuer_disclosed' || row.actualCashFlow !== false ||
          !entities[row.from] || !entities[row.to] || row.from === row.to ||
          !day(row.disclosedOn) || !day(row.reviewedOn) || row.disclosedOn > row.reviewedOn ||
          row.reviewedOn > graph.compiledOn || !/^https:\/\/[^/\s]+\/\S+$/i.test(row.sourceUrl) ||
          ![row.id,row.status,row.type,row.subject,row.sourceLocator].every(x=>typeof x==='string' && x.trim()) ||
          !/^[-A-Za-z0-9._:]{1,140}$/.test(row.id) || seen.has(row.id)) return;
      if (row.eventOn != null && (!day(row.eventOn) || row.eventOn > row.disclosedOn)) return;
      if (row.status === 'historical_holding' && row.type !== 'equity_investment') return;
      seen.add(row.id);
      const holding = row.status === 'historical_holding';
      const capitalPct = holding ? stakes.get(stakeKey(row)) : null;
      const held = holding && capitalPct === null && (row.ownershipPercent != null || row.subject.includes('%'));
      edges.push({id:edges.length, disclosureId:row.id, reviewedOn:row.reviewedOn, source:row.from, target:row.to, type:row.type,
        capitalPct, subject:held ? 'Capital figure unavailable. See original disclosure.' : row.subject,
        status:row.status, asOf:row.status === 'historical_holding' ? row.eventOn ?? null : null,
        eventOn:row.status === 'historical_holding' ? null : row.eventOn ?? null,
        date:row.disclosedOn, url:row.sourceUrl, locator:row.sourceLocator,
        conditions:!held && typeof row.conditions === 'string' ? row.conditions : ''});
    }
    // A common issuer is context for an existing link, never a new edge.
    // Group by graph identity across the full review, before UI filters.
    // Don't pick a favourite observation among repeats or ambiguous names.
    const labels = new Map(), issuers = new Map();
    const label = id => entities[id].name.normalize('NFKC').trim().replace(/\s+/g,' ').toLowerCase();
    for (const id of Object.keys(entities)) labels.set(label(id),(labels.get(label(id))||0)+1);
    for (const edge of edges) {
      if (edge.status !== 'historical_holding') continue;
      if (!issuers.has(edge.target)) issuers.set(edge.target,new Map());
      const holders = issuers.get(edge.target);
      holders.set(edge.source,holders.has(edge.source) ? null : edge);
    }
    for (const [issuer,holders] of issuers) {
      if (labels.get(label(issuer)) !== 1) continue;
      const eligible = [...holders.values()].filter(e =>
        e?.capitalPct != null && labels.get(label(e.source)) === 1);
      if (eligible.length < 2) continue;
      const ids = eligible.map(e => e.id);
      for (const e of eligible) e.sharedCapitalIds = ids;
    }
    data.edges = edges;
    data.entities = entities;
    data.compiled = graph.compiledOn;
  }

  // This public pilot describes a dated subsidiary. Keep it separate
  // from commercial links, assets, capacity and geographic endpoints.
  function groupEvidence(data, doc) {
    const safe = x => x && typeof x === 'object' && !Array.isArray(x) &&
      ['private','privateLead','restricted','pending','unverified','candidate',
       'reviewOnly','reviewRequired','needsReview','requiresReview','pendingReview','reviewCandidate','duplicate','blocked','requiresApproval','held','rejected','privateOnly','requiresVerification']
        .every(k => !(k in x) || x[k] === false) &&
      ['public','approved','reviewed','publishable'].every(k => !(k in x) || x[k] === true) &&
      (!('visibility' in x) || x.visibility === 'public') &&
      !('status' in x || 'reviewStatus' in x || 'evidenceStatus' in x || 'duplicateOf' in x || 'reviewState' in x || 'publicationStatus' in x);
    const day = x => typeof x === 'string' && DAY.test(x) && Number.isFinite(Date.parse(x)) &&
      new Date(x).toISOString().slice(0,10) === x && Date.parse(x) <= Date.now();
    const text = x => typeof x === 'string' && x.trim() !== '';
    if (!data.directory || !safe(doc) || doc.schemaVersion !== 1 || !Array.isArray(doc.links)) return;
    const groups = new Map(), seen = new Set();
    for (const x of doc.links) {
      // Only accept the existing Norwegian pilot, matching both registry ID and parent.
      if (!safe(x) || x.ticker !== 'NHY.OL' || x.parent !== 'Norsk Hydro ASA' ||
          x.orgNumber !== '930187240' || x.subsidiary !== 'Hydro Energi AS' ||
          x.identitySource !== 'https://virksomhet.brreg.no/nb/oppslag/enheter/'+x.orgNumber ||
          !text(x.ownershipSource) || !/^https:\/\/www\.hydro\.com\/[^\s\\]+$/.test(x.ownershipSource) ||
          !text(x.sourceLocator) || !text(x.subsidiary) || !text(x.parent) ||
          !day(x.asOf) || !day(x.reviewedOn) || x.asOf > x.reviewedOn ||
          !Number.isFinite(x.sharePct) || x.sharePct !== 100 || seen.has(x.orgNumber)) return;
      const key = data.directory.ids.get(x.ticker);
      const parent = data.records.find(r => r.id === key);
      if (!parent || parent.kind !== 'listed' || parent.listing !== x.ticker ||
          parent.name !== x.parent.replace(/ ASA$/, '') || parent.name === x.subsidiary) return;
      seen.add(x.orgNumber);
      if (!groups.has(key)) groups.set(key,[]);
      groups.get(key).push({name:x.subsidiary,org:x.orgNumber,asOf:x.asOf,reviewed:x.reviewedOn,
        percent:x.sharePct,locator:x.sourceLocator,source:x.ownershipSource,registry:x.identitySource});
    }
    data.groupEvidence = groups;
  }

  function note(p, r) {
    var foot = document.querySelector(".sourcefoot details");
    if (!foot) return;
    var el = document.createElement("p");
    el.className = "nordl-live-note";
    var extra = 0, more = [];
    if (p) Object.keys(p.extra).forEach(function (k) {
      if (!p.extra[k]) return;
      extra += p.extra[k];
      more.push(p.extra[k] + (k === "Cboe" ? " from Cboe Europe end-of-day closes (source: Cboe Europe; Cboe's close, not the primary exchange's official close)"
                                           : " from " + k + " end-of-day closes"));
    });
    el.textContent = (p ? "Live: dated closes for " + p.count + " companies: " + (p.count - extra) + " from the Stockwatch hourly scan of " +
                          p.generated.slice(0, 16).replace("T", " ") + " UTC" +
                          (p.kept ? " (" + p.kept + " of them saved by an earlier scan)" : "") + (more.length ? "; " + more.join("; ") : "") + "."
                        : "Live prices could not be read; quotes below are the snapshot's.") + " " +
                     (r ? "Companies: onboarding registry generation " + r.generation + "."
                        : window.NORDL_REGISTRY_LIVE ? "Companies: registry from the last site build (generation " + window.NORDL_REGISTRY_LIVE.generation + ")."
                        : "The onboarding registry could not be read; newly admitted companies are missing.");
    var summary = foot.querySelector("summary");
    foot.insertBefore(el, summary ? summary.nextSibling : foot.firstChild);
  }

  function start() {
    var i = 0;
    function unavailable(required) {
      const area = document.querySelector('.toolbar') || document.body.firstElementChild;
      let box = document.getElementById('mapLoadNotice');
      if (!box) {
        box = document.createElement('div');
        box.id = 'mapLoadNotice';
        box.setAttribute('role','alert');
        area.before(box);
        const retry = document.createElement('button');
        retry.type = 'button';
        retry.textContent = 'Reload map';
        retry.onclick = () => window.location.reload();
        box.append(required ? 'Map unavailable. A required script failed to load. ' :
          'Some additional map layers could not load. ',retry);
      }
      if (required) {
        box.firstChild.textContent = 'Map unavailable. A required script failed to load. ';
        window.NORDL_MAP_READY = false;
        document.body.classList.add('map-unavailable');
        document.dispatchEvent(new Event('nordl-map-error'));
      }
    }
    (function next() {
      if (i >= files.length) { window.NORDL_MAP_READY = true; document.dispatchEvent(new Event("nordl-map-ready")); return; }
      var s = document.createElement("script");
      s.src = files[i++];
      const file = files[i-1].split('?')[0];
      const required = ['map.js','activity-data.js','globe.js'].includes(file);
      s.onload = () => {
        if ((file === 'map.js' && typeof drawMap !== 'function') ||
            (file === 'activity-data.js' && typeof NORDL_ACTIVITY === 'undefined') ||
            (file === 'globe.js' && !document.getElementById('globeOverlay'))) return unavailable(true);
        next();
      };
      s.onerror = () => {
        unavailable(required);
        if (!required) next();
      };
      document.body.appendChild(s);
    })();
  }

  Promise.all([
    get("signals.json").then(prices).catch(function () { return null; }),
    get("onboarding-registry.json").then(raw => ({raw, parsed:registry(raw)})).catch(function () { return null; }),
    get("cboe-eod-closes-v1.json").catch(function () { return null; }),
    get("marketstack-closes-v1.json").catch(function () { return null; }),
    get("company-directory-v1.json").catch(() => null),
    get("company-relationships.json").catch(() => null),
    get("ownership-pilot-v1.json").catch(() => null)
  ]).then(function (r) {
    fill(r[0], r[2], "Cboe");
    fill(r[0], r[3], "Marketstack");
    if (r[0]) window.NORDL_PRICES_LIVE = r[0];
    const pair = r[1];
    if (pair) window.NORDL_REGISTRY_LIVE = pair.parsed;
    window.NORDL_SYNC_MAP = data => {
      if (pair && r[4]) directory(data, r[4], pair.parsed, pair.raw);
      if (data.directory && document.getElementById?.('companyLens')) {
        operatingEvidence(data, r[4], pair.raw, null);
        get('company-economic-segments-v1.json').then(doc => {
          operatingEvidence(data, r[4], pair.raw, doc);
          document.dispatchEvent(new Event('nordl-segments-ready'));
        }).catch(() => { /* Keep the issuer's unavailable state. */ });
      }
      if (r[5]) disclosures(data, r[5]);
      if (r[6]) groupEvidence(data, r[6]);
    };
    start();
    note(r[0], pair?.parsed);
  });
})();
