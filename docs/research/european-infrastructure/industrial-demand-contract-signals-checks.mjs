function run(analyze,h,c,e){
 const out=[],check=(name,fn)=>{if(!fn())throw Error(name);out.push(name)},bad=(fn)=>{try{fn();return false}catch{return true}},r=analyze(h,c,e),clone=x=>JSON.parse(JSON.stringify(x));
 check('205 unique notices',()=>r.history.uniqueNotices===205);
 check('76 award queue',()=>r.history.awardNotices===76&&r.history.unreviewed===70);
 check('Poland transformer concentration',()=>r.cells.some(x=>x.country==='POL'&&x.family==='transformers'&&x.tenders===25&&x.awardNotices===13));
 check('Germany switchgear concentration',()=>r.cells.some(x=>x.country==='DEU'&&x.family==='switchgear'&&x.tenders===17&&x.awardNotices===2));
 check('contract net amount',()=>r.confirmedNetPLN===331678000&&r.signedContracts.length===2);
 check('contract notice lag',()=>r.signedContracts.every(x=>x.publicationLagDays===31));
 check('secondary amounts excluded',()=>r.other.length===4&&r.other.every(x=>!x.valueEligible));
 check('Cenergy linked notice',()=>r.cenergyPortfolio.some(x=>x.noticeId==='844749-2026'&&x.announcementToNoticeDays===25));
 check('no incremental backlog or revenue',()=>r.cenergyPortfolio.every(x=>!x.incrementalBacklogClaimAuthorized&&!x.revenueClaimAuthorized));
 check('framework kept separate',()=>r.cenergyPortfolio.some(x=>x.stage==='framework_award'&&x.noticeId===null));
 check('order independent cells',()=>JSON.stringify(analyze({...h,rows:[...h.rows].reverse()},c,e))===JSON.stringify(r));
 check('duplicate notice rejected',()=>{const x=clone(h);x.rows[1]=x.rows[0];return bad(()=>analyze(x,c,e))});
 check('unknown CPV rejected',()=>{const x=clone(h);x.rows[0].cpv=['00000000'];return bad(()=>analyze(x,c,e))});
 check('unknown contract rejected',()=>{const x=clone(c);x.records[0].noticeId='1-2026';return bad(()=>analyze(h,x,e))});
 check('duplicate issuer report rejected',()=>{const x=clone(c);x.records[1].issuerReport=x.records[0].issuerReport;return bad(()=>analyze(h,x,e))});
 check('incorrect contract sum rejected',()=>bad(()=>analyze(h,{...c,confirmedNetContractValuePLN:1},e)));
 check('incorrect notice link rejected',()=>{const x=clone(e);x.portfolio[0].noticeId='849934-2026';return bad(()=>analyze(h,c,x))});
 check('publication escalation rejected',()=>bad(()=>analyze(h,c,{...e,publicationAuthorized:true})));
 check('input preserved',()=>{const prior=JSON.stringify([h,c,e]);analyze(h,c,e);return prior===JSON.stringify([h,c,e])});
 return out;
}
export {run};
