"""Official Nordic minute CSV: strict current-only candidate extraction.
No raw file retention, quote commits, API or historical product.
"""
import argparse,csv,io,json,re
from collections import Counter,defaultdict
from datetime import datetime,timezone,timedelta
from decimal import Decimal
from pathlib import Path
HEADER=("Trading date and time","Instrument identification code","Price","Missing Price","Price currency","Price notation","Quantity","Venue of execution","Trading system","Publication date and time","Venue of publication","Transaction identification code","Flags")
ROOT=Path(__file__).resolve().parents[1]
MAX_BYTES=8*1024*1024
MAX_ROWS=100000
CCY={"XSTO":"SEK","XCSE":"DKK","XHEL":"EUR"}
DELAY=timedelta(minutes=15)
AGE=timedelta(hours=48)
def stamp(s):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z",s):raise ValueError("UTC timestamp required")
    return datetime.fromisoformat(s.replace("Z","+00:00"))
def amount(s):
    if len(s)>32 or not re.fullmatch(r"\d+(?:\.\d+)?",s):raise ValueError("Invalid amount")
    v=Decimal(s)
    if not 0<v<=Decimal("1000000000000"):raise ValueError("Invalid amount")
    return v
def load_targets(root=ROOT):
    data=json.loads((root/"scripts/nasdaq_official_csv_targets.json").read_text(encoding="utf-8"))
    targets={};ids=set()
    for r in data["records"]:
        key=(r["isin"],r["mic"])
        if key in targets or r["listingId"] in ids or not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]",r["isin"]) or CCY.get(r["mic"])!=r["currency"]:raise ValueError("Invalid target mapping")
        targets[key]=r;ids.add(r["listingId"])
    return targets
def parse(raw):
    if not raw or len(raw)>MAX_BYTES:raise ValueError("File size")
    reader=csv.reader(io.StringIO(raw.decode("utf-8-sig"),newline=""),delimiter=";",strict=True)
    first=next(reader,None)
    if first==["sep=;"]:first=next(reader,None)
    if tuple(first or ())!=HEADER:raise ValueError("Unrecognized Nasdaq schema")
    for n,row in enumerate(reader,1):
        if n>MAX_ROWS:raise ValueError("Row limit")
        if len(row)!=len(HEADER):raise ValueError("Malformed CSV row")
        yield row
def select(files,targets,now):
    if now.tzinfo is None:raise ValueError("UTC clock required")
    seen={};blocked=set();groups=defaultdict(list);counts=Counter();pairs=set();eligible=set();venues=Counter()
    for raw in files:
        counts["files"]+=1
        if counts["files"]>60:raise ValueError("Batch file limit")
        for r in parse(raw):
            counts["rows"]+=1
            trade_s,isin,price,missing,ccy,notation,qty,mic,system,pub_s,pvenue,tid,flags=r
            venues[mic]+=1;pair=(isin,mic);pairs.add(pair)
            target=targets.get(pair)
            # Conservative handling: a correction/amendment or unknown flags on a
            # target venue withhold that listing for this bounded batch.
            if target and any(x.strip() in {"CANC","AMND"} for x in flags.split(",")):
                blocked.add(pair);counts["corrections"]+=1;continue
            if mic not in CCY or pvenue!=mic or CCY[mic]!=ccy or system!="CLOB" or notation!="MONE" or missing:continue
            if flags not in ("ALGO","---",""):
                if target:blocked.add(pair)
                counts["unreviewed_flags"]+=1;continue
            try:
                trade,pub=stamp(trade_s),stamp(pub_s)
                if not trade<=pub<=now-DELAY or now-trade>AGE:raise ValueError("Delay or age")
                v=amount(price);q=amount(qty)
                if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,120}",tid):raise ValueError("Trade ID")
            except (ValueError,ArithmeticError):
                if target:blocked.add(pair)
                counts["invalid_rows"]+=1;continue
            eligible.add(pair)
            if not target:continue
            counts["matched_rows"]+=1
            k=(pair,tid);sig=(trade,pub,v,q)
            if k in seen:
                if seen[k]!=sig:blocked.add(pair)
                continue
            seen[k]=sig;groups[pair].append(sig)
    candidates=[]
    for pair,rows in groups.items():
        if pair in blocked:continue
        latest=max(r[0] for r in rows)
        same=[r for r in rows if r[0]==latest]
        if len({r[2] for r in same})!=1:blocked.add(pair);continue
        r=max(same,key=lambda r:r[1])
        candidates.append({**targets[pair],"price":format(r[2],"f"),"tradeTime":r[0].isoformat(),"publicationTime":r[1].isoformat(),"label":"Data Delayed 15 minutes","kind":"delayed_order_book_trade","publicApproved":False})
    return candidates,dict(counts)|{"instrumentVenuePairs":len(pairs),"eligibleInstrumentVenuePairs":len(eligible),"matchedListings":len(groups),"candidateListings":len(candidates),"withheldListings":len(blocked),"byExecutionVenue":dict(venues),"publicPublication":False}
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("csv",type=Path,nargs="+");p.add_argument("--as-of",help="Optional explicit replay UTC timestamp; not a current display")
    args=p.parse_args()
    def read():
        for path in args.csv:
            path=path.resolve()
            if path==ROOT or ROOT in path.parents:raise ValueError("Source file must be outside repository")
            with path.open("rb") as f:yield f.read(MAX_BYTES+1)
    now=stamp(args.as_of) if args.as_of else datetime.now(timezone.utc)
    _,counts=select(read(),load_targets(),now)
    print(json.dumps(counts,sort_keys=True))
    return 0 if counts["candidateListings"] else 1
if __name__=="__main__":raise SystemExit(main())
