"""Read-only energy adapters for N46. No new upstream fetch or publication."""
from datetime import date, datetime, timedelta, timezone
import math
import hashlib

SOURCE = "https://github.com/LordOftheIdiot5/energy/blob/main/data/energy.json"


def number(v, lower=None, upper=None):
    if isinstance(v, bool) or not isinstance(v, (int,float)) or not math.isfinite(v):
        raise ValueError("invalid number")
    if (lower is not None and v < lower) or (upper is not None and v > upper):
        raise ValueError("out of range")
    return v


def timestamp(v):
    t = datetime.fromisoformat(v)
    if t.tzinfo is None:
        raise ValueError("timezone required")
    return t.astimezone(timezone.utc)


def observation(series, kind, period, value, unit, source, note, **extra):
    ident = hashlib.sha256(f"{series}|{kind}|{period}".encode()).hexdigest()[:20]
    return dict(id=ident, series=series, kind=kind, date=period, value=value,
                unit=unit, source=source, note=note, publication="private_review_only", **extra)


def reservoirs(doc, as_of):
    r = doc["reservoirs"]
    end = date.fromisocalendar(r["year"],r["week"],7)
    if not 0 <= (as_of-end).days <= 21:
        raise ValueError("reservoir period stale or future")
    out = []
    for z, row in sorted(r["zones"].items()):
        fill, normal = number(row["fill"],0,1), number(row["normal"],0,1)
        cap = number(row["capacityTwh"],0)
        years = row["years"]
        if cap <= 0 or type(years) is not int or years < 10:
            raise ValueError("insufficient reference")
        delta = fill-normal
        if abs(delta) >= .10:
            out.append(observation("reservoir:"+z,"seasonal_deviation",end.isoformat(),
                round(fill*100,4),"% capacity",SOURCE,
                "NVE same-week reference; capacity-based TWh estimate, not forecast.",
                baseline=round(normal*100,4),changePp=round(delta*100,4),
                estimatedDeltaTWh=round(delta*cap,4),sampleSize=years))
    return out


def prices(doc, as_of):
    out=[]
    for z in doc["zones"]:
        a,b=z.get("today") or {},z.get("tomorrow") or {}
        if z.get("stale") is not False or a.get("complete") is not True or b.get("complete") is not True:
            continue
        if a["date"]!=as_of.isoformat() or b["date"]!=(as_of+timedelta(days=1)).isoformat():
            continue
        currency=z["currency"]
        if currency not in ("NOK","SEK"):
            continue
        av,bv=number(a["mean"]),number(b["mean"])
        # Negative/zero prices remain valid observations; omit percentage when
        # baseline is nonpositive to avoid a misleading percent change.
        if abs(bv-av) < .20:
            continue
        change=(bv/av-1)*100 if av>0 else None
        if change is not None and abs(change)<15:
            continue
        out.append(observation("power:"+z["zone"],"next_day_price_change",b["date"],bv,
            currency+"/kWh",SOURCE,"Day-ahead market reference; not realized consumption cost.",
            baseline=av,baselineDate=a["date"],changePct=round(change,4) if change is not None else None,
            absoluteChange=round(bv-av,4),sourceUrls=[a["sourceUrl"],b["sourceUrl"]]))
    return out


def gas(doc, as_of):
    d=doc["gasStorage"]
    if d.get("status")!="ok" or d.get("source")!="GIE AGSI":
        raise ValueError("gas source unavailable")
    out=[]
    for r in d["countries"]:
        when=date.fromisoformat(r["date"])
        if not 0 <= (as_of-when).days <= 7:
            continue
        fill=number(r["fullPct"],0,100)
        # Absolute threshold is a descriptive screen, not seasonal anomaly.
        if fill<60:
            out.append(observation("gas:"+r["code"],"storage_below_60_pct",r["date"],fill,
                "% capacity",SOURCE,"GIE AGSI; absolute threshold only, seasonal normal not supplied.",
                threshold=60,attribution="GIE AGSI"))
    return out


def weather(doc, as_of):
    out=[]
    for zone,r in sorted(doc["weather"].items()):
        start,end,updated=(timestamp(r[k]) for k in ("forecastStart","forecastEnd","sourceUpdatedAt"))
        if not 0 <= (as_of-updated.date()).days <= 1 or start.date()!=as_of:
            continue
        hours=number(r["precipCoverageHours"],0,168)
        mm=number(r["precipMm"],0)
        if hours<144 or abs((end-start).total_seconds()/3600-hours)>1 or mm<40:
            continue
        out.append(observation("weather:"+zone,"point_precip_forecast",start.isoformat(),mm,
            "mm",SOURCE,"MET Norway point forecast; not observed rain, catchment inflow or melt.",
            forecastEnd=end.isoformat(),coverageHours=hours,sourceUpdatedAt=updated.isoformat()))
    return out


ADAPTERS={"reservoirs":reservoirs,"dayAhead":prices,"gasStorage":gas,"weather":weather}


def scan_energy(doc, as_of):
    if timestamp(doc["generated"]).date()!=as_of:
        raise ValueError("energy snapshot not from as-of day")
    findings,coverage=[],{}
    for name,adapter in ADAPTERS.items():
        try:
            result=adapter(doc,as_of)
            findings.extend(result)
            coverage[name]={"status":"evaluated","findings":len(result)}
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError) as exc:
            coverage[name]={"status":"unavailable_or_invalid","reason":type(exc).__name__}
    return findings,coverage
