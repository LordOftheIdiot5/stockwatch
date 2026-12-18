"""Review-only corporate-action transition validation; no I/O or mutation."""
from datetime import date
from urllib.parse import urlsplit

def validate_transition(row):
    required = ("ticker", "isin", "previousTicker", "previousIsin",
                "effectiveDate", "historyPolicy", "corporateActionSource")
    if any(not isinstance(row.get(k), str) or not row[k].strip() for k in required):
        raise ValueError("incomplete transition")
    if row["ticker"] == row["previousTicker"] or row["isin"] == row["previousIsin"]:
        raise ValueError("expected distinct predecessor and successor securities")
    if row["historyPolicy"] != "separate_predecessor_security":
        raise ValueError("unsafe history policy")
    if date.fromisoformat(row["effectiveDate"]).isoformat() != row["effectiveDate"]:
        raise ValueError("invalid effective date")
    u = urlsplit(row["corporateActionSource"])
    if u.scheme != "https" or not u.hostname or u.username or u.password:
        raise ValueError("invalid evidence URL")
    return dict(row)

def selection_aliases(rows, active_ids):
    """Resolve company selections only; never use for prices or ownership joins."""
    aliases = {}
    active = set(active_ids)
    for raw in rows:
        row = validate_transition(raw)
        old, new = row["previousTicker"], row["ticker"]
        if old in aliases or old in active or new not in active:
            raise ValueError("ambiguous or inactive transition")
        aliases[old] = new
    return aliases
