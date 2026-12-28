"""Direct prior-day Aquis EU Nordic trade acquisition; review-only until rights and schema acceptance.
No browser, no provider key, no raw/price logging, no publication or storage.
"""
import argparse, csv, io, json, os, re
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta, date
from decimal import Decimal
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlsplit
from exchange_identity import valid_isin
from nasdaq_official_csv import amount

ROOT=Path(__file__).resolve().parents[1]
URL="https://aquis-public-files.s3.eu-west-2.amazonaws.com/market_data/previous/EU_OTH_posttrd_previous.txt"
EU_FILES={"OTH":URL,"ENXT":"https://aquis-public-files.s3.eu-west-2.amazonaws.com/market_data/previous/EU_ENXT_posttrd_previous.txt","XET":"https://aquis-public-files.s3.eu-west-2.amazonaws.com/market_data/previous/EU_XET_posttrd_previous.txt"}
EU_SPLIT_MICS={"OTH":{"XSTO","XCSE","XHEL","XOSL"},"ENXT":{"XPAR","XAMS","XBRU","XLIS","XDUB"},"XET":{"XETR","XWBO"}}
MAX_BYTES=256*1024*1024
MAX_ROWS=2000000
CCY={"XSTO":"SEK","XCSE":"DKK","XHEL":"EUR","XOSL":"NOK","XETR":"EUR","XWBO":"EUR","XPAR":"EUR","XAMS":"EUR","XBRU":"EUR","XLIS":"EUR","XDUB":"EUR"}
EXEC={"AQEU","AQEA","AQED"}
ALIASES={
    "trade":("tradingdateandtime","tradingdatetime","tradetime","tradedatetime"),
    "isin":("instrumentidentificationcode","isin","mifidinstrumentsid","mifidinstrumentid"),
    "price":("price","tradeprice","mifidprice"),
    "currency":("pricecurrency","currency","mifidcurrency"),
    "quantity":("quantity","size","tradequantity","mifidquantity"),
    "venue":("venueofexecution","executionvenue","venue","mic"),
    "publication":("publicationdateandtime","publicationdatetime","publicationtime"),
    "id":("transactionidentificationcode","transactionid","tradeid","tradeuniqueidentifier"),
    "flags":("flags","tradeflags","mmtflags"),
    "notation":("pricenotation",),
    "missing":("missingprice",),
    "system":("tradingsystem",),
}
REQUIRED=("trade","isin","price","currency","quantity","venue","publication","id","flags")
def clean(s):return s.strip().strip("\\\"\'").strip()
def norm(s):return re.sub(r"[^a-z0-9]","",clean(s).lower())
def stamp(s):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?Z",s):raise ValueError("UTC timestamp")
    return datetime.fromisoformat(s.replace("Z","+00:00"))
def schema(line):
    candidates=[]
    for delim in (",",";","|","\t"):
        try:header=next(csv.reader([line],delimiter=delim,strict=False,skipinitialspace=True))
        except csv.Error:continue
        keys=[norm(x) for x in header]
        if len(set(keys))!=len(keys):continue
        mapping={}
        for name,aliases in ALIASES.items():
            cols=[i for i,k in enumerate(keys) if k in aliases]
            if len(cols)==1:mapping[name]=cols[0]
            elif len(cols)>1:break
        else:
            if all(x in mapping for x in REQUIRED):candidates.append((delim,len(header),mapping))
    if len(candidates)!=1:raise ValueError("unrecognized Aquis trade header")
    return candidates[0]
def targets(inventory,fixed,private=None):
    known={r["id"]:r for r in inventory}
    if len(known)!=len(inventory):raise ValueError("duplicate inventory")
    by_id={}
    for r in inventory:
        mic=r.get("mic")
        if mic in CCY and valid_isin(r.get("isin") or ""):
            by_id[r["id"]]={"listingId":r["id"],"mic":mic,"isin":r["isin"],"currency":CCY[mic]}
    for r in [*fixed,*(private or [])]:
        ident=r["listingId"];row=known.get(ident);mic=r["mic"]
        if not row or row.get("mic")!=mic or mic not in CCY or r.get("currency")!=CCY[mic] or not valid_isin(r["isin"]):continue
        if row.get("isin") and row["isin"]!=r["isin"]:raise ValueError("inventory ISIN conflict")
        if ident in by_id and any(by_id[ident][k]!=r[k] for k in ("mic","isin","currency")):raise ValueError("mapping conflict")
        by_id[ident]={k:r[k] for k in ("listingId","mic","isin","currency")}
    pairs=defaultdict(list)
    for r in by_id.values():pairs[(r["isin"],r["currency"])].append(r)
    return {k:v[0] for k,v in pairs.items() if len(v)==1},known
def acquire(url=URL):
    if url not in EU_FILES.values():raise ValueError("unapproved source URL")
    req=Request(url,headers={"User-Agent":"Nordl daily regulatory-data source validation (+https://nordl.dev/)","Accept-Encoding":"identity"})
    with urlopen(req,timeout=40) as response:
        if response.status!=200 or response.geturl()!=url:raise ValueError("unexpected source response")
        raw=response.read(MAX_BYTES+1)
    if not 0<len(raw)<=MAX_BYTES:raise ValueError("source size")
    return raw
def select(raw,mapping,known,now):
    if now.tzinfo is None or now.utcoffset()!=timedelta(0) or not 0<len(raw)<=MAX_BYTES:raise ValueError("input scope")
    text=io.StringIO(raw.decode("utf-8-sig"),newline="")
    first=text.readline()
    delim,width,idx=schema(first)
    def get(row,k):return clean(row[idx[k]]) if k in idx else ""
    grouped=defaultdict(list); blocked=set(); seen={}; counts=Counter(); dates=Counter(); venue_counts=Counter()
    for n,row in enumerate(csv.reader(text,delimiter=delim,strict=True,skipinitialspace=True),1):
        if n>MAX_ROWS:raise ValueError("row limit")
        if not row:continue
        if len(row)!=width:raise ValueError("row width")
        counts["rows"]+=1
        isin,ccy,venue=get(row,"isin"),get(row,"currency"),get(row,"venue")
        if venue not in EXEC:continue
        venue_counts[venue]+=1
        key=(isin,ccy);target=mapping.get(key)
        try:
            trade,pub=stamp(get(row,"trade")),stamp(get(row,"publication"))
            if not trade<=pub<=now-timedelta(minutes=15) or not 1<=(now.date()-trade.date()).days<=7:
                raise ValueError("not previous session")
        except ValueError:
            counts["bad_date"]+=1
            if target:blocked.add(key)
            continue
        dates[str(trade.date())]+=1
        if not target:continue
        counts["matchedRows"]+=1
        flags=get(row,"flags")
        # No guessing of unknown flag schemes or correction semantics.
        if flags not in ("","---","ALGO") or get(row,"missing") or get(row,"notation") not in ("","MONE") or get(row,"system") not in ("","CLOB"):
            blocked.add(key);counts["withheldConditionRows"]+=1;continue
        try:
            price=amount(get(row,"price"));qty=amount(get(row,"quantity"));tid=get(row,"id")
            if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,120}",tid):raise ValueError("trade ID")
        except (ValueError,ArithmeticError):
            blocked.add(key);counts["invalidMatchedRows"]+=1;continue
        k=(venue,tid);sig=(key,trade,pub,price,qty)
        if k in seen:
            if seen[k]!=sig:blocked.update((key,seen[k][0]))
            continue
        seen[k]=sig
        grouped[key].append((trade,pub,venue,price))
    if not dates or len(dates)!=1:raise ValueError("prior batch has no single verified trade date")
    out=[]
    for key,rows in grouped.items():
        if key in blocked:continue
        last=max(r[0] for r in rows);same=[r for r in rows if r[0]==last]
        if len({(r[2],r[3]) for r in same})!=1:blocked.add(key);continue
        trade,pub,venue,price=max(same,key=lambda r:r[1])
        out.append({**mapping[key],"executionMic":venue,"price":str(price),"date":str(trade.date()),
            "tradeTime":trade.isoformat(),"publicationTime":pub.isoformat(),"kind":"alternate_venue_last_trade",
            "source":"Aquis EU delayed regulatory post-trade","publicApproved":False})
    additional=sum(not known[r["listingId"]].get("priceDate") for r in out)
    return out,dict(counts)|{"tradeDate":next(iter(dates)),"targetMappings":len(mapping),"executionVenues":dict(venue_counts),
          "candidateListings":len(out),"missingBaselineCandidates":additional,"withheldListings":len(blocked),
          "publicPublication":False}
# Actual export uses JSON-like messages with an anonymous first (header)
# object, and underscore-suffixed keys. Never interpret fields by position.
NATIVE_KEYS={"msgtype","securityid","isin","currency","mic","tradetype","quantity","price","traderef","timestamp","pubtimestamp","teststock","tradeable","ispricedasrate","exchangesymbol","marketid","mdflags","binarymmt","mmt"}
# The vendor's printed native messages are not guaranteed valid JSON.
# Recognize only quoted, explicitly named scalar fields. This is diagnostic,
# not a complete message decoder or a price acceptance path.
NATIVE_TOKEN=re.compile(r'"([A-Za-z][A-Za-z0-9_ ]*)"\s*:\s*("(?:[^"\\]|\\.)*"|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null)(?=\s*[,}\]])')

def projected_private_records(client,now):
    """Reuse the pinned verified Nordic reference receipt; no writes or exports."""
    from nasdaq_reference_rollout import get,RECEIPT,RECEIPT_SHA
    from private_r2_archive import BUCKET
    from nasdaq_reference_review import review,inventory
    # Prefer the same weekly verified pointer consumed by the display Worker.
    # Fall back to the original receipt only when the pointer does not exist.
    receipt,receipt_sha=RECEIPT,RECEIPT_SHA
    try:
        pointer=client.get_object(Bucket=BUCKET,Key="listing-identity/v1/current/nordic.json")
    except Exception as exc:
        if getattr(exc,"response",{}).get("ResponseMetadata",{}).get("HTTPStatusCode")!=404:raise
    else:
        body=pointer["Body"]
        try:
            if not 0<pointer["ContentLength"]<=4096:raise ValueError("pointer bound")
            raw=body.read(4097)
        finally:body.close()
        if len(raw)!=pointer["ContentLength"]:raise ValueError("pointer size")
        p=json.loads(raw);receipt=p.get("receiptKey","")
        match=re.fullmatch(r"listing-identity/v1/receipts/([a-f0-9]{64})\.json",receipt)
        if p.get("schemaVersion")!=1 or p.get("group")!="nordic" or not match:raise ValueError("pointer scope")
        receipt_sha=match.group(1)
    meta=json.loads(get(client,receipt,receipt_sha))
    digest=meta["objectSha256"]; source_date=date.fromisoformat(meta["sourceDate"])
    key=meta["objectKey"]
    observed=datetime.fromisoformat(meta["mappingObservedAt"])
    if (meta.get("schemaVersion")!=1 or meta.get("readbackVerified") is not True
        or meta.get("publicPublication") is not False or meta.get("currentStateEstablished") is not False
        or not re.fullmatch(r"[a-f0-9]{64}",digest)
        or key!="listing-identity/v1/nordic/"+str(source_date)+"/"+digest+".json"
        or not 0<=(now.date()-source_date).days<=14 or observed.tzinfo is None or observed>now):
        raise ValueError("private receipt scope")
    doc=json.loads(get(client,key,digest))
    if (doc.get("schemaVersion")!=1 or doc.get("group")!="nordic" or doc.get("source")!="ESMA FIRDS"
        or doc.get("sourceDate")!=str(source_date) or doc.get("currentStateEstablished") is not False
        or doc.get("publicPublication") is not False or doc.get("candidateMatches")!=meta.get("candidateMatches")
        or len(doc["records"])!=doc.get("candidateMatches") or len(doc["records"])>335):
        raise ValueError("private reference scope")
    inv,symbols=inventory(ROOT)
    fixed=json.loads((ROOT/"scripts/nasdaq_official_csv_targets.json").read_text())["records"]
    report=review(doc["records"],inv,symbols,fixed,require_missing=False)
    known={r["id"]:r for r in inv}
    admitted=[r for r in doc["records"] if r["listingId"] in known
        and known[r["listingId"]].get("mic")==r["mic"] and known[r["listingId"]].get("figi")==r["figi"]
        and r["currency"]==CCY.get(r["mic"]) and r["listingId"] in symbols
        and isinstance(symbols[r["listingId"]],str) and 0<len(symbols[r["listingId"]].strip())<=40]
    if len(admitted)!=report["candidateRows"] or len(admitted)<225:raise ValueError("reference projection coverage")
    return admitted
def private_records(now):
    import boto3
    from botocore.config import Config
    from private_r2_archive import configuration
    account=configuration(os.environ,smoke_only=True)
    client=boto3.client("s3",endpoint_url=f"https://{account}.r2.cloudflarestorage.com",
        region_name="auto",aws_access_key_id=os.environ["STOCKWATCH_R2_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["STOCKWATCH_R2_SECRET_ACCESS_KEY"],
        config=Config(signature_version="s3v4",connect_timeout=15,read_timeout=30,retries={"max_attempts":2}))
    return projected_private_records(client,now)
# Native binary timestamp is UTC epoch nanoseconds. Text dump may render a
# compact ISO date/time; recognize exact date/time shapes, not arbitrary numbers.
NATIVE_TIME_SHAPE=re.compile(r'"(timestamp_|pubTimestamp_)"\s*:\s*([^,}\]]+)',re.I)
NATIVE_TIME=re.compile(r'"(timestamp_|pubTimestamp_)"\s*:\s*"?(\d{8}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|\+00:00|\+0000)?|\d{8}T\d{6}(?:\.\d{1,9})?(?:Z|\+00:00|\+0000)?|\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|\+00:00|\+0000)?|\d{19})"?(?=\s*[,}\]])',re.I)
def native_timestamp(value):
    if value.endswith(("+00:00","+0000")):value=value.removesuffix("+00:00").removesuffix("+0000")+"Z"
    if re.fullmatch(r"\d{19}",value):
        seconds,ns=divmod(int(value),10**9)
        return datetime.fromtimestamp(seconds,timezone.utc)+timedelta(microseconds=ns//1000)
    match=re.fullmatch(r"(\d{8})T(\d{2}):?(\d{2}):?(\d{2})(?:\.(\d{1,9}))?Z?",value)
    if match:
        d,h,m,s,frac=match.groups()
        return datetime.strptime(d+h+m+s,"%Y%m%d%H%M%S").replace(tzinfo=timezone.utc,microsecond=int((frac or "").ljust(6,"0")[:6]))
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?Z?",value):
        return datetime.fromisoformat(value.removesuffix("Z")+"+00:00")
    raise ValueError("unknown native timestamp")

def native_fields(line):
    out={}
    for m in NATIVE_TOKEN.finditer(line):
        name=norm(m.group(1))
        if name not in NATIVE_KEYS:continue
        value=json.loads(m.group(2),parse_float=Decimal)
        if value is None:continue
        value=str(value).strip()
        if name in out and out[name]!=value:raise ValueError("ambiguous native field")
        out[name]=value
    for m in NATIVE_TIME.finditer(line):
        name=norm(m.group(1)); value=m.group(2)
        if name in out and out[name]!=value:raise ValueError("ambiguous timestamp")
        out[name]=value
    if "msgtype" not in out:raise ValueError("native message header not recognized")
    return out
def native_review(raw,mapping,known):
    # v4.2 message 8 = definition, 5 = trade, 6 = bust.
    # This diagnostic deliberately does not interpret price scaling or flags.
    types=Counter(); shapes=defaultdict(set); definitions={}; conflicts=set(); trades=Counter()
    unmatched=0; lexical=Counter(); time_days=Counter(); conditions=Counter(); timestamp_shapes=Counter(); sample_shape=None
    for n,line in enumerate(io.BytesIO(raw),1):
        if n>MAX_ROWS:raise ValueError("row limit")
        decoded=line.decode("utf-8-sig")
        try:pairs=native_fields(decoded)
        except (ValueError,TypeError):pairs={}
        msg=pairs.get("msgtype") or ""
        if not msg.isdigit():
            unmatched+=1
            if sample_shape is None:
                # Preserve punctuation and field names, redact all other content.
                sample_shape=re.sub(r"[A-Za-z0-9]+",lambda m:m.group(0) if m.group(0).lower() in {k.lower() for k in NATIVE_KEYS} else "#",decoded[:100]).strip()
            continue
        types[msg]+=1
        shapes[msg].update(pairs)
        sid=pairs.get("securityid")
        if not sid or not sid.isdigit():continue
        if msg=="8":
            key=(pairs.get("isin"),pairs.get("currency"),pairs.get("mic"))
            if not valid_isin(key[0] or "") or not key[1] or not key[2]:continue
            if sid in definitions and definitions[sid]!=key:conflicts.add(sid)
            definitions[sid]=key
        elif msg=="5":
            trades[sid]+=1
            value=pairs.get("price") or ""
            lexical["price_decimal" if re.fullmatch(r"\d+\.\d+",value) else "price_integer" if value.isdigit() else "price_unknown"]+=1
            value=pairs.get("timestamp") or ""
            if not value:
                for name,rawvalue in NATIVE_TIME_SHAPE.findall(decoded):
                    shape=re.sub(r"[0-9]","#",rawvalue.strip()[:80]);shape=re.sub(r"[A-Za-z]",lambda m:m.group(0) if m.group(0) in "TZ" else "x",shape)
                    if len(timestamp_shapes)<20 or (name.lower()+":"+shape) in timestamp_shapes:timestamp_shapes[name.lower()+":"+shape]+=1
            conditions[pairs.get("tradetype") if pairs.get("tradetype") in {"1","2","3","4","5","6","12"} else "unknown"]+=1
            try:
                observed=native_timestamp(value);time_days[str(observed.date())]+=1
                lexical["timestamp_decoded"]+=1
                published=native_timestamp(pairs.get("pubtimestamp") or "")
                lexical["publication_time_ordered" if published>=observed else "publication_before_trade"]+=1
            except (ValueError,OverflowError,OSError):lexical["timestamp_or_publication_incomplete"]+=1
    matches=set()
    for sid,(isin,currency,mic) in definitions.items():
        target=mapping.get((isin,currency))
        if sid not in conflicts and trades[sid] and target and target["mic"]==mic:
            matches.add(target["listingId"])
    return {"messageCounts":dict(types),"fieldNamesByType":{k:sorted(v) for k,v in shapes.items()},
        "definitions":len(definitions),"definitionConflicts":len(conflicts),"tradeSecurityIds":len(trades),
        "unparsedMessages":unmatched,"unparsedShape":sample_shape,"valueShapes":dict(lexical),"tradeDates":dict(time_days),"tradeTypes":dict(conditions),"unknownTimestampShapes":dict(timestamp_shapes),
        "exactIdentityTradeMatches":len(matches),"missingBaselineTradeMatches":sum(not known[i].get("priceDate") for i in matches),
        "validatedPrices":0,"publicPublication":False}

class DefinitionsOnly(ValueError):
    """Well-formed definitions without any trades or cancellations. Undated."""
    def __init__(self,count):
        super().__init__("prior batch contains definitions only; no verified trade date")
        self.count=count


def native_daily_candidates(raw,mapping,known,now):
    """Review candidates only, not primary closes or licensed history.

    Use the provider's CLOB statistical inclusion convention (trade types 1/2,
    AQEU), exclude tests and rate instruments, and apply same-file busts.
    Native export lacks decoded MMT flags; a successful candidate is NOT
    regulatory-flag certification or permission to display.
    """
    if now.tzinfo is None or now.utcoffset()!=timedelta(0) or not 0<len(raw)<=MAX_BYTES:
        raise ValueError("input scope")
    defs={}; blocked=set(); orders={}; cancelled=set(); counts=Counter(); dates=Counter()
    for n,line in enumerate(io.BytesIO(raw),1):
        if n>MAX_ROWS:raise ValueError("row limit")
        r=native_fields(line.decode("utf-8-sig"))
        msg=r["msgtype"]; sid=r.get("securityid","")
        if msg not in {"5","6","8"}:raise ValueError("unexpected native message type")
        if not sid.isdigit():raise ValueError("invalid native security ID")
        if msg=="8":
            identity=(r.get("isin"),r.get("currency"),r.get("mic"))
            if not valid_isin(identity[0] or "") or not identity[1] or not identity[2]:
                blocked.add(sid);continue
            target=mapping.get(identity[:2])
            eligible=(r.get("teststock") in {"0","False","false"} and
                r.get("ispricedasrate") in {"0","False","false"} and
                r.get("tradeable") in {"1","True","true"})
            item=(identity,eligible)
            if sid in defs and defs[sid]!=item:blocked.add(sid)
            defs[sid]=item
            if target and target["mic"]==identity[2] and not eligible:
                counts["ineligibleDefinitionRows"]+=1
            continue
        ref=r.get("traderef","")
        if not re.fullmatch(r"\d{1,20}",ref):blocked.add(sid);counts["invalidReferences"]+=1;continue
        key=(sid,ref)
        if msg=="6":
            cancelled.add(key);counts["bustMessages"]+=1;continue
        try:
            trade=native_timestamp(r.get("timestamp") or "")
            pub=native_timestamp(r.get("pubtimestamp") or "")
            if not trade<=pub<=now-timedelta(minutes=15) or not 1<=(now.date()-trade.date()).days<=7:
                raise ValueError("not prior session")
        except (ValueError,OverflowError,OSError):
            blocked.add(sid);counts["invalidTimestamps"]+=1;continue
        dates[str(trade.date())]+=1
        if r.get("tradetype") not in {"1","2"} or r.get("mic")!="AQEU":
            counts["excludedTradeTypesOrVenues"]+=1;continue
        try:
            # Printed decimal price is already scaled, unlike the binary u64.
            # Do not silently interpret an integer or unknown notation as money.
            if not re.fullmatch(r"\d+\.\d{1,5}",r.get("price","")):
                raise ValueError("price representation")
            price=amount(r["price"])
            if not re.fullmatch(r"\d{1,12}",r.get("quantity","")):
                raise ValueError("quantity representation")
            qty=int(r["quantity"])
            if qty<=0:raise ValueError("quantity")
        except (ValueError,ArithmeticError):
            blocked.add(sid);counts["invalidPriceOrQuantity"]+=1;continue
        sig=(trade,pub,price,qty)
        if key in orders and orders[key]!=sig:
            blocked.add(sid);counts["conflictingTradeReferences"]+=1;continue
        orders[key]=sig
    # A previous-file URL and the request clock cannot date a batch.
    # Do not let a valid row conceal another trade with an unverifiable date.
    if counts["invalidReferences"]:
        raise ValueError("prior batch has invalid references")
    if counts["invalidTimestamps"]:
        raise ValueError("prior batch has invalid or out-of-window trade timestamps")
    if not dates:
        if blocked or not defs:
            raise ValueError("prior batch lacks valid security definitions")
        if counts["bustMessages"]:
            raise ValueError("prior batch contains busts without trades")
        raise DefinitionsOnly(len(defs))
    if len(dates)!=1:
        raise ValueError("prior batch has mixed trade dates")
    per_listing=defaultdict(list)
    for (sid,ref),(trade,pub,price,qty) in orders.items():
        if (sid,ref) in cancelled:counts["bustedTradesExcluded"]+=1;continue
        if sid in blocked or sid not in defs:
            counts["unresolvedTradeReferences"]+=1
            continue
        identity,eligible=defs[sid]
        if eligible:
            counts["verifiedTradeReferences"]+=1
            if identity[2] in EU_SPLIT_MICS["OTH"]:
                counts["nordicTradeReferences"]+=1
            # EU OTH includes Spain. For Dec 24 accept only positive evidence
            # inside Madrid's continuous session (09:03–13:55 CET). No price use.
            # https://www.aquis.eu/markets/statistics
            # https://www.bolsasymercados.es/dam/descargas/regulacion/renta-variable/sociedad-de-bolsas/instrucciones-operativas/2026/2026-148-oi-24dec-and-31dec-schedule-eng.pdf
            elif (identity[1:]==("EUR","XMAD") and str(trade.date())=="2026-12-24"
                  and (8,3)<=(trade.hour,trade.minute)<(12,55)):
                counts["madridHolidayWitnesses"]+=1
            else:
                counts["unresolvedTradeReferences"]+=1
        else:
            counts["unresolvedTradeReferences"]+=1
        target=mapping.get(identity[:2])
        if not eligible or not target or target["mic"]!=identity[2]:continue
        per_listing[target["listingId"]].append((trade,pub,price,sid))
    out=[]
    for ident,rows in per_listing.items():
        latest=max(r[0] for r in rows)
        same=[r for r in rows if r[0]==latest]
        if len({r[2] for r in same})!=1:counts["ambiguousLatestListings"]+=1;continue
        trade,pub,price,sid=max(same,key=lambda x:x[1])
        identity=defs[sid][0]
        out.append({**mapping[identity[:2]],"price":str(price),"date":str(trade.date()),
            "tradeTime":trade.isoformat(),"publicationTime":pub.isoformat(),
            "executionMic":"AQEU","kind":"alternate_venue_last_continuous_trade",
            "source":"Aquis EU previous-day post-trade export","publicApproved":False,
            "regulatoryFlagsVerified":False})
    bymic=Counter(r["mic"] for r in out)
    missing=Counter(r["mic"] for r in out if not known[r["listingId"]].get("priceDate"))
    return out,dict(counts)|{"tradeDate":next(iter(dates)),"continuousTradeReferences":len(orders),
        "blockedSecurityIds":len(blocked),"candidateListings":len(out),"missingBaselineCandidates":sum(missing.values()),
        "byPrimaryMic":dict(bymic),"missingByPrimaryMic":dict(missing),"regulatoryFlagsVerified":False,
        "publicPublication":False,"validatedPublicPrices":0}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--expanded",action="store_true");args=p.parse_args()
    now=datetime.now(timezone.utc)
    inv=json.loads((ROOT/"data/listing-coverage-v1.json").read_text())["records"]
    fixed=json.loads((ROOT/"scripts/nasdaq_official_csv_targets.json").read_text())["records"]
    mapping,known=targets(inv,fixed,private_records(now) if args.expanded else None)
    raw=acquire()
    print("AQUIS_SOURCE_RECEIVED "+json.dumps({"bytes":len(raw),"targetMappings":len(mapping)}),flush=True)
    if norm(raw[:100].decode("utf-8-sig",errors="replace")).startswith("msgtype") or raw.lstrip().startswith(b"{{"):
        review=native_review(raw,mapping,known)
        print("AQUIS_NATIVE_REVIEW "+json.dumps(review,sort_keys=True),flush=True)
        if review["unparsedMessages"] or not review["definitions"] or not review["tradeSecurityIds"] or not review["exactIdentityTradeMatches"]:raise SystemExit(1)
        _,candidates=native_daily_candidates(raw,mapping,known,now)
        print("AQUIS_DAILY_CANDIDATES "+json.dumps(candidates,sort_keys=True),flush=True)
        if not candidates["candidateListings"]:raise SystemExit(1)
        return # candidate review only; not price acceptance
    try:
        _,summary=select(raw,mapping,known,datetime.now(timezone.utc))
    except (ValueError,csv.Error) as exc:
        # Only header metadata; no raw data row or source quote ever logged.
        first=raw.split(b"\n",1)[0].decode("utf-8-sig",errors="replace").strip()
        fields=[]
        for delim in (",",";","|","\t"):
            try:cols=next(csv.reader([first],delimiter=delim,strict=False,skipinitialspace=True))
            except csv.Error:continue
            cols=[clean(x) for x in cols]
            fields.append({"separator":repr(delim),"width":len(cols),"fieldLengths":[len(x) for x in cols[:40]],"normalizedHeader":[re.sub(r"\d","#",norm(x))[:80] for x in cols[:40]] if len(cols)==25 and any("isin" in norm(x) for x in cols) and any("currency" in norm(x) for x in cols) and any("price" in norm(x) for x in cols) else [],"recognizedWords":[[w for w in ("trading","trade","date","time","instrument","identification","isin","price","currency","quantity","venue","execution","publication","transaction","flag","notation","system","missing","size","id","cancel","amend","deferral","algo","aquis") if w in norm(x)] for x in cols[:40]],"headerLabels":[x.strip() for x in cols if re.fullmatch(r"[A-Za-z][A-Za-z _/-]{1,60}",x.strip())] if len(cols)>3 else [],"fieldShapes":[("utc" if re.match(r"^\d{4}-\d{2}-\d{2}T",x.strip()) else "isin" if valid_isin(x.strip()) else "numeric" if re.fullmatch(r"\d+(?:\.\d+)?",x.strip()) else "empty" if not x.strip() else "other") for x in cols[:40]]})
        print("AQUIS_SCHEMA_REVIEW "+json.dumps(fields),flush=True)
        raise
    print("AQUIS_DAILY_REVIEW "+json.dumps(summary,sort_keys=True),flush=True)
    if not summary["candidateListings"]:raise SystemExit(1)
if __name__=="__main__":
    try:main()
    except Exception as exc:
        print("AQUIS_DAILY_FAILED "+type(exc).__name__+": "+(str(exc) if type(exc) is ValueError and str(exc) in {"unexpected source response","source size","unrecognized Aquis trade header","row width","prior batch has no single verified trade date","row limit","input scope"} else "bounded acquisition or validation failure"),flush=True)
        raise SystemExit(1) from None
