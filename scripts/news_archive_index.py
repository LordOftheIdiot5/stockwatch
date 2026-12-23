"""Offline lossless index of retained news observations; no network or writes to sources."""
import hashlib
import json
from pathlib import Path

def build(root):
    sources = {}
    for folder in ("news-store", "news-universe"):
        for path in sorted((Path(root)/"data"/folder).glob("????-??.json")):
            for ordinal, row in enumerate(json.loads(path.read_text(encoding="utf-8"))["items"]):
                url = row.get("url")
                if not isinstance(url, str) or not url:
                    raise ValueError(f"Missing URL: {path}:{ordinal}")
                key = hashlib.sha256(url.encode()).hexdigest()
                source = sources.setdefault(key, {"url": url, "observations": []})
                source["observations"].append({"archive": folder, "month": path.stem, "ordinal": ordinal, "record": row})
    return sources

def persist_local(db, sources):
    """SQLite rehearsal only; retain changed observations at the same ordinal."""
    with db:
        db.executemany("INSERT OR IGNORE INTO news_history_sources VALUES (?,?)", ((k,v["url"]) for k,v in sources.items()))
        def observations():
            for k,v in sources.items():
                for o in v["observations"]:
                    record=json.dumps(o["record"],ensure_ascii=False,sort_keys=True,separators=(",",":"))
                    yield k,o["archive"],o["month"],o["ordinal"],hashlib.sha256(record.encode()).hexdigest(),o["record"].get("ticker"),record
        db.executemany("INSERT OR IGNORE INTO news_history_observations VALUES (?,?,?,?,?,?,?)",observations())

def company_history(db, ticker, start, end, limit=100):
    from datetime import date
    if not isinstance(ticker,str) or not ticker or not 1<=limit<=500:
        raise ValueError("Invalid history query")
    if date.fromisoformat(start+"-01")>date.fromisoformat(end+"-01"):
        raise ValueError("Reversed month range")
    return [json.loads(r[0]) for r in db.execute("SELECT record FROM news_history_observations WHERE ticker=? AND month BETWEEN ? AND ? ORDER BY month DESC,ordinal DESC,sha,record_sha LIMIT ?",(ticker,start,end,limit))]

def company_coverage(db,ticker):
    return [{"month":m,"observations":n,"sources":u} for m,n,u in db.execute("SELECT month,count(*),count(DISTINCT sha) FROM news_history_observations WHERE ticker=? GROUP BY month ORDER BY month",(ticker,))]

if __name__ == "__main__":
    sources = build(Path.cwd())
    print(json.dumps({"sources": len(sources), "observations": sum(len(s["observations"]) for s in sources.values())}))
