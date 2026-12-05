"""H124 immutable exact H123 metadata, source and normalized objects."""
import argparse,hashlib,json
from datetime import datetime
from pathlib import Path
from housing_completions_h123 import SOURCES,select,normalize
RECEIPTS={
"FI":(3840,"baf053f6e75728a8e2043e6d4c938b3540a1d50642714a611d0037786c9c994f","014d75314bd9c61f811140980b47ccf4a05ca7fae8c9bdb512f59271021dc328","9028de407935b434832642d3d1cc7cebcca9da3e731790d6b8421861da38ceb8"),
"NO":(1680,"fcf48d79cd5b458162ab68a0cd3e87de75420fc06f81fe132d3424006bb7da65","163ed57dde30f135071c6d0b1b0dd8311409769d1ac719ef03b04b9fc2830634","5d64472c2df750cc6d3d851878bd05d441bc70f06869bf5fdcce75648d94d248"),
"SE":(128,"52ff4af00bb13b700dd98612d9c0136c906233cb014535c64f2f5c3d34a4bd1e","5b0433c9f1d48bb665c6c40985e8a1c4773e75a59b16cf9789837ffcf6639594","717ca5590983c37774c9ec3a405fa997bffdef6bdff949452f3b2087a701199b")}
KINDS=("metadata","source","normalized")
def sha(raw):return hashlib.sha256(raw).hexdigest()
def load(root):
    objects=[]
    for country,(count,*digests) in RECEIPTS.items():
        raws=[(root/country/f"h123-{country}-{kind}.json").read_bytes() for kind in KINDS]
        if any(not 0<len(raw)<=8*1024*1024 or sha(raw)!=digest for raw,digest in zip(raws,digests,strict=True)):raise ValueError("exact artifact hash or size mismatch "+country)
        meta,source,d=map(json.loads,raws)
        query,scope,labels=select(country,meta)
        rows,missing=normalize(source,scope,labels)
        stamp=datetime.fromisoformat(d["retrievedAt"])
        if stamp.tzinfo is None or stamp.date().isoformat()!="2026-12-05":raise ValueError("retrieval date")
        url,source_url,description,_=SOURCES[country]
        expected={"schemaVersion":1,"country":country,"sourceUrl":source_url,"apiUrl":url,"sourceTitle":meta["title"],"scope":description,"query":query,"labels":labels,"retrievedAt":d["retrievedAt"],"metadataSha256":digests[0],"sourceSha256":digests[1],"publication":"private_review_only","rows":rows,"observationCount":len(rows),"missingCells":missing}
        if d!=expected or len(rows)!=count or missing!=0:raise ValueError("re-normalization mismatch "+country)
        objects.extend((country,kind,count,raw) for kind,raw in zip(KINDS,raws,strict=True))
    return objects
def archive(client,objects,verified_put):
    for country,kind,count,raw in objects:
        ident="housing-completions-h123-"+country.lower();digest=sha(raw)
        key=f"official-statistics/v1/{ident}/{kind}/{digest}.json"
        status=verified_put(client,raw,key,{"dataset":ident,"artifactkind":kind,"publicpublication":"false"},"application/json")
        yield {"dataset":ident,"kind":kind,"records":count,"bytes":len(raw),"sha256":digest,"storageStatus":status,"readbackVerified":True,"publicPublication":False}
def main():
    p=argparse.ArgumentParser();p.add_argument("root",type=Path);p.add_argument("--archive",action="store_true");a=p.parse_args()
    objects=load(a.root)
    for country,kind,count,raw in objects:print("H124_VALIDATED "+json.dumps({"country":country,"kind":kind,"records":count,"sha256":sha(raw)}),flush=True)
    if not a.archive:return
    import os,boto3
    from botocore.config import Config
    from private_r2_archive import configuration
    from private_observation_archive import verified_put
    account=configuration(os.environ,smoke_only=True)
    client=boto3.client("s3",endpoint_url=f"https://{account}.r2.cloudflarestorage.com",region_name="auto",aws_access_key_id=os.environ["STOCKWATCH_R2_ACCESS_KEY_ID"],aws_secret_access_key=os.environ["STOCKWATCH_R2_SECRET_ACCESS_KEY"],config=Config(signature_version="s3v4",connect_timeout=15,read_timeout=60,retries={"max_attempts":3,"mode":"standard"}))
    for row in archive(client,objects,verified_put):print("H124_ARCHIVE "+json.dumps(row),flush=True)
if __name__=="__main__":main()
