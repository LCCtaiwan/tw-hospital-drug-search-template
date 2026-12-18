import io
import json
from pathlib import Path
import tempfile
from datetime import date
import unittest
from openpyxl import Workbook
import formulary as f
import drive_input as drive

TODAY=date(2026,12,18)
ROW=['RX001','測試品項','A000000001','2026-12-17']


def make(*rows):
    book=Workbook()
    book.active.append(f.HEADER)
    for row in rows:
        book.active.append(row)
    out=io.BytesIO()
    book.save(out)
    return out.getvalue()


def sources(root):
    folder=root/'official/current'
    raw=folder/'raw'
    raw.mkdir(parents=True)
    (root/'nhi').mkdir()
    (root/'structured').mkdir()
    licenses=json.dumps([{'許可證字號':'衛署藥製字第000001號','有效日期':'2028/12/01'}]).encode()
    nhi=('藥品代號,有效起日,有效迄日,給付規定章節,藥品代碼超連結\n'
         'A000000001,1150101,1151231,9.69.,https://lmspiq.fda.gov.tw/test?licId=01000001\n').encode()
    (raw/'licenses.raw').write_bytes(licenses)
    (raw/'nhi_items.raw').write_bytes(nhi)
    m={'version':'115.12.1','version_date':'2026-12-01','retrieved_at':'2026-12-17T00:00:00Z',
       'official_url':'https://www.nhi.gov.tw/test','docx_url':'https://www.nhi.gov.tw/test.docx',
       'pdf_url':'https://www.nhi.gov.tw/test.pdf','docx_sha256':'a'*64,'pdf_sha256':'b'*64}
    (root/'nhi/rules.json').write_text(json.dumps({'schema_version':1,'meta':m,'chapters':{'9.69':{'text':'9.69. 測試'}}}))
    (root/'structured/state.json').write_text(json.dumps({'catalog_hash':f.digest(licenses),'items':{}}))
    (root/'data-state-manifest.json').write_text(json.dumps({'partial_progress':False,'official_snapshot_id':'test',
        'nhi_rules_status':'ready','nhi_rules':m,'nhi_rules_version_date':m['version_date'],
        'complete':False,'incremental_initialized':False}))
    (folder/'manifest.json').write_text(json.dumps({'snapshot_id':'test','ready':True,'created_at':m['retrieved_at'],
        'sources':{'licenses':{'sha256':f.digest(licenses)},'nhi_items':{'sha256':f.digest(nhi)}}}))


class PrivateTests(unittest.TestCase):
    def test_input(self):
        self.assertEqual(f.workbook(make(ROW), TODAY)[1][0],tuple(ROW[:3]))
        for rows in ([],[ROW,ROW],[['ID','=1+1',*ROW[2:]]],[ROW[:3]+['2027-02-01']],[ROW+['額外欄']]):
            with self.assertRaises(f.Invalid): f.workbook(make(*rows),TODAY)
        self.assertTrue(f.safe_cell(' =1').startswith("'"))

    def test_fresh_install_and_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            sources(root)
            a,b=root/'a',root/'b'
            sheet=make(ROW)
            self.assertTrue(f.build(sheet,root,root/'none',a,TODAY))
            self.assertFalse(f.build(sheet,root,a,b,TODAY))
            self.assertFalse(b.exists())
            self.assertTrue(f.build(make(['R2',*ROW[1:]]),root,a,b,TODAY))
            self.assertIn('衛署藥製字第000001號',(a/'mapping.csv').read_text())
            self.assertIn('尚待查詢',(a/'mapping.csv').read_text())
            self.assertEqual(f.load(a/'summary.json')['next_review'],'2027-01-01')
            with self.assertRaises(f.Invalid):
                f.build(make(ROW[:3]+['2026-10-01']),root,b,root/'c',TODAY)
            (root/'official/current/raw/nhi_items.raw').write_bytes(b'wrong')
            with self.assertRaises(f.Invalid): f.build(sheet,root,a,root/'c',TODAY)
            self.assertFalse((root/'c').exists())

    def test_drive_content_check(self):
        from unittest.mock import MagicMock
        with tempfile.TemporaryDirectory() as tmp:
            target=Path(tmp)/'input.xlsx'
            key='EXAMPLE_ID_123'
            meta=dict(id=key,version='123',size='3',sha256Checksum=f.digest(b'abc'),trashed=False,
                      mimeType='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            session=MagicMock()
            r=session.get.return_value
            r.status_code=200
            r.__enter__.return_value=r
            r.iter_content.return_value=[b'abc']
            r.json.side_effect=[meta,dict(meta,version='456'),meta,meta]
            with self.assertRaises(ValueError): drive.download(session,key,target)
            self.assertFalse(target.exists())
            drive.download(session,key,target)
            self.assertEqual(target.read_bytes(),b'abc')
            self.assertFalse(session.get.call_args.kwargs['allow_redirects'])
