import {esc,companyUrl,longDay} from './common-v2.js?v=2h2';

const source=url=>{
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

// Resolve each endpoint once against the active issuer projection. Ambiguous keys
// stay unlinked, including when two different key types point at different issuers.
export function issuerResolver(companies){
  const keys=new Map();
  for(const c of companies){
    const ids=new Set([c.id,...array(c.listingIds),...array(c.members)]);
    for(const id of ids){
      if(typeof id!=='string'||!id){ids.delete(id);continue}
      if(id.startsWith('listing:'))ids.add(id.slice(8));
      if(/^(ref|grid):[A-Z0-9]{4}:/.test(id))ids.add(id.slice(id.indexOf(':')+1));
    }
    for(const id of ids)keys.set(id,keys.has(id)?null:c);
  }
  function lookup(...names){
    const hits=new Set(names.filter(x=>keys.has(x)).map(x=>keys.get(x)));
    return hits.size===1?[...hits][0]||undefined:undefined;
  }
  function resolve(node){
    const c=lookup(node.profileId,node.listingId,node.memberId);
    if(!c||node.isin&&node.isin!==c.isin||node.memberId&&!array(c.members).includes(node.memberId))return;
    return c;
  }
  return {lookup,resolve};
}

export function connectionIndex(companies,data,graph){
  const {lookup,resolve}=issuerResolver(companies);
  const rows=new Map(companies.map(c=>[c.id,[]])),seen=new Set();
  function emit(from,to,left,right,edge,record){
    if((!from&&!to)||from===to||!left||!right||!source(edge.url)||!day(edge.at))return;
    const token=JSON.stringify([from?.id||left,to?.id||right,edge.type,edge.title,edge.url,edge.at]);
    if(seen.has(token))return;
    seen.add(token);
    if(from)rows.get(from.id).push({...edge,outgoing:true,other:right,id:to?.id,entity:record?.to});
    if(to)rows.get(to.id).push({...edge,outgoing:false,other:left,id:from?.id,entity:record?.from});
  }
  if(graph&&(!data.links||confirmed(data.links)))for(const e of graph.edges){
    const from=graph.nodes.get(e.from),to=graph.nodes.get(e.to);
    if(!confirmed(from)||!confirmed(to)||!confirmed(e)||!day(e.reviewedOn)||e.evidenceStatus!=='issuer_disclosed'||e.actualCashFlow!==false)continue;
    emit(resolve(from),resolve(to),from.name,to.name,{title:e.subject,kind:e.type,
      type:e.type.replaceAll('_',' '),status:e.status?.replaceAll('_',' '),at:e.disclosedOn,url:e.sourceUrl,
      detail:e.conditions,locator:e.sourceLocator,
      ...(e.type==='equity_investment'&&e.status==='historical_holding'?{ownershipPercent:e.ownershipPercent,eventOn:e.eventOn}:{})},e);
  }
  const doc=data.owners;
  if(confirmed(doc)&&doc.schemaVersion===1&&day(doc.compiledOn))for(const owner of array(doc.owners)){
    if(!eligible(owner))continue;
    const from=lookup(...array(owner.listingTickers));
    for(const item of array(owner.investments)){
      if(!eligible(item))continue;
      const history=array(item.ownership).filter(x=>eligible(x)&&day(x.publishedOn)&&x.publishedOn<=doc.compiledOn&&
        source(x.sourceUrl)&&typeof x.sourceLocator==='string'&&x.sourceLocator.trim()&&
        (owner.id!=='wilh-wilhelmsen-holding'||new URL(x.sourceUrl).hostname==='www.wilhelmsen.com')&&
        typeof x.asOf==='string'&&(x.precision==='day'?day(x.asOf):x.precision==='month'&&
          /^\d{4}-\d\d$/.test(x.asOf)&&day(x.asOf+'-01'))&&x.asOf<=x.publishedOn)
        .sort((a,b)=>b.asOf.localeCompare(a.asOf)||b.publishedOn.localeCompare(a.publishedOn));
      const x=history[0];
      if(!x||!share(x.percent)||history.some(y=>y.asOf===x.asOf&&y.publishedOn===x.publishedOn&&y.percent!==x.percent))continue;
      emit(from,lookup(item.targetTicker),owner.name,item.targetName,{title:x.percent+'% as of '+x.asOf,
        type:'reported ownership',at:x.publishedOn,url:x.sourceUrl,locator:x.sourceLocator});
    }
  }
  if(confirmed(data.subsidiaries)&&data.subsidiaries.schemaVersion===1)for(const r of array(data.subsidiaries.links)){
    if(!eligible(r)||!day(r.asOf)||r.asOf>r.reviewedOn||!share(r.sharePct)||!r.orgNumber||!source(r.identitySource))continue;
    emit(lookup(r.ticker),undefined,r.parent,r.subsidiary,{title:r.sharePct+'% as of '+r.asOf,
      type:'reported ownership',at:r.reviewedOn,url:r.ownershipSource,review:true,locator:r.sourceLocator});
  }
  const registry=data.gridRegistry;
  if(confirmed(registry)&&registry.schemaVersion===1&&day(registry.reviewed)){
    for(const r of array(registry.records)){
      if(!eligible(r)||r.sameIssuerAs||!r.relatedGroupId)continue;
      const parent=lookup(r.relatedGroupId),child=lookup(r.id);
      const ref=array(r.links).find(x=>x.label?.startsWith('Research source'));
      if(parent&&child&&ref)emit(parent,child,parent.name,child.name,{title:'Group affiliation',type:'group company',
        at:registry.reviewed,url:ref.url,review:true});
    }
    for(const r of array(registry.operatingEntities)){
      if(!eligible(r)||!['operating_subsidiary','fully acquired operating business'].includes(r.relationship))continue;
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

export function holderRows(edges){
  // The graph also includes subsidiaries, investment transactions and funding.
  // Only an incoming, dated percentage can describe a holder of this issuer.
  const holders=new Map();
  for(const e of edges){
    if(!confirmed(e)||e.outgoing!==false||e.review||!e.other||
       !source(e.url)||!day(e.at)||!e.locator||e.candidate||e.reviewRequired)continue;
    const historical=e.kind==='equity_investment'&&e.status==='historical holding';
    if(!historical&&(e.kind||e.type!=='reported ownership'))continue;
    if(historical&&(!share(e.ownershipPercent)||!day(e.eventOn)||
       e.title!==e.ownershipPercent+'% of share capital on '+e.eventOn))continue;
    const m=historical?[null,e.ownershipPercent,e.eventOn]:/^(\d+(?:\.\d+)?)% as of (\d{4}-\d\d(?:-\d\d)?)$/.exec(e.title);
    if(!m||!share(+m[1])||!day(m[2].length===7?m[2]+'-01':m[2])||m[2]>e.at)continue;
    const key=e.id||e.other;
    const rows=holders.get(key)||[];
    rows.push({...e,percent:+m[1],asOf:m[2]});
    holders.set(key,rows);
  }
  const visible=[];
  for(const rows of holders.values()){
    const latest=rows.sort((a,b)=>b.asOf.localeCompare(a.asOf))[0];
    if(!rows.some(r=>r.asOf===latest.asOf&&r.percent!==latest.percent))visible.push(latest);
  }
  return visible.sort((a,b)=>b.asOf.localeCompare(a.asOf)||b.percent-a.percent);
}
function ownershipView(edges){
  const rows=holderRows(edges);
  if(!rows.length)return '<p class="nk-source">No verified shareholder percentage in the available disclosures. A funding announcement alone does not establish a stake.</p>';
  return rows.map(r=>{
    const rest=Number((100-r.percent).toFixed(10));
    return `<div class="cp-stake">
      <svg viewBox="0 0 100 100" aria-hidden="true"><circle cx="50" cy="50" r="41"/>
      <circle cx="50" cy="50" r="41" pathLength="100" stroke-dasharray="${r.percent} ${rest}" transform="rotate(-90 50 50)"/>
      <text x="50" y="54" text-anchor="middle">${r.percent}%</text></svg>
      <div><strong>${esc(r.other)}</strong>
      <p>${r.percent}%${r.kind?' of share capital':''} reported as of ${esc(r.asOf)}</p>
      ${rest?'<small>'+rest+'% held by others · breakdown unavailable</small>':''}
      <small>${link(r.url,'Disclosure · '+r.at)} · ${esc(r.locator)}</small></div></div>`;
  }).join('')+'<p class="nk-source">Each ring shows one disclosed stake. Other holders may include funds, companies or individuals.</p>';
}

export function intelligence(u,all,d,extra,news){
  const c=u.issuer,edges=extra.links;
  const related=e=>e.id?`<a href="${companyUrl(e.id)}#intelligence-map">${esc(e.other)}</a>`:
    e.entity?`<a href="intelligence-v2.html?entity=${encodeURIComponent(e.entity)}#ig-network">${esc(e.other)}</a>`:esc(e.other);
  const stamp=e=>(e.review?'Reviewed ':'Disclosed ')+esc(e.at);
  const line=e=>`<li><div><strong>${related(e)}</strong><small>${esc(e.type)} · ${stamp(e)}</small></div>
    <div>${link(e.url,e.title)}${e.status?`<small>${esc(e.status)}</small>`:''}
    ${e.detail||e.locator?`<details><summary>Source details</summary>${esc(e.detail)} <small>${esc(e.locator)}</small></details>`:''}</div></li>`;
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
    next.push(`<h4>Via ${via}</h4>${paths.map(e=>`<p>${e.outgoing?via:related(e)} → ${e.outgoing?related(e):via}
      · ${link(e.url,e.title)}<small>${esc(e.type)} · ${stamp(e)}</small></p>`).join('')}`);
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
      <h3>Reported shareholders · ${esc(c.name)}</h3>
      ${ownershipView(edges)}
    </section>
    <div id="cp-direct" class="cp-section">
      <h3>Documented connections</h3>
      ${!d.completeNetwork?'<p role="status">Some relationship sources are unavailable. Connections may be missing.</p>':''}
      ${edges.length?'<p class="nk-source">Arrows follow supply, investment or group direction. Disclosures can be historical or conditional.</p>':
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
