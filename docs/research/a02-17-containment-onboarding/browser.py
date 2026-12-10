"""Offline prototype UI harness, not Stockwatch production UI acceptance."""
import json, subprocess
from pathlib import Path
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parent
p=json.loads(subprocess.check_output(['node','--input-type=module','-e',"import {pilot} from './pilot.mjs'; console.log(JSON.stringify(pilot()))"],cwd=root))
html='''<!doctype html><meta name="viewport" content="width=device-width, initial-scale=1"><style>body{font:16px system-ui;margin:16px}article{border:1px solid #aaa;padding:12px;margin:12px 0}li{overflow-wrap:anywhere}button:disabled{opacity:.55}</style><main><h1>Research admission review</h1><p>Unavailable is not zero. No execution authorized.</p></main><script>const p=PAYLOAD;for(const x of p.proposals){const a=document.createElement('article');const h=document.createElement('h2');h.textContent=x.id;a.append(h);const ul=document.createElement('ul');for(const s of x.slots){const l=document.createElement('li');l.textContent=s.kind+': '+(s.availability==='not_applicable'?'Not applicable':'Requires review');ul.append(l)}a.append(ul);const b=document.createElement('button');b.textContent='Execute';b.disabled=!x.executionAuthorized;a.append(b);document.querySelector('main').append(a)}</script>'''.replace('PAYLOAD',json.dumps(p).replace('<','\\u003c'))
with sync_playwright() as w:
    b=w.chromium.launch(executable_path='/usr/bin/chromium',args=['--no-sandbox','--disable-dev-shm-usage'])
    for name,width,height in [('desktop',1440,900),('mobile',390,844)]:
        page=b.new_page(viewport={'width':width,'height':height},is_mobile=name=='mobile',device_scale_factor=1,has_touch=name=='mobile');page.route('**/*',lambda route:route.abort());page.set_content(html);assert page.locator('article').count()==5;assert page.locator('li').count()==65;assert page.get_by_text('Not applicable',exact=False).count()==8;assert page.locator('button:disabled').count()==5;assert page.evaluate('document.documentElement.scrollWidth <= innerWidth');print(f'{name}: 5 entities, 65 slots, 8 not applicable, 5 disabled execution controls, no horizontal overflow; PASS prototype only');page.close()
    b.close()
