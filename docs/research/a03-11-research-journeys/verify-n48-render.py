"""Isolated exact N48 renderer native check; not full briefing build or source acceptance."""
import hashlib,sys
from pathlib import Path
from html import escape
ROOT=Path(__file__).resolve().parents[3]
raw=(ROOT/"scripts/nordl_briefing_n48.py").read_text(encoding="utf-8")
start=raw.index("def render(d,")
source=raw[start:raw.index("\ndef main():",start)].encode()
assert hashlib.sha1(source).hexdigest()=="38237c04e3a4327ea1f004da798e826fd69af33a"
calls=[]
def mark(name):
    def f(x):
        calls.append(name)
        return '<section id="'+name+'"></section>'
    return f
ns={'escape':escape,'STOCKS':'https://example.invalid/stock','LEIVRO':'https://example.invalid/leivro','ENERGY':'https://example.invalid/nve','FREIGHT':'https://example.invalid/usda','LIVE_COVERAGE':'https://example.invalid/coverage','render_public_paths':mark('public-evidence-paths'),'render_graph_preview':mark('evidence-graph'),'render_price_recovery':mark('price-recovery'),'render_intelligence_coverage':mark('sentinel-crypto-coverage'),'render_us_grid':mark('us-grid'),'render_grid':mark('grid')}
exec(compile(source,"N48 exact renderer","exec"),ns)
d={'asOf':'2026-12-02','publication':'review_candidate_only','daily':{'stockwatch':None,'leivro':None,'sentinelCryptoCoverage':{'synthetic':'test only'}},'weekly':{'start':'2026-11-23','end':'2026-11-29','reservoirs':[],'freight':[{'route':'<test>','date':'2026-11-25','value':110,'changePct':None}],'stockwatch':'Unavailable','leivro':'Unavailable'},'unavailable':['stockwatch'],'themes':[{}]}
page=ns['render'](d)
checks={'daily_empty':'No eligible daily coverage metrics available' in page,'week_dates':'2026-11-23 to 2026-11-29' in page,'missing_baseline':'Unavailable — no comparable baseline' in page and 'Unavailable%' not in page,'escape':'&lt;test&gt;' in page,'accessible_nav':'aria-label="Briefing sections"' in page,'focusable_tables':page.count('tabindex="0" role="region"')==2,'review_private_helpers':all(x in calls for x in ('sentinel-crypto-coverage','price-recovery','evidence-graph'))}
calls.clear()
d['publication']='public_aggregate_noindex'
page=ns['render'](d)
checks['public_helper_denials']=all(x not in calls and ('id="'+x+'"') not in page for x in ('sentinel-crypto-coverage','price-recovery','evidence-graph'))
checks['public_noindex']='noindex' in page
d['weekly']['freight'][0]['changePct']=0
checks['real_zero_distinct']='>0%</td>' in ns['render'](d)
assert all(checks.values()),checks
print(sys.version.split()[0],checks,f'{sum(checks.values())}/{len(checks)} exact extracted renderer checks; synthetic inputs and stub helpers only')
