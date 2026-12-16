// Retained Stockwatch evidence. Market values stay attached to their own listing.
export function unlistedNews(d) {
  const out=[];
  for(const [doc,reviewed] of [[d.cards,true],[d.unlisted,false]]) for(const x of doc?.items || []){
    if(!x.company || !x.title || !Number.isFinite(Date.parse(x.date)))continue;
    try{
      const url=new URL(x.url);
      if(url.protocol!=="https:"||url.username||url.password||(!reviewed && (x.tier!=="named reference"||
          url.hostname!=="news.google.com"||!url.pathname.startsWith("/rss/articles/"))))continue;
    }catch{continue}
    out.push({...x,ticker:"unlisted:"+x.company,headline:x.title,published:x.date,identityTier:reviewed?"reviewed":"named_reference"});
  }
  return out;
}

export function evidence(u,d){
  const company=u.issuer, keys=new Set(company?.listingIds?.length?company.listingIds:[u.id]);
  const periods=d.history?.payloadHash===d.onboard?.payloadHash && d.history?.generation===d.onboard?.generation
    ? d.history?.periods?.[company?.id || u.id] : null;
  const ops=(d.metrics?.companies||[]).filter(r=>keys.has(r.ticker)).flatMap(c=>c.series.flatMap(s=>
    s.observations.filter(v=>Number.isFinite(v.value)&&v.sourceUrl).map(v=>({date:v.periodEnd,title:s.label+" · "+v.value+" "+s.unit,url:v.sourceUrl}))));
  const owners=(d.owners?.owners||[]).filter(o=>o.listingTickers.some(t=>keys.has(t)));
  const ids=new Set([...keys,...(company?.members||[]).filter(k=>k.startsWith("listing:")).map(k=>k.slice(8)),
    ...[...keys].filter(k=>k.startsWith("ref:")).map(k=>k.slice(4))]);
  if(u.mic && u.c?.ticker && !u.c.ticker.includes("."))ids.add(u.mic+":"+u.c.ticker);
  const graph=d.links?.schemaVersion===1?globalThis.StockwatchRelationships?.graph(d.links):null;
  const related=new Set([...(graph?.nodes.values()||[])].filter(e=>ids.has(e.listingId)).map(e=>e.id));
  const links=(graph?.edges||[]).filter(r=>r.evidenceStatus==="issuer_disclosed"&&(related.has(r.from)||related.has(r.to)));
  const events=(d.events?.items||[]).filter(e=>e.ticker===u.id && e.sourceUrl && e.date);
  return {periods,ops,links,owners,events,graph};
}

// True = observed here, false = unavailable, null = outside the company's scope.
export function coverageRows(u,news,e){
  const listed=u.kind!=="unlisted", market=v=>listed?!!v:null;
  return [
    ["Company profile",!!u.name],["Price",market(u.c||u.ms)],["Price history",market(u.c?.spark?.length>1||u.ms?.previous)],
    ["News and filings",!!news.length||!!Object.keys(e.periods||{}).length],["Financial statements",!!u.fund],
    ["Sector",!!u.sector],["Description",!!u.description],["Operating metrics",!!e.ops?.length],
    ["Issuer identifiers",!!(u.issuer?.members.length || u.isin || u.figi)],
    ["Corporate actions",market(e.events?.some(a=>a.type==="corporate_action"))],
    ["Earnings and dividends",market(e.events?.some(a=>["earnings","dividend"].includes(a.type)))],
    ["Contracts and capacity",!!e.links?.some(a=>["contract","capacity","supplies","order"].includes(a.type))],
    ["Briefing archive access",true]
  ];
}
