/* V105: report only. Do not modify any market price, heatmap or quote source. */
(function(){
'use strict';
const root=document.getElementById('dailyPriceCoverage');
if(!root)return;
const text=(tag,value,cls)=>{
 const node=document.createElement(tag);
 if(cls)node.className=cls;
 node.textContent=String(value);
 return node;
};
const append=(parent,...nodes)=>nodes.forEach(n=>parent.append(n));
const integer=x=>Number.isInteger(x)&&x>=0?x.toLocaleString('en-GB'):'Not measured';
function card(label,number,note){
 const item=text('div','','sw105-stat');
 append(item,text('small',label),text('strong',integer(number)),text('span',note,'sw-meta'));
 return item;
}
function gapReview(data){
 const d=data.directory,c=d?.gapReview?.counts;
 const labels={conflict:'Resolve conflicting records',segment:'Confirm exchange segment',
  shareClass:'Check the exact share class',identity:'Verify listing identifiers',
  venue:'Find an eligible venue source',mapping:'Check source mapping and permissions',retired:'Retired listings excluded'};
 const safe=x=>Number.isSafeInteger(x)&&x>=0;
 const box=document.createElement('section');
 box.append(text('h3','Price gaps across the full directory'));
 if(d?.status!=='reconciled'||d.gapReview?.status!=='review'||!c||
    !data.generated||d.scannedAt!==data.generated||!safe(d.listings)||!safe(d.dated)||!safe(d.missing)||
    d.listings!==data.populations?.expandedDirectory||d.dated+d.missing!==d.listings||
    !Object.keys(labels).every(k=>safe(c[k]))||Object.keys(c).length!==Object.keys(labels).length||
    Object.keys(labels).reduce((n,k)=>n+c[k],0)!==d.missing){
  box.append(text('p','The full directory review is unavailable for this scan. The baseline audit follows.','sw-meta'));
  return box;
 }
 const active=d.missing-c.retired;
 box.append(text('p',integer(d.dated)+' of '+integer(d.listings)+' listings have a dated price after fallback checks. '+
  integer(d.missing)+' have no price, including '+integer(c.retired)+' retired. '+integer(active)+' need review.'));
 const list=document.createElement('ul');
 for(const [key,label] of Object.entries(labels))if(c[key])list.append(text('li',label+' ('+integer(c[key])+')'));
 if(list.childElementCount)box.append(list);
 box.append(text('p','Each gap counts once by its first check. A price for another share class cannot fill it. '+
  'Collection, display, retention and export each need separate permission. Dated prices may be stale.','sw-meta'));
 return box;
}
function render(data){
 if(!data||data.schemaVersion!==1||!data.summary||!Array.isArray(data.byVenue))throw Error('Invalid coverage report');
 const s=data.summary;
 if(!Number.isInteger(s.listings)||s.listings<1||s.datedPrice+s.missingPrice!==s.listings)
  throw Error('Incomplete coverage accounting');
 root.replaceChildren();
 const method=data.basis&&data.comparisonMethod||'Legacy report. Session method unverified.';
 const status=text('p','Comparison date '+(data.comparisonDate||'unavailable')+' · '+method,'sw-meta');
 const p=data.populations;
 if(p){
  if(p.scannerInBaseline!==s.monitored||p.scannerInBaseline+p.onboardingExcluded!==p.scanner||
     (p.expandedDirectory!=null&&p.expandedDirectory!==s.listings+p.onboardingExcluded+p.gridAdditions))
   throw Error('Inconsistent listing populations');
  status.append(text('span',' Scan '+data.generated+' covered '+integer(p.scanner)+' listings ('+
   integer(p.scannerInBaseline)+' in the baseline and '+integer(p.onboardingExcluded)+' added separately). '+
   integer(p.scannerRetained)+' retained quotes and '+integer(p.scannerUnavailable)+' unavailable scanner rows. '+
   (p.expandedDirectory==null?'Expanded directory count unavailable.':
    'The directory includes '+integer(p.expandedDirectory)+' listings including '+integer(p.gridAdditions)+' grid additions.')+
   ' The price counts below cover only the '+integer(s.listings)+' baseline listings.'));
 }
 const grid=text('div','','sw105-summary');
 append(grid,
  card('Research listings',s.listings,'Target: every exchange trading session'),
  card('Dated prices',s.datedPrice,'Last-known observations'),
  card('Dated on comparison day',s.targetDatedPrice,'Not independently exchange-certified'),
  card('Monitored session comparable',s.monitoredComparableHeuristic,'Heuristic only; see source status'),
  card('Still without a price',s.missingPrice,'Requires a suitable quote source'),
  card('Licensed historical charts',s.licensedHistory,'Real stored bars only'));
 const note=text('p','Existing hourly/frequent sources, heatmap and graphs are preserved. A/B pair references ('+integer(s.pairOnly)+') are not complete daily series. Official EOD verification remains separate.','sw-meta');
 const controls=text('div','','sw105-venue-head');
 append(controls,text('h3','Daily coverage by exchange'));
 // The recovery queue is an internal operator work queue: it stays off the
 // public site (public-pages manifest excludedReview), so it is not linked.
 const wrap=text('div','','sw105-table-wrap');
 const table=document.createElement('table');
 table.className='sw105-table';
 const header=document.createElement('thead'), hr=document.createElement('tr');
 for(const label of ['Exchange','Listings','Dated price','Target date','Missing','Exact ID'])append(hr,text('th',label));
 header.append(hr);
 const body=document.createElement('tbody');
 for(const v of data.byVenue){
  if(!v||typeof v.venue!=='string'||!Number.isInteger(v.listings))continue;
  const tr=document.createElement('tr');
  append(tr,text('th',v.venue),text('td',integer(v.listings)),
   text('td',integer(v.datedPrice)),text('td',integer(v.targetDatedPrice)),
   text('td',integer(v.missingPrice)),text('td',integer(v.exactIdentity)));
  body.append(tr);
 }
 append(table,header,body);wrap.append(table);
 const caveat=text('p',data.notice||'Source and licensing verification required.','sw-meta');
 append(root,gapReview(data),text('h3','Baseline listing audit'),status,grid,note,controls,wrap,caveat);
}
fetch('data/daily-price-coverage-v105.json',{cache:'no-store'})
 .then(r=>{if(!r.ok)throw Error('Coverage audit not published');return r.json();})
 .then(render)
 .catch(()=>{root.replaceChildren(text('p','The 500-listing daily coverage audit is not available yet. Existing scanner and market views continue unchanged.','sw-meta'));});
})();
