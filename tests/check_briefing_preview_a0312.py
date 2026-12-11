"""Native preview receipt check. No upload or publication."""
import hashlib,json,sys
from pathlib import Path
p=Path(sys.argv[1]);r=json.loads((p/'review-receipt.json').read_bytes())
assert r['scope']=='review_candidate_only' and r['publicationAuthorized'] is False
assert [e['kind'] for e in r['editions']]==['daily','weekly']
for e in r['editions']:
 for ext,v in e['files'].items():
  raw=(p/v['name']).read_bytes()
  assert len(raw)==v['bytes'] and hashlib.sha256(raw).hexdigest()==v['sha256']
  if ext=='pdf':assert raw.startswith(b'%PDF-') and v['mime']=='application/pdf'
  elif ext=='html':assert b'noindex,nofollow' in raw and b'Review preview' in raw
  else:assert json.loads(raw)['publication']=='review_candidate_only'
 assert e['files']['json']['sha256']==e['projectionSHA256']
print('A03-12 6 preview file SHA256/length checks and review-only scope passed')
