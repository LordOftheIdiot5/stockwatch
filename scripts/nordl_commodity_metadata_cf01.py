"""CF01z: inspect definitions, prepare normalized in-memory series; do not retain prices."""
import hashlib,io,json,re,sys
from datetime import datetime,timezone
from openpyxl import load_workbook
from nordl_commodity_history_cf01 import CURRENT,fetch,inspect,source_name,TARGETS,norm

PROVIDERS=("london metal exchange","lme","fastmarkets","argus","platts","s&p global","bloomberg","refinitiv","reuters","ice","cme","lbma","eia","usda","imf","world bank","fao","icis")
RESTRICTIONS=("copyright","permission","redistribut","licensed","license","licence","proprietary","restricted","all rights reserved","third-party","third party")
def metadata(rows,series):
    result={s["id"]:[] for s in series}
    for i,row in enumerate(rows,1):
        if i>500 or len(row)>100:raise ValueError("description bounds")
        cells=[str(v).strip() for v in row if isinstance(v,str) and v.strip()]
        if any(len(c)>12000 for c in cells):raise ValueError("description cell bound")
        if not cells:continue
        combined=" ".join(cells)
        lower=norm(combined)
        for s in series:
            ident=s["id"];aliases=TARGETS[ident]
            # Require a separate exact label or a description starting with the
            # named benchmark; never match a word anywhere in unrelated prose.
            exact=any(source_name(c) in aliases for c in cells)
            prefix=any(any(re.match(r"^"+re.escape(alias)+r"(?=\s*[,(:;–—]|$)",norm(c)) for alias in aliases) for c in cells)
            if not (exact or prefix):continue
            provider=[p for p in PROVIDERS if re.search(r"(?<![a-z0-9])"+re.escape(p)+r"(?![a-z0-9])",lower)]
            flags=[p for p in RESTRICTIONS if p in lower]
            result[ident].append({"row":i,"exactLabel":exact,"definitionSha256":hashlib.sha256(combined.encode()).hexdigest(),
                "providerMentions":provider,"restrictionMentions":flags,"yearMentions":sorted(set(re.findall(r"\b(?:19|20)\d{2}\b",combined)))[:20]})
    return [{"id":k,"matchedRows":v,"reviewStatus":"manual_series_review_required","retentionApproved":False,"publicationApproved":False} for k,v in sorted(result.items())]
def prepare(raw,latest):
    normalized={};coverage=inspect(raw,latest,normalized)
    if sum(map(len,normalized.values()))!=coverage["numericObservations"]:raise ValueError("normalized record count")
    book=load_workbook(io.BytesIO(raw),read_only=True,data_only=True,keep_links=False)
    try:
        if "Description" not in book.sheetnames:raise ValueError("description missing")
        sheet=book["Description"]
        if (sheet.max_row or 0)>500 or (sheet.max_column or 0)>100:raise ValueError("description bounds")
        records=metadata(sheet.iter_rows(values_only=True),coverage["series"])
    finally:book.close()
    # Candidate data stays in memory. Emit only hashes, counts and review metadata.
    encoded=json.dumps(normalized,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    return {"scope":"in_memory_normalization_and_definition_review","sourceSha256":coverage["sourceSha256"],
        "seriesCount":len(coverage["series"]),"numericObservations":coverage["numericObservations"],"missingTargetColumns":coverage["missingTargetColumns"],
        "normalizedCandidateSha256":hashlib.sha256(encoded).hexdigest(),"normalizedCandidateBytes":len(encoded),
        "definitionMatchedSeries":sum(bool(r["matchedRows"]) for r in records),"seriesReview":records,
        "retentionApproved":False,"archiveWritten":False,"publicPublication":False}
def main():
    now=datetime.now(timezone.utc)
    raw=fetch(CURRENT)
    print("CF01_COMMODITY_METADATA "+json.dumps(prepare(raw,now.year*12+now.month-2),sort_keys=True),flush=True)
if __name__=="__main__":
    try:main()
    except Exception as exc:
        print("CF01_COMMODITY_METADATA_FAILED "+type(exc).__name__,flush=True)
        sys.exit(1)
