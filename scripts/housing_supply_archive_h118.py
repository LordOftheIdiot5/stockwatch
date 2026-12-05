"""H118 exact H117 artifact import; original and normalized byte readback."""
import argparse
import hashlib
import json
from pathlib import Path
from datetime import datetime
from housing_supply_h117 import normalize, MAX_BYTES

RECEIPTS = {
    "rents": ("6c018c0fd6296906354a96239f3bb12643b2987ff9a54ea8238a94faf0f942e1","a05f5622ede36bc291aff3262278b31ba77ebaf7eebcc060fb674f8926f757aa",5989,30),
    "permits": ("cfe2f5e0285788267deafff3bf28975b9d9d8d349a0b143d93b5cd5bdd37be49","503112784b7e485f4fb2c9b5761d653825b18134d9b438a167a60709db5c9599",1862,28),
}
def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def validate(name, source, snapshot):
    rawsha, snapsha, count, countries = RECEIPTS[name]
    if not 0<len(source)<=MAX_BYTES or not 0<len(snapshot)<=MAX_BYTES:
        raise ValueError("artifact size")
    if digest(source)!=rawsha or digest(snapshot)!=snapsha:
        raise ValueError("exact acquisition hash mismatch")
    expected=normalize(name,json.loads(source))
    actual=json.loads(snapshot)
    retrieved=actual.get("retrievedAt","")
    dt=datetime.fromisoformat(retrieved)
    if dt.tzinfo is None or dt.date().isoformat()!="2026-12-05":
        raise ValueError("retrieval timestamp")
    expected.update(sourceSha256=rawsha,retrievedAt=retrieved)
    if expected!=actual or actual["observationCount"]!=count or len(actual["series"])!=countries:
        raise ValueError("normalized source mismatch")
    return count

def load(root):
    result=[]
    for name in RECEIPTS:
        folder=root/name
        source=(folder/f"h117-{name}-source.json").read_bytes()
        snapshot=(folder/f"h117-{name}-normalized.json").read_bytes()
        count=validate(name,source,snapshot)
        for kind,raw in (("source",source),("normalized",snapshot)):
            result.append((name,kind,count,raw))
    return result

def archive(client, objects, verified_put):
    results=[]
    for name,kind,count,raw in objects:
        sha=digest(raw)
        ident="housing-"+name+"-h117"
        key=f"official-statistics/v1/{ident}/{kind}/{sha}.json"
        status=verified_put(client,raw,key,{"dataset":ident,"artifactkind":kind,"publicpublication":"false"},"application/json")
        results.append({"dataset":ident,"kind":kind,"records":count,"bytes":len(raw),"sha256":sha,"storageStatus":status,"readbackVerified":True,"publicPublication":False})
    return results

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("root",type=Path)
    parser.add_argument("--archive",action="store_true")
    args=parser.parse_args()
    objects=load(args.root)
    for name,kind,count,raw in objects:
        print("H118_VALIDATED "+json.dumps({"dataset":name,"kind":kind,"records":count,"sha256":digest(raw)}),flush=True)
    if not args.archive:
        return
    import os,boto3
    from botocore.config import Config
    from private_r2_archive import configuration
    from private_observation_archive import verified_put
    account=configuration(os.environ,smoke_only=True)
    client=boto3.client("s3",endpoint_url=f"https://{account}.r2.cloudflarestorage.com",region_name="auto",aws_access_key_id=os.environ["STOCKWATCH_R2_ACCESS_KEY_ID"],aws_secret_access_key=os.environ["STOCKWATCH_R2_SECRET_ACCESS_KEY"],config=Config(signature_version="s3v4",connect_timeout=15,read_timeout=60,retries={"max_attempts":3,"mode":"standard"}))
    for row in archive(client,objects,verified_put):
        print("H118_ARCHIVE "+json.dumps(row),flush=True)
if __name__=="__main__":
    main()
