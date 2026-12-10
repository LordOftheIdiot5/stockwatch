"""Read the public aggregate only; no quote capture or persistence."""
import json,re
from html.parser import HTMLParser
from urllib.request import Request,urlopen
URL="https://stockwatch-nasdaq-display.gauchovidar.workers.dev/coverage"
COVERAGE_HEADLINE=re.compile(r"Combined dated coverage: (\d+) / (\d+) · (\d+) unique additional listings from current Nasdaq/Euronext(?:/Aquis(?:/Cboe)?)?(?:/LSEG)?(?:/TRADEcho)?(?:/Marketstack)? snapshots beyond (\d+) existing dated listings\. Not a completed-session freshness count\.")
class Audit(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.par=None;self.parts=[];self.tables=[];self.table=None;self.row=None;self.cell=None;self.total=None
    def handle_starttag(self,t,a):
        if t=="p":self.par=[]
        if t=="table":self.table=[]
        if t=="tr" and self.table is not None:self.row=[]
        if t in ("td","th") and self.row is not None:self.cell=[]
    def handle_data(self,d):
        if self.par is not None:self.par.append(d)
        if self.cell is not None:self.cell.append(d)
    def handle_endtag(self,t):
        if t=="p" and self.par is not None:
            v=" ".join("".join(self.par).split())
            m=COVERAGE_HEADLINE.fullmatch(v)
            if m:
                if self.total is not None:raise ValueError("duplicate coverage headline")
                self.total=tuple(map(int,m.groups()))
            self.par=None
        if t in ("td","th") and self.cell is not None:self.row.append("".join(self.cell).strip());self.cell=None
        if t=="tr" and self.row is not None:self.table.append(self.row);self.row=None
        if t=="table" and self.table is not None:self.tables.append(self.table);self.table=None
def load():
    with urlopen(Request(URL,headers={"User-Agent":"Stockwatch deployment verifier","Cache-Control":"no-cache"}),timeout=15) as r:
        if r.status!=200 or r.geturl()!=URL:raise ValueError("coverage readback")
        raw=r.read(1024*1024+1)
    if len(raw)>1024*1024:raise ValueError("coverage bound")
    p=Audit();p.feed(raw.decode());p.close()
    if not p.total or len(p.tables)!=3 or not all(p.tables):raise ValueError("coverage contract")
    total,universe,added,baseline=p.total
    if universe!=500 or total!=baseline+added or not 0<=total<=universe:raise ValueError("coverage count")
    rows=[dict(zip(("mic","total","covered","remaining","mapped","unmapped"),[x[0],*map(int,x[1:])])) for x in p.tables[0][1:]]
    if sum(x["total"] for x in rows)!=universe or sum(x["covered"] for x in rows)!=total or sum(x["remaining"] for x in rows)!=universe-total or len(p.tables[2])-1!=universe-total:raise ValueError("coverage reconciliation")
    missing={x[2] for x in p.tables[2][1:]}
    if len(missing)!=universe-total:raise ValueError("missing ID uniqueness")
    return {"combined":total,"universe":universe,"additional":added,"baseline":baseline,"remaining":universe-total,"byVenue":rows,"sources":p.tables[1][1:]},missing
def main():
    result,_=load()
    print("LIVE_PRICE_COVERAGE "+json.dumps(result))
if __name__=="__main__":main()
