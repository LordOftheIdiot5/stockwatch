"""Research-only trailing financial normalization; no market feed or advice."""
import json,math
from datetime import date
from pathlib import Path
from decimal import Decimal
ROOT=Path(__file__).resolve().parents[1]
def num(v):
    if type(v) not in (int,float) or not math.isfinite(v):raise ValueError("invalid number")
    return Decimal(str(v))
def period(p):
    for k in ("start","end","published"):date.fromisoformat(p[k])
    if not p["start"]<=p["end"]<=p["published"] or not p["source"].startswith("https://"):raise ValueError("invalid period")
    return num(p["value"])
def trailing(row):
    a,p,c=(row[k] for k in ("annual","prior","current"))
    if row["currency"] not in {"EUR","CHF"} or not row["scope"] or row["metric"] not in {"profit_attributable_to_parent","reported_profit_after_tax"}:raise ValueError("scope")
    y=int(a["start"][:4])
    if a["start"]!=f"{y}-01-01" or a["end"]!=f"{y}-12-31" or p["start"]!=a["start"] or c["start"]!=f"{y+1}-01-01" or p["end"][:4]!=str(y) or c["end"][:4]!=str(y+1) or p["end"][4:]!=c["end"][4:] or p["end"]>=a["end"]:raise ValueError("nonmatching periods")
    value=period(a)-period(p)+period(c)
    out={"id":row["id"],"currency":row["currency"],"metric":row["metric"],"scope":row["scope"],"trailingProfitMillions":float(value),"periodEnd":c["end"],"knownFrom":max(a["published"],p["published"],c["published"]),"currentPE":None,"currentValuationStatus":"missing verified dated market value"}
    cap=row.get("historicalMarketCap")
    if cap and row["metric"]=="profit_attributable_to_parent" and cap["currency"]==row["currency"] and cap["asOf"]==c["end"] and cap["published"]>=cap["asOf"] and num(cap["value"])>0 and value>0:
        out["retrospectiveRoundedMarketCapToTrailingProfit"]=float(round(num(cap["value"])/value,2))
        out["historicalAsOf"]=cap["asOf"]
        out["historicalKnownFrom"]=max(out["knownFrom"],cap["published"])
        out["historicalNotice"]="Retrospective estimate using rounded issuer-reported market cap and later-published earnings; not a contemporaneous trading signal."
    if "fcf" in row:
        f=row["fcf"]
        if f["definition"]!="issuer reported free cash flow; same reported basis":raise ValueError("FCF definition")
        out["trailingReportedFCFMillions"]=float(num(f["annual"])-num(f["prior"])+num(f["current"]))
    return out
def main():
    d=json.loads((ROOT/"data/opportunity-financial-inputs-n87.json").read_text())
    if d["schemaVersion"]!=1 or len(d["companies"])!=2:raise ValueError("source scope")
    rows=[trailing(r) for r in d["companies"]]
    print("N87_FINANCIAL_REVIEW "+json.dumps(rows,ensure_ascii=True),flush=True)
if __name__=="__main__":main()
