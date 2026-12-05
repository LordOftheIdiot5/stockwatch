"""H121: exact private archive and review of acquired Eurostat income/overburden data."""
import argparse,hashlib,json
from datetime import datetime
from pathlib import Path
from housing_income_h120 import normalize, SOURCES, MAX_BYTES
RECEIPTS={
"income":("cdbf52fc6f8ed721182634b6bd0f12e8c9d06dbd8204ecf709ef8a228d2f2f6f","bf0e499fc2ff89fe25293c000084fc230fe48d79d0f2f91f71652560e1c220bb",483),
"overburden":("94fa7d6983a7fa850ef4b11b122eb0f82c2ba1b436a216a39598118c18cacab2","c831b0b9b673ddd1010100645a1402cd3b41f2b6dc87685f40ae82bf5c4bec6c",482)}
def sha(raw):return hashlib.sha256(raw).hexdigest()
def load(root):
    objects=[]
    for name,(rawsha,snapsha,count) in RECEIPTS.items():
        src=(root/name/f"h120-{name}-source.json").read_bytes()
        snap=(root/name/f"h120-{name}-normalized.json").read_bytes()
        if not 0<len(src)<=MAX_BYTES or not 0<len(snap)<=MAX_BYTES or sha(src)!=rawsha or sha(snap)!=snapsha:raise ValueError("exact acquisition hash or size mismatch")
        d=json.loads(snap);filters=SOURCES[name][1][0]
        expected=normalize(name,filters,json.loads(src))
        stamp=datetime.fromisoformat(d["retrievedAt"])
        if stamp.tzinfo is None or stamp.date().isoformat()!="2026-12-05":raise ValueError("retrieval date")
        from urllib.parse import urlencode
        from housing_income_h120 import BASE,COUNTRIES
        url=BASE+SOURCES[name][0]+"?"+urlencode([("lang","en"),("sinceTimePeriod","2010")]+list(filters.items())+[("geo",g) for g in sorted(COUNTRIES)])
        expected.update(sourceUrl=url,sourceSha256=rawsha,retrievedAt=d["retrievedAt"])
        if expected!=d or d["observationCount"]!=count or len(d["series"])!=31:raise ValueError("exact normalization mismatch")
        objects.extend([(name,"source",count,src),(name,"normalized",count,snap)])
    return objects
def archive(client,objects,verified_put):
    for name,kind,count,raw in objects:
        ident="housing-"+name+"-h120";digest=sha(raw)
        key=f"official-statistics/v1/{ident}/{kind}/{digest}.json"
        status=verified_put(client,raw,key,{"dataset":ident,"artifactkind":kind,"publicpublication":"false"},"application/json")
        yield {"dataset":ident,"kind":kind,"records":count,"bytes":len(raw),"sha256":digest,"storageStatus":status,"readbackVerified":True,"publicPublication":False}
def main():
    p=argparse.ArgumentParser();p.add_argument("root",type=Path);p.add_argument("--archive",action="store_true");a=p.parse_args()
    objects=load(a.root)
    for name,kind,count,raw in objects:print("H121_VALIDATED "+json.dumps({"dataset":name,"kind":kind,"records":count,"sha256":sha(raw)}),flush=True)
    if not a.archive:return
    import os,boto3
    from botocore.config import Config
    from private_r2_archive import configuration
    from private_observation_archive import verified_put
    account=configuration(os.environ,smoke_only=True)
    client=boto3.client("s3",endpoint_url=f"https://{account}.r2.cloudflarestorage.com",region_name="auto",aws_access_key_id=os.environ["STOCKWATCH_R2_ACCESS_KEY_ID"],aws_secret_access_key=os.environ["STOCKWATCH_R2_SECRET_ACCESS_KEY"],config=Config(signature_version="s3v4",connect_timeout=15,read_timeout=60,retries={"max_attempts":3,"mode":"standard"}))
    for row in archive(client,objects,verified_put):print("H121_ARCHIVE "+json.dumps(row),flush=True)
if __name__=="__main__":main()
