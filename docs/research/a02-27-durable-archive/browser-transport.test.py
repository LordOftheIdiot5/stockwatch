"""Actual Chromium same-origin scratch transport; not A03 product UI acceptance."""
import json, os, pathlib, subprocess, sys
from playwright.sync_api import sync_playwright
runner=pathlib.Path(__file__).with_name('http-native.cjs')
p=subprocess.Popen(['node',str(runner),sys.argv[1]],env={**os.environ,'A0227_SERVE':'1'},stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
try:
    config=json.loads(p.stdout.readline())
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM_BIN','/usr/bin/chromium'),args=['--no-sandbox'])
        page=browser.new_page()
        page.goto(config['origin']+'/scratch')
        result=page.evaluate('''async c=>{
          const canon=x=>Array.isArray(x)?x.map(canon):x!==null&&typeof x==='object'?Object.fromEntries(Object.keys(x).sort().map(k=>[k,canon(x[k])])):x;
          const bytes=s=>Uint8Array.from(atob(s),v=>v.charCodeAt(0));
          const key=await crypto.subtle.importKey('spki',bytes(c.publicKey),{name:'Ed25519'},false,['verify']);
          const verify=o=>crypto.subtle.verify('Ed25519',key,bytes(o.signature),new TextEncoder().encode(JSON.stringify(canon(o.body))));
          const post=async csrf=>{const r=await fetch('/private/company-admission',{method:'POST',headers:{authorization:'Bearer '+c.token,'x-csrf-token':csrf,'content-type':'application/json'},body:JSON.stringify(c.input)});return {status:r.status,data:await r.json()}};
          const denied=await post('wrong'),first=await post(c.csrf),replay=await post(c.csrf),o=replay.data;
          const signature=await verify(o),projection=await verify(o.body.projection);const altered=structuredClone(o);altered.body.receipt.actor='tampered';
          return {denied:denied.status,first:first.status,replay:replay.status,signature,projection,tamperRejected:!(await verify(altered)),actor:o.body.receipt.actor,generation:o.body.receipt.generation,replayed:o.body.replayed,benchmark:o.body.projection.body.benchmarkCount};
        }''',config)
        assert result=={'denied':403,'first':409,'replay':200,'signature':True,'projection':True,'tamperRejected':True,'actor':'fictional-operator','generation':1,'replayed':True,'benchmark':521},result
        print('PASS Chromium actual same-origin HTTP, CSRF denial, postcommit retry, Ed25519 outcome and projection, tamper rejection')
        print(json.dumps({'chromium':browser.version,**result,'scope':'scratch transport only, not product UI'}))
        browser.close()
finally:
    p.terminate();p.wait(timeout=10)
