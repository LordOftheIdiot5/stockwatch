import {plan,digest} from './admission.mjs';
// Normalized selected fields from pinned pilot seed and unlisted project packets, not full inventory.
const seed='d75dfd4d09b2363d108b122a94c4f31dbad33218', unlisted='90141e2fbebe2016ea28bbdcb6f5230159569b81';
// These digests bind the selected reference to the reported Git blob ID, not the source document bytes.
const ref=(blob,id)=>digest([blob,id]);
export const baseline=[{id:'EUZ.DE',mic:'XETR',symbol:'EUZ',isin:null,entityId:null,benchmarkMember:true}];
const l=(id,name,kind,mic,symbol,isin,sector,source)=>({id,name,kind,entityId:'provisional:'+id,mic,symbol,isin,sector,source,evidencePin:ref(seed,id),country:null,registrationNumber:null});
const o=(registrationNumber,name,sector,lang)=>{const id='org:NO:'+registrationNumber;return {id,name,kind:'unlisted',entityId:id,mic:null,symbol:null,isin:null,sector,source:'https://virksomhet.brreg.no/'+lang+'/oppslag/enheter/'+registrationNumber,evidencePin:ref(unlisted,id),country:'NO',registrationNumber}};
export const candidates=[l('EUZ.DE','Eckert & Ziegler SE','existing','XETR','EUZ','DE0005659700','Medicine','https://www.ezag.com/investors/share/'),l('grid:XSWX:SRAIL','Stadler Rail AG','new','XSWX','SRAIL','CH0002178181','Road & Railroads','https://www.stadlerrail.com/en/investor-relations'),l('grid:XETR:PTP','Pentixapharm Holding AG','new','XETR','PTP','DE000A40AEG0','Medicine','https://live.deutsche-boerse.com/equity/pentixapharm-holding-ag'),o('917082308','Bane NOR SF','Road & Railroads','en'),o('814630722','Sykehusbygg HF','Medicine','nb')];
export const input={baseline,baselinePin:digest(baseline),candidates,window:'2026-12-10',policyRevision:'review-only-v1',adapterRevision:'contract-v1'};
export const pilot=()=>plan(input);
