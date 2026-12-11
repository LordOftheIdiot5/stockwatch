"""Batch 4: actual metadata-only product discovery and indexed coverage."""
import functools
import http.server
import json
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]

def main():
 server=http.server.ThreadingHTTPServer(
  ('127.0.0.1',0),
  functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(ROOT)))
 threading.Thread(target=server.serve_forever,daemon=True).start()
 base=f'http://127.0.0.1:{server.server_port}/'
 views=[]
 try:
  with sync_playwright() as p:
   browser=p.chromium.launch(headless=True,args=['--no-sandbox'])
   try:
    for width in (375,1440):
     context=browser.new_context(viewport={'width':width,'height':900},
       accept_downloads=True,reduced_motion='reduce')
     try:
      page=context.new_page()
      errors=[];page.on('pageerror',lambda err:errors.append(str(err)))
      try:
       response=page.goto(base+'data-products-v2.html',wait_until='domcontentloaded',timeout=30000)
       assert response and response.status==200
       page.locator('#dpGrid .dp-product').first.wait_for(timeout=30000)
       assert page.locator('#dpGrid .dp-product').count()==8
       index=json.loads((ROOT/'data/research-index.json').read_text(encoding='utf-8'))
       rows=index['datasets']
       assert page.locator('#dpi-datasets').inner_text()==f"{len(rows):,}"
       assert page.locator('#dpi-records').inner_text()==f"{sum(r['records'] for r in rows if isinstance(r.get('records'),int) and r['records']>=0):,}"
       assert page.locator(".sw2-nav a").count()==32
       assert page.locator(".sw2-nav a[href='aviation-v2.html']").count()==1
       assert page.locator(".sw2-nav a[href='road-rail-v2.html']").count()==1
       assert page.locator(".sw2-nav a[href='medicine-v2.html']").count()==1
       assert page.locator('.sw2-nav a[aria-current=page]').get_attribute('href')=='data-products-v2.html'
       if width==375:
        page.locator('.sw2-menu').click()
        assert page.locator("#sw2-drawer a").count()==32
        assert page.locator("#sw2-drawer a[href='aviation-v2.html']").count()==1
        assert page.locator("#sw2-drawer a[href='road-rail-v2.html']").count()==1
        assert page.locator("#sw2-drawer a[href='medicine-v2.html']").count()==1
        page.locator('.sw2-menu').click()
       states=sorted({r['status'] for r in rows if r.get('status')})
       assert states
       state='stale' if 'stale' in states else next((s for s in states if s!='ok'),states[0])
       assert set(page.locator('#dpi-state option').evaluate_all("(xs)=>xs.map(x=>x.value)"))==set(states)|{''}
       page.locator('#dpi-state').select_option(state)
       visible=page.locator('#dpi-rows tr[data-state]')
       assert visible.count()==min(6 if width==375 else 12,sum(r['status']==state for r in rows))
       assert all(x==state for x in visible.evaluate_all("(xs)=>xs.map(x=>x.dataset.state)"))
       page.locator('#dpi-state').select_option('')
       page.locator('#dpi-query').fill('no-such-index-record-xyz')
       assert 'No matching dataset entries' in page.locator('#dpi-rows').inner_text()
       page.locator('#dpi-query').fill('')
       page.locator('#dpi-next').click()
       assert page.locator('#dpi-page').inner_text().startswith('7–' if width==375 else '13–')
       page.locator('#dpi-prev').click()
       assert page.get_by_text('Not launched',exact=True).count()==1
       assert page.get_by_text('Metadata only',exact=True).count()==1
       assert page.locator('.dp-path-actions .dp-request[href^="mailto:vidar@nordl.dev"]').count()==1
       assert page.locator('.dp-path-actions a[href="https://t.me/NordlOfficial"]').count()==1
       assert page.locator('#dpGrid a.dp-contact-link[href^="mailto:vidar@nordl.dev"]').count()==8
       assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+3'),(width,'overflow')
       assert not errors,(width,errors)
       # Metadata-only public catalogue: no bars, prices, API keys or records in export.
       with page.expect_download() as info:
        page.locator('#dpExport').click()
       download=info.value
       assert download.suggested_filename=='stockwatch-catalog-metadata.json'
       exported=json.loads(Path(download.path()).read_text(encoding='utf-8'))
       assert len(exported['products'])==8
       assert 'No underlying data' in exported['notice']
       assert all('records' not in p and 'history' not in p and 'apiKey' not in p
           for p in exported['products'])
       # One real catalog profile filters by terms and retains its source policy.
       page.locator('#dpQuery').fill('shipping')
       cards=page.locator('#dpGrid .dp-product')
       assert cards.count()==1,(width,cards.count())
       card=cards.first
       card.locator('details summary').click()
       assert card.locator('details').get_attribute('open') is not None
       schema=json.loads(card.locator('pre.dp-schema').inner_text())
       assert schema['datasetId']=='shipping'
       assert schema['apiAvailable'] is False
       assert schema['commercialRedistributionApproved'] is False
       assert schema['sampleRecords']==[]
       assert schema['latestObservationTime'] is None
       assert len(schema['fields'])>=1
       assert 'Source-specific' in schema['sourceRightsReview']
       href=card.locator('a.dp-contact-link').get_attribute('href')
       assert href.startswith('mailto:vidar@nordl.dev?subject=')
       assert 'shipping' in href.lower()
       with page.expect_download() as info:
        card.locator('button.dp-schema-export').click()
       schema_dl=json.loads(Path(info.value.path()).read_text(encoding='utf-8'))
       assert schema_dl==schema
       # Navigation and keyboard remain accessible with new UI.
       card.locator('a.dp-contact-link').focus()
       assert card.locator('a.dp-contact-link').evaluate('(a)=>a===document.activeElement')
       assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+3')
       assert not errors,(width,errors)
       out=ROOT/'workspace-previews';out.mkdir(exist_ok=True)
       page.locator('#dpQuery').fill('')
       page.evaluate('scrollTo(0,0)')
       page.screenshot(path=str(out/f'batch4-data-products-firstfold-{width}.png'),animations='disabled')
       page.screenshot(path=str(out/f'batch4-data-products-{width}.png'),full_page=True,animations='disabled')
       views.append({'width':width,'profiles':8,'schemaDownload':True,'noRawExport':True})
      finally:page.close()
     finally:context.close()
    fail=browser.new_page(viewport={'width':375,'height':900})
    fail.route('**/data/research-index.json',lambda r:r.abort())
    fail.goto(base+'data-products-v2.html')
    fail.wait_for_function("document.querySelector('#dpi-status').textContent.includes('unavailable')")
    assert fail.locator('#dpi-datasets').inner_text()=='—'
    fail.locator('#dpGrid .dp-product').first.wait_for()
    assert fail.locator('#dpGrid .dp-product').count()==8
    fail.close()
   finally:browser.close()
 finally:server.shutdown();server.server_close()
 print(json.dumps({'v115':'pass','views':views}))

if __name__=='__main__':main()
