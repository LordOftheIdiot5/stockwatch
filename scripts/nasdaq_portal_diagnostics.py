"""Independent Nasdaq portal diagnostics. No quote values, archive or publication."""
import json,re
from html.parser import HTMLParser
from urllib.error import HTTPError,URLError
from datetime import datetime,timezone
from time import sleep
from nasdaq_nordic_identity_bridge import retry_read
from nasdaq_private_csv_probe import fetch_exact,MAX_BYTES
from delayed_exchange import NAS_PORTALS,nasdaq_links

PORTALS={
    "nordic_post":NAS_PORTALS["nordic"],
    "nordic_pre":"https://tradereports.nasdaq.com/shares/trade-reports/pre-trade",
    "baltic_post":NAS_PORTALS["baltic"],
}
class ReportAnchors(HTMLParser):
    def __init__(self):
        super().__init__();self.report_like=0
    def handle_starttag(self,tag,attrs):
        if tag=="a" and re.search(r"(?:pretrade|posttrade|\.csv)",dict(attrs).get("href","") or "",re.I):
            self.report_like+=1

def probe(fetch=fetch_exact,pause=sleep):
    results={}
    for name,url in PORTALS.items():
        try:
            raw=retry_read(url,MAX_BYTES,fetch,pause)
            html=raw.decode("utf-8",errors="strict")
            a=ReportAnchors();a.feed(html)
            expected={"nordic_post":"Post-Trade Reports for Nordic Equity","nordic_pre":"Pre-Trade Reports for Nordic Equity","baltic_post":"Trade Reports for Baltic Equity"}[name]
            if expected not in html:
                results[name]={"status":"unexpected_page","reportLikeAnchors":a.report_like}
                continue
            links=nasdaq_links(raw,"nordic" if name=="nordic_post" else "baltic") if name!="nordic_pre" else []
            results[name]={"status":"report_links_observed" if a.report_like else "no_report_links_observed",
                           "reportLikeAnchors":a.report_like,"recognizedPostTradeLinks":len(links)}
        except HTTPError as exc:
            results[name]={"status":"http_error","httpStatus":exc.code}
            if exc.code in (401,403,429):break
        except (URLError,TimeoutError,ConnectionError,OSError,ValueError) as exc:
            results[name]={"status":"unavailable","errorType":type(exc).__name__}
        pause(1)
    return {"checkedAt":datetime.now(timezone.utc).isoformat(),"portals":results,
            "publicPublication":False,"retentionEnabled":False,"tradeFilesDownloaded":0}

if __name__=="__main__":
    print("NASDAQ_PORTAL_DIAGNOSTICS "+json.dumps(probe(),sort_keys=True),flush=True)
