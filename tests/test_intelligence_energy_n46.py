import sys
import unittest
from datetime import date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import intelligence_energy_n46 as m


class EnergyTests(unittest.TestCase):
    as_of=date(2026,12,1)

    def test_reservoir_units_and_seasonality(self):
        d={"reservoirs":{"year":2026,"week":47,"zones":{"NO2":{"fill":.5,"normal":.8,"capacityTwh":34,"years":31}}}}
        r=m.reservoirs(d,self.as_of)[0]
        self.assertAlmostEqual(r["changePp"],-30)
        self.assertAlmostEqual(r["estimatedDeltaTWh"],-10.2)
        self.assertEqual(r["sampleSize"],31)
        with self.assertRaises(ValueError):
            m.reservoirs(d,date(2027,1,1))

    def test_negative_prices_and_stale(self):
        d={"zones":[{"zone":"NO3","currency":"NOK","stale":False,
            "today":{"date":"2026-12-01","mean":-.1,"complete":True,"sourceUrl":"https://example.com/a"},
            "tomorrow":{"date":"2026-12-02","mean":.4,"complete":True,"sourceUrl":"https://example.com/b"}}]}
        self.assertIsNone(m.prices(d,self.as_of)[0]["changePct"])
        d["zones"][0]["stale"]=True
        self.assertEqual(m.prices(d,self.as_of),[])

    def test_gas_not_seasonal_anomaly(self):
        d={"gasStorage":{"source":"GIE AGSI","status":"ok","countries":[{"code":"DE","date":"2026-11-29","fullPct":52}]}}
        self.assertEqual(m.gas(d,self.as_of)[0]["kind"],"storage_below_60_pct")
        self.assertEqual(m.gas(d,date(2026,12,10)),[])

    def test_weather_point_forecast(self):
        d={"weather":{"NO4":{"forecastStart":"2026-12-01T12:00:00+00:00","forecastEnd":"2026-12-08T12:00:00+00:00","sourceUpdatedAt":"2026-12-01T11:00:00Z","precipCoverageHours":168,"precipMm":90}}}
        r=m.weather(d,self.as_of)[0]
        self.assertEqual(r["kind"],"point_precip_forecast")
        d["weather"]["NO4"]["precipCoverageHours"]=100
        self.assertEqual(m.weather(d,self.as_of),[])

    def test_partial_coverage(self):
        findings,coverage=m.scan_energy({"generated":"2026-12-01T12:00:00Z"},self.as_of)
        self.assertEqual(findings,[])
        self.assertTrue(all(x["status"]=="unavailable_or_invalid" for x in coverage.values()))
        with self.assertRaises(ValueError):
            m.scan_energy({"generated":"2026-11-30T12:00:00Z"},self.as_of)


if __name__=="__main__":
    unittest.main()
