"""Report actual retained historical coverage, not theoretical feed availability."""
from pathlib import Path
from datetime import datetime, timezone,date
import json,math
if __package__:
    from . import import_licensed_history as licensed, import_reference_prices as ref
else:
    import import_licensed_history as licensed, import_reference_prices as ref
ROOT=Path(__file__).resolve().parents[1]
OUT="data/history-coverage.json"
def load(p):
    try:return json.loads(p.read_text(encoding="utf-8"))
    except (OSError,ValueError):return {}
def validday(x):
    try:
        v=date.fromisoformat(x)
        return v<=datetime.now(timezone.utc).date() and len(x)==10
    except (TypeError,ValueError):return False
def summary(dates):
    return {"observations":len(dates),"first":min(dates,default=None),"last":max(dates,default=None)}
def num(v):return type(v) in (float,int) and math.isfinite(v) and v>0
def reference_index(root):
    """Match the separate reference importer's index, without opening paths from it."""
    path = root/ref.OUT
    if not path.exists():
        return {}, {}
    records = licensed.strict_json(path)['records']
    if not isinstance(records, list):
        raise ValueError('Invalid reference records')
    index = {}
    for row in records:
        listing = row['listingId']
        if not licensed.clean(listing) or listing in index:
            raise ValueError('Ambiguous reference index')
        index[listing] = row
    return index, ref.allowed(root) if index else {}


def verify_reference(path, doc, bars, index, allowed):
    listing = doc['listingId']
    if (listing not in allowed or doc['mic'] != allowed[listing]
            or path.stem != ref.key(listing) or doc['priceType'] != 'end_of_day'
            or not licensed.clean(doc.get('providerSymbol'))):
        raise ValueError('Invalid reference listing')
    row = index[listing]
    licensed.rights(row, 'source', reference=True)
    if licensed.adjustment_basis(row) != licensed.adjustment_basis(doc):
        raise ValueError('Reference basis mismatch')
    for key in (*licensed.SECURITY, 'currency', 'source', 'sourceUrl', 'licenseReference',
                'publicDisplayPermitted', 'redistributionPermitted', 'rawRedistributionPermitted',
                'priceType', 'validFrom', 'validThrough'):
        if doc.get(key) != row.get(key):
            raise ValueError('Reference metadata mismatch')
    dates = sorted(bars)
    last = bars[dates[-1]]['close']
    previous = dates[-2] if len(dates) > 1 else None
    change = round(100*(last/bars[previous]['close']-1),6) if previous else None
    expected = dict(historyPath='data/licensed-reference-history/'+path.name,
                    observations=len(dates), firstDate=dates[0], lastDate=dates[-1],
                    close=last, previousDate=previous, changePct=change)
    if any(k not in row or isinstance(row[k],bool) or row[k] != v for k,v in expected.items()):
        raise ValueError('Reference summary mismatch')


def retained(root, reference=False):
    """Report only complete, consistent series. A held file contributes no dates or links."""
    folder = root/'data'/('licensed-reference-history' if reference else 'history')
    entries, dates = [], []
    held = display = 0
    by_basis = {basis:0 for basis in licensed.BASIS}
    invalid = (ValueError, KeyError, TypeError, OSError, OverflowError, RecursionError)
    index, allowed, universe = {}, {}, {}
    try:
        if reference:
            index, allowed = reference_index(root)
        else:
            universe = licensed.equity_universe(root)
    except invalid:
        held += 1
    found = set()
    for path in sorted(folder.glob('*.json')):
        try:
            doc = licensed.strict_json(path)
            raw = licensed.rights(doc, 'source', reference=reference)
            basis = licensed.adjustment_basis(doc)
            if not reference and (doc.get('ticker') != path.stem or path.stem not in universe):
                raise ValueError('Unmatched security')
            identity = licensed.security(doc, universe.get(path.stem, ()))
            bars = licensed.checked_bars(doc['bars'], {**doc,**identity})
            if reference:
                verify_reference(path, doc, bars, index, allowed)
                found.add(doc['listingId'])
                if not raw:
                    # Display permission is not a licence to redistribute raw records.
                    display += 1
                    continue
            item = {key:doc[key] for key in ('source','currency','adjusted')}
            if reference:
                item['listingId'] = doc['listingId']
            else:
                item.update(ticker=path.stem, sourceUrl=doc['sourceUrl'], licenseReference=doc['licenseReference'])
            for key in ('mic','isin'):
                if key in identity:
                    item[key] = identity[key]
            entries.append(dict(item, adjustmentBasis=basis, **summary(bars)))
            by_basis[basis] += 1
            dates.extend(bars)
        except invalid:
            held += 1
    missing = len(set(index)-found) if reference else len(set(universe)-{x['ticker'] for x in entries})
    status = ('partial' if held or missing and reference else 'available') if entries else (
        'withheld' if held else 'display_only' if display else 'missing')
    return dict(series=len(entries), details=entries, status=status, byAdjustmentBasis=by_basis,
                validationIssues=held, unmatched=missing, displayOnlySeries=display, **summary(dates),
                notice='Retained dated observations only. Dates are not certified exchange sessions. '
                       'No observations means unavailable, not a zero price.')


def build(root=ROOT):
    data=root/"data"
    equity = retained(root)
    references = retained(root, reference=True)
    spreads=load(data/"spread-observations.json")
    ratios=[];pairs=0
    for key,points in spreads.get("pairs",{}).items():
        dates={x["date"] for x in points if isinstance(x,dict) and validday(x.get("date")) and num(x.get("value"))}
        if dates:pairs+=1;ratios.extend(dates)
    news=load(data/"news-store/index.json");months=news.get("months",[])
    first=[x["first"] for x in months if isinstance(x.get("first"),str) and x.get("count",0)>0]
    last=[x["last"] for x in months if isinstance(x.get("last"),str) and x.get("count",0)>0]
    mapping=load(data/"research-coverage.json").get("records",[])
    directory=load(data/"instrument-directory.json").get("records",[])
    audit={"generated":datetime.now(timezone.utc).isoformat(),"licensedEquityHistory":equity,"licensedReferenceHistory":references,"dailyABIndicators":{"series":pairs,**summary(ratios),"notice":"One observed ratio per UTC scan day, not reconstructed OHLCV; commercial rights need review."},"newsMetadata":{"records":news.get("total",0),"first":min(first,default=None),"last":max(last,default=None),"notice":"Source-linked metadata, not full publisher articles."},"instrumentReference":{"venueRecords":len(directory),"researchTargets":len(mapping),"currentCandidates":sum(r.get("mappingStatus")=="candidate" for r in mapping),"observedMappingChanges":sum(len(r.get("mappingHistory",[])) for r in mapping)}}
    (root/OUT).write_text(json.dumps(audit,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    return audit
if __name__=="__main__":print(json.dumps(build(),ensure_ascii=False))
