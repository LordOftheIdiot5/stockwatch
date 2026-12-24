import io
import json
import tempfile
import time
import unittest.mock
import zipfile
import sys
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
import urllib.error
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import entsoe_open as m

START=datetime(2026,11,15,tzinfo=timezone.utc)
END=START+timedelta(days=1)
PARAM={"documentType":"A65","processType":"A01","outBiddingZone_Domain":m.ZONES["NO1"]}
XML=b'''<GL_MarketDocument xmlns="urn:iec62325"><type>A65</type><process.processType>A01</process.processType><TimeSeries><outBiddingZone_Domain.mRID>10YNO-1--------2</outBiddingZone_Domain.mRID><quantity_Measure_Unit.name>MAW</quantity_Measure_Unit.name><curveType>A03</curveType><Period><timeInterval><start>2026-11-15T00:00Z</start><end>2026-11-16T00:00Z</end></timeInterval><resolution>PT15M</resolution><Point><position>1</position><quantity>100</quantity></Point><Point><position>3</position><quantity>200</quantity></Point></Period></TimeSeries></GL_MarketDocument>'''
class OpenEnergyTests(unittest.TestCase):
    def test_sparse_points_not_filled(self):
        out=m.parse(XML,PARAM,START,END)
        self.assertEqual(len(out),2)
        self.assertEqual(out[1]["startUtc"],"2026-11-15T00:30:00Z")
        self.assertEqual(out[1]["mw"],200)
    def test_wrong_license_scope_and_units_rejected(self):
        for raw in (XML.replace(b"A01</process",b"A16</process"),
                    XML.replace(b"10YNO-1--------2",b"10YNO-2--------T"),
                    XML.replace(b"MAW",b"MWH"),b"<!DOCTYPE foo>"+XML):
            with self.assertRaises(ValueError):m.parse(raw,PARAM,START,END)
    def test_flow_direction_checked(self):
        p={"documentType":"A11","out_Domain":m.ZONES["NO1"],"in_Domain":m.ZONES["SE3"]}
        raw=XML.replace(b"GL_MarketDocument",b"Publication_MarketDocument").replace(b"<type>A65</type>",b"<type>A11</type>").replace(b"outBiddingZone_Domain.mRID",b"out_Domain.mRID").replace(b"<quantity_Measure",b"<in_Domain.mRID>10Y1001A1001A46L</in_Domain.mRID><quantity_Measure",1)
        self.assertEqual(len(m.parse(raw,p,START,END)),2)
        with self.assertRaises(ValueError):m.parse(raw,{**p,"in_Domain":m.ZONES["SE1"]},START,END)
    def test_missing_token_never_calls(self):
        def fail(*a):raise AssertionError("network called")
        doc=m.collect("",END,fail)
        self.assertTrue(all(s["status"]=="awaiting_token" for s in doc["series"]))
    def test_limit_stops_without_leaking_token(self):
        calls=[]
        def rate(*a):
            calls.append(1)
            raise urllib.error.HTTPError("https://example.org/?token=PRIVATE",429,"PRIVATE",None,None)
        doc=m.collect("PRIVATE",END,rate)
        self.assertEqual(len(calls),1)
        self.assertNotIn("PRIVATE",json.dumps(doc))
        self.assertTrue(all(s["status"]=="skipped_provider_limit" for s in doc["series"][1:]))
    def test_only_licensed_requests(self):
        items=list(m.plan())
        self.assertEqual(len(items),42)
        params=[p for _,reqs,_,_ in items for p in reqs]
        # Free re-use list only: 6.1.b, 12.1.g, 17.1.g, 10.1. Never 12.1.d (A44),
        # 6.1.a (A65/A16), 16.1 (A73/A75) or 15.1 (A80).
        self.assertEqual({p["documentType"] for p in params},{"A65","A11","A85","A78"})
        self.assertTrue(all(p.get("processType")=="A01" for p in params if p["documentType"]=="A65"))
        self.assertEqual({meta["article"] for meta,_,_,_ in items},{"6.1.b","12.1.g","17.1.g","10.1"})
        zones={meta["zone"] for meta,_,_,_ in items if meta["kind"]=="imbalance_price"}
        self.assertEqual(zones,set(m.NORDIC))
        self.assertTrue(zones<=set(m.ZONES))
        self.assertTrue(all(z in m.ZONES for pair in m.OUTAGE_BORDERS for z in pair))

def zipped(*docs):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w") as z:
        for i,doc in enumerate(docs):
            z.writestr("doc%d.xml"%i,doc)
    return buf.getvalue()

IMB_PARAM={"documentType":"A85","controlArea_Domain":m.ZONES["NO1"]}
IMB=b'''<Balancing_MarketDocument xmlns="urn:iec62325:balancing"><mRID>x</mRID><type>A85</type><process.processType>A16</process.processType><area_Domain.mRID codingScheme="A01">10YNO-1--------2</area_Domain.mRID><TimeSeries><mRID>1</mRID><businessType>A19</businessType><currency_Unit.name>EUR</currency_Unit.name><price_Measure_Unit.name>MWH</price_Measure_Unit.name><curveType>A03</curveType><Period><timeInterval><start>2026-11-14T23:00Z</start><end>2026-11-16T00:00Z</end></timeInterval><resolution>PT15M</resolution><Point><position>1</position><imbalance_Price.amount>99</imbalance_Price.amount><imbalance_Price.category>A04</imbalance_Price.category><Financial_Price><amount>1</amount><priceDescriptor.type>A01</priceDescriptor.type></Financial_Price></Point><Point><position>5</position><imbalance_Price.amount>209.98</imbalance_Price.amount><imbalance_Price.category>A04</imbalance_Price.category></Point><Point><position>5</position><imbalance_Price.amount>-12.5</imbalance_Price.amount><imbalance_Price.category>A05</imbalance_Price.category></Point></Period></TimeSeries></Balancing_MarketDocument>'''
ACK=b'''<Acknowledgement_MarketDocument xmlns="urn:ack"><mRID>a</mRID><Reason><code>999</code><text>No matching data found</text></Reason></Acknowledgement_MarketDocument>'''

class ImbalanceTests(unittest.TestCase):
    def test_zipped_prices_in_window_with_categories(self):
        out=m.parse_imbalance(zipped(IMB),IMB_PARAM,START,END)
        # Position 1 is 23:00 on the previous day and falls outside the window.
        self.assertEqual(out,[
            {"startUtc":"2026-11-15T00:00:00Z","resolutionMinutes":15,"price":209.98,"curveType":"A03","category":"excess_balance"},
            {"startUtc":"2026-11-15T00:00:00Z","resolutionMinutes":15,"price":-12.5,"curveType":"A03","category":"insufficient_balance"}])
    def test_wrong_area_currency_or_type_rejected(self):
        for raw in (IMB.replace(b"10YNO-1--------2",b"10YNO-2--------T"),IMB.replace(b">EUR<",b">NOK<"),
                    IMB.replace(b"<type>A85",b"<type>A44"),IMB.replace(b"209.98",b"NaN")):
            with self.assertRaises((ValueError,m.InvalidOperation)):m.parse_imbalance(raw,IMB_PARAM,START,END)
    def test_acknowledgement_is_no_data(self):
        with self.assertRaises(m.NoData):m.parse_imbalance(ACK,IMB_PARAM,START,END)
        doc=m.collect("TOKEN",END,lambda *a:ACK)
        row=next(s for s in doc["series"] if s["id"]=="imbalance-price:NO1")
        self.assertEqual((row["status"],row["unit"]),("no_data","EUR/MWh"))
    def test_zip_guards(self):
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,"w") as z:z.writestr("../evil.xml",IMB)
        with self.assertRaises(ValueError):m.documents(buf.getvalue())
        with self.assertRaises(ValueError):m.documents(zipped(*[ACK]*(m.MAX_ZIP_FILES+1)))

def outage(mrid="o1",revision="1",status="A05",start="2026-11-15",end="2026-11-17",out="10YNO-1--------2",into="10Y1001A1001A46L",business="A53",qty="300"):
    return ('''<Unavailability_MarketDocument xmlns="urn:iec62325:outage"><mRID>%s</mRID><revisionNumber>%s</revisionNumber><type>A78</type><docStatus><value>%s</value></docStatus><TimeSeries><businessType>%s</businessType><in_Domain.mRID>%s</in_Domain.mRID><out_Domain.mRID>%s</out_Domain.mRID><start_DateAndOrTime.date>%s</start_DateAndOrTime.date><start_DateAndOrTime.time>06:00:00Z</start_DateAndOrTime.time><end_DateAndOrTime.date>%s</end_DateAndOrTime.date><end_DateAndOrTime.time>18:00:00Z</end_DateAndOrTime.time><quantity_Measure_Unit.name>MAW</quantity_Measure_Unit.name><Asset_RegisteredResource><mRID>L1</mRID><name>Line\t1</name></Asset_RegisteredResource><Available_Period><timeInterval><start>%sT06:00Z</start><end>%sT18:00Z</end></timeInterval><resolution>PT60M</resolution><Point><position>1</position><quantity>%s</quantity></Point><Point><position>2</position><quantity>500</quantity></Point></Available_Period></TimeSeries><Reason><code>B19</code><text>Maintenance</text></Reason></Unavailability_MarketDocument>'''
            %(mrid,revision,status,business,into,out,start,end,start,end,qty)).encode()

OUT_PARAM={"documentType":"A78","out_Domain":m.ZONES["NO1"],"in_Domain":m.ZONES["SE3"]}
OUT_END=END+timedelta(days=m.OUTAGE_DAYS)

class UnavailabilityTests(unittest.TestCase):
    def test_latest_active_revision_in_window(self):
        a=m.parse_unavailability(zipped(outage(),outage(revision="2",qty="100"),outage(mrid="o2",status="A09")),OUT_PARAM,START,OUT_END)
        # Other direction: o3 forced outage, and an older o1 revision that must not win.
        b=m.parse_unavailability(zipped(outage(mrid="o3",business="A54",out=m.ZONES["SE3"],into=m.ZONES["NO1"]),
                                        outage(revision="1",out=m.ZONES["SE3"],into=m.ZONES["NO1"])),
                                 {**OUT_PARAM,"out_Domain":m.ZONES["SE3"],"in_Domain":m.ZONES["NO1"]},START,OUT_END)
        events=m.merge_events([a,b],START,OUT_END)
        self.assertEqual([(e["mRID"],e["revision"],e["type"]) for e in events],[("o1",2,"planned"),("o3",1,"forced")])
        first=events[0]
        self.assertEqual((first["startUtc"],first["endUtc"],first["minAvailableMw"]),("2026-11-15T06:00:00Z","2026-11-17T18:00:00Z",100.0))
        self.assertEqual(first["assets"],[{"mRID":"L1","name":"Line 1"}])
        self.assertEqual((first["reasonCode"],first["reasonText"]),("B19","Maintenance"))
        self.assertNotIn("active",first)
    def test_long_minute_resolution_capacity_period(self):
        raw=outage(start="2026-06-28",end="2027-03-31").replace(b"<resolution>PT60M",b"<resolution>PT1M")
        ev=m.parse_unavailability(raw,OUT_PARAM,START,OUT_END)
        self.assertEqual(ev["o1"]["minAvailableMw"],300.0)
    def test_outside_window_dropped(self):
        ev=m.parse_unavailability(outage(start="2026-12-20",end="2026-12-21"),OUT_PARAM,START,OUT_END)
        self.assertEqual(m.merge_events([ev],START,OUT_END),[])
    def test_wrong_border_or_unit_rejected(self):
        for raw in (outage(into=m.ZONES["SE1"]),outage().replace(b">MAW<",b">MWH<"),outage(qty="-5"),
                    outage().replace(b"06:00:00Z</start_DateAndOrTime",b"6am</start_DateAndOrTime")):
            with self.assertRaises((ValueError,m.InvalidOperation)):m.parse_unavailability(raw,OUT_PARAM,START,OUT_END)
    def test_no_outages_is_an_ok_empty_list(self):
        doc=m.collect("TOKEN",END,lambda *a:ACK)
        row=next(s for s in doc["series"] if s["id"]=="transmission-unavailability:NO1:SE3")
        self.assertEqual((row["status"],row["events"],row["endUtc"]),("ok",[],m.stamp(OUT_END)))
    def test_time_budget_skips_remaining_requests(self):
        ticks=iter([0]+[m.RUN_SECONDS+1]*100)
        with unittest.mock.patch.object(m,"clock",side_effect=lambda:next(ticks)):
            doc=m.collect("TOKEN",END,lambda *a:ACK)
        self.assertTrue(all(s["status"]=="skipped_time_budget" for s in doc["series"]))
    def test_hung_request_hits_wall_clock_deadline(self):
        class Hang:
            def open(self,*a,**k):time.sleep(5)
        with unittest.mock.patch.object(m.urllib.request,"build_opener",return_value=Hang()), \
             unittest.mock.patch.object(m,"REQUEST_SECONDS",0.2):
            with self.assertRaises(TimeoutError):m.read(IMB_PARAM,"TOKEN",START,END)

def ok_doc(day,status="ok",article="6.1.b"):
    return {"series":[{"id":"load-forecast:NO1","article":article,"status":status,"startUtc":day+"T00:00:00Z","points":[{"mw":1}]}]}

class CatchUpTests(unittest.TestCase):
    SUNDAY=datetime(2026,12,20,7,31,tzinfo=timezone.utc)
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name);(self.root/"data").mkdir()
        self.path=self.root/m.PATH
        (self.root/"data/dataset-catalog.json").write_text('{"datasets":[]}',encoding="utf-8")
    def run_with(self,doc,now=SUNDAY):
        with unittest.mock.patch.object(m,"collect",return_value=doc) as c:
            m.catch_up(self.root,now)
        return c
    def store(self,doc):self.path.write_text(json.dumps(doc),encoding="utf-8")
    def test_missing_weekend_day_is_collected_once(self):
        self.store(ok_doc("2026-12-17"))
        c=self.run_with(ok_doc("2026-12-19"));c.assert_called_once()
        self.assertEqual(c.call_args.args[1],self.SUNDAY)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")),ok_doc("2026-12-19"))
        self.run_with(None,self.SUNDAY+timedelta(hours=1)).assert_not_called()
    def test_waits_for_the_weekday_run(self):
        self.store(ok_doc("2026-12-17"))
        self.run_with(None,self.SUNDAY.replace(hour=6)).assert_not_called()
    def test_retained_or_other_kinds_do_not_count_as_collected(self):
        for doc in (ok_doc("2026-12-19",status="retained"),ok_doc("2026-12-19",article="17.1.g")):
            self.store(doc)
            self.assertTrue(m.missing(self.root,self.SUNDAY))
    def test_empty_result_keeps_the_previous_file(self):
        self.store(ok_doc("2026-12-17"))
        self.run_with(ok_doc("2026-12-19",status="unavailable")).assert_called_once()
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")),ok_doc("2026-12-17"))
