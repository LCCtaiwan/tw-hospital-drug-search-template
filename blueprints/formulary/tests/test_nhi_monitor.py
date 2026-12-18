import hashlib
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import nhi_monitor as m

TODAY = date(2026, 12, 18)
FIRST = date(2027, 1, 1)
URL = m.ORIGIN + 'cp-123-abc-3258-1.html'
PDF = m.ORIGIN + 'dl-1-' + 'a'*32 + '-1.pdf'
DATA = b'%PDF-stub'
EXAMPLE = {'number': '測試文號', 'url': URL, 'posted': '2026-12-15', 'issued': '2026-12-14',
           'topic': '測試', 'chapters': ['9.69'], 'pdf': PDF, 'sha256': hashlib.sha256(DATA).hexdigest()}
HEADER = '「藥品給付規定」修訂對照表\n第 9 節\n（自 116 年 1 月 1 日生效）\n修訂後給付規定\n9.69. 測試 (110/1/1、113/2/3)'
ITEM = {'批價碼': 'TEST', '健保碼': 'A000000001', '給付章節': '9.69', '院內藥名': '測試藥'}


class MonitorTests(unittest.TestCase):
    def test_tw_and_gregorian(self):
        self.assertEqual(m.effective_date(HEADER), FIRST)
        self.assertEqual(m.effective_date(HEADER.replace('116', '2027')), FIRST)

    def test_no_date_guess(self):
        for bad in ('自公告日起生效', '民國115年1月1日', '自116年2月30日生效', '刊登期限118年12月15日'):
            self.assertIsNone(m.effective_date('藥品給付規定修訂對照表\n'+bad))
        self.assertIsNone(m.effective_date(HEADER+'\n另自116年3月1日生效'))
        self.assertIsNone(m.effective_date('原公告\n自116年1月1日生效'))

    def test_taiwan_boundary(self):
        self.assertIn('尚未生效', m.timing(TODAY, FIRST, date(2026,12,31)))
        self.assertIn('已屆生效日', m.timing(TODAY, FIRST, FIRST))
        self.assertIn('待核對', m.timing(TODAY, None, FIRST))
        self.assertIn('待核對', m.timing(TODAY, date(2026,12,1), FIRST))

    def test_exact_related_and_prefix_collision(self):
        for code in ['9.6', '9.690', '9.7', '']:
            self.assertFalse(m.matches([{**ITEM,'給付章節':code}], ['9.69']))
        for code in ['9', '9.69.1']:
            self.assertIn('上下層', m.matches([{**ITEM,'給付章節':code}], ['9.69'])[0][1])
        hits=m.matches([{**ITEM,'給付章節':'5.1、5.1.3.2'}], ['5.1.3.2'])
        self.assertEqual([h[1] for h in hits], ['章號相符'])

    def test_rows_not_collapsed_by_nhi_code(self):
        self.assertEqual(len(m.matches([ITEM,{**ITEM,'批價碼':'TEST2'}],['9.69'])),2)

    def test_attachment_integrity(self):
        with self.assertRaises(m.Invalid):
            m.attachment(EXAMPLE,DATA+b'changed')
        with patch('subprocess.run') as run:
            run.return_value.stdout=HEADER.encode()
            self.assertEqual(m.attachment(EXAMPLE,DATA), FIRST)
            with self.assertRaises(m.Invalid):
                m.attachment({**EXAMPLE,'chapters':['9.6']},DATA)

    def test_unknown_notice_is_not_effective(self):
        xml=f'<rss><channel><item><title>公告修訂9.69.測試藥品</title><link>{URL}</link><pubDate>Thu, 17 Dec 2026 10:00:00 +0800</pubDate></item></channel></rss>'
        rows=m.feed(xml.encode())
        self.assertEqual(m.candidates(rows,{URL},[ITEM]),[])
        entry=m.candidates(rows,set(),[ITEM])[0]
        self.assertIsNone(entry['effective'])
        self.assertIsNone(entry['posted'])
        self.assertEqual(entry['exact'],1)

    def test_no_empty_success_or_external_requests(self):
        for xml in ['<html>Just a moment</html>','<rss><channel/></rss>',
                    '<rss><channel><item><title>公告</title><link>https://example.org</link></item></channel></rss>']:
            with self.assertRaises(m.Invalid):
                m.feed(xml.encode())
        for url in [PDF+'?q=x', PDF.replace('www.nhi.gov.tw','www.nhi.gov.tw.example.org'), URL+'?redirect=outside']:
            with self.assertRaises(m.Invalid):
                m.fetch(url)

    def test_saved_index_never_follows_external_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            page=Path(tmp)/'index.html'
            page.write_text('<a href="https://example.org/">bad</a><a href="cp-123-abc-3258-1.html">新增藥品</a>')
            self.assertEqual(m.saved_index(page),{URL:'新增藥品'})
            page.write_text('Just a moment')
            with self.assertRaises(m.Invalid):
                m.saved_index(page)

    def test_rss_403_keeps_other_sources_and_dates(self):
        requests=[]
        def get(url):
            requests.append(url)
            if url==m.RSS:
                raise m.Invalid('HTTP 403')
            return DATA
        with patch.object(m,'check_rules',return_value={'changed':[]}),patch('subprocess.run') as run:
            run.return_value.stdout=HEADER.encode()
            report,rows=m.monitor([ITEM],[EXAMPLE],TODAY,None,get)
        self.assertIsNone(report['feed'])
        self.assertIn('403',report['problems'][0])
        self.assertEqual(requests,[m.RSS, m.INDEX, PDF])
        self.assertEqual(rows[0][1:4],['2026-12-15','2026-12-14','2027-01-01'])

    def test_failed_download_does_not_promote_today_or_erase_known_hits(self):
        with patch.object(m,'check_rules',side_effect=RuntimeError),patch.object(m,'feed',return_value={}):
            report,rows=m.monitor([ITEM],[EXAMPLE],TODAY,None,lambda _:b'')
        self.assertTrue(report['problems'])
        self.assertEqual(rows[0][3],'')
        self.assertIn('待核對',rows[0][4])

    def test_rules_changes_have_no_invented_dates(self):
        before={'9.69':'old','9.20':'x'}
        self.assertEqual(m.diff(before,{'9.69':'new','9.20':'y'},{'9.69'}),['9.69'])
        with self.assertRaises(m.Invalid):
            m.diff(before,{}, {'9.69'})
        with patch.object(m,'check_rules',return_value={'changed':['9.69']}):
            _,rows=m.monitor([ITEM],[EXAMPLE],TODAY,None,lambda _:b'')
        self.assertTrue(any(r[1:4]==['','',''] and r[6]=='整份條文比對' for r in rows))

    def test_manifest_duplicate_and_future(self):
        for bad in [[EXAMPLE,EXAMPLE],[{**EXAMPLE,'posted':'2027-01-01'}]]:
            with self.assertRaises(m.Invalid):
                m.validate(bad,TODAY)
        m.validate([], TODAY)

    def test_drug_strength_not_section_number(self):
        rows=m.candidates({URL:'公告異動藥品 9.69mg 給付規定'},set(),[ITEM])
        self.assertEqual(rows[0]['possible_chapters'],[])

    def test_saved_bulletin_does_not_mask_feed_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'index.html'
            path.write_text('<a href="cp-111-a-3258-1.html">修訂9.69.藥品給付規定</a>')
            with patch.object(m,'check_rules',return_value={'changed':[]}),patch.object(m,'attachment',return_value=FIRST):
                report,rows=m.monitor([ITEM],[EXAMPLE],TODAY,None,lambda _:b'<html/>',path)
            self.assertIn('RSS',report['problems'][0])
            self.assertEqual(report['pending'][0]['exact'],1)
            self.assertIsNone(report['pending'][0]['effective'])
            self.assertEqual(len(rows),1)


NEW = m.ORIGIN + 'cp-456-ccc-3258-1.html'
OTHER = PDF.replace('dl-1-', 'dl-2-')
TITLE = '公告修訂9.69.測試藥品給付規定'
LIST = f'<a href="{NEW}"><span>{TITLE}</span></a>'.encode()
PAGE = f"""<table><tr><th>主旨</th><td>{TITLE}</td></tr>
<tr><th>發文字號</th><td>健保審字第1150057731號</td></tr>
<tr><th>發文日期</th><td>115-12-14</td></tr></table>
<a href="https://example.com/no.pdf">pdf</a><a href="{OTHER}">pdf</a>
<dt>發布日期</dt><dd>115-12-15</dd><dt>更新日期</dt><dd>115-12-16</dd>""".encode()


class DirectTests(unittest.TestCase):
    def run_check(self, page=PAGE, header=HEADER, pages=None):
        calls=[]
        def get(url):
            calls.append(url)
            if url == m.RSS or (url == NEW and page is None):
                raise m.Invalid('HTTP 403')
            return {m.INDEX:LIST,NEW:page,OTHER:DATA,PDF:DATA}[url]
        with patch.object(m,'check_rules',return_value={'changed':[]}), patch.object(m,'pdf_text',return_value=header):
            report,rows=m.monitor([ITEM],[EXAMPLE],TODAY,None,get,pages=pages)
        return report,rows,calls

    def test_direct_dates_are_independent_and_candidates_remain_unverified(self):
        r,rows,calls=self.run_check()
        self.assertEqual(calls,[m.RSS,m.INDEX,NEW,OTHER,PDF])
        self.assertEqual(r['problems'],[])
        self.assertIn('403',r['feed_warning'])
        entry=r['pending'][0]
        self.assertEqual([entry[k] for k in ('posted','issued','effective')],
                         ['2026-12-15','2026-12-14','2027-01-01'])
        self.assertEqual(entry['pdf'],OTHER)
        self.assertEqual(entry['exact'],1)
        self.assertEqual(len(r['notices']),1)
        self.assertTrue(any(row[0].startswith('待覆核') for row in rows))

    def test_restricted_or_conflicting_page_keeps_the_link(self):
        for page in (None, PAGE.replace('發布日期'.encode(),'更新日期'.encode()),
                     PAGE+'刊登日期115-12-17'.encode(), PAGE.replace(TITLE.encode(),b'unrelated')):
            r,_,calls=self.run_check(page=page)
            self.assertTrue(r['problems'])
            self.assertEqual(r['pending'][0]['url'],NEW)
            self.assertIsNone(r['pending'][0]['effective'])
            self.assertNotIn(OTHER,calls)

    def test_offline_detail_uses_official_attachment(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d)/NEW.split('/')[-1]).write_bytes(PAGE)
            r,_,calls=self.run_check(page=None,pages=Path(d))
            self.assertNotIn(NEW,calls)
            self.assertIn(OTHER,calls)
            self.assertEqual(r['pending'][0]['effective'],'2027-01-01')

    def test_ambiguous_new_attachment_keeps_posted_date(self):
        for header in (HEADER+'\n另自116年2月2日生效', HEADER.replace('116','114'), '普通附件'):
            r,_,_=self.run_check(header=header)
            entry=r['pending'][0]
            self.assertEqual(entry['posted'],'2026-12-15')
            self.assertIsNone(entry['effective'])
            self.assertTrue(r['problems'])

    def test_correction_never_takes_prior_effective_date(self):
        entry={'title':'更正'+TITLE,'effective':None}
        m.inspect_candidate(entry,PAGE.replace(TITLE.encode(),entry['title'].encode()),TODAY,
                            lambda _:self.fail('must review manually'),[ITEM])
        self.assertIsNone(entry['effective'])
        self.assertIn('人工',entry['status'])

    def test_list_dates_survive_a_blocked_detail_and_exclude_expiry(self):
        table = f"""<table><tr><th>主旨</th><th>發文字號</th><th>發文日期</th><th>刊登日期</th><th>刊登期限</th></tr>
        <tr><td>{LIST.decode()}</td><td>健保審字第1150057731號</td>
        <td>115-12-14</td><td>115-12-15</td><td>118-12-15</td></tr></table>"""
        with patch.dict(globals(),LIST=table.encode()):
            r,_,_=self.run_check(page=None)
            e=r['pending'][0]
            self.assertEqual((e['posted'],e['issued'],e['effective']),('2026-12-15','2026-12-14',None))
            r,_,_=self.run_check(page=PAGE.replace(b'115-12-15',b'115-12-16'))
            self.assertIsNone(r['pending'][0]['effective'])
            self.assertIn('不一致',r['problems'][0])
