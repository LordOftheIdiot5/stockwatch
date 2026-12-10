"""Global ESEF amount hold; no financial claims or private input in output."""
import json, hashlib
from datetime import date

def hold(doc):
    if not isinstance(doc,dict) or doc.get('schemaVersion')!=1 or doc.get('dataset')!='esef-annual-fundamentals' or not isinstance(doc.get('companies'),list):
        raise ValueError('unknown ESEF envelope')
    asof=doc.get('asOf')
    if not isinstance(asof,str) or date.fromisoformat(asof).isoformat()!=asof: raise ValueError('invalid asOf')
    return {'schemaVersion':1,'dataset':'esef-annual-fundamentals','asOf':asof,'source':'https://filings.xbrl.org/','notice':'ESEF annual figures temporarily withheld pending primary-statement, accounting-unit and issuer verification. No figures available is not zero.','companies':[],'coverage':{'companies':0,'listings':0,'storedIssuers':0,'periodEndYears':{}},'publicationStatus':'held_pending_primary_verification'}

def held_bytes(raw):
    return (json.dumps(hold(json.loads(raw)),ensure_ascii=False,indent=1)+'\n').encode()

BASES={'scripts/esef_public_fundamentals.py':'6cffa7374c1ba8ce075c9f018d6b92cb00ad272f','scripts/build_public_pages_v122.py':'e7abf8222c49ca7417c471358fd22d620baf0ee0'}
def git_blob(raw): return hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
def patch(path,raw):
    """Return proposed source bytes only; never writes checkout or runs either entry point."""
    if path not in BASES or git_blob(raw)!=BASES[path]: raise ValueError('base identity mismatch')
    s=raw.decode(); old='\n    changed = write_if_changed(doc)'; new='\n    from esef_publication_hold import hold\n    doc = hold(doc)\n    changed = write_if_changed(doc)'
    if path.endswith('build_public_pages_v122.py'):
        old='        shutil.copyfile(root / rel,dest)'; new='        if rel == "data/fundamentals-esef-v1.json":\n            from esef_publication_hold import held_bytes\n            dest.write_bytes(held_bytes((root / rel).read_bytes()))\n        else:\n            shutil.copyfile(root / rel,dest)'
    if s.count(old)!=1: raise ValueError('patch boundary mismatch')
    return s.replace(old,new).encode()
