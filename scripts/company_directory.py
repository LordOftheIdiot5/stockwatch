"""One browsable company per reviewed group, preserving exact security routes."""
import json
from urllib.parse import quote
from company_coverage import coverage, read, configured_transitions
from sync_onboarding_registry import listed_row


def project(snapshot, watch, profiles, *, reviewed_transitions=None):
    reviewed_transitions = tuple(configured_transitions(watch) if reviewed_transitions is None else reviewed_transitions)
    totals = coverage(snapshot, watch, profiles, reviewed_transitions=reviewed_transitions)
    if totals != snapshot['companyCoverage']:
        raise ValueError('inconsistent signed generation or counts')
    active = {r['id']: r for r in snapshot['added'] if r['status'] == 'enabled'}
    links = {r['existing']: r['registry'] for r in snapshot['links']}
    groups = {r['alias']: r['anchor'] for r in json.loads(read('scripts/reviewed-share-classes.json'))}
    securities = {r['id']: r for f in ('listing-coverage-v1', 'grid-listing-expansion-v1')
                  for r in json.loads(read(f'data/{f}.json'))['records']}
    for r in snapshot['listingRevision']['rows']:
        securities[r['id']].update(r)
    for r in watch['tickers']:
        if r.get('onboarding'):
            expected = listed_row(active[r['onboarding']])
            if any(r.get(k) != expected[k] for k in ('ticker','isin','mic','name','sector')):
                raise ValueError('security projection drift')
            securities[r['ticker']] = r
    # Replace only the active directory projection, never the baseline records.
    historical = {}
    for transition in reviewed_transitions:
        old, new = transition["previousTicker"], transition["ticker"]
        if old in links or any(r["id"] == old for r in snapshot["listingRevision"]["rows"]):
            raise ValueError("transition requires signed link revision")
        previous = securities.pop(old)
        current = next(r for r in watch["tickers"] if r["ticker"] == new)
        securities[new] = current.copy()
        historical[new] = dict(ticker=old, isin=transition["previousIsin"],
                               figi=previous.get("figi"),
                               effectiveDate=transition["effectiveDate"],
                               historyPolicy=transition["historyPolicy"])
    rows = {}

    def add(key, data, kind, listing_ids):
        member = data.get('onboarding') or links.get(key)
        signed = active.get(member, {})
        if signed and signed['kind'] != kind:
            raise ValueError('cross-kind link')
        aliases = data.get('aliases') or []
        name = signed.get('name') or data.get('name') or (aliases and aliases[0])
        ident = 'unlisted:' + key if kind == 'unlisted' else key
        if not name or ident in rows:
            raise ValueError('empty name or duplicate profile')
        rows[ident] = dict(id=ident, name=name, kind=kind, listingIds=listing_ids,
                           members=[member] if member else [],
                           profile='company-preview.html?id=' + quote(ident, safe=''),
                           aliases=[*aliases, data.get('name'), signed.get('symbol')],
                           **{k: signed.get(k) or data.get(k) for k in ('country','sector','mic','isin')})

    for key, data in securities.items():
        if key not in groups:
            add(key, data, 'listed', [key])
    for alias, anchor in groups.items():
        rows[anchor]['listingIds'].append(alias)
        rows[anchor]['aliases'].extend([securities[alias].get(k) for k in ('name','isin','figi')])
        if alias in links:
            rows[anchor]['members'].append(links[alias])
    for data in profiles['companies']:
        add(data['id'], data, 'unlisted', [])
    for key, previous in historical.items():
        rows[key]['previousSecurity'] = previous
        rows[key]['selectionAliases'] = [previous['ticker']]
    for row in rows.values():
        labels = [*row['aliases'], row['isin'], securities.get(row['id'], {}).get('figi')]
        row['aliases'] = list(dict.fromkeys(x for x in labels if x and x != row['name']))
    if (len(rows) != totals['total'] or sorted(m for r in rows.values() for m in r['members']) != sorted(active)
            or sum(r['kind']=='listed' for r in rows.values()) != totals['listed']):
        raise ValueError('incomplete projection')
    return dict(schema=1, generation=snapshot['generation'], payloadHash=snapshot['payloadHash'],
                coverage=totals, companies=sorted(rows.values(), key=lambda r:r['id']))
