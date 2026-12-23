import csv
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
    (root/'nhi/versions').mkdir()
    text = '9.69. 測試'
    (root/'nhi/versions/2026-12-01.txt').write_text(text)
    (root/'nhi/word-history.json').write_text(json.dumps([
        dict(version=m['version_date'], docx_sha256=m['docx_sha256'],
             text_sha256=f.digest(text.encode()), changes=[])]))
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

    def test_history_drives_rebuild_and_rejects_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sources(root)
            a, b = root/'a', root/'b'
            sheet = make(ROW)
            f.build(sheet, root, root/'none', a, TODAY)
            self.assertEqual(len((a/'word-impact.csv').read_text().splitlines()), 1)
            path = root/'nhi/word-history.json'
            history = f.load(path)
            text = '9.69. 前版'
            (root/'nhi/versions/2026-11-01.txt').write_text(text)
            history.insert(0, dict(version='2026-11-01', docx_sha256='c'*64,
                                   text_sha256=f.digest(text.encode()), changes=[]))
            history[1]['changes'] = [dict(chapter='9.69',kind='修改')]
            path.write_text(json.dumps(history))
            self.assertTrue(f.build(sheet, root, a, b, TODAY))
            self.assertEqual(f.load(b/'summary.json')['word_versions'], 2)
            with (b/'word-impact.csv').open(encoding='utf-8-sig') as report:
                row, = csv.DictReader(report)
            self.assertEqual((row['院內碼'], row['比對結果']), ('RX001', '章號相符'))
            self.assertEqual([row['公告日'], row['生效日']], ['待核對']*2)
            history[1]['changes'] = []
            path.write_text(json.dumps(history))
            with self.assertRaisesRegex(ValueError, '歷史差異'):
                f.build(sheet, root, b, root/'bad', TODAY)
            self.assertFalse((root/'bad').exists())

    def test_impact_scope_and_safe_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old = root/'mapping.csv'
            old.write_text('批價碼,健保碼,給付章節\nID,A000000001,9.20\n')
            changes = [dict(chapter=ch, kind='修改') for ch in ['9.2.1','9.20','9.21','通則']]
            history = [dict(version='2026-11-01'),dict(version='2026-12-01', changes=changes)]
            f.write_impact(root/'report.csv', history, [['ID','=test','A000000001','9.2']], old)
            with (root/'report.csv').open(encoding='utf-8-sig') as report:
                rows = list(csv.DictReader(report))
            self.assertEqual([r['比對結果'] for r in rows],
                             ['僅上下層，待核對','僅舊對照相符，待核對','適用範圍需人工核對'])
            self.assertEqual(rows[0]['院內藥名'], "'=test")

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
