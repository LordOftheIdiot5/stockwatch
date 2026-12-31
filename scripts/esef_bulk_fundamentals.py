"""Bulk ESEF annual fundamentals: exact issuer LEI, dated undimensioned IFRS facts.
No quotes, no ranking, no raw report retention. Private review candidate profiles.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import re
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen
from http.client import IncompleteRead
from urllib.error import HTTPError
from email.utils import parsedate_to_datetime
from gleif_isin_lei import valid_lei
from esef_ifrs_pilot import transient
from nasdaq_reference_rollout import RECEIPT, RECEIPT_SHA, get
from private_r2_archive import BUCKET, configuration, immutable_put

ROOT=Path(__file__).resolve().parents[1]
BASE="https://filings.xbrl.org/"
LIMIT=64*1024*1024
REPORT_LIMIT=16*1024*1024
USER_AGENT="Nordl Stockwatch research (+https://stocks.nordl.dev/)"
IFRS=re.compile(r"https?://xbrl\.ifrs\.org/taxonomy/\d{4}-\d{2}-\d{2}/ifrs-full/?")
LEI_NS={"http://standards.iso.org/iso/17442","https://standards.iso.org/iso/17442"}
FIELDS={
    "Revenue":("revenue","duration"),
    # Many issuers tag turnover only under the IFRS 15 or IFRS 17 element. Kept as their own
    # metrics, never merged into "revenue", so two different totals can never conflict.
    "RevenueFromContractsWithCustomers":("revenueFromContracts","duration"),
    "InsuranceRevenue":("insuranceRevenue","duration"),
    "ProfitLoss":("netIncome","duration"),
    "ProfitLossAttributableToOwnersOfParent":("parentNetIncome","duration"),
    "ProfitLossFromOperatingActivities":("operatingIncome","duration"),
    "Assets":("assets","instant"),
    "Liabilities":("liabilities","instant"),
    "Equity":("equity","instant"),
    "EquityAttributableToOwnersOfParent":("parentEquity","instant"),
    "CashAndCashEquivalents":("cash","instant"),
    "CashFlowsFromUsedInOperatingActivities":("operatingCashFlow","duration"),
    "PurchaseOfPropertyPlantAndEquipment":("ppePurchases","duration"),
}
# Bumped when FIELDS change: stored profiles from an older extraction are read again once.
EXTRACTION_VERSION=2
def iso_day(v):
    if not isinstance(v,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",v):
        raise ValueError("date shape")
    return date.fromisoformat(v)
def known_date(v):
    if not isinstance(v,str):return None
    try:
        if len(v)==10:return iso_day(v)
        return datetime.fromisoformat(v.replace("Z","+00:00")).date()
    except ValueError:return None
def fetch(url,limit=LIMIT,*,timeout=45):
    p=urlsplit(url)
    if p.scheme!="https" or p.netloc!="filings.xbrl.org" or p.query or p.fragment:
        raise ValueError("unexpected source URL")
    req=Request(url,headers={"User-Agent":USER_AGENT,"Accept":"application/json"})
    with urlopen(req,timeout=timeout) as r:
        if r.geturl()!=url:raise ValueError("unexpected source redirect")
        raw=r.read(limit+1)
    if len(raw)>limit:raise ValueError("source size")
    return json.loads(raw)


def annual_index(year, fetcher, deadline):
    """Retry only transient reads of one index. Never retry a report or storage operation."""
    url = BASE + f"indexes/filings-{year}.json"
    for attempt in range(1, 4):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            print(f"ESEF_INDEX year={year} status=exhausted", flush=True)
            raise TimeoutError("index time budget")
        try:
            if fetcher is fetch:
                result = fetcher(url, LIMIT, timeout=min(45, remaining))
            else:
                result = fetcher(url, LIMIT)
        except (OSError, IncompleteRead, ValueError) as exc:
            # Never log URLs, source content or exception messages.
            temporary = transient(exc)
            delay = 2 ** (attempt - 1)
            retry = temporary and attempt < 3 and time.monotonic() + delay < deadline
            status = "retry" if retry else ("exhausted" if temporary else "stopped")
            reason = type(getattr(exc, "reason", exc)).__name__
            if isinstance(exc, HTTPError):
                reason = f"http_{exc.code}"
                if exc.code == 404:
                    status = "skipped"
            print(f"ESEF_INDEX year={year} attempt={attempt} status={status} reason={reason}", flush=True)
            if not retry:
                raise
            time.sleep(delay)
            continue
        if time.monotonic() >= deadline:
            print(f"ESEF_INDEX year={year} attempt={attempt} status=exhausted", flush=True)
            raise TimeoutError("index time budget")
        return result


def report_url(v):
    if not isinstance(v,str) or not v:return None
    u=urljoin(BASE,v)
    p=urlsplit(u)
    if p.scheme!="https" or p.netloc!="filings.xbrl.org" or p.query or p.fragment or not p.path.endswith(".json"):
        return None
    return u
REFERENCE_RECEIPTS=(
    ("nordic",RECEIPT_SHA),
    ("euronext","7bc75bf9146cef3d8b00bb28c354903a79724a027f4df58506df1db7523f3c3a"),
)
REFERENCE_MICS={"nordic":{"XSTO","XHEL","XCSE"},"euronext":{"XOSL","XPAR","XAMS","XBRU","XDUB","XLIS","XMIL"}}
def read_reference(client,group,receipt_sha):
    if group not in REFERENCE_MICS or not re.fullmatch(r"[a-f0-9]{64}",receipt_sha):
        raise ValueError("receipt selection")
    receipt=json.loads(get(client,"listing-identity/v1/receipts/"+receipt_sha+".json",receipt_sha))
    digest=receipt["objectSha256"]
    key=receipt["objectKey"]
    source_date=iso_day(receipt["sourceDate"])
    if (receipt.get("schemaVersion")!=1 or receipt.get("readbackVerified") is not True
        or receipt.get("publicPublication") is not False or receipt.get("currentStateEstablished") is not False
        or not re.fullmatch(r"[a-f0-9]{64}",digest)
        or key!="listing-identity/v1/"+group+"/"+source_date.isoformat()+"/"+digest+".json"):
        raise ValueError("reference scope")
    doc=json.loads(get(client,key,digest))
    if (doc.get("schemaVersion")!=1 or doc.get("group")!=group or doc.get("candidateMatches")!=len(doc["records"])
        or doc.get("candidateMatches")!=receipt.get("candidateMatches") or doc.get("sourceDate")!=receipt["sourceDate"]
        or doc.get("publicPublication") is not False or doc.get("currentStateEstablished") is not False):
        raise ValueError("reference mismatch")
    return doc
def reconcile_references(inventory,documents):
    by_id={r["id"]:r for r in inventory}
    if len(by_id)!=len(inventory):raise ValueError("duplicate inventory")
    candidates=defaultdict(set)
    for doc in documents:
        group=doc["group"]
        seen=set()
        for r in doc["records"]:
            i=r["listingId"]
            if i in seen:raise ValueError("duplicate listing in receipt")
            seen.add(i)
            prior=by_id.get(i)
            if (not prior or prior.get("figi")!=r["figi"] or prior.get("mic")!=r["mic"]
                or r["mic"] not in REFERENCE_MICS[group]
                or (prior.get("isin") and prior["isin"]!=r["isin"])
                or r.get("status")!="exact_candidate_join" or r.get("reviewRequired") is not True
                or r.get("pricePublicationAllowed") is not False or not valid_lei(r["lei"])):
                continue
            candidates[i].add((r["lei"],r["isin"],r["mic"]))
    # Cross-receipt conflicts are quarantined rather than choosing an issuer.
    issuers=defaultdict(set)
    pair_ids=defaultdict(set)
    for i,identities in candidates.items():
        for lei,isin,mic in identities:pair_ids[(isin,mic)].add(i)
    for i,identities in candidates.items():
        if len(identities)!=1:continue
        lei,isin,mic=next(iter(identities))
        if len(pair_ids[(isin,mic)])!=1:continue
        issuers[lei].add(i)
    return {k:sorted(v) for k,v in issuers.items()}
def reference_issuers(client):
    inventory=json.loads((ROOT/"data/listing-coverage-v1.json").read_text())["records"]
    docs=[read_reference(client,group,digest) for group,digest in REFERENCE_RECEIPTS]
    return reconcile_references(inventory,docs)
def index_filings(doc,issuers,as_of):
    entities={}
    for e in doc.get("included",[]):
        if e.get("type")!="entity":continue
        lei=e.get("attributes",{}).get("identifier")
        if lei in issuers:
            for k in (str(e["id"]),lei):
                if k in entities and entities[k]!=lei:raise ValueError("ambiguous entity identity")
                entities[k]=lei
    groups=defaultdict(list)
    for f in doc["data"]:
        if f.get("type")!="filing":continue
        a=f["attributes"]; rel=f.get("relationships",{}).get("entity",{})
        eid=(rel.get("data") or {}).get("id")
        related=rel.get("links",{}).get("related")
        lei=entities.get(str(eid))
        if not lei and isinstance(related,str):
            lei=entities.get(urlsplit(related).path.rstrip("/").split("/")[-1])
        if not lei:continue
        end=known_date(a.get("period_end"))
        published=known_date(a.get("published"))
        added=known_date(a.get("date_added"))
        # Added date proves availability in this repository, not issuer publication.
        available=published or added
        fid=a.get("fxo_id")
        u=report_url(a.get("json_url"))
        if (not end or not available or not end<=available<=as_of
            or (as_of-end).days>550 or not isinstance(fid,str) or not fid.startswith(lei+"-")
            or "-ESEF-" not in fid or not u or a.get("error_count")!=0):
            continue
        groups[lei].append({"lei":lei,"periodEnd":end.isoformat(),"published":published.isoformat() if published else None,
                            "availableDate":available.isoformat(),"filingId":fid,"jsonUrl":u,
                            "sourceUrl":BASE+"filing/"+fid,"errorCount":0})
    return groups
def midnight(v):
    if not isinstance(v,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T00:00:00(?:Z)?",v):
        raise ValueError("unsupported xbrl period")
    return iso_day(v[:10])
def period_matches(v,end,kind):
    try:
        boundary=end+timedelta(days=1)
        if kind=="instant":return midnight(v)==boundary
        start,stop=v.split("/")
        a,b=midnight(start),midnight(stop)
        return b==boundary and 350<=(b-a).days<=380
    except (ValueError,TypeError,AttributeError):return False
def numeric(v):
    if not isinstance(v,(str,int,float)) or isinstance(v,bool) or len(str(v))>80:return None
    try:
        x=Decimal(str(v))
        if not x.is_finite() or abs(x)>Decimal("1e18"):return None
        return x
    except (InvalidOperation,ValueError):return None
def extract(report,filing):
    ns=report["documentInfo"]["namespaces"]
    end=iso_day(filing["periodEnd"])
    values=defaultdict(set);starts=defaultdict(set)
    for fact in report["facts"].values():
        d=fact.get("dimensions",{})
        if set(d)!={"concept","entity","period","unit"}:continue
        try:
            prefix,concept=d["concept"].split(":",1)
            ep,lei=d["entity"].split(":",1)
            up,ccy=d["unit"].split(":",1)
        except (ValueError,AttributeError):continue
        if (not IFRS.fullmatch(ns.get(prefix,"")) or concept not in FIELDS or lei!=filing["lei"]
            or ns.get(ep) not in LEI_NS or ns.get(up)!="http://www.xbrl.org/2003/iso4217"
            or not re.fullmatch(r"[A-Z]{3}",ccy)):continue
        metric,kind=FIELDS[concept]
        if not period_matches(d["period"],end,kind):continue
        amount=numeric(fact.get("value"))
        if amount is None:continue
        values[(ccy,metric)].add(amount)
        if kind=="duration":starts[ccy].add(d["period"].split("/")[0][:10])
    by_currency=defaultdict(dict);conflicts=0
    for (ccy,metric),vs in values.items():
        if len(vs)!=1:conflicts+=1;continue
        by_currency[ccy][metric]=format(next(iter(vs)),"f")
    if len(by_currency)!=1:raise ValueError("ambiguous or missing reporting currency")
    ccy,metrics=next(iter(by_currency.items()))
    if len(starts[ccy])!=1:raise ValueError("ambiguous annual period")
    if not {"assets","equity"}<=metrics.keys() or not ({"netIncome","parentNetIncome"}&metrics.keys()):
        raise ValueError("insufficient core annual facts")
    if Decimal(metrics["assets"])<=0:raise ValueError("invalid assets")
    return {"currency":ccy,"periodStart":next(iter(starts[ccy])),"metrics":metrics,"conflictingFacts":conflicts}


# Caller-only private review, separate from the JSON feed and its receipt format.
_IX = "{http://www.xbrl.org/2013/inlineXBRL}"
_X = "{http://www.xbrl.org/2003/instance}"
_HTML = "{http://www.w3.org/1999/xhtml}"
_ISO = "http://www.xbrl.org/2003/iso4217"


PRIVATE_REPORT_LIMIT = 48 * 1024 * 1024


def _reviewed_member(archive, candidates, review):
    """Only the separately reviewed package path can have paired sidecars."""
    name = review["primaryMember"]
    preview = review.get("previewMember")
    if (not isinstance(name, str) or not re.fullmatch(r"(?:[^/]+/)?reports/[^/]+\.xhtml", name)
            or name.endswith("_preview.xhtml") or name.split("/")[-1].startswith("._")
            or ("previewMember" in review and preview != name[:-6]+"_preview.xhtml")):
        raise ValueError("invalid pinned member")
    allowed = {name}
    if preview:
        allowed.add(preview)
    paired = {"__MACOSX/"+p.rsplit("/", 1)[0]+"/._"+p.rsplit("/", 1)[1] for p in allowed}
    members = {}
    for entry in candidates:
        if entry.filename in allowed:
            members[entry.filename] = entry
        elif (entry.filename not in paired or not 26 <= entry.file_size <= 4096
              or archive.read(entry)[:8] != b"\x00\x05\x16\x07\x00\x02\x00\x00"):
            raise ValueError("unreviewed or ambiguous report member")
    if members.keys() != allowed:
        raise ValueError("pinned report member missing")
    return members[name]


def _primary_document(payload, *, review=None):
    import io
    import struct
    import zipfile
    import zlib

    if not payload.startswith(b"PK"):
        if review is not None:
            raise ValueError("review requires a pinned package")
        if len(payload) > REPORT_LIMIT:
            raise ValueError("report size")
        return payload
    # Bound central directory memory before ZipFile builds any member objects.
    # Only ordinary single-disk ZIPs without trailing comments are supported.
    if len(payload) < 22 or payload[-22:-18] != b"PK\x05\x06":
        raise ValueError("invalid package directory")
    disk, parent, count, entries, size, offset, comment = struct.unpack("<4H2IH", payload[-18:])
    if (disk or parent or comment or count != entries or entries > 512 or size > 512*1024
            or offset + size != len(payload) - 22):
        raise ValueError("package directory size")
    try:
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            if len(archive.infolist()) != entries:
                raise ValueError("package directory count")
            seen, primary, total = set(), [], 0
            for entry in archive.infolist():
                name = entry.filename.casefold()
                parts = name.rstrip("/").split("/")
                if review is not None and (not name.isprintable() or any(
                        part.endswith((" ", ".")) for part in parts)):
                    raise ValueError("unsafe reviewed package path")
                if (name in seen or entry.orig_filename != entry.filename or "\\" in name
                        or ":" in name or any(p in ("", ".", "..") for p in parts)
                        or entry.flag_bits & 1 or entry.compress_type not in (0, 8)
                        or (entry.external_attr >> 16) & 0o170000 == 0o120000):
                    raise ValueError("unsafe package member")
                seen.add(name)
                total += entry.file_size
                if len(seen) > 512 or total > LIMIT:
                    raise ValueError("package size")
                if not entry.is_dir() and name.endswith((".xhtml", ".xht", ".htm", ".html")):
                    if review is not None or len(parts) == 1 or "reports" in parts[:-1]:
                        primary.append(entry)
                    elif "meta-inf" not in parts[:-1]:
                        raise ValueError("ambiguous report location")
            if review is not None:
                entry, limit = _reviewed_member(archive, primary, review), PRIVATE_REPORT_LIMIT
            elif len(primary) == 1:
                entry, limit = primary[0], REPORT_LIMIT
            else:
                raise ValueError("missing or ambiguous primary report")
            if entry.file_size > limit or entry.file_size > 200 * entry.compress_size:
                raise ValueError("report size")
            with archive.open(entry) as fp:
                doc = fp.read(limit + 1)
            if len(doc) != entry.file_size:
                raise ValueError("report size mismatch")
            if review is not None and hashlib.sha256(doc).hexdigest() != review["primarySha256"]:
                raise ValueError("unverified primary report digest")
            return doc
    except (zipfile.BadZipFile, OSError, EOFError, RuntimeError, zlib.error, UnicodeError):
        raise ValueError("invalid report package") from None


def _inline_tree(document):
    import io
    from defusedxml import ElementTree as et
    from defusedxml.common import DefusedXmlException

    ns, ids = {}, set()
    depth = count = 0
    try:
        events = et.iterparse(io.BytesIO(document), events=("start-ns", "start", "end"),
                              forbid_dtd=True, forbid_entities=True, forbid_external=True)
        for event, node in events:
            if event == "start-ns":
                key, uri = node
                # Only root bindings may resolve QName values. A sibling
                # declaration cannot grant a prefix to another statement.
                if depth and key not in ns:
                    continue
                if ns.setdefault(key, uri) != uri:
                    raise ValueError("namespace redefinition")
            elif event == "start":
                count += 1
                depth += 1
                if count > 200000 or depth > 128 or len(ns) > 512:
                    raise ValueError("document complexity")
                if node.tag.startswith(_IX) and node.get("target", ""):
                    raise ValueError("unsupported report target")
                if "id" in node.attrib:
                    if not node.get("id") or node.get("id") in ids:
                        raise ValueError("empty or duplicate id")
                    ids.add(node.get("id"))
            else:
                depth -= 1
    except (DefusedXmlException, et.ParseError, LookupError, UnicodeError):
        raise ValueError("unsafe or malformed XML") from None
    root = events.root
    if root.tag != _HTML+"html" or len(list(root.iter(_IX+"resources"))) != 1:
        raise ValueError("expected one inline report")
    return root, ns


def _group_period(context, review):
    if context.find(".//"+_X+"segment") is not None or context.find(".//"+_X+"scenario") is not None:
        raise ValueError("dimensioned context")
    if [n.tag for n in context] != [_X+"entity", _X+"period"]:
        raise ValueError("invalid annual context")
    entity, period = context
    if len(entity) != 1 or entity[0].tag != _X+"identifier" or entity[0].get("scheme") not in LEI_NS:
        raise ValueError("invalid identity scheme")
    if len(entity[0]) or entity[0].text != review["lei"]:
        raise ValueError("issuer identity mismatch")
    if not any(len(n) for n in period):
        dates = [(n.tag, n.text) for n in period]
        if dates == [(_X+"instant", review["periodEnd"])]:
            return "instant"
        if dates == [(_X+"startDate", review["periodStart"]), (_X+"endDate", review["periodEnd"])]:
            return "duration"
    raise ValueError("annual period mismatch")


def _inline_amount(node, ns, *, reviewed=False):
    if (len(node) or "continuedAt" in node.attrib or node.get("sign", "") not in ("", "-")
            or "{http://www.w3.org/2001/XMLSchema-instance}nil" in node.attrib
            or not re.fullmatch(r"-?[0-9]{1,2}", node.get("scale", "0"))
            or not re.fullmatch(r"INF|-?[0-9]{1,2}", node.get("decimals", ""))):
        raise ValueError("unsupported amount")
    text = (node.text or "").strip()
    if "precision" in node.attrib or len(text) > 48:
        raise ValueError("amount size or precision")
    if "format" in node.attrib:
        prefix, _, fmt = node.get("format").partition(":")
        if (ns.get(prefix) not in {"http://www.xbrl.org/inlineXBRL/transformation/2020-02-12",
                                  "http://www.xbrl.org/inlineXBRL/transformation/2022-02-16"}
                or fmt not in ("num-dot-decimal", "num-comma-decimal")):
            raise ValueError("unsupported amount format")
        if reviewed and re.fullmatch(r"[0-9]{1,3}([ \u00a0\u202f])[0-9]{3}(?:\1[0-9]{3})*(?:[.,][0-9]+)?", text):
            decimal_mark = "," if fmt == "num-comma-decimal" else "."
            if any(ch in text and ch != decimal_mark for ch in ",."):
                raise ValueError("mixed amount separators")
            text = "".join(text.split())
        if fmt == "num-comma-decimal":
            text = text.translate(str.maketrans(",.", ".,"))
        if re.fullmatch(r"[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?", text):
            text = text.replace(",", "")
    scale = int(node.get("scale", "0"))
    if abs(scale) > 12 or not re.fullmatch(r"[0-9]{1,19}(?:\.[0-9]{1,8})?", text):
        raise ValueError("invalid amount")
    amount = Decimal(node.get("sign", "")+text).scaleb(scale)
    if amount.copy_abs() > Decimal("1e18"):
        raise ValueError("amount out of range")
    return amount


_SHEET = {"assets", "equity", "liabilities", "cash"}
_FLOW = {"operatingCashFlow"}
_RESULT = {"revenue", "netIncome"}
_STATEMENT_TITLES = {
    "consolidatedfinancialstatements": _SHEET | _FLOW | _RESULT,
    "consolidatedstatementoffinancialposition": _SHEET,
    "consolidatedbalancesheet": _SHEET,
    "groupbalancesheet": _SHEET,
    "koncernensbalansr\u00e4kning": _SHEET,
    "koncernrapport\u00f6verfinansiellst\u00e4llning": _SHEET,
    "consolidatedincomestatement": _RESULT,
    "groupincomestatement": _RESULT,
    "consolidatedstatementofprofitorloss": _RESULT,
    "koncernensresultatr\u00e4kning": _RESULT,
    "koncernresultatr\u00e4kning": _RESULT,
    "consolidatedcashflowstatement": _FLOW,
    "consolidatedstatementofcashflows": _FLOW,
    "groupcashflowstatement": _FLOW,
    "koncernenskassafl\u00f6desanalys": _FLOW,
}


def _statement_anchors(root, claims):
    """Match exact reviewed heading IDs or one-based body element ordinals.

    Only explicitly linked facts in the same section can qualify. An intervening
    heading, parent label or hidden subtree cannot establish group evidence.
    """
    if (not isinstance(claims, dict) or not 1 <= len(claims) <= 500
            or any(not isinstance(s, str) or not re.fullmatch(r"[\w.:-]{1,72}|@[1-9]\d{0,5}", s)
                   for pair in claims.items() for s in pair)):
        raise ValueError("invalid statement locators")
    body = root.find(_HTML+"body")
    if body is None:
        raise ValueError("statement body missing")
    ordinals = {node: "@"+str(i) for i, node in enumerate(body.iter(), 1)}
    anchors = {}
    headings = {_HTML+"h"+str(i) for i in range(1, 7)}
    labels = {_HTML+k for k in ("p", "span", "div", "strong", "th", "caption")}

    def hidden(node):
        style = "".join(node.get("style", "").casefold().split())
        return (node.tag in (_IX+"header", _IX+"hidden", _HTML+"style", _HTML+"script", _HTML+"template")
                or "hidden" in node.attrib or node.get("aria-hidden", "").casefold() == "true"
                or "display:none" in style or "visibility:hidden" in style)

    generation = 0

    def visit(node, active):
        nonlocal generation
        if hidden(node):
            return
        if node.tag == _IX+"nonFraction":
            fid = node.get("id")
            if fid in claims:
                if not active or claims[fid] not in active[0]:
                    raise ValueError("missing reviewed consolidated heading")
                anchors[node] = (claims[fid], active[1])
            return
        for child in node:
            if hidden(child):
                continue
            heading = child.tag in headings or child.get("role") == "heading"
            if heading or (child.tag in labels and len(child) <= 16
                           and all(x.tag in (_HTML+"span", _HTML+"b", _HTML+"strong") for x in child)):
                label = "".join("".join(child.itertext()).casefold().split())
                # A non-group title can be a plain text block, including a
                # suffix such as "income statement of the parent company".
                boundary = any(word in label for word in (
                    "parent", "separate", "standalone", "companyonly", "individualfinancial",
                    "companyfinancialstatements", "companyincomestatement", "companybalancesheet",
                    "companycashflow", "moderbolag", "moderselskab", "issueronly",
                ))
                if heading or boundary or label in _STATEMENT_TITLES:
                    active = None
                    generation += 1
                if not boundary and label in _STATEMENT_TITLES and not any(hidden(e) for e in child.iter()):
                    anchor = child.get("id", "")
                    if anchor.startswith("@"):
                        raise ValueError("ambiguous ordinal heading")
                    active = ((anchor, ordinals[child]), _STATEMENT_TITLES[label])
            before = generation
            visit(child, active)
            if generation != before:
                # A nested section cannot export its heading or restore an older one.
                active = None

    visit(body, None)
    if len(anchors) != len(claims):
        raise ValueError("unresolved statement locator")
    return anchors


def review_issuer_lines(payload, review):
    """Offline only. The reviewer pins both package and primary digests, exact
    reviewed contexts and a map from each fact ID to its group heading locator.
    No unreviewed metric is returned. Attach the exact roster identity in DATA36.
    """
    from decimal import Context, localcontext

    required = {"sha256", "lei", "periodStart", "periodEnd", "currency", "scope",
                "groupContexts", "primaryMember", "primarySha256", "lineHeadings"}
    if not isinstance(review, dict) or review.keys() - {"previewMember"} != required:
        raise ValueError("missing or unexpected review fields")
    with localcontext(Context(prec=50)):
        return _inspect_private(payload, review, reviewed=True)


def inspect_issuer_package(payload, review):
    '''Offline only. The reviewer supplies the original file digest, exact LEI,
    consolidated statement context IDs, annual dates and reporting currency.
    Never infer group scope from a name, available facts, or a missing dimension.
    No receipt, permission, publication or collection is produced by this call.
    '''
    from decimal import Context, localcontext

    # Insulate both scaled values and balance comparisons from caller precision.
    with localcontext(Context(prec=50)):
        return _inspect_private(payload, review)


def _inspect_private(payload, review, *, reviewed=False):
    if not isinstance(payload, bytes) or not 0 < len(payload) <= LIMIT:
        raise ValueError("package size")
    if not isinstance(review, dict) or hashlib.sha256(payload).hexdigest() != review.get("sha256"):
        raise ValueError("unverified package digest")
    if not valid_lei(review.get("lei")):
        raise ValueError("invalid issuer identity")
    start, end = iso_day(review.get("periodStart")), iso_day(review.get("periodEnd"))
    if not 350 <= (end-start).days+1 <= 380:
        raise ValueError("invalid annual period")
    currency = review.get("currency")
    if currency not in ("DKK", "EUR", "NOK", "SEK", "USD", "GBP", "CHF"):
        raise ValueError("invalid currency unit")
    refs = review.get("groupContexts")
    if (review.get("scope") != "consolidated" or not isinstance(refs, list) or not 1 <= len(refs) <= 512
            or any(not isinstance(r, str) or not 1 <= len(r) <= 256 for r in refs)
            or len(set(refs)) != len(refs)):
        raise ValueError("missing consolidated scope")

    root, ns = _inline_tree(_primary_document(payload, review=review if reviewed else None))
    anchors = _statement_anchors(root, review["lineHeadings"]) if reviewed else {}
    lines, precision = [], {}
    resources = root.find(".//"+_IX+"resources")
    contexts = {c.get("id"): c for c in resources.findall(_X+"context")}
    if set(refs) - contexts.keys():
        raise ValueError("missing reviewed context")
    periods = {r: _group_period(contexts[r], review) for r in refs}
    units = {u.get("id"): u for u in resources.findall(_X+"unit") if u.get("id")}
    values, used, taxonomies = {}, set(), set()
    for node in root.iter(_IX+"nonFraction"):
        prefix, _, concept = node.get("name", "").partition(":")
        if not prefix or prefix not in ns:
            raise ValueError("unverified fact namespace")
        taxonomy = ns[prefix]
        if concept not in FIELDS or not IFRS.fullmatch(taxonomy):
            continue
        ref = node.get("contextRef")
        if ref not in periods:
            # Ignore comparatives and dimensional breakdowns, but a second
            # undimensioned statement for this year cannot be silently ignored.
            c = contexts.get(ref)
            if c is None:
                raise ValueError("unknown fact context")
            if c.find(".//"+_X+"segment") is not None or c.find(".//"+_X+"scenario") is not None:
                continue
            dates = [n.text for n in c.findall(_X+"period/*") if n.tag in (_X+"instant", _X+"endDate")]
            if len(dates) != 1 or iso_day(dates[0]) == end:
                raise ValueError("ambiguous statement scope")
            continue
        metric, kind = FIELDS[concept]
        if periods[ref] != kind:
            raise ValueError("fact period type")
        unit = units.get(node.get("unitRef"))
        if unit is None or len(unit) != 1 or unit[0].tag != _X+"measure" or len(unit[0]):
            raise ValueError("unsupported unit")
        code, _, ccy = (unit[0].text or "").partition(":")
        if ns.get(code) != _ISO or ccy != currency:
            raise ValueError("unexpected currency unit")
        used.add(ref)
        taxonomies.add(taxonomy)
        amount = _inline_amount(node, ns, reviewed=reviewed)
        if values.setdefault(metric, amount) != amount:
            raise ValueError("conflicting duplicate fact")
        if reviewed:
            dec = node.get("decimals")
            if precision.setdefault(metric, dec) != dec:
                raise ValueError("conflicting precision")
        if node in anchors:
            heading, allowed = anchors[node]
            scale = int(node.get("scale", "0"))
            if (metric not in allowed or dec == "INF" or scale not in (0, 3, 6, 9)
                    or -amount.as_tuple().exponent != int(dec)):
                raise ValueError("unsupported statement heading or precision")
            locator = f"#{heading} / #{node.get('id')} / {concept} / {ref}"
            if len(locator) > 240 or not locator.isprintable():
                raise ValueError("unsupported statement locator")
            lines.append(dict(lei=review["lei"], sha256=review["sha256"], metric=metric,
                              reported=format(amount.scaleb(-scale), "f"), scale=scale, decimals=int(dec),
                              unit=currency, start=review["periodStart"] if kind == "duration" else None,
                              end=review["periodEnd"], scope="consolidated", verified=True,
                              basis="reported_total", locator=locator))
    if not {"assets", "equity", "netIncome"} <= values.keys() or values["assets"] <= 0:
        raise ValueError("missing or invalid group core")
    if used != set(refs) or len(taxonomies) != 1:
        raise ValueError("ambiguous consolidated scope")
    if "liabilities" in values and values["assets"] != values["equity"] + values["liabilities"]:
        raise ValueError("balance conflict")
    if reviewed:
        if len(lines) != len(anchors):
            raise ValueError("unverified annual line context")
        return {"lines": lines, "publication": "private_review_only",
                "primarySha256": review["primarySha256"], "primaryMember": review["primaryMember"],
                "metrics": {r["metric"]: format(values[r["metric"]], "f") for r in lines}}
    return {"issuerLei": review["lei"], "sha256": review["sha256"],
            "periodStart": start.isoformat(), "periodEnd": end.isoformat(),
            "currency": currency, "scope": "reviewed_consolidated_contexts",
            "publication": "private_review_only",
            "metrics": {k: format(v.normalize(), "f") for k, v in values.items()}}



def combine(versions,filings,listings):
    if not versions:raise ValueError("no usable filing")
    base=versions[0]
    if any((v["currency"],v["periodStart"])!=(base["currency"],base["periodStart"]) for v in versions):
        raise ValueError("conflicting report scope")
    # Keep only values consistently present across all selected versions.
    common=set.intersection(*(set(v["metrics"]) for v in versions))
    metrics={k:base["metrics"][k] for k in sorted(common)
             if len({Decimal(v["metrics"][k]) for v in versions})==1}
    if not {"assets","equity"}<=metrics.keys() or not ({"netIncome","parentNetIncome"}&metrics.keys()):
        raise ValueError("conflicting core facts")
    return {"issuerLei":filings[0]["lei"],"listingIds":listings,"periodEnd":filings[0]["periodEnd"],
            "periodStart":base["periodStart"],"currency":base["currency"],"metrics":metrics,
            "sourceFilings":[{k:f[k] for k in ("sourceUrl","jsonUrl","published","availableDate")} for f in filings],
            "scope":"undimensioned_issuer_annual_facts_consolidation_unconfirmed",
            "valuationStatus":"review_and_price_required","publication":"private_review_only",
            "extractionVersion":EXTRACTION_VERSION}
def collect(issuers,as_of,max_issuers=60,fetcher=fetch,prior=None,pace_seconds=4):
    prior=prior or {}
    if prior.get("runStatus")=="access_denied":
        return {**prior,"asOf":as_of.isoformat(),"attemptedIssuers":0}
    if prior.get("retryNotBefore") and iso_day(prior["retryNotBefore"])>as_of:
        return {**prior,"asOf":as_of.isoformat(),"runStatus":"rate_limit_cooldown","attemptedIssuers":0}
    groups=defaultdict(list);counts=Counter()
    # Both indexes share this budget. The workflow retains its outer timeout.
    deadline = time.monotonic() + 180
    for year in (as_of.year-1,as_of.year):
        try:doc=annual_index(year,fetcher,deadline)
        except HTTPError as e:
            if e.code==404:continue
            raise
        for lei,rows in index_filings(doc,issuers,as_of).items():groups[lei].extend(rows)
    profiles={r["issuerLei"]:{**r,"listingIds":issuers[r["issuerLei"]]} for r in prior.get("profiles",[]) if r.get("issuerLei") in issuers}
    outcomes={k:v for k,v in prior.get("outcomes",{}).items() if k in issuers}
    attempted=0;retry=None;denied=False;accepted_new=0
    for lei,filings in sorted(groups.items()):
        newest=max(f["periodEnd"] for f in filings)
        candidates={f["jsonUrl"]:f for f in filings if f["periodEnd"]==newest}
        selected=sorted(candidates.values(),key=lambda f:f["filingId"])
        signature=hashlib.sha256(json.dumps(selected,sort_keys=True).encode()).hexdigest()
        if (lei in profiles and profiles[lei]["periodEnd"]==newest and {f["jsonUrl"] for f in profiles[lei]["sourceFilings"]}==set(candidates)
            and profiles[lei].get("extractionVersion")==EXTRACTION_VERSION):
            counts["already_acquired"]+=1;continue
        if lei in profiles and profiles[lei]["periodEnd"]==newest:counts["re_extracted"]+=1
        if outcomes.get(lei)=={"signature":signature,"status":"review_required"}:
            counts["already_review_required"]+=1;continue
        if attempted>=max_issuers:break
        attempted+=1
        if len(selected)>4:
            counts["too_many_versions"]+=1
            outcomes[lei]={"signature":signature,"status":"review_required"};continue
        try:
            versions=[]
            for f in selected:
                if fetcher is fetch:time.sleep(pace_seconds)
                versions.append(extract(fetcher(f["jsonUrl"],REPORT_LIMIT),f))
            profiles[lei]=combine(versions,selected,issuers[lei]);accepted_new+=1
            outcomes.pop(lei,None)
        except HTTPError as e:
            counts["http_"+str(e.code)]+=1
            if e.code in (401,403):
                denied=True;break
            if e.code==429:
                retry=as_of+timedelta(days=1)
                h=e.headers.get("Retry-After") if e.headers else None
                if h:
                    try:
                        if h.isdigit():end=datetime.now(timezone.utc)+timedelta(seconds=int(h))
                        else:end=parsedate_to_datetime(h)
                        retry=max(retry,end.date()+timedelta(days=1))
                    except (ValueError,TypeError,OverflowError):pass
                break
        except (ValueError,KeyError,TypeError,AttributeError,InvalidOperation,OverflowError):
            counts["report_review_required"]+=1
            outcomes[lei]={"signature":signature,"status":"review_required"}
        except (TimeoutError,OSError):
            counts["source_unavailable"]+=1
    ordered=sorted(profiles.values(),key=lambda r:r["issuerLei"])
    return {"schemaVersion":1,"asOf":as_of.isoformat(),"source":BASE,"publication":"private_review_only",
            "issuerUniverse":len(issuers),"listingUniverse":sum(map(len,issuers.values())),
            "indexMatchedIssuers":len(groups),"attemptLimit":max_issuers,"attemptedIssuers":attempted,
            "acceptedIssuers":len(ordered),"acceptedListings":sum(len(r["listingIds"]) for r in ordered),
            "newOrUpdatedIssuers":accepted_new,"retryNotBefore":retry.isoformat() if retry else None,
            "runStatus":"access_denied" if denied else ("rate_limited" if retry else "evaluated"),"skips":dict(counts),"profiles":ordered,"outcomes":outcomes}
def archive(client,report):
    raw=json.dumps(report,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    digest=hashlib.sha256(raw).hexdigest()
    key="issuer-fundamentals/v1/esef/"+report["asOf"]+"/"+digest+".json"
    immutable_put(client,raw,key,{"dataset":"esef-annual-fundamentals","publicpublication":"false"},"application/json")
    if get(client,key,digest)!=raw:raise ValueError("profile readback")
    return key
POINTER="issuer-fundamentals/v1/esef/current.json"
SEED="issuer-fundamentals/v1/esef/2026-12-01/6155f9c99ec0cb8c48aa5b489ebb72900a2312dc2ab8011af818207b58636e08.json"
STATE_KEY=re.compile(r"issuer-fundamentals/v1/esef/(\d{4}-\d{2}-\d{2})/([a-f0-9]{64})\.json")
def load_prior(client):
    try:
        obj=client.get_object(Bucket=BUCKET,Key=POINTER)
    except Exception as e:
        if getattr(e,"response",{}).get("ResponseMetadata",{}).get("HTTPStatusCode")!=404:raise
        key=SEED
    else:
        body=obj["Body"]
        try:
            if not 0<obj["ContentLength"]<=4096:raise ValueError("state pointer bound")
            p=json.loads(body.read(4097))
        finally:body.close()
        if p.get("schemaVersion")!=1 or p.get("publication")!="private_review_only":raise ValueError("pointer scope")
        key=p["objectKey"]
    match=STATE_KEY.fullmatch(key)
    if not match:raise ValueError("state key")
    state=json.loads(get(client,key,match[2]))
    if (state.get("schemaVersion")!=1 or state.get("publication")!="private_review_only"
        or state.get("asOf")!=match[1] or len(state["profiles"])!=state["acceptedIssuers"]
        or len({r["issuerLei"] for r in state["profiles"]})!=len(state["profiles"])):
        raise ValueError("invalid prior report")
    # First actual acquisition stopped on HTTP 429 before durable cooldown
    # was implemented. Do not fetch again on the same UTC day.
    if key==SEED and state.get("skips",{}).get("http_429"):
        state["retryNotBefore"]=(iso_day(state["asOf"])+timedelta(days=1)).isoformat()
    return state

def save_pointer(client,key):
    if not STATE_KEY.fullmatch(key):raise ValueError("state key")
    raw=json.dumps({"schemaVersion":1,"objectKey":key,"publication":"private_review_only"},sort_keys=True,separators=(",",":")).encode()
    client.put_object(Bucket=BUCKET,Key=POINTER,Body=raw,ContentType="application/json")
    if get(client,POINTER,hashlib.sha256(raw).hexdigest())!=raw:raise ValueError("pointer readback")

def claim_day(client,day):
    """One bounded source attempt per UTC day across all workflow triggers."""
    raw=json.dumps({"schemaVersion":1,"day":day.isoformat(),"purpose":"esef_daily_attempt"},sort_keys=True,separators=(",",":")).encode()
    key="issuer-fundamentals/v1/esef/attempts/"+day.isoformat()+".json"
    return immutable_put(client,raw,key,{"dataset":"esef-attempt","publicpublication":"false"},"application/json")=="created"

def coverage_review(state,issuers,inventory):
    """Private readback coverage audit; aggregate only, never export issuer facts."""
    by_id={r["id"]:r for r in inventory}
    if len(by_id)!=len(inventory):raise ValueError("duplicate inventory")
    counts=Counter();currencies=Counter();periods=Counter();venues=Counter();sectors=Counter()
    matched=set();matched_listings=set();stale=0;metric_coverage=Counter()
    as_of=iso_day(state["asOf"])
    for row in state["profiles"]:
        lei=row["issuerLei"]
        if not valid_lei(lei) or row.get("publication")!="private_review_only":
            raise ValueError("profile identity or rights")
        current=set(issuers.get(lei,[]))
        ids=set(row["listingIds"])
        exact=ids & current & by_id.keys()
        if not exact:
            counts["no_current_reference"]+=1
            continue
        if lei in matched or exact & matched_listings:raise ValueError("duplicate covered identity")
        start,end=iso_day(row["periodStart"]),iso_day(row["periodEnd"])
        if not 350<=(end-start).days+1<=380 or end>as_of:raise ValueError("annual period")
        if not re.fullmatch(r"[A-Z]{3}",row["currency"]):raise ValueError("currency")
        if not row.get("sourceFilings"):raise ValueError("source evidence")
        for f in row["sourceFilings"]:
            if not report_url(f["jsonUrl"]) or not end<=iso_day(f["availableDate"])<=as_of:raise ValueError("source date")
        if any(numeric(v) is None for v in row["metrics"].values()):raise ValueError("metric")
        matched.add(lei);matched_listings.update(exact)
        currencies[row["currency"]]+=1;periods[str(end.year)]+=1
        stale+=(as_of-end).days>550
        for metric in row["metrics"]:metric_coverage[metric]+=1
        for v in {by_id[i].get("mic") or "unclassified" for i in exact}:venues[v]+=1
        for v in {by_id[i].get("sector") or "unclassified" for i in exact}:sectors[v]+=1
    return {"asOf":state["asOf"],"storedIssuers":len(state["profiles"]),"currentReferenceIssuers":len(issuers),
            "currentReferenceListings":sum(len(v) for v in issuers.values()),"matchedIssuers":len(matched),
            "matchedListings":len(matched_listings),"missingIssuerProfiles":len(set(issuers)-matched),
            "staleAnnualProfiles":stale,"currencies":dict(currencies),"periodEndYears":dict(periods),
            "metricsByIssuer":dict(metric_coverage),"venuesByIssuer":dict(venues),"sectorsByIssuer":dict(sectors),
            "exclusions":dict(counts),"sourceRunStatus":state.get("runStatus"),"retryNotBefore":state.get("retryNotBefore"),
            "readbackVerified":True,"publicPublication":False,"consolidationVerified":False}

def hold_receipt(prior,today,reason):
    """Report only the verified prior private state; never call a hold a new acquisition."""
    if reason not in {"source_hold","daily_attempt_already_recorded","completed_today","source_response_hold"}:
        raise ValueError("hold reason")
    as_of=iso_day(prior["asOf"])
    accepted=prior["acceptedIssuers"]
    if as_of>today or type(accepted) is not int or accepted<0:raise ValueError("hold evidence")
    status=prior.get("runStatus")
    return {"reason":reason,"checkedAt":today.isoformat(),"priorAsOf":as_of.isoformat(),
            "priorAcceptedIssuers":accepted,"priorRunStatus":status if status in {"evaluated","rate_limited","rate_limit_cooldown","access_denied"} else "unknown",
            "priorReadbackVerified":True,"newAcquisition":False,"publicPublication":False}

def main():
    import os
    import boto3
    from botocore.config import Config
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--max-issuers",type=int,default=25,choices=range(1,61))
    p.add_argument("--replay-only",action="store_true",help="Verify prior state without external acquisition or writes")
    p.add_argument("--coverage-only",action="store_true",help="Audit private profiles against current exact reference receipts, no source requests or writes")
    p.add_argument("--reference-only",action="store_true",help="Verify expanded issuer scope without source requests or writes")
    a=p.parse_args()
    account=configuration(os.environ,smoke_only=True)
    client=boto3.client("s3",endpoint_url=f"https://{account}.r2.cloudflarestorage.com",region_name="auto",
        aws_access_key_id=os.environ["STOCKWATCH_R2_ACCESS_KEY_ID"],aws_secret_access_key=os.environ["STOCKWATCH_R2_SECRET_ACCESS_KEY"],
        config=Config(signature_version="s3v4",connect_timeout=15,read_timeout=45,retries={"max_attempts":2}))
    if a.reference_only:
        issuers=reference_issuers(client)
        print("ESEF_REFERENCE_SCOPE "+json.dumps({"groups":[r[0] for r in REFERENCE_RECEIPTS],"issuers":len(issuers),"listings":sum(map(len,issuers.values())),"readbackVerified":True,"publication":"private_review_only"}),flush=True)
        return
    prior=load_prior(client)
    if a.coverage_only:
        inventory=json.loads((ROOT/"data/listing-coverage-v1.json").read_text())["records"]
        print("N101_EUROPE_COVERAGE "+json.dumps(coverage_review(prior,reference_issuers(client),inventory)),flush=True)
        return
    if a.replay_only:
        print("ESEF_REPLAY "+json.dumps({k:v for k,v in prior.items() if k not in ("profiles","outcomes")}|{"readbackVerified":True}),flush=True)
        return
    acquire(client,prior,datetime.now(timezone.utc).date(),a.max_issuers)


def acquire(client,prior,today,max_issuers):
    if prior.get("runStatus")=="access_denied" or (prior.get("retryNotBefore") and iso_day(prior["retryNotBefore"])>today):
        print("ESEF_HOLD "+json.dumps(hold_receipt(prior,today,"source_hold")),flush=True)
        return
    if prior.get("asOf")==today.isoformat():
        print("ESEF_HOLD "+json.dumps(hold_receipt(prior,today,"completed_today")),flush=True)
        return
    if not claim_day(client,today):
        print("ESEF_HOLD "+json.dumps(hold_receipt(prior,today,"daily_attempt_already_recorded")),flush=True)
        return
    result=collect(reference_issuers(client),today,max_issuers,prior=prior)
    if result["runStatus"] in ("rate_limit_cooldown","access_denied") and not result.get("attemptedIssuers"):
        print("ESEF_HOLD "+json.dumps(hold_receipt(prior,today,"source_response_hold")|{"runStatus":result["runStatus"],"retryNotBefore":result.get("retryNotBefore")}),flush=True)
        return
    if not result["acceptedIssuers"]:raise ValueError("no usable annual fundamentals")
    key=archive(client,result)
    save_pointer(client,key)
    print("ESEF_BULK "+json.dumps({k:v for k,v in result.items() if k not in ("profiles","outcomes")}|{"privateObject":key,"readbackVerified":True}),flush=True)
if __name__=="__main__":
    try:main()
    except Exception as e:
        print("ESEF_BULK_FAILED "+type(e).__name__,flush=True)
        raise SystemExit(1) from None
