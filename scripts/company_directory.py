"""One browsable company per reviewed group, preserving exact security routes."""
import json
from urllib.parse import quote
from company_coverage import coverage, read
from sync_onboarding_registry import listed_row


# Public exchange notice 688789 applies only to the Oslo security.
# The signed issuer kind, grouping and historical identifiers remain unchanged.
def attach_listing_events(rows, securities):
    key = 'registry:XOSL:BBG000QBN055'
    record = securities.get(key) or {}
    issuers = [r for r in rows.values() if key in r['listingIds']]
    if (len(issuers) != 1 or issuers[0]['kind'] != 'listed'
            or record.get('mic') != 'XOSL' or record.get('figi') != 'BBG000QBN055'
            or record.get('name') != 'AKVA GROUP ASA'
            or record.get('isin') not in (None, 'NO0003097503')):
        raise ValueError('review Oslo listing notice against current identity')
    issuers[0]['listingEvents'] = [dict(
        listingId=key, status='delisted', mic='XOSL', effective='2026-12-15',
        lastTradingDay='2026-12-14', source='https://newsweb.oslobors.no/message/688789')]


def project(snapshot, watch, profiles):
    totals = coverage(snapshot, watch, profiles)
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
    for row in rows.values():
        labels = [*row['aliases'], row['isin'], securities.get(row['id'], {}).get('figi')]
        row['aliases'] = list(dict.fromkeys(x for x in labels if x and x != row['name']))
    if (len(rows) != totals['total'] or sorted(m for r in rows.values() for m in r['members']) != sorted(active)
            or sum(r['kind']=='listed' for r in rows.values()) != totals['listed']):
        raise ValueError('incomplete projection')
    attach_listing_events(rows, securities)
    return dict(schema=1, generation=snapshot['generation'], payloadHash=snapshot['payloadHash'],
                coverage=totals, companies=sorted(rows.values(), key=lambda r:r['id']),
                listingEventsVersion=1)


def main(argv=None):
    """Rebuild data/company-directory-v1.json from the committed registry snapshot, watchlist, unlisted
    profiles and listing coverage. The scan runs this after the listing coverage refresh, so an upstream
    identity change (for example a FIGI withdrawn by OpenFIGI) updates the directory instead of leaving it
    out of step with coverage. Fails closed: on any inconsistency nothing is written."""
    import argparse, sys
    from pathlib import Path
    from sync_onboarding_registry import write_json
    a = argparse.ArgumentParser(); a.add_argument('--write', action='store_true'); args = a.parse_args(argv)
    root = Path(__file__).resolve().parents[1]
    load = lambda n: json.loads((root / n).read_text(encoding='utf-8'))
    try:
        directory = project(load('data/onboarding-registry.json'), load('watchlist.json'),
                            load('data/unlisted-news-reviewed-n41.json'))
    except (ValueError, OSError, TypeError, KeyError) as error:
        print(f'Company directory needs review ({type(error).__name__}); kept the published file', file=sys.stderr)
        return 1
    out = root / 'data' / 'company-directory-v1.json'
    same = out.exists() and json.loads(out.read_text(encoding='utf-8')) == directory
    print('Company directory unchanged' if same else 'Company directory updated' if args.write else 'Company directory differs')
    if args.write and not same:
        write_json(out, directory)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
