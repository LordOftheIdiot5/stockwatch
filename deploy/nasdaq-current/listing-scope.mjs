// Narrow the existing human-readable, already eligible display; never create a quote API.
const routes=new Set(["","XSTO","XHEL","XCSE","cboe","aquis","euronext","lseg","tradecho"]);
export function listingScope(url,market){
 if(!url.search)return null;
 if(!routes.has(market)||[...url.searchParams].length!==1||!url.searchParams.has("listing"))return false;
 const id=url.searchParams.get("listing");
 return /^[A-Za-z0-9][A-Za-z0-9:._ \/-]{0,119}$/.test(id)?id:false;
}
export function scopeRows(rows,id){return id?rows.filter(r=>r.listingId===id):rows;}
