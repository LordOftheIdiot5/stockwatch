"""Lossless review-only annual production observations from two USGS releases.

Do not join the older free-text product classification to the newer taxonomy.
No conversions, cross-vintage totals, or missing-value imputation.
"""
import csv
import hashlib
import io
import json
import re
import sqlite3
import xml.etree.ElementTree as ET
from collections import Counter
from decimal import Decimal
from pathlib import Path
from mineral_yearbook_tables_h94 import get_file
from mineral_yearbooks_h94 import fetch_catalog, review

SOURCES = {
    "2019": ("2019_MYBviii_Table1_08-21-2025.csv", "58ff0356973d6e7859d1ce13dbd8174cbb673a4cf72761cfbfcec41d7117d4b9", 4970, "2019_MYBviii_table1_08-21-2025.xml", "fd1ec66129523f9327e5fb79fc385c60874a2dd284298479c530bd190d577cb0"),
    "2024": ("2024MYBv3_Production_table.csv", "a7e8e80bbac49c40182e03055495340f1478d488a251d203deafd481ddb7ee27", 18855, "2024_MYBv3_metadata.xml", "734ba58ac0450991553b1b9b942823009b7f22247c9dcf89e39461b6a130b46e"),
}
DOI = {"2019": "https://doi.org/10.5066/P13HTKV3", "2024": "https://doi.org/10.5066/P1KEQASH"}
OLD = ["Chapter Title", "Country", "Commodity", "Commodity Product", "Commodity Type", "Commodity Footnotes", "Units", "Other Footnotes", "Source", "Source Publication Date"] + [f"{year} {suffix}" for year in range(2015, 2020) for suffix in ("Production", "Footnotes")]
NEW = ["ObjectID", "Publication Year", "Publication Short Name and Volume", "Country Report Title", "Country (Short Form) or Locality", "Level 1 (Commodity Group)", "Level 2 (Commodity)", "Level 3 (Type)", "Level 4 (Phase)", "Level 5 (Form)", "Descriptor", "Commodity Unit", "Commodity Unit Classification", "Time Period", "Timeframe", "Data Type", "Value", "Unit", "Value Notes", "Other Notes", "Source 1", "Source 2", "Currentness Date"]
NUMBER = re.compile(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?\Z")

def records(raw, vintage):
    try:
        s = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        s = raw.decode("cp1252")
    reader = csv.DictReader(io.StringIO(s), strict=True)
    fields = reader.fieldnames or []
    if len(fields) != len(set(fields)) or set(fields) != set(OLD if vintage == "2019" else NEW):
        raise ValueError("unexpected source schema")
    for i, row in enumerate(reader, 1):
        if i > 100000 or None in row or any(v is None for v in row.values()):
            raise ValueError("invalid row")
        yield i, row

def numeric(value):
    s = value.strip()
    if not NUMBER.fullmatch(s):
        return None
    d = Decimal(s.replace(",", ""))
    return format(d, "f") if d.is_finite() and d >= 0 else None

def observations(vintage, row):
    if vintage == "2019":
        key = [row[k] for k in ("Chapter Title", "Country", "Commodity", "Commodity Product", "Commodity Type", "Units")]
        for year in range(2015, 2020):
            yield (str(year), "Annual", "Production", key, row["Units"], row[f"{year} Production"], row[f"{year} Footnotes"])
    else:
        key = [row[k] for k in ("Country Report Title", "Country (Short Form) or Locality", "Level 1 (Commodity Group)", "Level 2 (Commodity)", "Level 3 (Type)", "Level 4 (Phase)", "Level 5 (Form)", "Descriptor", "Commodity Unit", "Commodity Unit Classification", "Unit")]
        yield (row["Time Period"], row["Timeframe"], row["Data Type"], key, row["Unit"], row["Value"], row["Value Notes"])

def metadata(raw):
    root = ET.fromstring(raw)
    result = []
    for node in root.iter():
        if node.tag.split("}")[-1].lower() != "attr":
            continue
        label = next((x.text or "" for x in node if x.tag.split("}")[-1].lower() == "attrlabl"), "")
        if any(s in label.lower() for s in ("production", "value", "unit", "timeframe", "period", "data type", "footnote")):
            result.append({"label": label, "definition": " ".join(x.strip() for x in node.itertext() if x.strip())[:4000]})
    return result

def init_db(db):
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript("""
      CREATE TABLE source_record(vintage TEXT, row_number INTEGER, source_id TEXT, raw_json TEXT NOT NULL, PRIMARY KEY(vintage,row_number));
      CREATE TABLE observation(vintage TEXT, row_number INTEGER, period TEXT, timeframe TEXT, data_type TEXT, series_key TEXT, unit TEXT, raw_value TEXT NOT NULL, numeric_text TEXT, value_note TEXT, PRIMARY KEY(vintage,row_number,period), FOREIGN KEY(vintage,row_number) REFERENCES source_record(vintage,row_number));
      CREATE INDEX observation_series ON observation(vintage,series_key,period);
    """)

def ingest(db, vintage, raw):
    counts = Counter()
    seen = set()
    for i, row in records(raw, vintage):
        source_id = str(i) if vintage == "2019" else row["ObjectID"]
        if not source_id.strip() or source_id in seen:
            raise ValueError("duplicate or empty source ID")
        seen.add(source_id)
        payload = json.dumps(row, ensure_ascii=True, sort_keys=True)
        db.execute("INSERT INTO source_record VALUES (?,?,?,?)", (vintage,i,source_id,payload))
        counts["rows"] += 1
        for period, timeframe, kind, key, unit, value, note in observations(vintage,row):
            candidate = numeric(value) if timeframe == "Annual" and kind == "Production" and period in {str(y) for y in (range(2015,2020) if vintage == "2019" else range(2020,2025))} and unit.strip() else None
            db.execute("INSERT INTO observation VALUES (?,?,?,?,?,?,?,?,?,?)",(vintage,i,period,timeframe,kind,json.dumps(key,ensure_ascii=True),unit,value,candidate,note))
            counts["observations"] += 1
            counts["numericCandidates"] += candidate is not None
            counts["unresolved"] += candidate is None
    for i,row in records(raw,vintage):
        stored = db.execute("SELECT raw_json FROM source_record WHERE vintage=? AND row_number=?",(vintage,i)).fetchone()
        if not stored or json.loads(stored[0]) != row:
            raise ValueError("raw roundtrip")
    return dict(counts)

def main():
    out = Path("h94-production-review")
    out.mkdir(exist_ok=True)
    dbpath = out / "production.sqlite"
    if dbpath.exists():
        raise ValueError("refusing to overwrite review database")
    db = sqlite3.connect(dbpath)
    init_db(db)
    receipts = []
    for vintage,(name,digest,expected,meta_name,meta_digest) in SOURCES.items():
        doc,_ = fetch_catalog(vintage)
        files = {f["name"]:f for f in review(doc,vintage)["files"]}
        raw,meta = get_file(vintage,files[name]),get_file(vintage,files[meta_name])
        if hashlib.sha256(raw).hexdigest()!=digest or hashlib.sha256(meta).hexdigest()!=meta_digest:
            raise ValueError("source vintage changed")
        counts=ingest(db,vintage,raw)
        if counts["rows"] != expected or counts["observations"] != expected*(5 if vintage=="2019" else 1):
            raise ValueError("source receipt mismatch")
        duplicates = db.execute("SELECT COUNT(*) FROM (SELECT series_key,period FROM observation WHERE vintage=? GROUP BY series_key,period HAVING COUNT(*)>1)",(vintage,)).fetchone()[0]
        codes = db.execute("SELECT raw_value,COUNT(*) FROM observation WHERE vintage=? AND numeric_text IS NULL GROUP BY raw_value ORDER BY COUNT(*) DESC LIMIT 30",(vintage,)).fetchall()
        periods = db.execute("SELECT period, timeframe, data_type, COUNT(*), COUNT(numeric_text) FROM observation WHERE vintage=? GROUP BY period,timeframe,data_type ORDER BY period",(vintage,)).fetchall()
        receipt = {"vintage":vintage,"doi":DOI[vintage],"sourceSha256":digest,"metadataSha256":meta_digest,**counts,"duplicateSeriesPeriods":duplicates,"unresolvedExamples":codes,"periods":periods,"published":False}
        receipts.append(receipt)
        (out/(vintage+"-metadata.json")).write_text(json.dumps(metadata(meta),indent=2,ensure_ascii=True)+"\n")
        print("H94_PRODUCTION_REVIEW "+json.dumps(receipt,ensure_ascii=True),flush=True)
    db.commit()
    if db.execute("PRAGMA integrity_check").fetchall()!=[("ok",)] or db.execute("PRAGMA foreign_key_check").fetchall():
        raise ValueError("database integrity")
    db.close()
    (out/"receipts.json").write_text(json.dumps({"releases":receipts,"databaseSha256":hashlib.sha256(dbpath.read_bytes()).hexdigest(),"crossVintageJoined":False,"published":False},indent=2)+"\n")

if __name__=="__main__":
    main()
