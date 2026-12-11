"""Bounded operator-only extension to CF01 health; no entrypoint, writes or schedule."""
import base64, hashlib, hmac, json, re, subprocess, time
from datetime import datetime, timezone

LIMIT=65536
TARGET='nordl-private-research-index'

def canonical(x):
    return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode('ascii')

def digest(x): return hashlib.sha256(canonical(x)).hexdigest()
def exact(x,keys): return type(x) is dict and set(x)==set(keys.split())
def hexn(x,n=64): return isinstance(x,str) and re.fullmatch('[a-f0-9]{%d}'%n,x) is not None
def integer(x,lo,hi): return type(x) is int and lo<=x<=hi
def day(x):
    try: return isinstance(x,str) and datetime.strptime(x,'%Y-%m-%d').date().isoformat()==x
    except ValueError: return False

def utc(x):
    if not isinstance(x,str) or not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|\+00:00)',x): raise ValueError('timestamp')
    return datetime.fromisoformat(x.replace('Z','+00:00'))

def auth(raw,signature,key,expected):
    # Verify raw bytes using the existing Node runtime, never a key carried in the manifest.
    if type(raw) is not bytes or not 0<len(raw)<=LIMIT or not hexn(expected) or hashlib.sha256(raw).hexdigest()!=expected: raise ValueError('signed input bound or digest')
    if type(signature) is not str or len(signature)!=88 or type(key) is not str or len(key)!=60: raise ValueError('signature shape')
    p=subprocess.run(['node','-e',"const c=require('node:crypto'),x=JSON.parse(require('node:fs').readFileSync(0,'utf8'));const k=c.createPublicKey({key:Buffer.from(x.key,'base64'),format:'der',type:'spki'});if(k.asymmetricKeyType!=='ed25519'||!c.verify(null,Buffer.from(x.raw,'base64'),k,Buffer.from(x.sig,'base64')))process.exit(1)"],input=canonical({'raw':base64.b64encode(raw).decode(),'sig':signature,'key':key}),capture_output=True,timeout=5)
    if p.returncode: raise ValueError('signature invalid')
    b=json.loads(raw)
    if canonical(b)!=raw: raise ValueError('noncanonical or duplicate JSON')
    return b

def source_pin(p):
    return exact(p,'commit path blob') and hexn(p['commit'],40) and hexn(p['blob'],40) and isinstance(p['path'],str) and len(p['path'])<=240 and re.fullmatch(r'(?:data|scripts|\.github/workflows)/[A-Za-z0-9_./-]+',p['path']) and all(s not in ('','.','..') for s in p['path'].split('/'))

def git_blob(root,p):
    if not source_pin(p): raise ValueError('source pin')
    def git(*args):
        v=subprocess.run(['git','-C',str(root),*args],capture_output=True,text=True,timeout=5,check=True).stdout.strip()
        if len(v)>100: raise ValueError('git result bound')
        return v
    if git('cat-file','-t',p['commit'])!='commit': raise ValueError('source commit')
    ref=p['commit']+':'+p['path']
    return git('cat-file','-t',ref)=='blob' and git('rev-parse','--verify',ref)==p['blob']

def manifest(raw,sig,key,expected,allowed,now):
    m=auth(raw,sig,key,expected)
    if not exact(m,'scope target targetDigest witnessDigest cutoff pageSize entries readScope publicationAuthorized mutationAuthorized') or m['scope']!='cf01_approved_receipt_review_v1' or m['target']!=TARGET or not hexn(m['targetDigest']) or not hexn(m['witnessDigest']) or utc(m['cutoff'])>now or not integer(m['pageSize'],1,2) or m['readScope'] not in ('scratch_only','owner_authorized_read_only') or m['publicationAuthorized'] is not False or m['mutationAuthorized'] is not False or type(m['entries']) is not list or not 1<=len(m['entries'])<=16: raise ValueError('manifest scope')
    seen=set();runs=set()
    for e in m['entries']:
        if not exact(e,'receiptSha checkedAt revision runId attempt rowCount selections') or not hexn(e['receiptSha']) or e['receiptSha'] in seen or not hexn(e['revision'],40) or utc(e['checkedAt'])>utc(m['cutoff']) or not isinstance(e['runId'],str) or not re.fullmatch(r'[1-9][0-9]{0,20}',e['runId']) or not isinstance(e['attempt'],str) or not re.fullmatch(r'[1-9][0-9]{0,5}',e['attempt']) or (e['runId'],e['attempt']) in runs or not integer(e['rowCount'],1,64) or type(e['selections']) is not list or not 1<=len(e['selections'])<=16: raise ValueError('receipt identity')
        seen.add(e['receiptSha']);runs.add((e['runId'],e['attempt']));selected=set()
        for s in e['selections']:
            if not exact(s,'dataset partition source') or type(s['dataset']) is not str or s['dataset'] not in allowed or s['dataset']=='scanner-observations' or not (s['partition']=='' or day(s['partition'])) or (s['dataset'],s['partition']) in selected or not (s['source'] is None or source_pin(s['source'])): raise ValueError('dataset scope')
            selected.add((s['dataset'],s['partition']))
    return m

def witness(m,read_witness,key,now):
    raw,sig=read_witness()
    w=auth(raw,sig,key,m['witnessDigest'])
    if not exact(w,'scope targetDigest anchorReceiptSha epoch issuedAt validUntil quiesced') or w['scope']!='cf01_review_window_v1' or w['targetDigest']!=m['targetDigest'] or not hexn(w['anchorReceiptSha']) or not hexn(w['epoch']) or w['quiesced'] is not True or not utc(w['issuedAt'])<=utc(m['cutoff'])<=now<=utc(w['validUntil']) or (utc(w['validUntil'])-utc(w['issuedAt'])).total_seconds()>900: raise ValueError('window witness')
    return w

def cursor_mac(body,key):return hmac.new(key,canonical(body),hashlib.sha256).hexdigest()

def reconcile_page(raw,sig,*,manifest_key,manifest_digest,witness_key,read_witness,cursor_key,cursor,allowed,bind,clock=lambda:datetime.now(timezone.utc)):
    if type(cursor_key) is not bytes or len(cursor_key)<32 or manifest_key==witness_key: raise ValueError('independent authority')
    started=time.monotonic();now=clock();m=manifest(raw,sig,manifest_key,manifest_digest,allowed,now)
    def bounded(fn,*a):
        if time.monotonic()-started>60: raise TimeoutError('page deadline')
        result=fn(*a)
        if time.monotonic()-started>60: raise TimeoutError('page deadline')
        return result
    w=bounded(witness,m,read_witness,witness_key,now);offset=0;chain='0'*64
    if cursor is not None:
        if not exact(cursor,'body mac') or not exact(cursor['body'],'manifestDigest witnessDigest offset chain') or not isinstance(cursor['mac'],str) or not hmac.compare_digest(cursor_mac(cursor['body'],cursor_key),cursor['mac']): raise ValueError('checkpoint authentication')
        c=cursor['body'];offset=c['offset'];chain=c['chain']
        if c['manifestDigest']!=manifest_digest or c['witnessDigest']!=m['witnessDigest'] or not integer(offset,1,len(m['entries'])-1) or offset%m['pageSize'] or not hexn(chain): raise ValueError('checkpoint binding')
    # Only after signed manifest, window and cursor verification may bindings resolve.
    b=bounded(bind,m)
    if b['targetDigest']!=m['targetDigest']: raise ValueError('target mismatch')
    def anchor():
        if bounded(b['anchor'])!=w['anchorReceiptSha']: raise ValueError('current receipt changed')
    anchor();rows=[]
    for e in m['entries'][offset:offset+m['pageSize']]:
        k='archive-verification/v1/'+e['checkedAt'][:10]+'/'+e['receiptSha']+'.json'
        out={'receiptSha':e['receiptSha'],'status':'unknown','datasetRows':None,'selections':[],'independentObjectReadback':False,'independentBackupRestore':False}
        try:
            rr=bounded(b['receipt'],k)
            if rr is None:out['status']='receipt_missing';rows.append(out);continue
            if type(rr) is not bytes or not 0<len(rr)<=LIMIT or hashlib.sha256(rr).hexdigest()!=e['receiptSha']: raise ValueError('receipt bytes')
            p=bounded(b['plan'],k,rr)
            if p['run'][:5]!=[e['receiptSha'],e['runId'],e['attempt'],e['revision'],e['checkedAt']] or len(p['rows'])!=e['rowCount']:raise ValueError('receipt provenance or count')
            ix={(r[1],r[2]):r for r in p['rows']}
            for s in e['selections']:
                r=ix.get((s['dataset'],s['partition']))
                if r is None:raise ValueError('partition absent')
                sp=s['source'];verified=None if sp is None else bounded(b['source'],sp)
                if verified is False:raise ValueError('source commit/blob mismatch')
                if verified is not None and verified is not True:raise ValueError('source resolver result')
                out['selections'].append({'dataset':r[1],'partition':r[2],'records':r[5],'observations':r[6],'series':r[7],'receiptObjectHashPresent':r[9] is not None,'sourceGitVerified':verified,'objectReadbackIndependent':False})
            out['datasetRows']=len(p['rows']);out['status']='receipt_index_verified' if bounded(b['readback'],p) else 'receipt_index_pending'
        except ValueError:out.update(status='integrity_mismatch',datasetRows=None,selections=[])
        except TimeoutError:raise
        except (OSError,subprocess.SubprocessError):out.update(status='unknown',datasetRows=None,selections=[])
        rows.append(out)
    anchor();bounded(witness,m,read_witness,witness_key,clock())
    next_offset=offset+len(rows);chain=digest({'prior':chain,'offset':offset,'rows':rows});c={'manifestDigest':manifest_digest,'witnessDigest':m['witnessDigest'],'offset':next_offset,'chain':chain}
    return {'scope':'cf01_receipt_metadata_review','rows':rows,'complete':next_offset==len(m['entries']),'chain':chain,'nextCheckpoint':None if next_offset==len(m['entries']) else {'body':c,'mac':cursor_mac(c,cursor_key)},'consistency':'signed_window_and_current_anchor_rechecked_not_snapshot_isolation','productionD1Written':False,'publicPublication':False,'accountUsageVerified':False}
