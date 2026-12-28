import {esc,companyUrl,longDay} from './common-v2.js?v=2h2';

const source=url=>{
  if(typeof url!=='string'||url.trim()!==url||!/^https:\/\//.test(url))return false;
  try{const u=new URL(url);return u.protocol==='https:'&&!u.username&&!u.password}
  catch{return false}
};
const link=(url,title)=>`<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(title)} ↗</a>`;
const date=stamp=>Number.isFinite(Date.parse(stamp))&&Date.parse(stamp)<=Date.now();
const day=x=>typeof x==='string'&&/^\d{4}-\d\d-\d\d$/.test(x)&&date(x)&&new Date(x).toISOString().slice(0,10)===x;
const array=x=>Array.isArray(x)?x:[];
export const confirmed=x=>!!x&&!x.reviewRequired&&!x.candidate&&!x.private&&!x.reviewOnly&&!x.duplicate&&!x.duplicateOf&&
  !['private','review','review_only','pending','rejected','unverified'].includes(x.status)&&x.identityTier!=='review_candidate';
const eligible=x=>confirmed(x)&&!x.status&&!x.evidenceStatus&&!x.reviewRequired&&!x.candidate;
const share=x=>Number.isFinite(x)&&x>0&&x<=100;
const nonblank=x=>typeof x==='string'&&!!x.trim();
// A named party can be an intermediary. Only a source locating its capacity
// in the same disclosure can support a role label. Never classify by name.
const capacities=new Map([
  ['nominee','Nominee · underlying holder unknown'],
  ['custodian','Custodian · underlying holder unknown'],
  ['beneficial_owner','Reported beneficial owner'],
  ['fund','Named investment fund']
]);
function issuerBasis(x){
  return !['shareClass','classId','classSpecific','votingRights','votingPercent','votingPower']
    .some(k=>x[k]!=null)&&['ownershipBasis','stakeBasis','basis'].every(k=>x[k]==null||x[k]==='share_capital');
}
function capacity(row){
  const role=capacities.get(row.holderRole);
  return role&&nonblank(row.holderRoleLocator)?
    {capacity:role,capacityLocator:row.holderRoleLocator}:{};
}
const publicRecord=x=>confirmed(x)&&typeof x==='object'&&!Array.isArray(x)&&
  ['pending','privateLead','needsReview','requiresReview','unverified','restricted','blocked',
   'reviewCandidate','pendingReview','requiresApproval','privateOnly','held','rejected','requiresVerification'].every(k=>!(k in x)||x[k]===false)&&
  ['approved','public','reviewed','publishable'].every(k=>!(k in x)||x[k]===true)&&
  (!('visibility' in x)||x.visibility==='public')&&
  (!('reviewState' in x)||x.reviewState==='approved')&&(!('reviewStatus' in x)||x.reviewStatus==='approved')&&
  (!('publicationStatus' in x)||x.publicationStatus==='published');
const stakeEligible=x=>publicRecord(x)&&eligible(x);

// Resolve each endpoint once against the active issuer projection. Ambiguous keys
// stay unlinked, including when two different key types point at different issuers.
export function issuerResolver(companies){
  const keys=new Map();
  for(const c of companies){
    if(!validKey(c?.id)||!publicRecord(c)||
       ('identityTier' in c&&!['issuer_verified','reviewed'].includes(c.identityTier)))continue;
    const ids=new Set([c.id,...array(c.listingIds),...array(c.members)]);
    for(const id of ids){
      if(typeof id!=='string'||!id){ids.delete(id);continue}
      if(id.startsWith('listing:'))ids.add(id.slice(8));
      if(/^(ref|grid):[A-Z0-9]{4}:/.test(id))ids.add(id.slice(id.indexOf(':')+1));
    }
    for(const id of ids)keys.set(id,keys.has(id)?null:c);
  }
  // Missing aliases can belong to untracked share classes. A collision, or
  // two different matched issuers, must never be treated as a missing profile.
  function match(...names){
    const hits=new Set(names.filter(x=>keys.has(x)).map(x=>keys.get(x)));
    return {issuer:hits.size===1?[...hits][0]||undefined:undefined,
      conflict:hits.size>1||hits.has(null)};
  }
  const lookup=(...names)=>match(...names).issuer;
  function resolve(node){
    const c=lookup(node.profileId,node.listingId,node.memberId);
    if(!c||node.isin&&node.isin!==c.isin||node.memberId&&!array(c.members).includes(node.memberId))return;
    return c;
  }
  return {lookup,resolve,match};
}

// Both the chart and its completeness indicator use exactly the same owner receipts.
const only=(x,fields)=>stakeEligible(x)&&Object.keys(x).every(k=>fields.includes(k));
const validKey=x=>nonblank(x)&&x.trim()===x&&/^[A-Za-z0-9][A-Za-z0-9._:=^ -]*\/?$/.test(x);
const slug=x=>nonblank(x)&&/^[a-z0-9][a-z0-9-]*$/.test(x);
const receiptKeys='percent precision asOf publishedOn sourceLocator sourceUrl holderRole holderRoleLocator holderRoleSourceUrl'.split(' ');
const distinct=(items,key)=>items.filter(x=>x?.[key]!=null).every((x,i,a)=>a.findIndex(y=>y[key]===x[key])===i);
const reportedByOwner=x=>source(x.sourceUrl)&&new URL(x.sourceUrl).hostname==='www.wilhelmsen.com';
const named=x=>nonblank(x)&&x.trim()===x;
function ownerFile(doc){
  return only(doc,['schemaVersion','compiledOn','notice','owners'])&&doc.schemaVersion===1&&day(doc.compiledOn)&&
    (!('notice' in doc)||nonblank(doc.notice))&&Array.isArray(doc.owners)&&doc.owners.length>0&&distinct(doc.owners,'id');
}
function ownerRecord(o){
  return only(o,['id','name','listingTickers','investments'])&&o.id==='wilh-wilhelmsen-holding'&&
    named(o.name)&&slugify(o.name)===o.id&&Array.isArray(o.listingTickers)&&o.listingTickers.length>0&&
    o.listingTickers.every(validKey)&&new Set(o.listingTickers).size===o.listingTickers.length&&
    Array.isArray(o.investments)&&o.investments.length>0&&distinct(o.investments,'targetId')&&distinct(o.investments,'targetTicker');
}
const slugify=x=>x.toLowerCase().replace(/ asa$/,'').replace(/[^a-z0-9]+/g,'-');
function investment(item){
  const financial=x=>only(x,['periodEnd','usdMillion','publishedOn','sourceUrl','sourceLocator'])&&
    day(x.periodEnd)&&day(x.publishedOn)&&x.periodEnd<=x.publishedOn&&Number.isFinite(x.usdMillion)&&
    reportedByOwner(x)&&nonblank(x.sourceLocator);
  return only(item,['targetId','targetName','targetTicker','relationship','ownership','bookValue','profitContribution'])&&
    slug(item.targetId)&&named(item.targetName)&&['associate','joint_venture'].includes(item.relationship)&&
    (item.targetTicker===null||validKey(item.targetTicker)&&slugify(item.targetName)===item.targetId)&&
    (!('bookValue' in item)||financial(item.bookValue))&&
    (!('profitContribution' in item)||Array.isArray(item.profitContribution)&&item.profitContribution.every(financial));
}
function disclosedPosition(item,doc){
  if(!investment(item))return;
  const history=array(item.ownership).filter(x=>only(x,receiptKeys)&&day(x.publishedOn)&&x.publishedOn<=doc.compiledOn&&
    share(x.percent)&&nonblank(x.sourceLocator)&&reportedByOwner(x)&&
    (!('holderRoleSourceUrl' in x)||x.holderRoleSourceUrl===x.sourceUrl)&&
    ['holderRole','holderRoleLocator'].every(k=>!(k in x)||nonblank(x[k]))&&
    typeof x.asOf==='string'&&(x.precision==='day'?day(x.asOf):x.precision==='month'&&
      /^\d{4}-\d\d$/.test(x.asOf)&&day(x.asOf+'-01'))&&x.asOf<=x.publishedOn)
    .sort((a,b)=>b.asOf.localeCompare(a.asOf)||b.publishedOn.localeCompare(a.publishedOn));
  const x=history[0];
  if(!x||history.length!==item.ownership.length||history.some(y=>
    (x.asOf.startsWith(y.asOf)||y.asOf.startsWith(x.asOf))&&
    (y.percent!==x.percent||capacity(y).capacity!==capacity(x).capacity)))return;
  return x;
}

function checkedGraph(data,graph){
  if(!publicRecord(data)||!publicRecord(graph)||typeof graph.verified!=='function'||('links' in data&&!publicRecord(data.links)))return;
  return graph.verified(data.links);
}
function ownerPositions(doc,match){
  const positions=[];
  if(!ownerFile(doc))return {complete:false,positions};
  let complete=true;
  for(const owner of doc.owners){
    if(!ownerRecord(owner)){complete=false;continue}
    const party=match(...owner.listingTickers),from=party.issuer;
    if(party.conflict||from&&(!named(from.name)||![owner.id,owner.id.replace(/-holding$/,'')].includes(slugify(from.name)))){
      complete=false;continue;
    }
    if(!from)complete=false;
    for(const item of owner.investments){
      const x=disclosedPosition(item,doc);
      if(!x){complete=false;continue}
      const destination=match(item.targetTicker),target=destination.issuer;
      if(destination.conflict||target&&(!named(target.name)||slugify(target.name)!==item.targetId)||from&&from===target){
        complete=false;continue;
      }
      // A disclosed company can have no ticker. If a supplied ticker goes
      // missing, retain the dated, unlinked disclosure and flag partial coverage.
      if(item.targetTicker&&!target)complete=false;
      positions.push({from,target,owner,item,x});
    }
  }
  return {complete,positions};
}

export function ownershipSourcesReady(data,graph,companies){
  const g=data?.links,doc=data?.owners,proof=checkedGraph(data,graph);
  return !!proof?.nodes.size&&Array.isArray(g?.entities)&&proof.nodes.size===g.entities.length&&
    Array.isArray(g.relationships)&&g.relationships.length>0&&proof.edges.length===g.relationships.length&&
    Array.isArray(companies)&&ownerPositions(doc,issuerResolver(companies).match).complete;
}

// Presentation labels never authorize themselves. Retain the source-bound
// role separately, so a caller cannot inject it through an object spread.
const roleEvidence=new WeakMap();
const identityOf=e=>JSON.stringify([e.id,e.entity,e.other,e.title,e.url,e.at,e.locator,e.outgoing,e.kind,e.type,e.status,e.detail]);
// This schema has no buyer or developer field. Stronger labels apply only
// to the reviewed parties and citation, never to a whole category of awards.
const airbus=['airbus','Airbus SE','AIR.PA'];
const orderRole='Supplier → customer at order date';
const receipts=new Map([
  ['airbus-mea-a321xlr',{role:orderRole,from:airbus,to:['middle-east-airlines','Middle East Airlines',null],
    disclosedOn:'2019-06-17',status:'historical_reported_order',subject:'Firm order for four A321XLR aircraft',
    sourceLocator:'Issuer aircraft order announcement',
    sourceUrl:'https://www.airbus.com/en/newsroom/press-releases/2019-06-middle-east-airlines-orders-four-airbus-a321xlrs'}],
  ['airbus-life-flight-h135',{role:orderRole,from:airbus,to:['life-flight','Life Flight Network',null],
    disclosedOn:'2026-10-26',status:'reported_order',subject:'H135 medical helicopter order',
    sourceLocator:'Original issuer announcement',
    sourceUrl:'https://www.airbus.com/en/newsroom/press-releases/2026-10-life-flight-network-orders-five-airbus-h135-helicopters'}],
  ['nkt-to-orsted-2023-03-31',{role:'Supplier → project developer',from:['nkt','NKT A/S','NKT.CO'],to:['orsted','Ørsted','ORSTED.CO'],
    disclosedOn:'2023-03-31',status:'project_supply_award',subject:'Export cables for the Ørsted-led Hornsea 3 project',
    sourceLocator:'NKT announcement 11, Hornsea 3 project developer and award',
    sourceUrl:'https://www.nkt.com/news-press-releases/nkt-awarded-supply-contract-for-the-hornsea-3-offshore-wind-farm-in-the-uk'}]
]);
const commercialEvidence=new WeakMap();
function commercialRole(record,nodes){
  const receipt=receipts.get(record?.id);
  if(!receipt||record.type!=='supply_contract')return;
  const {role,from,to,...fields}=receipt;
  const matches=(node,[id,name,listing])=>node?.id===id&&node.name===name&&node.listingId===listing&&
    !node.profileId&&!node.memberId&&!node.isin&&!node.cik;
  if(matches(nodes.get(record.from),from)&&matches(nodes.get(record.to),to)&&
     Object.entries(fields).every(([key,value])=>record[key]===value))return role;
}
function remember(edge,role){
  const {capacity,capacityLocator,...row}=edge;
  if(role)commercialEvidence.set(row,{role,identity:identityOf(row)});
  if(capacity)roleEvidence.set(row,{capacity,capacityLocator,identity:identityOf(row)});
  return row;
}
// Keep comparison provenance off public rows. A copied edge or current
// portfolio must never create history on a replayed relationship.
const positionProof=new WeakMap(),positionChanges=new WeakMap();
function earlierInterest(item,current){
  // These receipts describe reported interests with an unspecified basis.
  // Preserve the historical observation without calculating a difference.
  if(item.ownership.length!==2)return;
  const prior=item.ownership.find(x=>x!==current);
  if(!prior||prior.asOf>=current.asOf||current.asOf.startsWith(prior.asOf)||
     prior.publishedOn!==current.publishedOn||prior.sourceUrl!==current.sourceUrl||
     prior.sourceLocator===current.sourceLocator||
     [prior,current].some(x=>'holderRole' in x||'holderRoleLocator' in x||'holderRoleSourceUrl' in x))return;
  return {asOf:prior.asOf,percent:prior.percent,at:prior.publishedOn,url:prior.sourceUrl,locator:prior.sourceLocator};
}
const replayReviews=new WeakMap();
export function connectionIndex(companies,data,graph,before=null){
  const {lookup,resolve,match}=issuerResolver(companies);
  const rows=new Map(companies.map(c=>[c.id,[]])),seen=new Map();
  if(!publicRecord(data))return rows;
  function emit(from,to,left,right,edge,record,prior){
    if((!from&&!to)||from===to||!named(left)||!named(right)||!source(edge.url)||!day(edge.at))return;
    const token=JSON.stringify([from?.id||left,to?.id||right,edge.type,edge.title,edge.url,edge.at,edge.capacity]);
    // Collapse duplicate edges for the map, but disqualify both copies
    // as evidence for a comparison, including repeats with different IDs.
    if(seen.has(token)){
      for(const entry of seen.get(token))positionProof.delete(entry);
      return;
    }
    const entries=[];
    seen.set(token,entries);
    const role=record&&commercialRole(record,graph.nodes);
    function append(local,row){
      const entry=remember(row,role);
      if(before===null&&from&&to&&(prior||edge.ownershipPercent&&day(compiled)&&record.reviewedOn<=compiled)){
        entries.push(entry);
        const roleFields=record&&['holderRole','holderRoleSourceUrl','holderRoleLocator'].some(k=>k in record);
        if(!roleFields||edge.capacity)positionProof.set(entry,{
          issuer:local.id,identity:identityOf(entry),prior,from:record?.from,to:record?.to
        });
      }
      if(before)replayReviews.set(entry,record.reviewedOn);
      rows.get(local.id).push(entry);
    }
    if(from)append(from,{...edge,outgoing:true,other:right,id:to?.id,entity:record?.to});
    if(to)append(to,{...edge,outgoing:false,other:left,id:from?.id,entity:record?.from});
  }
  // Validate against the complete original receipt before any date filtering.
  // Never reuse current ownership, registry or subsidiary rows in a replay.
  graph=checkedGraph(data,graph);
  const compiled=data.links?.compiledOn;
  if(before!==null){
    if(!day(before)||!day(compiled)||compiled>=before)return rows;
    data={links:data.links};
  }
  if(graph)for(const e of graph.edges){
    if(before&&(!day(e.disclosedOn)||e.reviewedOn>compiled||e.disclosedOn>=before))continue;
    const from=graph.nodes.get(e.from),to=graph.nodes.get(e.to);
    if(!publicRecord(from)||!publicRecord(to)||!publicRecord(e)||!day(e.reviewedOn)||e.reviewedOn<e.disclosedOn||e.evidenceStatus!=='issuer_disclosed'||e.actualCashFlow!==false)continue;
    const left=resolve(from),right=resolve(to);
    if(before&&(!left||!right))continue;
    emit(left,right,from.name,to.name,{title:e.subject,kind:e.type,
      type:e.type.replaceAll('_',' '),status:e.status?.replaceAll('_',' '),at:e.disclosedOn,url:e.sourceUrl,
      detail:e.conditions,locator:e.sourceLocator,
      ...(e.type==='equity_investment'&&e.status==='historical_holding'&&issuerBasis(e)?{ownershipPercent:e.ownershipPercent,eventOn:e.eventOn,...capacity(e)}:{})},e);
  }
  for(const {from,target,owner,item,x} of ownerPositions(data.owners,match).positions){
    emit(from,target,owner.name,item.targetName,{title:x.percent+'% as of '+x.asOf,
      type:'reported ownership',at:x.publishedOn,url:x.sourceUrl,locator:x.sourceLocator,...capacity(x)},
      null,earlierInterest(item,x));
  }
  if(publicRecord(data.subsidiaries)&&data.subsidiaries.schemaVersion===1)for(const r of array(data.subsidiaries.links)){
    if(!stakeEligible(r)||!day(r.asOf)||r.asOf>r.reviewedOn||!share(r.sharePct)||!r.orgNumber||!source(r.identitySource))continue;
    emit(lookup(r.ticker),undefined,r.parent,r.subsidiary,{title:r.sharePct+'% as of '+r.asOf,
      type:'reported ownership',at:r.reviewedOn,url:r.ownershipSource,review:true,locator:r.sourceLocator});
  }
  const registry=data.gridRegistry;
  // The grid's reviewed field is a calendar date, not a publication flag.
  if(registry?.schemaVersion===1&&day(registry.reviewed)&&publicRecord({...registry,reviewed:true})){
    for(const r of array(registry.records)){
      if(!stakeEligible(r)||r.sameIssuerAs||!r.relatedGroupId)continue;
      const parent=lookup(r.relatedGroupId),child=lookup(r.id);
      const ref=array(r.links).find(x=>publicRecord(x)&&typeof x.label==='string'&&x.label.startsWith('Research source'));
      if(parent&&child&&ref)emit(parent,child,parent.name,child.name,{title:'Group affiliation',type:'group company',
        at:registry.reviewed,url:ref.url,review:true});
    }
    for(const r of array(registry.operatingEntities)){
      if(!stakeEligible(r)||!['operating_subsidiary','fully acquired operating business'].includes(r.relationship))continue;
      const parent=lookup(r.parentId);
      if(parent)emit(parent,lookup(r.id),parent.name,r.name,{title:r.relationship.replaceAll('_',' '),
        type:'group company',at:registry.reviewed,url:r.source,review:true});
    }
  }
  for(const list of rows.values())list.sort((a,b)=>b.at.localeCompare(a.at)||a.other.localeCompare(b.other));
  return rows;
}

export function connections(company,companies,data,graph){
  return connectionIndex(companies,data,graph).get(company.id)||[];
}

export function researchLeads(news){
  const categories=new Set(['Contracts','Capital & ownership','M&A','Partnerships','Financing',
    'Customers','Products','Projects','Acquisitions','Funding','Commercial deployments']);
  const mentions=x=>Number(x.identityTier==='named_reference');
  const seen=new Set();
  return array(news).filter(x=>x&&categories.has(x.category)&&source(x.url)&&
    typeof x.published==='string'&&day(x.published.slice(0,10))&&date(x.published)&&
    !x.routine&&!x.duplicate&&!x.duplicateOf&&['reviewed','issuer_verified','named_reference'].includes(x.identityTier))
    .sort((a,b)=>mentions(a)-mentions(b)||Date.parse(b.published)-Date.parse(a.published))
    .filter(x=>!seen.has(x.url)&&seen.add(x.url)).slice(0,3);
}

function sectorContext(data,sector){
  if(data?.schemaVersion!==1||!sector)return '';
  const routes=new Set(['shipping.html','commodities.html','health.html','terminal.html?research=official']);
  return array(data.rules).filter(r=>array(r?.sectors).includes(sector)).map(r=>{
    const links=array(data.datasets).filter(x=>routes.has(x?.href)&&array(r.datasets).includes(x.id))
      .map(x=>`<a href="${esc(x.href)}">${esc(x.label)}</a>`);
    return links.length?`<details><summary>Sector research · ${esc(r.label)}</summary>
      <p class="nk-source">These indicators describe the sector. Check filings for company exposure.</p>
      <div class="cp-actions">${links.join('')}</div></details>`:'';
  }).join('');
}

const positionFields='title kind type status at url detail locator ownershipPercent eventOn outgoing other id entity asOf percent capacity capacityLocator'.split(' ');
export function holderRows(edges,outgoing=false){
  // The graph also includes subsidiaries, investment transactions and funding.
  // Only an incoming, dated percentage can describe a holder of this issuer.
  const holders=new Map();
  for(const e of array(edges)){
    if(!publicRecord(e)||!Object.keys(e).every(k=>positionFields.includes(k))||
       (e.id!==undefined&&!validKey(e.id))||(e.entity!==undefined&&!slug(e.entity))||
       !nonblank(e.title)||(e.detail!=null&&!nonblank(e.detail))||!issuerBasis(e)||e.outgoing!==outgoing||e.review||!nonblank(e.other)||
       !nonblank(e.url)||!source(e.url)||!day(e.at)||!nonblank(e.locator)||e.candidate||e.reviewRequired)continue;
    const historical=e.kind==='equity_investment'&&e.status==='historical holding';
    if(historical?e.type!=='equity investment':e.kind!==undefined||e.status!==undefined||
       e.type!=='reported ownership'||e.eventOn!==undefined||e.ownershipPercent!==undefined)continue;
    if(historical&&(!share(e.ownershipPercent)||!day(e.eventOn)||
       e.title!==e.ownershipPercent+'% of share capital on '+e.eventOn))continue;
    const m=historical?[null,e.ownershipPercent,e.eventOn]:/^(\d+(?:\.\d+)?)% as of (\d{4}-\d\d(?:-\d\d)?)$/.exec(e.title);
    if(!m||!share(+m[1])||!day(m[2].length===7?m[2]+'-01':m[2])||m[2]>e.at)continue;
    const key=e.id||e.other;
    const rows=holders.get(key)||[];
    const evidence=roleEvidence.get(e);
    const {capacity,capacityLocator,...clean}=e;
    if(evidence&&evidence.identity===identityOf(e)){
      clean.capacity=evidence.capacity;
      clean.capacityLocator=evidence.capacityLocator;
    }
    const projected={...clean,percent:+m[1],asOf:m[2]};
    const proof=positionProof.get(e);
    if(proof&&proof.identity===identityOf(e))positionProof.set(projected,proof);
    rows.push(projected);
    holders.set(key,rows);
  }
  const visible=[];
  for(const rows of holders.values()){
    const latest=rows.sort((a,b)=>b.asOf.localeCompare(a.asOf))[0];
    // A month-precision report cannot be sequenced against a day inside
    // that month. Do not select one of two incompatible stake descriptions.
    if(!rows.some(r=>(r.asOf.startsWith(latest.asOf)||latest.asOf.startsWith(r.asOf))&&
      (r.percent!==latest.percent||r.capacity!==latest.capacity||r.kind!==latest.kind))) {
      visible.push(latest);
      const proof=positionProof.get(latest);
      if(!proof)continue;
      if(proof.prior&&rows.length===1){
        positionChanges.set(latest,{issuer:proof.issuer,prior:proof.prior});
        continue;
      }
      // Only compare the same reported party and issuer, on the same
      // share-capital basis, across two distinct verified observations.
      const prior=rows[1],other=positionProof.get(prior);
      if(rows.length===2&&other&&latest.kind==='equity_investment'&&prior.kind===latest.kind&&
         proof.issuer===other.issuer&&proof.from===other.from&&proof.to===other.to&&
         prior.other===latest.other&&prior.capacity===latest.capacity&&
         prior.asOf<latest.asOf&&prior.at<=latest.at&&
         (prior.url!==latest.url||prior.locator!==latest.locator)){
        positionChanges.set(latest,{issuer:proof.issuer,prior});
      }
    }
  }
  return visible.sort((a,b)=>b.asOf.localeCompare(a.asOf)||b.percent-a.percent);
}
function ownershipView(edges,issuer,complete){
  const rows=holderRows(edges),portfolio=holderRows(edges,true);
  const party=r=>r.id?`<a class="cp-holder" href="${companyUrl(r.id)}#cp-ownership">${esc(r.other)} →</a>`:
    `<strong>${esc(r.other)}</strong><small>Profile match unavailable</small>`;
  const receipt=r=>`<small>${link(r.url,'Disclosed '+r.at)} · ${esc(r.locator)}</small>`;
  const role=r=>`${esc(r.capacity||'Reported holder · role unspecified')}${r.capacityLocator?' · '+esc(r.capacityLocator):''}`;
  const basis=r=>r.kind?'of issuer share capital':'reported interest · basis unspecified';
  const history=r=>{
    const proof=positionChanges.get(r);
    if(!proof||proof.issuer!==issuer.id)return '';
    const {prior}=proof;
    const difference=Number((r.percent-prior.percent).toFixed(10));
    const note=r.kind?`Reported share capital · ${difference>0?'+':''}${difference} percentage points.
      A change alone does not establish a purchase or sale.`:
      'Reported interests only. The basis is unspecified, so the figures may not be comparable.';
    const point=x=>`<p><b>${x.percent}%</b> as of ${esc(x.asOf)}${receipt(x)}
      ${x.capacity?`<small>${role(x)}</small>`:''}</p>`;
    return `<details class="cp-position-history"><summary>Earlier disclosure and latest position</summary>
      ${point(prior)}${point(r)}<p>${note}</p>
    </details>`;
  };
  const warning=complete?'':'<p role="status">Ownership sources incomplete. Some disclosures may be missing.</p>';
  const holdings=rows.map(r=>`<article class="cp-stake">
    <svg viewBox="0 0 100 100" aria-hidden="true"><circle cx="50" cy="50" r="41"/>
      <circle cx="50" cy="50" r="41" pathLength="100" stroke-dasharray="${r.percent} ${Number((100-r.percent).toFixed(10))}" transform="rotate(-90 50 50)"/>
      <text x="50" y="54" text-anchor="middle">${r.percent}%</text></svg>
    <div>${party(r)}
      <small>${role(r)}</small>
      <p><b>${r.percent}%</b> ${basis(r)}<br>As of <time>${esc(r.asOf)}</time></p>
      ${receipt(r)}${history(r)}
    </div></article>`).join('');
  const outgoing=portfolio.length?`<details class="cp-portfolio">
    <summary>Stakes reported by ${esc(issuer.name)} · ${portfolio.length}</summary>
    <p class="nk-source">Historical positions in other companies. Current holdings may differ.</p>
    <ul>${portfolio.map(r=>`<li>${party(r)}
      <small>Holder · ${esc(issuer.name)} · ${role(r)}</small>
      <p>${r.percent}% ${basis(r)} · as of ${esc(r.asOf)}</p>${receipt(r)}${history(r)}</li>`).join('')}</ul></details>`:'';
  const multi=issuer.listingIds?.length>1;
  return warning+(holdings?`<p class="nk-source">Dated disclosures only. ${multi?'These figures cover the issuer across listings. Individual classes and voting rights may differ.':'Current stakes and voting rights may differ.'}</p>
    ${holdings}<p class="nk-source">Each ring shows one reported stake. The remainder is unclassified. Separate disclosures can overlap.</p>`:
    '<p class="nk-source">No verified shareholder percentage in the available disclosures. A financing or share issue alone cannot establish a holding.</p>')+
    outgoing+`<details class="cp-holder-guide"><summary>Funds and ownership roles</summary>
      <p>Only explicitly named funds and beneficial owners are labelled as such. Nominees and custodians may hold shares for someone else. Unspecified means the filing data here does not establish that role.</p>
      <p>These are individual disclosures. They cannot establish a retail share or a complete register of owners.</p>
    </details>`;
}

// Read uncollapsed feeds. A private, conflicting or reassigned copy must
// invalidate the event even when the ordinary news list kept another copy.
function latestDisclosure(company,{directory,feeds}){
  if(!Array.isArray(directory)||!Array.isArray(feeds)||company.kind!=='listed'||company.mic!=='XOSL')return;
  const {lookup}=issuerResolver(directory);
  if(lookup(company.id)!==company)return;
  const groups=new Map(),urls=new Map();
  for(const feed of feeds)for(const item of array(feed?.items)){
    if(!item||typeof item!=='object')continue;
    if(nonblank(item.id)){
      const seen=urls.get(item.id)||new Set();
      seen.add(item.url);
      urls.set(item.id,seen);
    }
    if(!nonblank(item.url)||!/^https:\/\/newsweb\.oslobors\.no\/message\/[1-9]\d*$/.test(item.url))continue;
    const copies=groups.get(item.url)||[];
    copies.push({feed,item});
    groups.set(item.url,copies);
  }
  const utc=stamp=>nonblank(stamp)&&/^\d{4}-\d\d-\d\dT(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\dZ$/.test(stamp)&&
    day(stamp.slice(0,10))&&date(stamp);
  const eventRecord=r=>publicRecord(r)&&!('status' in r)&&!('evidenceStatus' in r);
  const eligible=[];
  for(const copies of groups.values()){
    const x=copies[0].item;
    if(!nonblank(x.id)||urls.get(x.id)?.size!==1||!nonblank(x.headline)||
       x.ticker!==company.id||!array(company.listingIds).includes(x.ticker)||
       !x.id.startsWith(x.ticker+':')||!nonblank(x.id.slice(x.ticker.length+1))||
       !nonblank(x.sourceIssuer)||x.sourceIssuer+'.OL'!==x.ticker||
       x.type!=='disclosure'||x.sourceFeed!=='newsweb'||x.identityTier!=='issuer_verified'||x.match!=='issuer_code'||
       !utc(x.published))continue;
    const fields=['id','ticker','sourceIssuer','sourceFeed','type','identityTier','match','published','headline'];
    if(copies.every(({feed,item})=>eventRecord(feed)&&eventRecord(item)&&!item.routine&&
        (!('name' in item)||item.name===company.name)&&
        (!('month' in feed)||feed.month===x.published.slice(0,7))&&
        (!('generated' in feed)||utc(feed.generated)&&feed.generated>=x.published)&&
        item.dateType!=='offer deadline'&&fields.every(k=>item[k]===x[k])))eligible.push(x);
  }
  eligible.sort((a,b)=>b.published.localeCompare(a.published));
  if(eligible.length&&eligible[0].published!==eligible[1]?.published)return eligible[0];
}

function directionLabel(e){
  if(e.kind==='supplies')return 'Reported supplier → named counterparty';
  if(e.kind==='service_contract')return 'Service provider → named counterparty';
  if(e.kind==='supply_contract'){
    if(e.status==='reported cooperation')return 'Cooperation partners';
    const proof=commercialEvidence.get(e);
    if(proof?.identity===identityOf(e))return proof.role;
    return 'Supplier → named counterparty';
  }
  if(e.status==='historical holding'||e.type==='reported ownership')return 'Reported holder → company';
  return '';
}

export function intelligence(u,all,d,extra,news){
  const c=u.issuer,edges=extra.links;
  const related=e=>e.id?`<a href="${companyUrl(e.id)}#intelligence-map">${esc(e.other)}</a>`:
    e.entity?`<a href="intelligence-v2.html?entity=${encodeURIComponent(e.entity)}#ig-network">${esc(e.other)}</a>`:esc(e.other);
  const stamp=e=>(e.review?'Reviewed ':'Disclosed ')+esc(e.at);
  const direction=(e,local)=>e.outgoing?local+' → '+related(e):related(e)+' → '+local;
  const evidence=(e,localEdges=edges)=>{
    const role=directionLabel(e);
    // Compare against the entire local portfolio, even for a filtered second hop.
    const holding=roleEvidence.has(e)&&holderRows(localEdges,e.outgoing).find(r=>identityOf(r)===identityOf(e));
    const capacity=holding?.capacity?`<small>Holder · ${esc(holding.capacity)} · ${esc(holding.capacityLocator)}</small>`:'';
    return `${role?`<small>${role}</small>`:''}${capacity}<small>${esc(e.type)} · ${stamp(e)}${e.status?' · '+esc(e.status):''}</small>`;
  };
  const citation=e=>`${link(e.url,e.title)}${e.locator?`<small>${esc(e.locator)}</small>`:''}${e.detail?`<small>${esc(e.detail)}</small>`:''}`;
  const line=e=>`<li><div><strong>${direction(e,esc(c.name))}</strong>${evidence(e)}</div>
    <div>${citation(e)}</div></li>`;
  const branch=(out,title)=>{
    const part=edges.filter(e=>e.outgoing===out);
    return part.length?`<div class="cp-branch"><h3>${title}</h3><ul>${part.map(line).join('')}</ul></div>`:'';
  };
  const names=new Map(all.map(p=>[p.id,p.name]));
  const direct=new Set(edges.map(e=>e.id).filter(Boolean));
  const next=[];
  for(const id of direct){
    const paths=d.network.get(id).filter(e=>e.id&&e.id!==c.id&&!direct.has(e.id));
    if(!paths.length)continue;
    const via=related({id,other:names.get(id)});
    next.push(`<h4>Via ${via}</h4>${paths.map(e=>`<p><strong>${direction(e,via)}</strong>
      ${evidence(e,d.network.get(id))}${citation(e)}</p>`).join('')}`);
  }
  function replayPanel(input){
    if(!input)return '';
    const event=latestDisclosure(c,input);
    if(!event)return '';
    const before=event.published.slice(0,10);
    const network=connectionIndex(input.directory,{links:input.links},input.graph,before);
    const first=network.get(c.id)||[],seen=new Set([c.id,...first.map(e=>e.id)]);
    const row=(e,id)=>`<li><strong>${direction(e,esc(names.get(id)))}</strong>
      ${evidence(e,network.get(id))}<small>Reviewed ${esc(replayReviews.get(e))}</small>${citation(e)}</li>`;
    const second=[];
    for(const id of new Set(first.map(e=>e.id))){
      const paths=network.get(id).filter(e=>!seen.has(e.id));
      if(paths.length)second.push(`<h4>Via ${esc(names.get(id))}</h4><ul>${paths.map(e=>row(e,id)).join('')}</ul>`);
    }
    return `<section class="cp-section" id="cp-replay" aria-labelledby="cp-replay-title">
      <h3 id="cp-replay-title">Connections before the disclosure</h3>
      <small>Oslo NewsWeb · <time datetime="${event.published}">${event.published.slice(0,10)} · ${event.published.slice(11,19)} UTC</time></small>
      <p>${link(event.url,event.headline)}</p>
      <p class="nk-source">Earlier links cannot identify an undisclosed client or establish a cause or market effect.</p>
      ${first.length?`<details><summary>Earlier disclosures · ${first.length}</summary>
        <p>Reconstructed from the current directory and records compiled ${esc(input.links.compiledOn)}. Only disclosures reviewed before ${before} are included.</p>
        <ul>${first.map(e=>row(e,c.id)).join('')}</ul>
        ${second.length?`<h4>Indirect context</h4><p>These links belong to the named counterparties.</p>${second.join('')}`:''}</details>`:
        '<p role="status">No earlier connections could be verified for this event.</p>'}
    </section>`;
  }
  const shared=array(extra.research?.shared).filter(r=>r.id!==c.id&&names.has(r.id)&&source(r.url)&&day(r.date));
  const leads=researchLeads(news);
  const topics=Object.entries(extra.research?.topics||{}).filter(([,n])=>Number.isSafeInteger(n)&&n>0)
    .sort(([a,x],[b,y])=>y-x||a.localeCompare(b));
  const dated=x=>typeof x==='string'&&day(x.slice(0,10))&&date(x);
  const reviewed=news.filter(x=>confirmed(x)&&x.dateType!=='offer deadline'&&dated(x.published)&&['issuer_verified','reviewed'].includes(x.identityTier)&&source(x.url)&&date(x.published)&&x.headline);
  const observations=[...extra.ops.filter(confirmed),...extra.events.filter(confirmed).map(x=>({date:x.date,title:x.title||x.type,url:x.sourceUrl}))]
    .filter(x=>x.title&&dated(x.date)&&source(x.url)).sort((a,b)=>b.date.localeCompare(a.date));
  reviewed.sort((a,b)=>Date.parse(b.published)-Date.parse(a.published));
  const lead=reviewed[0],fact=observations[0],edge=edges[0];
  const filing=confirmed(u.fund)&&array(u.fund.filings)
    .filter(f=>confirmed(f)&&source(f.url)&&(!f.published||dated(f.published)))
    .sort((a,b)=>(Date.parse(b.published)||0)-(Date.parse(a.published)||0))[0];
  const annual=filing&&date(u.fund.periodEnd);
  const close=u.c||u.ms;
  const price=close&&Number.isFinite(close.close)&&date(close.date)&&close.currency;
  const anchor=all.find(p=>p.id===c.id)||u;
  const groups=[];
  for(const [field,label] of [["sector","Category"],["venue","Market"]]){
    const value=anchor[field];
    if(!value)continue;
    const members=all.filter(p=>p[field]===value);
    const href="company-preview.html?"+field+"="+encodeURIComponent(value);
    groups.push(`<a href="${href}"><small>${label}</small>${esc(value)} · ${members.length}</a>`);
  }
  const sectorPeers=all.filter(p=>p.id!==c.id&&anchor.sector&&p.sector===anchor.sector);
  const bySector=sectorPeers.length>0;
  const comparison=(bySector?sectorPeers:all.filter(p=>p.id!==c.id&&anchor.venue&&p.venue===anchor.venue))
    .map(p=>({p,common:topics.map(([name])=>name).filter(name=>d.history.research[p.id]?.topics?.[name]>0)}))
    .sort((a,b)=>b.common.length-a.common.length||Number(b.p.venue===anchor.venue)-Number(a.p.venue===anchor.venue)||a.p.name.localeCompare(b.p.name));
  const referenceCount=Object.values(extra.periods||{}).reduce((a,b)=>a+b,0);
  // Keep the reporting period, last price and actual disclosure dates distinct.
  const updates=[
    lead&&[lead.published,lead.identityTier==='issuer_verified'?'Issuer update':'Reviewed reference',lead.url,lead.english||lead.headline],
    annual&&dated(filing.published)&&[filing.published,'Annual filing',filing.url,'Financial year ending '+u.fund.periodEnd],
    ...edges.filter(e=>!e.review&&confirmed(e)&&dated(e.at)&&source(e.url)&&e.title)
      .map(e=>[e.at,'Disclosed relationship',e.url,e.other+' · '+e.title+(e.status?' ('+e.status+')':'')])
  ].filter(Boolean).sort((a,b)=>Date.parse(b[0])-Date.parse(a[0]));
  const latest=updates[0];
  const highlight=`<section class="cp-spot" aria-label="Latest supported company update">
    <div>${latest?`<p class="nk-label">${esc(latest[1])} · <time datetime="${esc(latest[0])}">${esc(latest[0].slice(0,10))}</time></p>
      <h2>${link(latest[2],latest[3])}</h2>`:
      '<p class="nk-label">Company updates</p><p>No dated, reviewed update available. <a href="#cp-news-h">Check news coverage</a></p>'}</div>
    <a class="cp-globe" href="intelligence-map/?company=${encodeURIComponent(c.id)}">Open on intelligence map →</a>
  </section>`;
  const brief=`<section class="nk-card cp-summary" id="company-brief" tabindex="-1">
    <h2>Company brief</h2>
    <p>${esc(c.name)} · ${esc([c.kind==='listed'?'Listed':'Unlisted',c.mic,c.country,c.sector].filter(Boolean).join(' · '))}</p>
    ${lead&&latest?.[2]!==lead.url?`<div><small>Latest reviewed reference · ${esc(longDay(lead.published))}</small>${link(lead.url,lead.english||lead.headline)}</div>`:''}
    ${fact?`<div><small>Operating period or event · ${esc(fact.date)}</small>${link(fact.url,fact.title)}</div>`:''}
    ${edge?`<div><small>${esc(edge.type)} · ${stamp(edge)}</small>${related(edge)} · ${link(edge.url,edge.title)}</div>`:''}
    ${annual?`<div><small>Annual report · year to ${esc(u.fund.periodEnd)}</small>${link(filing.url,u.fund.kind==='sec'?'SEC filing':'ESEF filing')} · <a href="#cp-annual">Reported figures</a></div>`:''}
    ${price?`<div><small>${close.priceStatus==="retained"?"Retained price":"Price observation"} · ${esc(close.date)}</small><a href="#cp-price-detail">${esc(close.close)} ${esc(close.currency)} · Price details</a></div>`:''}
    ${referenceCount?`<a href="#cp-history">${referenceCount} archived reference${referenceCount===1?"":"s"}${c.listingIds?.length>1?" across share classes":""}</a>`:''}
    ${!lead&&!edge&&!fact&&!annual?'<p>No reviewed update in the loaded sources. Named mentions below may need verification.</p>':''}
    <div class="cp-actions"><a href="#intelligence-map">Explore connections ↓</a><a href="#cp-news-h">News and filings</a>
    <a href="briefings-v2.html">Daily and weekly reports</a></div>
  </section>`;
  const map=`<section class="nk-card cp-map" id="intelligence-map" tabindex="-1">
    <h2>Intelligence map</h2>
    <div class="cp-hub"><strong>${esc(c.name)}</strong><small>${esc([c.sector,c.country,c.mic].filter(Boolean).join(' · ')||c.kind)}</small></div>
    <nav class="cp-lanes" aria-label="Company evidence">
      <a href="#cp-direct"><strong>${edges.length||'—'}</strong>Disclosures</a>
      <a href="#cp-sources"><strong>${referenceCount||'—'}</strong>References</a>
      <a href="#cp-comparisons"><strong>${comparison.length||'—'}</strong>${bySector?'Sector peers':c.kind==='unlisted'?'Other unlisted':'Market peers'}</a>
    </nav>
    <section class="cp-section" id="cp-ownership" tabindex="-1">
      <h3>Reported shareholders · ${c.listingIds?.length>1?'Across all listings':esc(c.name)}</h3>
      ${ownershipView(edges,c,d.completeOwnership)}
    </section>
    ${replayPanel(d.replay)}
    <div id="cp-direct" class="cp-section">
      <h3>Documented connections</h3>
      ${!d.completeNetwork?'<p role="status">Some relationship sources are unavailable. Connections may be missing.</p>':''}
      ${edges.length?'<p class="nk-source">Arrows follow the disclosure. Historical and conditional agreements do not establish current deliveries or revenue.</p>':
        '<p class="nk-source">No documented counterparty in the available records. Check the references below for developments.</p>'}
      ${branch(false,'Incoming → '+esc(c.name)+' · '+edges.filter(e=>!e.outgoing).length)}${branch(true,esc(c.name)+' → Outgoing · '+edges.filter(e=>e.outgoing).length)}
      ${next.length?`<details class="cp-next"><summary>Explore another step</summary>
        <p>These are the counterparties’ own disclosures. They do not establish a direct relationship with ${esc(c.name)}.</p>${next.join('')}</details>`:''}
    </div>
    <div id="cp-sources" class="cp-section">
      <h3>Research leads</h3>
      ${leads.length?`<p class="nk-source">Check these references for named counterparties. Mentions may be incidental.</p>
        <ul class="cp-leads">${leads.map(x=>`<li>${x.identityTier==='named_reference'?'Named mention':'Reviewed reference'} ·
          ${link(x.url,x.category+' · '+x.published.slice(0,10))}</li>`).join('')}</ul>`:''}
      ${shared.length?`<p class="nk-source">The same link appears in both archives. Check the source before drawing a connection.</p>
        <ul class="cp-shared">${shared.map(r=>`<li>${related({id:r.id,other:names.get(r.id)})} · ${link(r.url,'Shared reference · '+r.date)}</li>`).join('')}</ul>`:''}
      ${topics.length?`<p class="nk-source">Archive topics include named mentions. Counts refer to distinct links.</p>
        <div class="cp-topics">${topics.map(([title,n])=>`<span>${esc(title)} <b>${n}</b></span>`).join('')}</div>`:''}
      ${!extra.research?'<p class="nk-source">Archive connections unavailable for this directory version.</p>':''}
      ${!referenceCount&&extra.research?'<p class="nk-source">No archived references yet. The map updates when eligible records arrive.</p>':''}
      <nav class="cp-actions" aria-label="Explore company sources">
        ${referenceCount?`<a href="#cp-history">Reference history</a>`:''}
        <a href="#cp-news-h">News and filings</a>
        ${annual?'<a href="#cp-annual">Financial statements</a>':''}
        ${price?'<a href="#cp-price-detail">Price details</a>':''}
        ${c.listingIds.length>1?c.listingIds.map(key=>`<a href="${companyUrl(key)}">${esc(key)}</a>`).join(''):''}
      </nav>
    </div>
    <div id="cp-comparisons" class="cp-section">
      <h3>Compare companies</h3>
      ${sectorContext(d.contextRules,anchor.sector)}
      <p class="nk-source">Shared categories, markets and news topics are comparison criteria only.</p>
      <div class="cp-groups">${groups.join('')}</div>
      ${comparison.length?`<small>Also in ${esc(bySector?anchor.sector:anchor.venue)}</small>
        <div class="cp-neighbors">${comparison.slice(0,6).map(({p,common})=>`<a href="${companyUrl(p.id)}#intelligence-map">${esc(p.name)}
          <small>${esc(common.length?'Shared topic · '+common[0]:bySector?p.venue:p.sector||p.venue)}</small></a>`).join('')}</div>`:''}
    </div>
    <a href="#company-brief">Back to brief ↑</a>
  </section>`;
  return {brief,map,highlight};
}
