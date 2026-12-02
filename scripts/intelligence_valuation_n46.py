"""Research-only issuer evidence. No automatic fair-value or trade ranking."""
from datetime import date
import math


def number(v):
    if type(v) not in (int,float) or not math.isfinite(v):
        raise ValueError("invalid numeric input")
    return v


def evaluate_issuer(record, as_of):
    published=date.fromisoformat(record["published"])
    period=date.fromisoformat(record["periodEnd"])
    if not period<=published<=as_of or (as_of-period).days>150:
        raise ValueError("stale or future disclosure")
    if record.get("evidenceStatus")!="issuer_reported" or not record["sourceUrl"].startswith("https://"):
        raise ValueError("issuer source required")
    facts=record["facts"]
    result={"issuer":record["issuer"],"symbol":record["symbol"],"periodEnd":record["periodEnd"],
            "published":record["published"],"sourceUrl":record["sourceUrl"],
            "publication":"private_review_only","valuationStatus":"price_input_required"}
    if record["model"]=="shipping_nav":
        nav=number(facts["navDkkPerShare"])
        low,high,gains=(number(facts[k]) for k in ("guidanceLowUsdM","guidanceHighUsdM","vesselSaleGainsUsdM"))
        if nav<=0 or not 0<=gains<=low<=high:
            raise ValueError("invalid guidance or NAV")
        result.update(navDkkPerShare=nav,guidanceExDisclosedVesselGainsUsdM=[low-gains,high-gains],
                      vesselGainsShareOfGuidanceMidpointPct=100*gains/((low+high)/2),
                      notice="Simple exclusion of disclosed gains, not normalized earnings or cash flow.")
    elif record["model"]=="energy_cashflow":
        operating,capex=(number(facts[k]) for k in ("operatingCashFlowAfterTaxUsdBn","totalCapexUsdBn"))
        if capex<0:
            raise ValueError("invalid capex")
        result.update(cashFlowLessTotalCapexUsdBn=round(operating-capex,4),
                      realizedEuropeanGasUsdPerMmbtu=number(facts["realizedEuropeanGasUsdPerMmbtu"]),
                      notice="Quarter cash-flow proxy, not company-defined FCF, trailing earnings or valuation.")
    else:
        raise ValueError("unsupported issuer model")
    return result
