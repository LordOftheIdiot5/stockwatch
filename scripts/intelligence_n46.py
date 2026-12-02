"""N46 offline research pilot. No network, writes, publication or trading."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import date, timedelta
from pathlib import Path
from intelligence_energy_n46 import scan_energy
from intelligence_valuation_n46 import evaluate_issuer
from intelligence_context_n46 import research_context

ROOT = Path(__file__).resolve().parents[1]


def positive(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0


def day(value):
    if not isinstance(value, str):
        raise ValueError("date must be a string")
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("expected YYYY-MM-DD")
    return parsed


def history(rows, as_of, key="value"):
    """Fail closed on conflicting duplicates, invalid dates or invalid values."""
    values = {}
    for row in rows:
        d = day(row["date"])
        if d > as_of:
            raise ValueError("future observation")
        v = row[key]
        if not positive(v):
            raise ValueError("invalid positive observation")
        if d in values and values[d] != v:
            raise ValueError("conflicting duplicate")
        values[d] = v
    return sorted(values.items())


def finding(series, kind, current, baseline, unit, source, n, note):
    d, value = current
    b, prior = baseline
    ident = hashlib.sha256(f"{series}|{kind}|{d}|{b}".encode()).hexdigest()[:20]
    return {"id": ident, "series": series, "kind": kind,
            "date": d.isoformat(), "baselineDate": b.isoformat(),
            "value": value, "baseline": prior, "unit": unit,
            "changePct": round((value / prior - 1) * 100, 4),
            "source": source, "sampleSize": n, "note": note,
            "publication": "private_review_only"}


def weekly_freight(doc, as_of):
    if doc.get("source", {}).get("status") != "ok":
        raise ValueError("source not healthy")
    out = []
    for s in doc["series"]:
        if s.get("frequency") != "weekly" or s.get("unit") != "index, 2017 = 100":
            raise ValueError("unsupported freight frequency or unit")
        rows = history(s["history"], as_of)
        if not rows or rows[-1] != (day(s["period"]), s["value"]):
            raise ValueError("latest summary does not match history")
        current = rows[-1]
        if (as_of - current[0]).days > 14:
            continue
        target = current[0] - timedelta(days=364)
        comparable = [r for r in rows[:-1] if abs((r[0] - target).days) <= 3]
        if comparable:
            base = min(comparable, key=lambda r: (abs((r[0] - target).days), r[0]))
            if abs(current[1] / base[1] - 1) >= .15:
                out.append(finding(s["key"], "52_week_change", current, base, s["unit"],
                                   s["sourceUrl"], len(rows),
                                   "USDA route cost index, not a spot rate or company earnings."))
        if len(rows) >= 52:
            high = max(rows[:-1], key=lambda r: r[1])
            low = min(rows[:-1], key=lambda r: r[1])
            for kind, base, condition in (("sample_high", high, current[1] > high[1]),
                                          ("sample_low", low, current[1] < low[1])):
                if condition:
                    out.append(finding(s["key"], kind, current, base, s["unit"], s["sourceUrl"],
                                       len(rows), "Strict record in available sample only."))
    return out


def share_spreads(doc, as_of):
    out = []
    for pair, observations in sorted(doc["sessionPairs"].items()):
        # Use matched source dates, never weekend-filled legacy snapshots.
        for r in observations:
            if day(r["scanDate"]) < day(r["date"]) or day(r["scanDate"]) > as_of:
                raise ValueError("invalid scan date")
        rows = history(observations, as_of)
        if len(rows) < 10 or (as_of - rows[-1][0]).days > 5:
            continue
        current, previous = rows[-1], rows[-2]
        if (current[0] - previous[0]).days > 5:
            continue
        source = "data/spread-observations.json"
        note = "Matched dated A/B ratio, not a live quote, arbitrage or completed-session certification."
        candidates = []
        if (current[1] - 1) * (previous[1] - 1) < 0:
            candidates.append(("parity_cross", previous))
        high = max(rows[:-1], key=lambda r: r[1])
        low = min(rows[:-1], key=lambda r: r[1])
        if current[1] > high[1]:
            candidates.append(("sample_high", high))
        if current[1] < low[1]:
            candidates.append(("sample_low", low))
        for kind, base in candidates:
            out.append(finding(pair, kind, current, base, "A/B price ratio", source, len(rows), note))
    return out


def nav_scenario(*, price, nav, price_date, nav_date, currency, nav_currency, as_of,
                 price_source, nav_source, nav_factor=1.0, multiple=1.0):
    """Private user-supplied scenario; never auto-rank or fetch market quotes."""
    if not all(positive(v) for v in (price, nav, nav_factor, multiple)):
        raise ValueError("positive finite inputs required")
    if not isinstance(currency, str) or len(currency) != 3 or currency != nav_currency or not currency.isupper():
        raise ValueError("currency mismatch")
    if not all(isinstance(s, str) and s.strip() for s in (price_source, nav_source)):
        raise ValueError("source evidence required")
    p, n = day(price_date), day(nav_date)
    if not 0 <= (as_of - p).days <= 7 or not 0 <= (as_of - n).days <= 150:
        raise ValueError("stale or future valuation inputs")
    scenario = nav * nav_factor * multiple
    if not positive(scenario) or not math.isfinite(price / nav) or not math.isfinite(scenario / price):
        raise ValueError("invalid computed valuation")
    return {"priceDate": price_date, "navDate": nav_date, "currency": currency,
            "priceSource": price_source, "navSource": nav_source,
            "priceToNav": price / nav, "discountPct": (1 - price / nav) * 100,
            "scenarioValue": scenario, "scenarioChangePct": (scenario / price - 1) * 100,
            "notice": "Scenario only; NAV estimate is not intrinsic value. No dividends, taxes or trading costs.",
            "publication": "private_review_only"}


ADAPTERS = {"shipping-open.json": weekly_freight, "spread-observations.json": share_spreads}


def scan(data_dir, as_of, energy_path=None, issuer_path=None):
    findings, status = [], {}
    for name, adapter in ADAPTERS.items():
        try:
            doc = json.loads((data_dir / name).read_text(encoding="utf-8"))
            result = adapter(doc, as_of)
            findings.extend(result)
            status[name] = {"status": "evaluated", "findings": len(result)}
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
            status[name] = {"status": "unavailable_or_invalid", "reason": type(exc).__name__}
    if energy_path is not None:
        try:
            energy = json.loads(energy_path.read_text(encoding="utf-8"))
            extra, coverage = scan_energy(energy, as_of)
            findings.extend(extra)
            status.update({"energy:"+k:v for k,v in coverage.items()})
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
            status["energy"] = {"status":"unavailable_or_invalid","reason":type(exc).__name__}
    else:
        status["energy"] = {"status":"not_supplied"}
    issuers = []
    if issuer_path is not None:
        try:
            records = json.loads(issuer_path.read_text(encoding="utf-8"))
            if not isinstance(records,list) or len({r["symbol"] for r in records}) != len(records):
                raise ValueError("invalid or duplicate issuer records")
            for record in records:
                try:
                    issuers.append(evaluate_issuer(record,as_of))
                    status["issuer:"+record["symbol"]]={"status":"evaluated","valuationStatus":"price_input_required"}
                except (ValueError,KeyError,TypeError,AttributeError,OverflowError) as exc:
                    status["issuer:"+record["symbol"]]={"status":"unavailable_or_invalid","reason":type(exc).__name__}
        except (OSError,ValueError,KeyError,TypeError,AttributeError,OverflowError) as exc:
            status["issuerEvidence"]={"status":"unavailable_or_invalid","reason":type(exc).__name__}
    else:
        status["issuerEvidence"]={"status":"not_supplied"}
    return {"schemaVersion": 1, "asOf": as_of.isoformat(), "publication": "private_review_only",
            "coverage": status, "findings": sorted(findings, key=lambda f: f["id"]), "issuerResearch":issuers,
            "researchConnections":research_context(issuers,findings)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--energy-file", type=Path, help="Local authorized Energy snapshot; no remote acquisition")
    parser.add_argument("--issuer-file", type=Path, help="Local issuer evidence registry")
    parser.add_argument("--as-of", required=True, type=day)
    args = parser.parse_args()
    print(json.dumps(scan(args.data_dir, args.as_of, args.energy_file, args.issuer_file), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
