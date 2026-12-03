"""Validate EOD aggregates in the no-fee/no-agreement EOD scope (Cboe policy pp.5,11).

Review only until a separate live display release passes. Never retain or export tick data.
"""
import re
from datetime import datetime,timezone,timedelta,date
from decimal import Decimal
POLICY="https://cdn.cboe.com/resources/participant_resources/Cboe_Europe_Data_Policy_August_2026.pdf"
SOURCE="https://www.cboe.com/markets/eu/equities/transparency-data/"
def snapshot(rows,now,url):
    m=re.search(r"_CEUX_(\d{8})_daily\.csv$",url)
    if not m or now.tzinfo is None or now.utcoffset()!=timedelta(0) or not 1<=len(rows)<=500:raise ValueError("EOD source scope")
    session=datetime.strptime(m.group(1),"%Y%m%d").date()
    if not 1<=(now.date()-session).days<=4:raise ValueError("completed day only")
    seen=set()
    for r in rows:
        if r["listingId"] in seen or r["date"]!=str(session) or r["executionMic"]!="CEUX" or r["kind"]!="observed_ceux_clob_daily_ohlc" or r["officialClose"] is not False:raise ValueError("EOD row scope")
        seen.add(r["listingId"])
        if type(r["eligibleTradeCount"]) is not int or r["eligibleTradeCount"]<=0:raise ValueError("EOD count")
        for key in ("open","high","low","close"):
            if not re.fullmatch(r"\d{1,12}\.\d{4}",r[key]) or Decimal(r[key])<=0:raise ValueError("EOD price")
        o,h,l,c=[Decimal(r[k]) for k in ("open","high","low","close")]
        if not l<=o<=h or not l<=c<=h:raise ValueError("EOD range")
    return {"schemaVersion":1,"source":"Cboe Europe CEUX public post-trade daily file","sourceUrl":SOURCE,"policy":POLICY,"scope":"prior_session_eod_aggregate_review_only","date":str(session),"checkedAt":now.isoformat(),"rows":sorted(rows,key=lambda r:r["listingId"])}
