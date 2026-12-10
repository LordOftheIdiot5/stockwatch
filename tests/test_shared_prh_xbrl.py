"""Synthetic XBRL parser tests, no network."""
import unittest
from hashlib import sha256
from scripts.shared_prh_xbrl import parse_synthetic_instance

XML = b'''<xbrl xmlns="http://www.xbrl.org/2003/instance"
 xmlns:l="http://www.xbrl.org/2003/linkbase" xmlns:h="http://www.w3.org/1999/xlink"
 xmlns:n="urn:nordl:synthetic:accounting">
 <l:schemaRef h:href="https://example.invalid/synthetic.xsd"/>
 <context id="i"><entity><identifier scheme="urn:nordl:synthetic:entity">synthetic:company</identifier></entity><period><instant>2025-12-31</instant></period></context>
 <context id="d"><entity><identifier scheme="urn:nordl:synthetic:entity">synthetic:company</identifier></entity><period><startDate>2025-01-01</startDate><endDate>2025-12-31</endDate></period></context>
 <unit id="u"><measure>syntheticEUR</measure></unit>
 <n:Assets contextRef="i" unitRef="u" decimals="0">9007199254740993.00</n:Assets>
 <n:Revenue contextRef="d" unitRef="u" decimals="-3">-1000.00</n:Revenue>
 </xbrl>'''


class TestSyntheticXbrl(unittest.TestCase):
    def reject(self, raw):
        with self.assertRaises((ValueError, SyntaxError, UnicodeError)):
            parse_synthetic_instance(raw)

    def test_exact_value_and_digest(self):
        result = parse_synthetic_instance(XML)
        self.assertEqual(result["sha256"], sha256(XML).hexdigest())
        self.assertEqual(result["facts"][0]["value"], "9007199254740993.00")
        self.assertEqual(result["facts"][1]["value"], "-1000.00")
        self.assertEqual(result["facts"][1]["decimals"], "-3")

    def test_context_periods(self):
        facts = parse_synthetic_instance(XML)["facts"]
        self.assertIsNone(facts[0]["start"])
        self.assertEqual(facts[1]["start"], "2025-01-01")

    def test_doctype_and_entities(self):
        self.reject(b'<!DOCTYPE xbrl [<!ENTITY a "x">]>' + XML)
        self.reject(b'<!DOCTYPE xbrl SYSTEM "file:///unavailable">' + XML)

    def test_processing_instruction(self):
        self.reject(b'<?example anything?>' + XML)

    def test_unsupported_taxonomy(self):
        self.reject(XML.replace(b"synthetic.xsd", b"other.xsd"))

    def test_entity_mismatch(self):
        self.reject(XML.replace(b"synthetic:company", b"other:company"))

    def test_dimension_or_scenario(self):
        self.reject(XML.replace(b"</entity>", b"<segment/></entity>", 1))
        self.reject(XML.replace(b"</period>", b"</period><scenario/>", 1))

    def test_unknown_references(self):
        self.reject(XML.replace(b'contextRef="i"', b'contextRef="missing"'))
        self.reject(XML.replace(b'unitRef="u"', b'unitRef="missing"'))

    def test_wrong_period_type(self):
        self.reject(XML.replace(b'contextRef="i"', b'contextRef="d"'))

    def test_duplicate_fact(self):
        fact = b'<n:Assets contextRef="i" unitRef="u" decimals="0">1</n:Assets>'
        self.reject(XML.replace(b"</xbrl>", fact + b"</xbrl>"))

    def test_bad_amount_or_precision(self):
        self.reject(XML.replace(b"9007199254740993.00", b"1e9"))
        self.reject(XML.replace(b'decimals="0"', b'decimals="oops"'))

    def test_unit_not_assumed(self):
        self.reject(XML.replace(b"syntheticEUR", b"iso4217:EUR"))

    def test_size_and_depth(self):
        self.reject(b" " * (4 * 1024 * 1024 + 1))
        self.reject(b"<a>" * 25 + b"</a>" * 25)

    def test_invalid_period(self):
        self.reject(XML.replace(b"2025-01-01", b"2026-01-01"))
        self.reject(XML.replace(b"2025-12-31", b"2025-02-30"))

    def test_extra_attributes(self):
        self.reject(XML.replace(b'decimals="0"', b'decimals="0" scale="3"'))

    def test_encoding_contract(self):
        valid = b'<?xml version="1.0" encoding="UTF-8"?>' + XML
        self.assertEqual(parse_synthetic_instance(valid)["sha256"], sha256(valid).hexdigest())
        for raw in (XML.decode().encode("utf-16le"), XML.decode().encode("utf-16be"),
                    b'\xef\xbb\xbf' + XML, b'<?xml version="1.0" encoding="ISO-8859-1"?>' + XML,
                    b'<?xml version="1.0" encoding="UTF-16"?>' + XML,
                    XML.replace(b"synthetic:company", b"synthetic:\xff"), XML[:-10]):
            with self.subTest(raw=raw[:60]), self.assertRaises(ValueError):
                parse_synthetic_instance(raw)

    def test_ascii_numeric_lexical_contract(self):
        for value in ("1٢", "1.٢", "1２"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_synthetic_instance(XML.replace(b"9007199254740993.00", value.encode("utf-8")))
        with self.assertRaises(ValueError):
            parse_synthetic_instance(XML.replace(b"2025-12-31", "202５-12-31".encode("utf-8")))

    def test_no_facts(self):
        self.reject(XML.split(b"<n:Assets")[0] + b"</xbrl>")


if __name__ == "__main__":
    unittest.main()
