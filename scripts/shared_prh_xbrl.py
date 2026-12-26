"""Bounded, offline XBRL instance parser for synthetic fixtures only.

No schema retrieval, taxonomy resolution, live ingestion or publication.
"""
from datetime import date
from hashlib import sha256
import re
from xml.parsers import expat
from xml.etree import ElementTree as ET

X = "{http://www.xbrl.org/2003/instance}"
L = "{http://www.xbrl.org/2003/linkbase}"
H = "{http://www.w3.org/1999/xlink}"
N = "{urn:nordl:synthetic:accounting}"
SCHEMA = "https://example.invalid/synthetic.xsd"
ENTITY = "synthetic:company"
SCHEME = "urn:nordl:synthetic:entity"
LIMIT = 4 * 1024 * 1024
CONCEPTS = {N + "Assets": "instant", N + "Revenue": "duration"}


def _fail(*_):
    raise ValueError("prohibited XML construct")


def _tree(raw):
    if not isinstance(raw, bytes) or not 0 < len(raw) <= LIMIT:
        raise ValueError("invalid byte size")
    # Restrict to UTF-8; no alternate encodings or DTD processing.
    # Synthetic contract: UTF-8 without BOM, no NUL or alternate declaration.
    # Both passes consume the same decoded text; the digest remains raw bytes.
    if raw.startswith(b"\xef\xbb\xbf") or b"\x00" in raw:
        raise ValueError("unsupported XML encoding")
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeError as exc:
        raise ValueError("unsupported XML encoding") from exc
    parser = expat.ParserCreate(encoding="UTF-8", namespace_separator="}")
    def declaration(version, encoding, standalone):
        if version != "1.0" or (encoding is not None and encoding.lower() != "utf-8"):
            raise ValueError("unsupported XML declaration")

    parser.XmlDeclHandler = declaration
    parser.StartDoctypeDeclHandler = _fail
    parser.EntityDeclHandler = _fail
    parser.ExternalEntityRefHandler = _fail
    parser.ProcessingInstructionHandler = _fail
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    depth = nodes = 0

    def start(*_):
        nonlocal depth, nodes
        depth += 1
        nodes += 1
        if depth > 24 or nodes > 20000:
            raise ValueError("XML complexity limit")

    def end(*_):
        nonlocal depth
        depth -= 1

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    try:
        parser.Parse(text, True)
        return ET.fromstring(text)
    except (expat.ExpatError, ET.ParseError) as exc:
        raise ValueError("invalid XML") from exc


def _one(parent, tag):
    matches = parent.findall(tag)
    if len(matches) != 1:
        raise ValueError("missing or duplicate element")
    return matches[0]


def _leaf(node):
    if len(node) or not node.text or not node.text.strip():
        raise ValueError("invalid leaf")
    return node.text.strip()


def _date(node):
    value = _leaf(node)
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("invalid date")
    date.fromisoformat(value)
    return value


def _children(node, allowed):
    if any(child.tag not in allowed for child in node):
        raise ValueError("unsupported context or unit structure")


def parse_synthetic_instance(raw):
    root = _tree(raw)
    if root.tag != X + "xbrl":
        raise ValueError("not an XBRL instance")
    ref = _one(root, L + "schemaRef")
    if ref.get(H + "href") != SCHEMA or len(ref):
        raise ValueError("unapproved taxonomy")
    # Reject unknown top-level content rather than interpreting it.
    _children(root, {L + "schemaRef", X + "context", X + "unit", *CONCEPTS})
    contexts = {}
    for ctx in root.findall(X + "context"):
        _children(ctx, {X + "entity", X + "period"})
        cid = ctx.get("id")
        if not cid or cid in contexts:
            raise ValueError("invalid context ID")
        entity = _one(ctx, X + "entity")
        _children(entity, {X + "identifier"})
        identifier = _one(entity, X + "identifier")
        if identifier.get("scheme") != SCHEME or _leaf(identifier) != ENTITY:
            raise ValueError("entity mismatch")
        period = _one(ctx, X + "period")
        _children(period, {X + "instant", X + "startDate", X + "endDate"})
        if len(period) == 1:
            start, end = None, _date(_one(period, X + "instant"))
        elif len(period) == 2:
            start = _date(_one(period, X + "startDate"))
            end = _date(_one(period, X + "endDate"))
            if start > end:
                raise ValueError("inverted period")
        else:
            raise ValueError("unsupported period")
        contexts[cid] = (start, end)
    # Use a deliberately fixed synthetic unit token, not unresolved QName
    # text. Real XBRL unit QName resolution is a separate acceptance gate.
    units = set()
    for unit in root.findall(X + "unit"):
        _children(unit, {X + "measure"})
        uid = unit.get("id")
        if not uid or uid in units or _leaf(_one(unit, X + "measure")) != "syntheticEUR":
            raise ValueError("unsupported unit")
        units.add(uid)
    facts, seen = [], set()
    for node in root:
        if node.tag not in CONCEPTS:
            continue
        cid, uid = node.get("contextRef"), node.get("unitRef")
        if cid not in contexts or uid not in units:
            raise ValueError("unresolved reference")
        start, end = contexts[cid]
        if (start is None) != (CONCEPTS[node.tag] == "instant"):
            raise ValueError("period type mismatch")
        # Reject attributes outside the narrow fixture contract, including
        # nil, precision, scaling, language and footnote-related attributes.
        if set(node.attrib) != {"contextRef", "unitRef", "decimals"}:
            raise ValueError("unsupported fact attributes")
        decimals = node.get("decimals")
        if not re.fullmatch(r"INF|-?[0-9]{1,2}", decimals or ""):
            raise ValueError("invalid decimals")
        value = _leaf(node)
        if not re.fullmatch(r"-?(?:0|[1-9][0-9]{0,29})(?:\.[0-9]{1,12})?", value):
            raise ValueError("invalid decimal")
        key = (node.tag, start, end)
        if key in seen:
            raise ValueError("duplicate semantic fact")
        seen.add(key)
        facts.append({"concept": node.tag, "contextId": cid, "unitId": uid,
                      "start": start, "end": end, "value": value,
                      "decimals": decimals, "unit": "syntheticEUR"})
    if not facts:
        raise ValueError("no supported facts")
    return {"schemaVersion": 1, "dataset": "synthetic", "entity": ENTITY,
            "taxonomy": SCHEMA, "sha256": sha256(raw).hexdigest(),
            "facts": facts, "notice": "Fixture only; not accepted financial data."}
