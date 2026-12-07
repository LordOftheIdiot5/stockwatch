"""Read only public aggregate display status; never emit quote rows."""
import json,re
from datetime import datetime,timezone
from html.parser import HTMLParser
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from check_nasdaq_deploy import DISPLAY,verify_body
from live_coverage_readback_n51 import load
class Paragraphs(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.current=None;self.paragraphs=[]
    def handle_starttag(self,tag,attrs):
        if tag=="p":self.current=[]
    def handle_data(self,data):
        if self.current is not None:self.current.append(data)
    def handle_endtag(self,tag):
        if tag=="p" and self.current is not None:
            self.paragraphs.append(" ".join("".join(self.current).split()));self.current=None
def stamp(value):
    try:
        x=datetime.fromisoformat(value.replace("Z","+00:00"))
        if x.tzinfo is None:return None
        return x.isoformat()
    except ValueError:return None
def parse(body,code):
    n=verify_body(code,body);p=Paragraphs();p.feed(body)
    status=[x for x in p.paragraphs if x.startswith(("Collector paused","Cloud refresh verified","Cloud refresh not yet verified"))]
    if len(status)!=1:raise ValueError("Nasdaq health paragraph")
    a=status[0];target=re.search(r"(\d+) collection targets",a)
    attempt=re.search(r"last cloud attempt (\S+)$",a)
    age=re.search(r"(\d+) min since snapshot check",a)
    return {"http":code,"eligible":n,"state":a.split(" · ")[0],"targets":int(target[1]) if target else None,"snapshotAgeMinutes":int(age[1]) if age else None,"attemptAt":stamp(attempt[1]) if attempt else None}
def read_nasdaq():
    url=DISPLAY+"/"
    try:r=urlopen(Request(url,headers={"User-Agent":"Stockwatch deployment verifier","Cache-Control":"no-cache"}),timeout=15)
    except HTTPError as exc:r=exc
    with r:
        if r.geturl()!=url:raise ValueError("display redirect")
        raw=r.read(1024*1024+1)
        if len(raw)>1024*1024:raise ValueError("display bound")
        return parse(raw.decode(),r.code)
def main():
    state=read_nasdaq()
    coverage,_=load()
    print("SOURCE_HEALTH "+json.dumps({"checkedAt":datetime.now(timezone.utc).isoformat(),"nasdaq":state,"coverage":coverage}))
if __name__=="__main__":main()
