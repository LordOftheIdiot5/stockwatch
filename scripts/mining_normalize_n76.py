"""Normalize the official MCS release into a reproducible research SQLite snapshot.
Source rows are not aggregated, deduplicated across definitions, or treated as live prices.
"""
import argparse,csv,io,json,hashlib,sqlite3
from decimal import Decimal,InvalidOperation
from datetime import datetime,timezone
from pathlib import Path
from mining_source_review_n76 import ROOT,ITEM,MAX,FIELDS,get,choose,review
def build(raw,out):
    receipt=review(raw)
    if Path(out).exists():raise ValueError("output must be new")
    text=raw.decode(receipt["encoding"])
    reader=csv.DictReader(io.StringIO(text),strict=True)
    db=sqlite3.connect(out)
    try:
        db.execute("""CREATE TABLE observations(
        source_row INTEGER PRIMARY KEY, chapter TEXT NOT NULL, section TEXT NOT NULL,
        commodity TEXT NOT NULL, country_label TEXT NOT NULL, statistic TEXT NOT NULL,
        statistic_detail TEXT NOT NULL, unit TEXT NOT NULL, period TEXT NOT NULL,
        raw_value TEXT NOT NULL, numeric_value TEXT, notes TEXT NOT NULL,
        critical_flag TEXT NOT NULL, other_notes TEXT NOT NULL)""")
        db.execute("CREATE TABLE provenance (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        count=0
        for count,r in enumerate(reader,1):
            try:
                v=Decimal(r["Value"].strip().replace(",",""))
                numeric=str(v) if v.is_finite() else None
            except InvalidOperation:numeric=None
            db.execute("INSERT INTO observations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(count,*[r[k] for k in FIELDS[:9]],numeric,*[r[k] for k in FIELDS[9:]]))
        db.executemany("INSERT INTO provenance VALUES (?,?)",[(k,str(v)) for k,v in {"source":"USGS Mineral Commodity Summaries 2026","source_url":"https://www.usgs.gov/data/mineral-commodity-summaries-2026-data-release","doi":receipt["sourceDOI"],"license":"CC0-1.0","sha256":receipt["sha256"],"retrieved_at":datetime.now(timezone.utc).isoformat(),"encoding":receipt["encoding"]}.items()])
        db.execute("CREATE INDEX series_lookup ON observations(chapter,section,statistic,unit,country_label,period)")
        db.commit()
        total,numeric=db.execute("SELECT COUNT(*),COUNT(numeric_value) FROM observations").fetchone()
        if total!=receipt["counts"]["rows"] or numeric!=receipt["counts"]["numeric"] or db.execute("PRAGMA integrity_check").fetchone()[0]!="ok":raise ValueError("reconciliation")
        # Round-trip verify raw text and source row order, including all notes.
        for original,stored in zip(csv.DictReader(io.StringIO(text)),db.execute("SELECT chapter,section,commodity,country_label,statistic,statistic_detail,unit,period,raw_value,notes,critical_flag,other_notes FROM observations ORDER BY source_row"),strict=True):
            if tuple(original[k] for k in FIELDS)!=stored:raise ValueError("round trip")
        return {"rows":total,"numeric":numeric,"missingOrNonnumeric":total-numeric,"sha256":receipt["sha256"],"sqliteIntegrity":True,"rawFieldsPreserved":True,"productionPublished":False}
    finally:db.close()
def main():
    parser=argparse.ArgumentParser();parser.add_argument("--out",required=True);a=parser.parse_args()
    raw=get(choose(json.loads(get(ROOT+ITEM+"?format=json",2*1024*1024))),MAX)
    print("N76_MINING_NORMALIZED "+json.dumps(build(raw,a.out)),flush=True)
if __name__=="__main__":main()
