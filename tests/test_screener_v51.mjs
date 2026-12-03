import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);const S=require('../screener-v51.js');
const day='2026-11-16',a={ticker:'A',date:day,close:10,volume:20,changePct:2,rvol:1,currency:'NOK'},b={...a,ticker:'B',date:'2026-11-13',changePct:99},c={...a,ticker:'C',volume:0,changePct:100},d={...a,ticker:'D',referenceOnly:true,changePct:200},e={...a,ticker:'E',changePct:-4,currency:'SEK'};
test('ranking never ranks stale or nontrading observations',()=>{assert.deepEqual(S.rank([b,c,d,e,a],'gain',day).map(x=>x.ticker),['A','E','B','C','D']);assert.deepEqual(S.rank([a,b,e],'loss',day).map(x=>x.ticker),['E','A','B']);assert.equal(S.heatValue(b,'change',day),null);assert.equal(S.heatValue(c,'volume',day),null)});
test('currency and comparable filters compose',()=>{assert.deepEqual(S.filters([a,b,c,d,e],{session:day,currency:'NOK',coverage:'comparable'}),[a]);assert.equal(S.comparable({...a,date:'2026-02-30'},'2026-02-30'),false);assert.equal(S.metric({...a,thin:true},'volume',day),null);});

test('dated last price remains displayable outside ranking session',()=>{assert.equal(S.hasPrice(b),true);assert.equal(S.latestChange(b),99);assert.equal(S.metric(b,'gain',day),null);assert.equal(S.latestChange(c),null);assert.equal(S.hasPrice(d),false);assert.deepEqual(S.rank([d,b,a],'gain',day).map(x=>x.ticker),['A','B','D'])});

test('existing pair observations never become scanner signals',()=>{const r={referenceOnly:true,referenceId:'XCSE:MAERSK A',mic:'XCSE',symbol:'MAERSK A',unavailable:true};const pair={a:'MAERSK-A.CO',b:'MAERSK-B.CO',aPrice:19980,bPrice:20360,currency:'DKK',priceDate:day};const q=S.pairQuote(r,[pair]);assert.equal(q.close,19980);assert.equal(S.displayPrice({...r,pairQuote:q}).date,day);assert.equal(S.comparable({...r,pairQuote:q},day),false);assert.equal(S.pairQuote({...r,mic:'XSTO'},[pair]),null);assert.equal(S.pairQuote(r,[{...pair,currency:'SEK'}]),null)});

test('V61: expanded venue+FIGI exact share-class identity required',()=>{
 const mappings=[['BBG000BB48H2','HUSQB','HUSQ-B.ST'],['BBG000BG96K6','INVEA','INVE-A.ST'],['BBG000BCH127','VOLVA','VOLV-A.ST'],['BBG000BGD8Q1','SSABB','SSAB-B.ST'],['BBG000BB28Z4','HUSQA','HUSQ-A.ST']];
 for(const [figi,symbol,ticker] of mappings){
  const row={referenceOnly:true,registryOnly:true,expandedReference:true,mic:'XSTO',figi,symbol,ticker:'registry:XSTO:'+figi};
  const pair={a:ticker,b:'OTHER.ST',aPrice:12,bPrice:999,currency:'SEK',priceDate:day};
  const q=S.pairQuote(row,[pair]);assert.equal(q.close,12);assert.equal(q.ticker,ticker);
  assert.equal(S.comparable({...row,pairQuote:q},day),false);
  for(const bad of [{symbol:'WRONG'},{figi:'WRONG'},{mic:'XCSE'},{ticker:'registry:XSTO:WRONG'},{expandedReference:false}])assert.equal(S.pairQuote({...row,...bad},[pair]),null);
  assert.equal(S.pairQuote(row,[pair,pair]),null);
  assert.equal(S.pairQuote(row,[{...pair,aPrice:0}]),null);
 }
});

test('individual A/B changes remain separate from scanner ranks',()=>{
 const r={referenceOnly:true, referenceId:'XCSE:MAERSK A',mic:'XCSE',symbol:'MAERSK A',unavailable:true};
 const m={date:'2026-11-17',previousDate:'2026-11-16',changePct:2.5,method:'individual_daily_closes'};
 const p={a:'MAERSK-A.CO',b:'MAERSK-B.CO',aPrice:100,bPrice:200,priceDate:m.date,currency:'DKK',aDailyMove:m,bDailyMove:{...m,changePct:-3},observationStatus:'retained'};
 const q=S.pairQuote(r,[p]);assert.equal(q.dailyMove.changePct,2.5);assert.equal(q.retained,true);
 const b=S.pairQuote({...r,referenceId:'XCSE:MAERSK B',symbol:'MAERSK B'},[p]);assert.equal(b.dailyMove.changePct,-3);
 assert.equal(S.comparable({...r,pairQuote:q},m.date),false);assert.equal(S.latestChange({...r,pairQuote:q}),null);
 for(const bad of [{...m,previousDate:'2026-11-13'},{...m,date:'2026-11-18'},{...m,method:'ratio'},{...m,changePct:NaN}])assert.equal(S.pairQuote(r,[{...p,aDailyMove:bad}]).dailyMove,undefined);
});

test('older individual pair move survives independently of newer retained quote',()=>{
 const r={referenceOnly:true, referenceId:'XCSE:MAERSK A',mic:'XCSE',symbol:'MAERSK A',unavailable:true};
 const saved={date:'2026-11-16',previousDate:'2026-11-13',changePct:2,method:'individual_daily_closes',ticker:'MAERSK-A.CO',currency:'DKK',close:95};
 const p={a:'MAERSK-A.CO',b:'MAERSK-B.CO',aPrice:100,bPrice:200,priceDate:'2026-11-17',currency:'DKK',aSavedDailyMove:saved};
 const q=S.pairQuote(r,[p]);assert.equal(q.close,100);assert.equal(q.dailyMove.close,95);assert.equal(q.dailyMove.date,'2026-11-16');
 assert.equal(q.dailyMove.saved,true);assert.equal(S.comparable({...r,pairQuote:q},p.priceDate),false);
 assert.equal(S.pairQuote(r,[{...p,aSavedDailyMove:{...saved,ticker:'MAERSK-B.CO'}}]).dailyMove,undefined);
});

test('reported heatmap can show current dated observations before strict UTC cutoff',()=>{
 const rows=Array.from({length:12},(_,i)=>({...a,ticker:'T'+i,date:'2026-12-03',changePct:i%2?2:-2}));
 const snapshot='2026-12-03T21:37:53Z';
 assert.equal(S.comparisonDate(snapshot,Date.parse(snapshot)),'2026-12-02');
 assert.equal(S.reportedSession(rows,snapshot),'2026-12-03');
 assert.equal(S.reportedMetric(rows[0],'change','2026-12-03'),-2);
 assert.equal(S.comparable(rows[0],'2026-12-02'),false);
 assert.equal(S.reportedMetric({...rows[0],volume:0},'change','2026-12-03'),null);
 assert.equal(S.reportedMetric({...rows[0],referenceOnly:true},'change','2026-12-03'),null);
 assert.equal(S.reportedSession(rows.map(r=>({...r,date:'2026-12-04'})),snapshot),null);
});
