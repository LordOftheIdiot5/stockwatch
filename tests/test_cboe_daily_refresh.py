from contextlib import redirect_stdout
from io import StringIO
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import cboe_daily_recovery as c
from cboe_reference_probe import dxe_index

NOW = datetime(2026,12,16,7,tzinfo=timezone.utc)
URL = "https://cdn.cboe.com/data/europe/equities/delayed_data/eqt_trade_CEUX/abc/daily/eqt_trade_CEUX_20261215_daily.csv"
LID = next(i for i in c.REVIEWED if ':XOSL:' in i)
KEY = ('NO0010096985','NOK')
REF = (KEY[0],'XOSL',KEY[1])
KNOWN = {LID:dict(id=LID,mic='XOSL',figi='test')}
ROW = dict(listingId=LID,isin=KEY[0],mic='XOSL',currency='NOK',figi='test',
           reviewRequired=True,pricePublicationAllowed=False,status='exact_candidate_join')


class DatedRefresh(unittest.TestCase):
    def test_reference(self):
        raw = ('environment=PROD,created=2026-12-15,warning=\n'
               'isin,mic,currency,live,asset_class\n'
               'NO0010096985,XOSL,NOK,t,EQTY\n').encode()
        day = NOW.date()-c.timedelta(days=1)
        self.assertEqual(dxe_index(raw,day)[REF],1)
        for changed in [raw.replace(b'warning=',b'warning=early'),raw.replace(b'12-15',b'12-16')]:
            with self.assertRaises(ValueError):
                dxe_index(changed,day)

    def test_identity(self):
        def result(row=ROW, count=1, known=KNOWN):
            return c.registry_targets(known,{REF:count},[],[row])
        self.assertEqual(result(),{KEY:LID})
        for change in [dict(figi='wrong'),dict(mic='XHEL'),dict(currency='EUR'),
                       dict(reviewRequired=False),dict(pricePublicationAllowed=True)]:
            self.assertFalse(result(dict(ROW,**change)))
        self.assertFalse(result(count=2))
        self.assertFalse(result(known={**KNOWN,'duplicate':dict(id='duplicate',isin=KEY[0],mic='XOSL')}))

    def test_whitelist_and_outage(self):
        legacy = {KEY:LID, ('legacy','EUR'):'original'}
        with patch.object(c,'dated_dxe',return_value={REF:1}) as dxe, patch.object(c,'oslo_reference',return_value=[ROW]) as oslo:
            # Exercise real GitHub annotations without sending mock outages to the runner.
            def check_refresh(expected, count, *warnings):
                log = StringIO()
                with redirect_stdout(log):
                    result = c.refresh_targets(KNOWN, legacy, [], [], URL, NOW)
                self.assertEqual(result, expected)
                self.assertEqual(log.getvalue().splitlines(), [
                    *('::warning::' + warning for warning in warnings),
                    f'CBOE_DXE_CHECK 2026-12-15 {count} of 29',
                ])

            missing = 'Some approved CEUX identities could not be verified for this date'
            retained = {('legacy', 'EUR'): 'original'}
            check_refresh(legacy, 1, missing)
            dxe.assert_called_once_with(NOW.date()-c.timedelta(days=1))
            oslo.side_effect = ValueError()
            check_refresh(retained, 0, 'Oslo receipt unavailable, retaining dated closes ValueError', missing)
            dxe.side_effect = OSError()
            check_refresh(retained, 0, 'Daily DXE validation unavailable, retaining dated closes OSError', missing)
            with self.assertRaises(ValueError):
                c.refresh_targets(KNOWN,legacy,[],[],URL.replace('1215','1216'),NOW)

    def test_no_corrections(self):
        self.assertEqual(c.eligible_daily([ROW],{LID}),[])
        self.assertEqual(len(c.REVIEWED),29)
        self.assertEqual(sum(':XOSL:' in i for i in c.REVIEWED),23)
