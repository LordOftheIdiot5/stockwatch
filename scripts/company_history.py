"""Reindex already public references on every Pages build. Keep raw stories at source."""
from collections import defaultdict
from datetime import date
import json
from urllib.parse import urlsplit


def archive(data, directory):
    groups = {}
    for c in directory['companies']:
        for key in c['listingIds'] or [c['id']]:
            if key in groups:
                raise ValueError('ambiguous issuer history')
            groups[key] = c['id']
    seen, periods = set(), defaultdict(lambda: defaultdict(int))

    def include(key, stamp, url):
        if key not in groups or not isinstance(url, str) or not isinstance(stamp, str):
            return
        try:
            u = urlsplit(url)
            if u.scheme != 'https' or not u.hostname or u.username or u.password:
                return
            month = str(date.fromisoformat(stamp[:10]))[:7]
        except ValueError:
            return
        token = (groups[key], url)
        if token not in seen:
            periods[groups[key]][month] += 1
            seen.add(token)

    for folder in ('news-store','news-universe'):
        for p in sorted((data / folder).glob('????-??.json')):
            for x in json.loads(p.read_text(encoding='utf8'))['items']:
                if (x.get('identityTier') in ('issuer_verified','named_reference') and
                        not any(x.get(k) for k in ('routine','duplicate','duplicateOf'))):
                    include(x.get('ticker'), x.get('published'), x.get('url'))
    for f in ('reviewed','latest'):
        p = data / ('unlisted-news-' + f + '-n41.json')
        for x in json.loads(p.read_text(encoding='utf8'))['items']:
            if f == 'reviewed' or (x.get('tier') == 'named reference' and
                                   str(x.get('url')).startswith('https://news.google.com/rss/articles/')):
                include('unlisted:'+str(x.get('company')), x.get('date'), x.get('url'))
    return {'schema':1, 'generation':directory['generation'], 'payloadHash':directory['payloadHash'],
            'periods':{c['id']:dict(sorted(periods[c['id']].items())) for c in directory['companies']}}


def publish(out):
    data = out / 'data'
    directory = json.loads((data / 'company-directory-v1.json').read_text(encoding='utf8'))
    reg = json.loads((data / 'onboarding-registry.json').read_text(encoding='utf8'))
    if (directory['generation'] != reg['generation'] or directory['payloadHash'] != reg['payloadHash']
            or directory['coverage'] != reg['companyCoverage'] or len(directory['companies']) != directory['coverage']['total']):
        raise ValueError('company directory out of sync')
    path = data / 'company-history-v1.json'
    from company_arrivals import published, read_receipts
    result = archive(data, directory)
    result["addedAt"] = published(read_receipts(), reg, directory)
    path.write_text(json.dumps(result,sort_keys=True,separators=(',',':'))+'\n',encoding='utf8')
