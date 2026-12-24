import copy
import csv
import io
import json
import sys
import unittest
import zipfile
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import directory_authorities as da

NOW = datetime(2026,12,16,16,tzinfo=timezone.utc)
BSP = dict(legalName='BENDING SPOONS S.P.A.',country='IT',registrationNumber='08931860962',
           lei='8156003EE5CFCCBBEB31',isin='IT0005717696',status='listed',registrationStatus='ISSUED',
           checkedAt='2026-12-16T00:22:05Z')
SEC = dict(cik='0002004711',name='Bending Spoons S.p.A.',tickers=['BSP'],exchanges=['Nasdaq'],
           sic='7370',filings={'recent':dict(form=['6-K','CERT'],filingDate=['2026-10-28','2026-07-01'],
           accessionNumber=['0000000000-26-000001','0001354457-26-000631'])})
JP = dict(legalName='Example Test Corporation',country='JP',registrationNumber='1234567890123',
          lei='10000000000000000500',status='needs_human',registrationStatus='ISSUED',
          checkedAt='2026-12-16T00:22:05Z')
def edinet(rows,day='2026年12月16日現在'):
    buf=io.StringIO()
    csv.writer(buf).writerows([['ダウンロード実行日',day,'件数',len(rows)],da.HEADER,*rows])
    z=io.BytesIO()
    with zipfile.ZipFile(z,'w') as archive:
        archive.writestr('EdinetcodeDlInfo.csv',buf.getvalue().encode('cp932'))
    return z.getvalue()
ROW=['E00111','内国法人・組合','非上場','','','','株式会社','Example Test Corporation','','','情報・通信業','','1234567890123']

class SourceTests(unittest.TestCase):
    def test_exact_certified_listing(self):
        pin=da.BRIDGES[BSP['lei']]
        out=da.sec_record(BSP,pin,SEC,NOW)
        self.assertEqual((out['symbol'],out['mic'],out['isin']),('BSP','XNAS','IT0005717696'))
        for key,val in [('name','Bending Corp'),('cik','0002004712'),('exchanges',['NYSE']),('tickers',['BSP','BSPW']),('sic','9999')]:
            self.assertIsNone(da.sec_record(BSP,pin,dict(SEC,**{key:val}),NOW))
        for key,val in [('registrationNumber','00000000000'),('country','US'),('isin','IT0005717697')]:
            self.assertIsNone(da.sec_record(dict(BSP,**{key:val}),pin,SEC,NOW))
        for form in ('25-NSE','15-12B','25','15F-12B'):
            x=copy.deepcopy(SEC);x['filings']['recent']['form'][0]=form
            self.assertIsNone(da.sec_record(BSP,pin,x,NOW))

    def test_explicit_unlisted_and_unique(self):
        def read(rows):return da.jp_records(edinet(rows),[JP],NOW)
        out=read([ROW]);self.assertEqual(out[0]['listingStatus'],'unlisted')
        self.assertEqual(out[0]['registrationNumber'],JP['registrationNumber'])
        self.assertNotIn('株式会社',json.dumps(out,ensure_ascii=False))
        self.assertFalse(read([ROW,ROW]))
        for pos,val in [(1,'外国法人・組合'),(2,'上場'),(2,''),(7,'Example Test Holdings'),(11,'11110'),(12,'0000000000000')]:
            row=ROW.copy();row[pos]=val
            self.assertFalse(read([row]))
            if pos in (2,11):self.assertFalse(read([ROW,row]))
        with self.assertRaises(ValueError): da.jp_records(edinet([ROW],'2026年11月01日現在'),[JP],NOW)

    def test_capped_and_closed(self):
        def run(r):
            return da.eligible({'items':[{'key':'K','tickerMentioned':False}],
                                'resolutions':{'K':r}},NOW)
        self.assertEqual(run(BSP),[BSP]);self.assertEqual(run(JP),[JP])
        for r in [dict(JP,isin='IT0005717696'),dict(JP,ambiguousSecurities=True),dict(JP,status='error'),
                  dict(BSP,registrationStatus='LAPSED'),dict(BSP,checkedAt='2025-12-16T00:00:00Z')]:
            self.assertEqual(run(r),[])

    def test_generic_us_bridge(self):
        r=dict(BSP,legalName='Fixture Inc.',country='US',isin='US0378331005',lei='fixture')
        index=dict(fields=['cik','name','ticker','exchange'],data=[[123,'Fixture Inc','TEST','Nasdaq']])
        self.assertEqual(da.us_pin(r,index)['cik'],'0000000123')
        row=dict(ticker='TEST',exchCode='US',securityType2='Common Stock')
        class Mapping:
            def call(self,url,body):
                return [{'data':[row]}]
        self.assertTrue(da.us_match(r['isin'],'TEST',Mapping()))
        row['securityType2']='Preference'
        self.assertFalse(da.us_match(r['isin'],'TEST',Mapping()))
        index['data'].append([123,'Fixture Inc','TESTB','Nasdaq'])
        self.assertIsNone(da.us_pin(r,index))

    def test_authority_refresh_limits_and_rights(self):
        network=[]
        def fetch(cik,user):
            network.append(cik);return SEC
        def get(url,agent):
            network.append(url);return edinet([ROW])
        def collect(agent):return da.collect([BSP,JP],NOW,agent,fetch,get,lambda seconds:None)
        self.assertEqual(len(collect(None)),1)
        self.assertEqual(network,[da.LIST])
        rights=collect('test@example.invalid')
        self.assertEqual(len(rights),2)
        self.assertTrue(all(x['publicReferenceAllowed'] for x in rights))
        self.assertEqual(rights[1]['records'][0]['cik'],'0002004711')
        self.assertNotIn('test@example.invalid',json.dumps(rights))
        self.assertEqual(da.collect([],NOW,None,fetch,get),[])

    def test_canadian_cross_listing_requires_same_security_federal_filing_and_us_common_stock(self):
        r=dict(JP,country='CA',registrationNumber='123456-7',isin='CA7800871021',status='listed')
        index=dict(fields=['cik','name','ticker','exchange'],data=[[123,r['legalName'],'EX','NYSE']])
        payload=dict(SEC,name=r['legalName'],cik='123',tickers=['EX'],exchanges=['NYSE'],stateOfIncorporation='Z4')
        class Net:
            def call(self,url,queries):
                self.query=queries[0]
                return [dict(data=[self.stock])]
        net=Net()
        net.stock=dict(ticker='EX',exchCode='US',securityType2='Common Stock')
        def check(candidate=r,filing=payload):
            rows=da.eligible(dict(items=[dict(key='a')],resolutions={'a':candidate}),NOW)
            return da.collect(rows,NOW,'a@example.invalid',lambda *args:filing,
                              lambda *args:json.dumps(index),lambda _:None,net)
        record=check()[0]['records'][0]
        self.assertEqual((record['incorporation'],record['foreignForm'],record['foreignDate']),('Z4','6-K','2026-10-28'))
        self.assertEqual(net.query['idValue'],r['isin'])
        self.assertEqual(net.query['exchCode'],'US')
        for change in (dict(isin='US0378331005'),dict(registrationNumber='123-4'),dict(country='GB')):
            self.assertFalse(check(dict(r,**change)))
        for change in (dict(stateOfIncorporation='A6'),dict(stateOfIncorporation=None),
                       dict(filings={'recent':dict(form=['6-K','10-Q'],filingDate=['2020-01-01','2026-10-28'])})):
            self.assertFalse(check(filing=dict(payload,**change)))
        net.stock['securityType2']='Depositary Receipt'
        self.assertFalse(check())

    def test_includes_last_but_never_truncates(self):
        items=[dict(key=str(i),tickerMentioned=False) for i in range(50)]
        doc=dict(items=items,resolutions={'49':JP,'25':BSP})
        self.assertEqual(da.eligible(doc,NOW),[BSP,JP])
        items.append(dict(key='50'))
        with self.assertRaises(ValueError): da.eligible(doc,NOW)

    def test_all_eligible_issuers_get_a_turn(self):
        rows=[dict(BSP,lei=str(i)) for i in range(50)]
        seen=set()
        for day in range(14):
            batch=da.sec_batch(rows,NOW+da.timedelta(days=day))
            self.assertEqual(len(batch),4)
            self.assertEqual(batch,da.sec_batch(rows[::-1],NOW+da.timedelta(days=day)))
            seen.update(r['lei'] for r in batch)
        self.assertEqual(len(seen),50)
        self.assertFalse(da.sec_batch([JP,BSP,BSP],NOW))

    def test_bilingual_issuer_checks_native_and_translated_names_and_number(self):
        r=dict(JP,registrationNumber='6010001000001',registeredAs='0100-01-000001',
               registrationAuthority='RA000412',nativeLegalName='株式会社試験')
        row=ROW.copy()
        row[6]=r['nativeLegalName']
        row[12]=r['registrationNumber']
        def read(r): return da.jp_records(edinet([row]),[r],NOW)
        self.assertEqual(read(r)[0]['registeredAs'],r['registeredAs'])
        for change in (dict(nativeLegalName='株式会社別'),dict(registrationAuthority='other'),
                       dict(registeredAs='0100-01-000002'),dict(legalName='Other Inc')):
            self.assertFalse(read(dict(r,**change)))
        row[12]='7010001000001'
        self.assertFalse(read(dict(r,registrationNumber=row[12])))

if __name__=='__main__':unittest.main()
