import sys,unittest
from datetime import date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import nordl_eia_monthly_cf02 as m
def fixture(duplicate=False,future=False,gap=False):
    def row(c):return "<tr>"+"".join("<td>"+str(x)+"</td>" for x in c)+"</tr>"
    rows=[row(["Year",*m.MONTHS])]
    for y in range(2000,2021):
        values=["1.25"]*12
        if y==2005 and gap:values[0]="W"
        rows.append(row([y,*values]))
    if duplicate:rows.append(row([2000,*["1.25"]*12]))
    if future:rows.append(row([2022,*["1"]*12]))
    return ("<html>Europe Brent Spot Price FOB (Dollars per Barrel) Release Date: 1/5/2022<table>"+"".join(rows)+"</table></html>").encode()
class Monthly(unittest.TestCase):
    def test_exact_grid_and_missing(self):
        r=m.parse(fixture(gap=True),"brent",date(2022,1,6))
        self.assertEqual((r["firstPeriod"],r["lastPeriod"],r["records"],r["internalMissingMonths"]),("2000-01","2020-12",251,1))
        self.assertEqual(r["unit"],"USD/barrel")
        self.assertEqual(r["sourceReleaseDate"],"2022-01-05")
    def test_upstream_rights_not_assumed(self):
        for key in m.SOURCES:
            raw=fixture().replace(b"Europe Brent Spot Price FOB",m.SOURCES[key][1].encode()).replace(b"Dollars per Barrel",m.SOURCES[key][2].encode())
            r=m.parse(raw,key,date(2022,1,6))
            self.assertEqual(r["rightsStatus"],"third_party_permission_unverified")
            self.assertEqual(r["upstreamEvidenceUrl"],m.UPSTREAM_EVIDENCE)
            self.assertTrue(all(r[k] is False for k in ("retentionApproved","publicationApproved","archiveWritten","publicPublication")))
    def test_exact_official_monthly_routes(self):
        for key,code in (("brent","rbrte"),("wti","rwtc")):
            self.assertEqual(m.SOURCES[key][0],"https://www.eia.gov/dnav/pet/hist/leafhandler.ashx?f=m&n=pet&s="+code)
    def test_case_insensitive_benchmark_identity(self):
        raw=fixture().replace(b'Europe Brent Spot Price FOB',b'EUROPE BRENT SPOT PRICE FOB').replace(b'Dollars per Barrel',b'Dollars per barrel')
        self.assertEqual(m.parse(raw,'brent',date(2022,1,6))['records'],252)
    def test_case_insensitive_month_header(self):
        raw=fixture().replace(b"<td>Year</td>",b"<td>YEAR</td>").replace(b"<td>Jan</td>",b"<td>JAN</td>")
        self.assertEqual(m.parse(raw,"brent",date(2022,1,6))["records"],252)
    def test_reject_duplicate_future_and_wrong_identity(self):
        for raw,key in [(fixture(duplicate=True),"brent"),(fixture(future=True),"brent"),(fixture(),"wti")]:
            with self.assertRaises(ValueError):m.parse(raw,key,date(2022,1,6))
if __name__=="__main__":unittest.main()
