"""Research connections and comparable equipment scenarios, never causal claims."""
import math

RULES = {
    "EQNR": {
        "prefixes": ("gas:",),
        "hypothesis": "European gas availability may influence realized gas prices; test against benchmarks, contract terms and production.",
        "counterEvidence": "Weather, LNG supply, demand, hedges and outages can dominate; storage level is not a gas price.",
        "nextEvidence": ["seasonal gas storage baseline","European gas benchmark","realized gas price","production and outages","next quarterly earnings"],
    },
    "DNORD": {
        "prefixes": ("usda:",),
        "hypothesis": "Grain-route cost pressure may be relevant to dry cargo market research; compare with segment realized rates and charter exposure.",
        "counterEvidence": "Route cost indices are not company earnings, spot charter rates or tanker earnings; vessel sales and charter costs matter.",
        "nextEvidence": ["segment realized earnings","charter coverage and costs","vessel asset values","next quarterly earnings"],
    },
}


def research_context(issuers, findings):
    output=[]
    for issuer in issuers:
        symbol=issuer["symbol"]
        rule=RULES.get(symbol)
        if not rule:
            continue
        links=[{"findingId":f["id"],"series":f["series"],"date":f["date"]}
               for f in findings if f["series"].startswith(rule["prefixes"])]
        output.append({"symbol":symbol,"issuerSource":issuer["sourceUrl"],
                       "relatedFindings":links,"relationshipStatus":"research_hypothesis",
                       "hypothesis":rule["hypothesis"],"counterEvidence":rule["counterEvidence"],
                       "nextEvidence":rule["nextEvidence"],"outcomeStatus":"not_measured",
                       "publication":"private_review_only"})
    return output


def equipment_scenario(*, efficient, baseline, production, operating_days,
                       tariff, currency, rating_unit, cohort_source, cohort_comparable):
    """Equal production scenario; inputs must be explicitly supplied, not inferred."""
    vals=(efficient,baseline,production,operating_days,tariff)
    if any(type(v) not in (int,float) or not math.isfinite(v) for v in vals):
        raise ValueError("finite numeric inputs required")
    if not (0<efficient<=baseline and production>0 and 0<operating_days<=366 and tariff>=0):
        raise ValueError("invalid operating scenario")
    if rating_unit!="kWh/100lb" or cohort_comparable is not True:
        raise ValueError("comparable ratings required")
    if not isinstance(cohort_source,str) or not cohort_source.strip() or currency not in ("NOK","SEK","DKK","EUR","USD"):
        raise ValueError("source and scenario currency required")
    delta=(baseline-efficient)*production/100*operating_days
    money=delta*tariff
    if not math.isfinite(delta) or not math.isfinite(money):
        raise ValueError("invalid computed scenario")
    return {"annualEnergyDifferenceKWh":round(delta,4),"annualCostDifference":round(money,4),
            "currency":currency,"cohortSource":cohort_source,"publication":"private_review_only",
            "notice":"Equal production scenario, not measured annual savings; excludes capex, maintenance and tariffs not supplied."}
