"""Build a research register from exact retained public benchmark fixtures, not prices."""
import csv
import hashlib
import io
import json
from pathlib import Path

PINS = {
 'data/listing-coverage-v1.json':'a5de7d0d6513ffed101432a2a4b2f1f8673329c4',
 'data/grid-listing-expansion-v1.json':'ac6eb3431c4f3bdd53e288329204232ee34bb6ad',
 'data/oslo-source-identities-n59c.json':'325c2e7f51f9403c9d3b61fe60c503e14e5dfbae',
 'docs/research/snapshots/securities-lifecycle-pilot-2026-12-10.json':'ddbd7217b04468c6565a803494e09d798aee4890',
 'docs/research/snapshots/securities-splits-review-2026-12-10.json':'c342b81f969117ad3f5f811e23759eb390fb13ed',
 'docs/research/snapshots/securities-other-actions-2026-12-10.json':'88f6d99ea9f8d55eafde212eabae8baf73c43b5e',
 'docs/research/snapshots/securities-lifecycle-supplement-r2-2026-12-10.json':'9ae3ba236b34547389c078cbd3845bb72be70e3f',
 'docs/research/snapshots/securities-accounting-continuity-a01-08-2026-12-10.json':'fa992ef8aedc62fa845e241ce47a44f6026c17e9',
}
AUTH = dict(productionAuthorized=False, adjustmentAuthorized=False, valuationAuthorized=False, collectionAuthorized=False)


def blob(b):
    return hashlib.sha1(('blob '+str(len(b))+'\0').encode()+b).hexdigest()


def build(root, intake):
    raw={p:(Path(root)/p).read_bytes() for p in PINS}
    if any(blob(b)!=PINS[p] for p,b in raw.items()): raise ValueError('input blob mismatch')
    docs={p:json.loads(b) for p,b in raw.items()}
    paths=list(PINS); original,expansion=(docs[p]['records'] for p in paths[:2])
    ids=[r['id'] for r in original+expansion]
    if len(original)!=500 or len(expansion)!=21 or len(set(ids))!=521: raise ValueError('cohorts')
    refs={i:[] for i in ids}; overlay={r['listingId']:r for r in docs[paths[2]]['records']}
    for p in paths[3:7]:
        for e in docs[p]['events']:
            refs[e['listingId']].append(dict(path=p,blob=PINS[p],eventId=e.get('id',e.get('eventId'))))
    for r in docs[paths[7]]['records']:
        for e in r['events']:
            refs[r['listingId']].append(dict(path=paths[7],blob=PINS[paths[7]],eventId=e['id']))
    seen=set(); events=[]
    for r in csv.DictReader(io.StringIO(intake.decode('utf-8')),delimiter='\t'):
        if None in r or any(v is None for v in r.values()) or r['listingId'] not in refs or r['eventId'] in seen or not r['eventId'] or not r['source'].startswith('https://'): raise ValueError('intake row')
        seen.add(r['eventId']); r['sources']=r.pop('source').split(';'); r['preIsin']=r['preIsin'] or None; r['postIsin']=r['postIsin'] or None
        r.update(AUTH); events.append(r); refs[r['listingId']].append(dict(intakeEventId=r['eventId']))
    rows=[]
    for cohort,rs in (('original',original),('expansion',expansion)):
        for r in rs:
            i=r['id']; o=overlay.get(i)
            rows.append(dict(listingId=i,cohort=cohort,name=r['name'],registryMic=r['mic'],reviewedOverlayMic=o['mic'] if o else None,inventoryIsin=r.get('isin'),overlayIsin=o['isin'] if o else None,identityStatus='inventory_or_overlay_reference_not_recertified' if r.get('isin') or o else 'inventory_isin_missing',evidenceStatus='partial_event_evidence' if refs[i] else 'unreviewed_no_matched_evidence',completeInterval=None,checkedSourceWindow=None,eventRefs=refs[i]))
    return dict(scope='research_only',windowRequested=['2025-01-01','2026-12-10'],reviewDate='2026-12-10',inputGitBlobs=PINS,intakeGitBlob=blob(intake),authorization=AUTH,events=events,rows=rows)


if __name__=='__main__':
    import sys
    result=build(sys.argv[1],Path(sys.argv[2]).read_bytes())
    Path(sys.argv[3]).write_text(json.dumps(result,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf-8')
