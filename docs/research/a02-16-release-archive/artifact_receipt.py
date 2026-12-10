"""Offline complete byte parity receipt. Never requests remote or publishes."""
import hashlib, json, re, argparse
from pathlib import Path
from esef_publication_hold import PATH, held_bytes

def git_blob(raw): return hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
def sha(raw): return hashlib.sha256(raw).hexdigest()

def file_at(root,rel):
    p=Path(rel)
    if p.is_absolute() or '..' in p.parts or p.as_posix()!=rel or not p.parts: raise ValueError('unsafe path')
    q=root/p
    if not q.is_file() or any(x.is_symlink() for x in (q,*q.parents) if x!=root and root in x.parents): raise ValueError('missing or unsafe file')
    return q

def verify(root,out,inventory,manifest):
    root,out=Path(root).resolve(),Path(out).resolve()
    if root==out or root in out.parents or out in root.parents: raise ValueError('nonisolated artifact')
    paths=set(manifest['files']); patterns=[re.compile(x) for x in manifest['patterns']]
    for folder in ('data/news-store','data/sec-companyfacts','data/news-universe'):
        d=root/folder
        if d.is_symlink(): raise ValueError('symlink directory')
        if d.is_dir(): paths.update(p.relative_to(root).as_posix() for p in d.iterdir() if any(r.fullmatch(p.relative_to(root).as_posix()) for r in patterns))
    expected={x['path']:x for x in inventory['expectedPaths']}
    if len(expected)!=len(inventory['expectedPaths']) or set(expected)!=paths: raise ValueError('inventory drift')
    emitted=list(out.rglob('*'))
    if any(p.is_symlink() for p in emitted): raise ValueError('artifact symlink')
    if {p.relative_to(out).as_posix() for p in emitted if p.is_file()}!=paths|{'.nojekyll'}: raise ValueError('output set drift')
    if (out/'.nojekyll').read_bytes()!=b'': raise ValueError('unexpected marker')
    receipts=[]
    for rel in sorted(paths):
        row=expected[rel]; raw=file_at(root,rel).read_bytes(); actual=file_at(out,rel).read_bytes()
        if git_blob(raw)!=row['sourceBlob'] or row['mode']!='100644': raise ValueError('source blob/mode pin mismatch: '+rel)
        projected=held_bytes(raw) if rel==PATH else raw
        if actual!=projected: raise ValueError('artifact byte mismatch: '+rel)
        receipts.append(dict(path=rel,sourceBlob=row['sourceBlob'],sourceSHA256=sha(raw),emittedSHA256=sha(actual),bytes=len(actual),projection='held' if rel==PATH else 'byte_copy'))
    return dict(scope='offline_artifact_parity',files=len(receipts),generatedMarkerSHA256=sha(b''),receipts=receipts,productionAuthorized=False)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--inventory',type=Path,required=True);p.add_argument('--manifest',type=Path,required=True);a=p.parse_args()
    print(json.dumps(verify(a.root,a.out,json.loads(a.inventory.read_text()),json.loads(a.manifest.read_text())),sort_keys=True))
