"""One-shot private archive for exact CC0 USGS yearbook release files.

No recurring source downloads, no market-data entitlements, no public output.
Commit receipt only after every original object has passed remote readback.
"""
import hashlib
import json
import os
from mineral_yearbook_tables_h94 import get_file,inspect_csv
from mineral_yearbooks_h94 import fetch_catalog,review
from private_observation_archive import verified_put
from private_r2_archive import storage_configuration

RELEASES={
 "2019":{"doi":"https://doi.org/10.5066/P13HTKV3","files":{
  "2019_MYBviii_Table1_08-21-2025.csv":("58ff0356973d6e7859d1ce13dbd8174cbb673a4cf72761cfbfcec41d7117d4b9",4970),
  "2019_MYBviii_table1_08-21-2025.xml":("fd1ec66129523f9327e5fb79fc385c60874a2dd284298479c530bd190d577cb0",None)}},
 "2024":{"doi":"https://doi.org/10.5066/P1KEQASH","files":{
  "2024MYBv3_Production_table.csv":("a7e8e80bbac49c40182e03055495340f1478d488a251d203deafd481ddb7ee27",18855),
  "2024MYBv3_Facilities_table.csv":("2d6848d75544feca715843a47a031f593bd3310c1cff865deb967486b901f10b",14752),
  "2024_MYBv3_metadata.xml":("734ba58ac0450991553b1b9b942823009b7f22247c9dcf89e39461b6a130b46e",None)}}}
def validate(raw,digest,rows):
    if not 0<len(raw)<=8*1024*1024 or hashlib.sha256(raw).hexdigest()!=digest:
        raise ValueError("unexpected source vintage")
    if rows is not None and inspect_csv(raw)["rows"]!=rows:
        raise ValueError("row receipt mismatch")

def acquire():
    objects=[]
    for year,release in RELEASES.items():
        doc,_=fetch_catalog(year)
        descriptors={f["name"]:f for f in review(doc,year)["files"]}
        for name,(digest,rows) in release["files"].items():
            raw=get_file(year,descriptors[name]);validate(raw,digest,rows)
            objects.append((year,name,raw))
    return objects

def archive(client,objects,put=verified_put):
    # All source files must be validated before any remote mutation.
    expected={(year,name) for year,release in RELEASES.items() for name in release["files"]}
    if len(objects)!=len(expected) or {(year,name) for year,name,_ in objects}!=expected:
        raise ValueError("incomplete or duplicated source set")
    for year,name,raw in objects:
        validate(raw,*RELEASES[year]["files"][name])
    receipts=[]
    for year,name,raw in objects:
        digest,rows=RELEASES[year]["files"][name]
        key=f"official-statistics/v1/usgs-yearbook/{year}/objects/{digest}/{name}"
        mime="text/csv" if name.endswith(".csv") else "application/xml"
        state=put(client,raw,key,{"dataset":"usgs-yearbook","vintage":year,"publicpublication":"false","license":"CC0-1.0"},mime)
        receipt={"year":year,"name":name,"doi":RELEASES[year]["doi"],"license":"CC0-1.0","sha256":digest,"bytes":len(raw),"sourceRows":rows,"objectKey":key,"readbackVerified":True}
        receipts.append(receipt)
        print("H95_YEARBOOK_ARCHIVE "+json.dumps({**receipt,"storageStatus":state},ensure_ascii=True),flush=True)
    manifest={"schemaVersion":1,"source":"USGS International Minerals Yearbook","files":sorted(receipts,key=lambda r:(r["year"],r["name"])),"publicPublication":False}
    payload=(json.dumps(manifest,sort_keys=True,separators=(",",":"),ensure_ascii=True)+"\n").encode()
    digest=hashlib.sha256(payload).hexdigest()
    key=f"official-statistics/v1/usgs-yearbook/manifests/{digest}.json"
    state=put(client,payload,key,{"dataset":"usgs-yearbook","publicpublication":"false"},"application/json")
    return {"files":len(receipts),"manifestSha256":digest,"manifestKey":key,"storageStatus":state,"readbackVerified":True,"publicPublication":False}

def main():
    import boto3
    from botocore.config import Config
    account=storage_configuration(os.environ)
    client=boto3.client("s3",endpoint_url=f"https://{account}.r2.cloudflarestorage.com",region_name="auto",aws_access_key_id=os.environ["STOCKWATCH_R2_ACCESS_KEY_ID"],aws_secret_access_key=os.environ["STOCKWATCH_R2_SECRET_ACCESS_KEY"],config=Config(signature_version="s3v4",connect_timeout=15,read_timeout=90,retries={"max_attempts":3,"mode":"standard"}))
    print("H95_YEARBOOK_MANIFEST "+json.dumps(archive(client,acquire())),flush=True)
if __name__=="__main__":main()
