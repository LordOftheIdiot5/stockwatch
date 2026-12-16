import {esc,companyUrl,longDay} from './common-v2.js?v=2h2';

const source=url=>{
  try{const u=new URL(url);return u.protocol==='https:'&&!u.username&&!u.password}
  catch{return false}
};
const link=(url,title)=>`<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(title)} ↗</a>`;
const date=stamp=>Number.isFinite(Date.parse(stamp))&&Date.parse(stamp)<=Date.now();
const identities=c=>new Set([...(c.listingIds||[]),...(c.members||[]).filter(x=>x.startsWith('listing:')).map(x=>x.slice(8)),
  ...(c.listingIds||[]).filter(x=>x.startsWith('ref:')).map(x=>x.slice(4))]);

// Same-sector peers are a separate comparison, never evidence of a trade or payment.
export function connections(company,companies,data,graph){
  const ids=identities(company),targets=new Map(),edges=[];
  for(const c of companies)for(const id of identities(c))targets.set(id,targets.has(id)?null:c.id);
  if(graph)for(const e of graph.edges){
    const from=graph.nodes.get(e.from),to=graph.nodes.get(e.to);
    const outgoing=ids.has(from.listingId),incoming=ids.has(to.listingId);
    if(outgoing===incoming||!date(e.disclosedOn)||!source(e.sourceUrl))continue;
    const other=outgoing?to:from;
    edges.push({outgoing,other:other.name,id:targets.get(other.listingId),title:e.subject,
      type:e.type.replaceAll('_',' '),status:e.status?.replaceAll('_',' '),at:e.disclosedOn,url:e.sourceUrl});
  }
  for(const owner of data.owners?.owners||[])for(const item of owner.investments||[]){
    const outgoing=owner.listingTickers.some(t=>ids.has(t)),incoming=ids.has(item.targetTicker);
    if(outgoing===incoming)continue;
    const observation=(item.ownership||[]).filter(x=>date(x.publishedOn)&&source(x.sourceUrl)&&
      Number.isFinite(x.percent)&&x.percent>=0&&x.percent<=100&&/^\d{4}-\d\d(-\d\d)?$/.test(x.asOf))
      .sort((a,b)=>b.asOf.localeCompare(a.asOf))[0];
    if(!observation)continue;
    const target=outgoing?item.targetTicker:owner.listingTickers[0];
    edges.push({outgoing,other:outgoing?item.targetName:owner.name,id:targets.get(target),
      title:observation.percent+'% as of '+observation.asOf,type:'reported ownership',
      at:observation.publishedOn,url:observation.sourceUrl});
  }
  return edges.sort((a,b)=>b.at.localeCompare(a.at));
}

export function intelligence(u,all,d,extra,news,peers){
  const c=u.issuer,edges=connections(c,all.map(x=>x.issuer),d,extra.graph);
  const related=e=>e.id?`<a href="${companyUrl(e.id)}#intelligence-map">${esc(e.other)}</a>`:esc(e.other);
  const line=e=>`<li><div><strong>${related(e)}</strong><small>${esc(e.type)} · ${esc(e.at)}</small></div>
    <div>${link(e.url,e.title)}${e.status?`<small>${esc(e.status)}</small>`:''}</div></li>`;
  const branch=(out,title)=>{
    const part=edges.filter(e=>e.outgoing===out);
    return part.length?`<div class="cp-branch"><h3>${title}</h3><ul>${part.map(line).join('')}</ul></div>`:'';
  };
  const reviewed=news.filter(x=>['issuer_verified','reviewed'].includes(x.identityTier)&&source(x.url)&&date(x.published)&&x.headline);
  const observations=[...extra.ops,...extra.events.map(x=>({date:x.date,title:x.title||x.type,url:x.sourceUrl}))]
    .filter(x=>x.title&&date(x.date)&&source(x.url)).sort((a,b)=>b.date.localeCompare(a.date));
  const lead=reviewed[0],fact=observations[0],edge=edges[0];
  const filing=u.fund?.filings?.find(f=>source(f.url)&&(!f.published||date(f.published)));
  const annual=filing&&date(u.fund.periodEnd);
  const close=u.c||u.ms;
  const price=close&&Number.isFinite(close.close)&&date(close.date)&&close.currency;
  const matched=extra.graph&&d.owners;
  const anchor=all.find(p=>p.id===c.id)||u;
  const groups=[];
  for(const [field,label] of [["sector","Category"],["venue","Market"]]){
    const value=anchor[field];
    if(!value)continue;
    const members=all.filter(p=>p[field]===value);
    const href="company-preview.html?"+field+"="+encodeURIComponent(value);
    groups.push(`<a href="${href}"><small>${label}</small>${esc(value)} · ${members.length}</a>`);
  }
  const comparison=peers.length?peers:all.filter(p=>p.id!==c.id&&anchor.venue&&p.venue===anchor.venue);
  const referenceCount=Object.values(extra.periods||{}).reduce((a,b)=>a+b,0);
  const brief=`<section class="nk-card cp-summary" id="company-brief" tabindex="-1">
    <h2>Company brief</h2>
    <p>${esc(c.name)} · ${esc([c.kind==='listed'?'Listed':'Unlisted',c.mic,c.country,c.sector].filter(Boolean).join(' · '))}</p>
    ${lead?`<div><small>Latest reviewed reference · ${esc(longDay(lead.published))}</small>${link(lead.url,lead.english||lead.headline)}</div>`:''}
    ${fact?`<div><small>Operating data or event · ${esc(fact.date)}</small>${link(fact.url,fact.title)}</div>`:''}
    ${edge?`<div><small>Disclosed connection · ${esc(edge.at)}</small>${related(edge)} · ${link(edge.url,edge.title)}</div>`:''}
    ${annual?`<div><small>Annual report · year to ${esc(u.fund.periodEnd)}</small>${link(filing.url,u.fund.kind==='sec'?'SEC filing':'ESEF filing')} · <a href="#cp-annual">Reported figures</a></div>`:''}
    ${price?`<div><small>${close.priceStatus==="retained"?"Retained price":"Price observation"} · ${esc(close.date)}</small><a href="#cp-price-detail">${esc(close.close)} ${esc(close.currency)} · Price details</a></div>`:''}
    ${referenceCount?`<a href="#cp-history">${referenceCount} archived references across share classes</a>`:''}
    ${!lead&&!edge&&!fact&&!annual?'<p>No reviewed update in the loaded sources. Named mentions below may need verification.</p>':''}
    <div class="cp-actions"><a href="#intelligence-map">Explore connections ↓</a><a href="#cp-news-h">News and filings</a>
    <a href="briefings-v2.html">Daily and weekly reports</a></div>
  </section>`;
  const map=`<section class="nk-card cp-map" id="intelligence-map" tabindex="-1">
    <h2>Intelligence map</h2>
    <p class="nk-source">Arrows show the direction in each disclosure. Dates refer to the source.</p>
    <div class="cp-hub"><strong>${esc(c.name)}</strong><small>${esc([c.sector,c.country,c.mic].filter(Boolean).join(' · ')||c.kind)}</small></div>
    <nav class="cp-actions" aria-label="Company evidence"><a href="#cp-news-h">News and filings</a>
      ${annual?'<a href="#cp-annual">Financial statements</a>':''}
      ${price?'<a href="#cp-price-detail">Price details</a>':''}
      ${c.listingIds.length>1?c.listingIds.map(key=>`<a href="${companyUrl(key)}">${esc(key)}</a>`).join(''):''}
    </nav>
    ${branch(false,'Counterparty → '+esc(c.name))}${branch(true,esc(c.name)+' → Counterparty')}
    ${!matched?'<p>Some relationship sources are unavailable.</p>':''}
    ${!edges.length?'<p>No documented business connections in the loaded data.</p>':''}
    <div class="cp-peer-map"><h3>Compare companies</h3>
      <p class="nk-source">Groups show shared categories or markets. A business relationship requires separate evidence.</p>
      <div class="cp-groups">${groups.join('')}</div>
      ${comparison.length?`<small>Also in ${esc(peers.length?u.sector:anchor.venue)}</small>
        <div class="cp-actions">${comparison.slice(0,5).map(p=>`<a href="${companyUrl(p.id)}#intelligence-map">${esc(p.name)}</a>`).join('')}</div>`:''}
    </div>
    <a href="#company-brief">Back to brief ↑</a>
  </section>`;
  return {brief,map};
}
