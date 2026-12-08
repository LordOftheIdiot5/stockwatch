"""CF02d: source-pinned, in-memory annual USGS DS140 normalization candidate.
No publication, storage, market spot price or permission inference.
"""
from collections import Counter
import hashlib,io,json,math,sys
from openpyxl import load_workbook
import nordl_usgs_history_cf02 as src

PINS={
 "lithium":"0d223134e29f0f0a3c95134e4405b114d58e83ee30b3197155d887dd0476a663",
 "nickel":"4afdbb4f9db50e8c6b036ab9e50500e9e444ef7e239139c5fe6733b302e496c0",
 "rare_earths":"0aed33ac422b49ec77b7c550d0e53e57a59b5a38ae315ea37d8e1088fc0bb85f"}
BASE_UNITS={
 "lithium":"metric tons (t) lithium",
 "nickel":"metric tons (t) nickel content",
 "rare_earths":"metric tons (t) rare-earth oxide equivalent"}
UNIT_LINES={
 "lithium":"[All values in metric tons (t) lithium unless otherwise noted]",
 "nickel":"[All values are in metric tons (t) nickel content unless otherwise noted]",
 "rare_earths":"[All quantities in metric tons (t) rare-earth oxide equivalent unless otherwise noted]"}
# Every column has its own identity, even when labels recur in different sheets.
# Unit and scope are source-header interpretations, subject to footnote review.
TABLES={
 "lithium":{"Lithium statistics":(1900,[
 ("production","Production"),("imports","Imports"),("exports","Exports"),
 ("estimated_consumption","Estimated consumption"),("unit_value_nominal","Unit value ($/t)"),
 ("unit_value_1998","Unit value (98$/t)"),("world_gross","World production (gross weight)"),
 ("world_lithium","World production (lithium content)"),("world_lce","World production (lithium carbonate equivalent)")])},
 "nickel":{"Nickel":(1900,[
 ("primary_production","Primary production"),("secondary_production","Secondary production"),
 ("imports","Imports"),("exports","Exports"),("stocks","Stocks"),("apparent_consumption","Apparent consumption"),
 ("unit_value_nominal","Unit value ($/t)"),("unit_value_1998","Unit value (98$/t)"),("world_production","World production")]),
 "World plant production":(1970,[("world_plant_production","World plant production")]),
 "Primary production":(1900,[("smelter_laterite","Smelter production from laterite"),
 ("refinery_matte","Refinery production from matte"),("byproduct_lead_cobalt","Byproduct of lead or cobalt production"),
 ("byproduct_copper","Byproduct of copper production"),("byproduct_talc","Byproduct of talc production"),
 ("byproduct_palladium_platinum","Byproduct of palladium and platinum production"),
 ("reported_primary","USGS reported primary production"),("adjusted_primary","Adjusted primary production")]),
 "Consumption":(1900,[("apparent_primary","Apparent primary"),("industry_primary","Industry reported primary"),
 ("industry_secondary","Industry reported secondary"),("apparent_consumption","Apparent consumption")])},
 "rare_earths":{"Rare earths":(1900,[("production","Production"),("imports","Imports"),("exports","Exports"),
 ("apparent_consumption","Apparent consumption"),("unit_value_nominal","Unit value ($/t)"),
 ("unit_value_1998","Unit value (98$/t)"),("world_production","World production")])}}
def norm(v):
    return " ".join(v.split()) if isinstance(v,str) else v
def check(ok,reason):
    if not ok:raise ValueError(reason)
def basis(key,metric):
    if metric=="unit_value_nominal":
        return "USD per metric ton", "annual_unit_value_nominal", "US_source_series"
    if metric=="unit_value_1998":
        return "1998 USD per metric ton", "annual_unit_value_1998_dollars", "US_source_series"
    special={"world_gross":"metric tons gross weight","world_lithium":"metric tons lithium content",
             "world_lce":"metric tons lithium carbonate equivalent"}
    return special.get(metric,BASE_UNITS[key]),"annual_quantity",("world_source_series" if metric.startswith("world_") else "US_source_series")
def cell(v):
    if v is None or isinstance(v,str) and not v.strip():
        return {"status":"blank_or_uncached","value":None}
    if type(v) in (int,float):
        check(math.isfinite(v),"nonfinite value")
        return {"status":"numeric","value":v}
    check(isinstance(v,str) and len(v)<=32000,"unsupported value type")
    # Keep every annotation verbatim; W, NA, dashes and flagged numerics are
    # not interchangeable. Never infer numeric values from strings.
    return {"status":"source_text_review","value":None,"sourceText":v}
# Exact pinned source row independently identified in focused run 48068378534.
# This is a duplicate-year record, not another annual period or a footnote.
REVIEWED_DUPLICATES={
 ("nickel","Nickel",126,2019):
 "f59bf8da1bad4e6b59344af2ab447ec1a9b00018cc380527523b1c716bda5cc7"}
def row_digest(row):
    return hashlib.sha256(json.dumps(row,ensure_ascii=False,default=str,separators=(",",":")).encode()).hexdigest()
def normalized_sheet(key,name,rows):
    first,fields=TABLES[key][name];end=src.SOURCES[key][0];n=end-first+1
    check(len(rows)>=5+n and len(rows)<=2000,"annual row count")
    check(norm(rows[1][0])=="U.S. GEOLOGICAL SURVEY","agency header")
    check(norm(rows[2][0])==UNIT_LINES[key],"unit header")
    expected=["Year"]+[label for _,label in fields]
    check([norm(v) for v in rows[4][:len(expected)]]==expected,"metric headers")
    check(all(src.year(row[0],end)==y for y,row in enumerate(rows[5:5+n],first)),"annual year grid")
    duplicate_rows={};extra_year_rows=[]
    for j,row in enumerate(rows[5+n:],6+n):
        if row and src.year(row[0],end) is not None:
            y=src.year(row[0],end);digest=row_digest(row)
            if REVIEWED_DUPLICATES.get((key,name,j,y))==digest and first<=y<=end and y not in duplicate_rows:
                duplicate_rows[y]=(j,row)
            else:
                extra_year_rows.append({"row":j,"yearLikeLabel":y,
                    "numericCellsAfterLabel":sum(type(v) in (int,float) for v in row[1:]),
                    "rowSha256":digest})
    if extra_year_rows:
        print("CF02_USGS_TRAILING_ROW_DIAGNOSTIC "+json.dumps({"id":key,"sheet":name,"rows":extra_year_rows[:32]},sort_keys=True),flush=True)
        raise ValueError("extra annual year")
    primary_numeric=0;withheld_primary_numeric=0
    series=[];excluded=0;unclassified_nonblank=0
    for i,(metric,label) in enumerate(fields,1):
        unit,kind,scope=basis(key,metric)
        points=[]
        for y,row in enumerate(rows[5:5+n],first):
            value=cell(row[i] if i<len(row) else None)
            primary_numeric+=int(value["status"]=="numeric")
            point={"year":y,**value}
            if y in duplicate_rows:
                extra_row,extra_values=duplicate_rows[y]
                alternative=cell(extra_values[i] if i<len(extra_values) else None)
                if value==alternative:
                    point["duplicateSourceRows"]=[y-first+6,extra_row]
                else:
                    withheld_primary_numeric+=int(value["status"]=="numeric")
                    point={"year":y,"status":"duplicate_year_conflict","value":None,
                           "sourceAlternatives":[{"row":y-first+6,**value},{"row":extra_row,**alternative}]}
            points.append(point)
        series.append({"id":key+":"+name+":"+metric,"sourceSheet":name,"sourceColumn":i+1,
            "sourceLabel":label,"sourceUnitHeader":rows[2][0],"unitCandidate":unit,
            "measureKind":kind,"geographyCandidate":scope,"mineral":key,"frequency":"annual",
            "priceBasisVerified":False,"footnoteReviewComplete":False,"observations":points})
    for row in rows[5:5+n]:
        for v in row[len(expected):]:
            if type(v) in (int,float) and math.isfinite(v):excluded+=1
            if v is not None and (not isinstance(v,str) or v.strip()):unclassified_nonblank+=1
    notes=[]
    duplicate_row_numbers={j for j,_ in duplicate_rows.values()}
    for j,row in enumerate(rows[5+n:],6+n):
        if j in duplicate_row_numbers:continue
        for i,v in enumerate(row,1):
            if v is not None and (not isinstance(v,str) or v.strip()):
                check(type(v) in (str,int,float) and (not isinstance(v,str) or len(v)<=32000),"note type")
                notes.append({"row":j,"column":i,"sourceText":str(v)})
    return {"sheet":name,"sourceTitle":rows[0][0],"sourceModification":rows[3][0],"series":series,
            "sourceNotes":notes,"excludedNumericCells":excluded,"unclassifiedNonblankCells":unclassified_nonblank,
            "primaryNumericCells":primary_numeric,"withheldPrimaryNumericCells":withheld_primary_numeric,
            "duplicateYearRows":[{"year":y,"row":j,"rowSha256":row_digest(row),"sourceCells":list(row)}
                                  for y,(j,row) in sorted(duplicate_rows.items())],
            "additionalDuplicateNumericCells":sum(type(v) in (int,float) and math.isfinite(v)
                                  for _,row in duplicate_rows.values() for v in row[1:])}
def normalize(raw,key):
    check(hashlib.sha256(raw).hexdigest()==PINS[key],"source changed; re-review required")
    evidence=src.inspect(raw,key)
    book=load_workbook(io.BytesIO(raw),read_only=True,data_only=True,keep_links=False)
    try:
        check(set(book.sheetnames)==set(TABLES[key]),"sheet identities")
        sheets=[normalized_sheet(key,name,list(book[name].iter_rows(values_only=True))) for name in TABLES[key]]
    finally:book.close()
    candidate={"schemaVersion":1,"id":key,"sourceSha256":PINS[key],"sourceUrl":evidence["sourceUrl"],
               "rightsEvidence":evidence["rightsEvidence"],"sourcePageUsage":"Public Domain",
               "normalizationStatus":"candidate_requires_footnote_review","sheets":sheets,
               "admittedObservations":0,"archiveWritten":False,"publicPublication":False}
    raw_candidate=json.dumps(candidate,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()
    series_summary=[]
    for sheet in sheets:
        for s in sheet["series"]:
            points=s["observations"];counts=Counter(p["status"] for p in points)
            years=[p["year"] for p in points if p["status"]=="numeric"]
            markers=Counter(p["sourceText"] for p in points if p["status"]=="source_text_review")
            # Do not log numeric values, raw annotations or source notes.
            series_summary.append({"id":s["id"],"sourceLabel":s["sourceLabel"],"unitCandidate":s["unitCandidate"],
              "measureKind":s["measureKind"],"geographyCandidate":s["geographyCandidate"],
              "yearCells":len(points),"numericCells":len(years),"blankCells":counts["blank_or_uncached"],
              "sourceTextCells":counts["source_text_review"],"distinctSourceTextMarkers":len(markers),
              "duplicateConflictCells":counts["duplicate_year_conflict"],
              "firstNumericYear":min(years) if years else None,"lastNumericYear":max(years) if years else None,
              "internalMissingYears":max(years)-min(years)+1-len(years) if years else None})
    classified=sum(s["numericCells"] for s in series_summary)
    excluded=sum(s["excludedNumericCells"] for s in sheets)
    discovered=sum(x.get("numericCellsUnclassified",0) for x in evidence["annualGridCandidates"])
    primary=sum(s["primaryNumericCells"] for s in sheets)
    withheld=sum(s["withheldPrimaryNumericCells"] for s in sheets)
    check(primary+excluded==discovered and classified+withheld==primary,"numeric reconciliation")
    return {"id":key,"sourceSha256":PINS[key],"candidateSha256":hashlib.sha256(raw_candidate).hexdigest(),
       "candidateBytes":len(raw_candidate),"series":len(series_summary),"numericCells":classified,
       "excludedNumericCells":excluded,"discoveredNumericCells":discovered,
       "withheldPrimaryNumericCells":withheld,
       "additionalDuplicateNumericCells":sum(s["additionalDuplicateNumericCells"] for s in sheets),
       "duplicateYearRows":sum(len(s["duplicateYearRows"]) for s in sheets),
       "duplicateConflictCells":sum(s["duplicateConflictCells"] for s in series_summary),
       "yearCells":sum(s["yearCells"] for s in series_summary),"blankCells":sum(s["blankCells"] for s in series_summary),
       "sourceTextCells":sum(s["sourceTextCells"] for s in series_summary),
       "sourceNoteCells":sum(len(s["sourceNotes"]) for s in sheets),
       "sourceNoteSha256":hashlib.sha256(json.dumps([s["sourceNotes"] for s in sheets],sort_keys=True,ensure_ascii=False).encode()).hexdigest(),
       "seriesCoverage":series_summary,"scope":"in_memory_normalization_candidate",
       "footnoteReviewComplete":False,"admittedObservations":0,"archiveWritten":False,"publicPublication":False}
def main():
    failed=0
    for key in src.SOURCES:
        try:
            print("CF02_USGS_NORMALIZATION "+json.dumps(normalize(src.fetch_raw(key),key),sort_keys=True),flush=True)
        except Exception as exc:
            failed+=1
            reason=str(exc) if isinstance(exc,ValueError) and str(exc) in {"source changed; re-review required","sheet identities","agency header","unit header","metric headers","annual year grid","extra annual year","annual row count","unsupported value type","nonfinite value","note type","numeric reconciliation"} else type(exc).__name__
            print("CF02_USGS_NORMALIZATION_FAILED "+json.dumps({"id":key,"reason":reason}),flush=True)
    return int(bool(failed))
if __name__=="__main__":sys.exit(main())
