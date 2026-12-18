"""Read-only NHIA notice and rule-change watch. Internet requests never use hospital rows."""
import argparse
import csv
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import unicodedata
from datetime import date, datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from defusedxml import ElementTree
from formulary import TZ, Invalid, require, safe_cell

HERE = Path(__file__).resolve().parent
ORIGIN = "https://www.nhi.gov.tw/ch/"
INDEX = ORIGIN + 'lp-3258-1.html'
RSS = ORIGIN + "rss-3258-1.xml"
DETAIL = re.compile(re.escape(ORIGIN) + r"cp-\d+-[a-f0-9]+-3258-1\.html")
FILE = re.compile(re.escape(ORIGIN) + r"dl-\d+-[a-f0-9]{32}-1\.(?:pdf|docx)")
CHAPTER = re.compile(r"[0-9]{1,2}(?:\.[0-9]{1,3}){1,5}")
LIMIT = 32 * 1024**2


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(url):
    require(url in (RSS, INDEX) or DETAIL.fullmatch(url) or FILE.fullmatch(url), '非指定健保署來源')
    try:
        # Use the same transparent product identity as the public rules updater.
        request = Request(url, headers={'User-Agent': 'TFDA-label-search-NHI/1.0', 'Accept-Encoding': 'identity'})
        with build_opener(NoRedirect()).open(request, timeout=90) as response:
            data = response.read(LIMIT + 1)
            size = response.headers.get('Content-Length')
            require(response.status == 200 and (not size or int(size) == len(data)), '回應不完整')
    except HTTPError as e:
        challenge = e.headers.get('cf-mitigated') == 'challenge'
        e.close()
        raise Invalid(f'HTTP {e.code}' + ('，Cloudflare 驗證頁' if challenge else '')) from None
    require(0 < len(data) <= LIMIT, '官方檔案為空或過大')
    return data


def feed(data):
    require(len(data) <= 2 * 1024**2, 'RSS 過大')
    root = ElementTree.fromstring(data, forbid_dtd=True)
    entries = root.findall('./channel/item')
    require(root.tag == 'rss' and entries, '無有效 RSS 項目')
    found = {}
    for entry in entries:
        title = ' '.join(entry.findtext('title', '').split())
        link = entry.findtext('link', '').strip()
        require(title and DETAIL.fullmatch(link), '公告主旨或連結有誤')
        require(link not in found or found[link] == title, '同一公告有不同主旨')
        # RSS pubDate is a feed timestamp. It is never an effective date.
        found[link] = title
    return found


class Bulletin(HTMLParser):
    """Read a saved official bulletin page without executing markup or following links."""
    def __init__(self):
        super().__init__()
        self.links = {}
        self.fields = {}
        self.columns = []
        self.row = []
        self.cell = None
        self.row_link = None
        self.link = None
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag == 'table':
            self.columns = []
        if tag == 'tr':
            self.row, self.row_link = [], None
        if tag in ('th', 'td'):
            self.cell = []
        if tag == 'a':
            href = urljoin(ORIGIN, dict(attrs).get('href') or '')
            self.link = href if DETAIL.fullmatch(href) else None
            self.parts = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)
        if self.link:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag in ('th', 'td') and self.cell is not None:
            self.row.append(compact(''.join(self.cell)))
            self.cell = None
        if tag == 'tr':
            if {'發文字號', '發文日期', '刊登日期'} <= set(self.row):
                self.columns = self.row
            elif self.row_link and self.columns and len(self.row) == len(self.columns):
                row = dict(zip(self.columns, self.row))
                record = {'posted': official_day(row['刊登日期']).isoformat(),
                          'issued': official_day(row['發文日期']).isoformat(),
                          'number': row['發文字號']}
                require(self.row_link not in self.fields or self.fields[self.row_link] == record,
                        '同一公告有衝突的刊登資料')
                self.fields[self.row_link] = record
        if tag == 'a' and self.link:
            self.row_link = self.link
            title = ' '.join(''.join(self.parts).split())
            if title and len(title) > len(self.links.get(self.link, '')):
                self.links[self.link] = title
            self.link = None


def official_day(value):
    match = re.fullmatch(r'(\d{2,4})[-/年](\d{1,2})[-/月](\d{1,2})日?', value)
    require(match, '無法辨識公告日期')
    y, m, d = map(int, match.groups())
    return date(y + 1911 if y < 1000 else y, m, d)


def read_index(data, fields=None):
    require(0 < len(data) <= 5 * 1024**2, '公告清單檔案大小異常')
    parser = Bulletin()
    parser.feed(data.decode('utf-8-sig'))
    parser.close()
    require(parser.links, '無可辨識的健保署法規公告，請核對來源')
    if fields is not None:
        fields.update(parser.fields)
    return parser.links


class NoticePage(HTMLParser):
    """Extract only the official labelled fields and same-origin PDF references."""
    def __init__(self):
        super().__init__()
        self.parts = []
        self.pdfs = []
        self.hidden = False

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self.hidden = True
        if tag == 'a':
            href = urljoin(ORIGIN, dict(attrs).get('href') or '')
            if FILE.fullmatch(href) and href.endswith('.pdf') and href not in self.pdfs:
                self.pdfs.append(href)

    def handle_endtag(self, tag):
        if tag in ('script', 'style'):
            self.hidden = False

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)

    def fields(self, title, today):
        text = compact(''.join(self.parts))
        require(compact(title) in text, '清單與公告主旨不符')
        def single(pattern):
            values = set(re.findall(pattern, text))
            require(len(values) == 1, '公告文號或日期缺漏、衝突')
            return values.pop()
        def day(label):
            return official_day(single(label + r'[:：]?(\d{2,4}[-/年]\d{1,2}[-/月]\d{1,2})(?!\d)'))
        issued = day('發文日期')
        posted = day('(?:發布日期|刊登日期)')
        require(issued <= posted <= today, '發文日或公告日異常')
        return {'posted': posted.isoformat(), 'issued': issued.isoformat(),
                'number': single(r'發文字號[:：]?([\u4e00-\u9fff]{2,12}字第\d{8,12}號)')}


def compact(value):
    return ''.join(unicodedata.normalize('NFKC', value).split())


def pdf_text(data):
    require(data.startswith(b'%PDF-') and len(data) <= LIMIT, '附件格式異常')
    raw = subprocess.run(['pdftotext', '-layout', '-', '-'], input=data, capture_output=True,
                         check=True, timeout=25).stdout.decode('utf-8')
    return unicodedata.normalize('NFKC', raw)


def section_numbers(text):
    return set(re.findall(r'(?m)^\s*(\d+(?:\.\d+)+)\.(?!\d)', text))


def inspect_candidate(entry, data, today, get, items):
    require(0 < len(data) <= 5 * 1024**2, '公告頁大小異常')
    page = NoticePage()
    page.feed(data.decode('utf-8-sig'))
    page.close()
    fields = page.fields(entry['title'], today)
    require(all(not entry.get(k) or entry[k] == v for k, v in fields.items()), '公告頁與清單文號或日期不一致')
    entry.update(fields)
    entry['attachments'] = page.pdfs
    if re.search('更正|撤銷|廢止|延後|生效日|勘誤|停止適用', compact(entry['title'])):
        entry['status'] = '可能更正或取代前案，待人工核對'
        return
    if not re.search('給付規定|給付標準', compact(entry['title'])):
        return
    require(1 <= len(page.pdfs) <= 4, 'PDF 缺漏或超過單篇上限')
    tables = []
    for url in page.pdfs:
        binary = get(url)
        text = pdf_text(binary)
        if '給付規定' in compact(text[:300]) and '修訂對照表' in compact(text[:300]):
            tables.append((url, hashlib.sha256(binary).hexdigest(), text))
    require(len(tables) == 1, '未找到唯一給付規定修訂對照表')
    url, digest, text = tables[0]
    entry.update(pdf=url, sha256=digest)
    chapters = sorted(section_numbers(text))
    require(chapters and all(CHAPTER.fullmatch(c) for c in chapters), '修訂章號待核對')
    entry.update(possible_chapters=chapters,
                 exact=sum(kind == '章號相符' for _, kind, _ in matches(items, chapters)))
    effective = effective_date(text)
    require(effective, '缺少唯一明確的生效日')
    require(effective >= date.fromisoformat(entry['posted']), '生效日早於公告，待人工核對')
    entry.update(effective=effective.isoformat(),
                 status='新公告待覆核，' + timing(date.fromisoformat(entry['posted']), effective, today))


def saved_index(path, fields=None):
    require(0 < path.stat().st_size <= 5 * 1024**2, '公告清單檔案大小異常')
    return read_index(path.read_bytes(), fields)


def candidates(entries, known, items):
    out = []
    for url, title in entries.items():
        if url in known or not re.search('藥品|藥物|給付規定|生效日|更正|撤銷|廢止|勘誤|支付價格', compact(title)):
            continue
        # Only an explicit number next to a rule/section marker is a hint; never infer from a dose.
        numbers = re.findall(r'(?:給付規定|修訂|章節|第)\s*([0-9]{1,2}(?:\.[0-9]{1,3}){1,5})(?![.0-9]*[0-9])(?=\.|節|章)', title)
        hits = matches(items, numbers)
        out.append({'url': url, 'title': title, 'possible_chapters': numbers,
                    'exact': sum(kind == '章號相符' for _, kind, _ in hits),
                    'posted': None, 'effective': None, 'status': '待核對公告及附件'})
    return out


def effective_date(text):
    # Only a standalone declaration in the comparison table header counts.
    lines = [re.sub(r'\s+', '', line) for line in unicodedata.normalize('NFKC', text).splitlines()]
    lines = [line for line in lines if line]
    header = lines[:6]
    if not any('藥品給付規定' in line and '修訂對照表' in line for line in header):
        return None
    declarations = [line for line in lines if re.search(r'生效|施行|實施', line)
                    and not re.search(r'生效前|生效後', line)]
    if len(declarations) != 1 or declarations[0] not in header:
        return None
    if any('修訂後給付規定' in line for line in header[:header.index(declarations[0])]):
        return None
    match = re.fullmatch(r'\(?自(?:中華民國|民國)?(\d{2,4})年(\d{1,2})月(\d{1,2})日生效\)?[。]?', declarations[0])
    if not match:
        return None
    year, month, day = map(int, match.groups())
    if len(match[1]) <= 3:
        year += 1911
    try:
        return date(year, month, day) if 2000 <= year <= 2100 else None
    except ValueError:
        return None


def timing(posted, effective, today):
    if not effective:
        return '生效日待核對'
    if effective < posted:
        return '生效日早於公告，待核對'
    return '已公告，尚未生效' if today < effective else '已屆生效日，請核對現行條文'


def attachment(notice, data):
    require(data.startswith(b'%PDF-') and hashlib.sha256(data).hexdigest() == notice['sha256'],
            '附件格式或指紋改變，請覆核')
    text = pdf_text(data)
    headings = section_numbers(text)
    require(headings == set(notice['chapters']), '附件章號需核對')
    return effective_date(text)


def matches(items, chapters):
    result = []
    for item in items:
        own = item['給付章節'].split('、') if item['給付章節'] else []
        exact = sorted(set(own).intersection(chapters))
        related = sorted({c for c in chapters for o in own if o and
                          (o.startswith(c + '.') or c.startswith(o + '.'))})
        if exact or related:
            result.append((item, '章號相符' if exact else '僅上下層，待核對', '、'.join(exact or related)))
    return result


def diff(before, after, tracked):
    require(tracked <= before.keys() and tracked <= after.keys(), '缺少院內章號，需核對對照')
    return sorted(c for c in tracked if before[c] != after[c])


def check_rules(baseline, tracked, get):
    # Use exactly the parser from the verified public project, on a temporary copy only.
    from tools.nhi.build_nhi_lookup import read_rules
    from tools.nhi.update_from_official import update_rules
    old = read_rules(baseline)
    meta = old['meta']
    source = {'rulesDocx': meta['docx_url'], 'rulesPdf': meta['pdf_url'], 'rulesPage': meta['official_url']}
    word = get(source['rulesDocx'])
    require(word.startswith(b'PK'), '整份 Word 下載異常')
    require(tracked <= old['chapters'].keys(), '院內有基準未收錄的章號')
    if hashlib.sha256(word).hexdigest() == meta['docx_sha256']:
        return {'version': meta['version_date'], 'changed': [], 'file_changed': False}

    def download(url, target, *, validator):
        target.write_bytes(word if url == source['rulesDocx'] else get(url))
        validator(target)
        return url, ''

    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / 'rules.json'
        copy.write_bytes(baseline.read_bytes())
        update_rules(copy, source, fetch=download, expected_chapters=set(old['chapters']))
        new = read_rules(copy)
        return {'version': new['meta']['version_date'], 'file_changed': True,
                'changed': diff(old['chapters'], new['chapters'], tracked)}


def validate(notices, today):
    require(isinstance(notices, list), '公告索引格式異常')
    for field in ('url', 'number', 'pdf'):
        require(len({n[field] for n in notices}) == len(notices), '公告重複，請核對')
    for n in notices:
        require(DETAIL.fullmatch(n['url']) and FILE.fullmatch(n['pdf']) and n['pdf'].endswith('.pdf')
                and re.fullmatch(r'[a-f0-9]{64}', n['sha256']), '公告來源或指紋有誤')
        require(n['chapters'] and all(CHAPTER.fullmatch(c) for c in n['chapters']), '公告章號有誤')
        require(date.fromisoformat(n['issued']) <= date.fromisoformat(n['posted']) <= today, '公告日期有誤')


def monitor(items, notices, today, baseline, get=fetch, bulletin=None, pages=None):
    validate(notices, today)
    tracked = {c for i in items for c in i['給付章節'].split('、') if c}
    require(items and tracked and all(CHAPTER.fullmatch(c) for c in tracked)
            and len({i['批價碼'] for i in items}) == len(items), '院內清單缺漏或重複')
    problems = []
    report = {'as_of': today.isoformat(), 'rows': len(items), 'tracked': len(tracked),
              'without_chapter': sum(not i['給付章節'] for i in items),
              'problems': problems, 'feed': None, 'rules': None, 'notices': []}

    def failure(source, error):
        if isinstance(error, Invalid):
            reason = str(error)
        elif isinstance(error, RuntimeError) and '同版內容雜湊改變' in str(error):
            reason = '同版條文內容有變，需人工覆核'
        else:
            reason = type(error).__name__ + '，請檢查來源格式、版本及連線'
        problems.append(source + '：' + reason)

    entries = {}
    listed = {}
    try:
        entries = feed(get(RSS))
        report['feed'] = {'count': len(entries)}
    except Exception as e:
        try:
            entries = read_index(get(INDEX), listed)
            report['web_index_count'] = len(entries)
            report['feed_warning'] = str(e) if isinstance(e, Invalid) else type(e).__name__
        except Exception as web_error:
            failure('法規公告 RSS', e)
            failure('法規公告網頁', web_error)
    if bulletin:
        try:
            offline = {}
            saved = saved_index(bulletin, offline)
            listed = {**offline, **listed}
            report['saved_index_count'] = len(saved)
            entries = {**saved, **entries}
        except Exception as e:
            failure('離線公告清單', e)
    report['pending'] = candidates(entries, {n['url'] for n in notices}, items)
    for entry in report['pending']:
        fields = listed.get(entry['url'])
        if fields:
            if fields['issued'] <= fields['posted'] <= today.isoformat():
                entry.update(fields)
            else:
                problems.append(entry['url'] + '：公告清單日期異常')
    # Never turn a first sighting into a reviewed rule. Leave excess rows visible.
    if len(report['pending']) > 12:
        problems.append('超過本輪 12 篇公告的讀取上限，請覆核剩餘連結')
    blocked = False
    for entry in report['pending'][:12]:
        try:
            name = entry['url'].rsplit('/', 1)[1]
            if pages and (pages / name).is_file():
                path = pages / name
                require(not path.is_symlink() and path.stat().st_size <= 5 * 1024**2, '離線公告檔案異常')
                page = path.read_bytes()
                entry['source'] = '另存公告頁'
            else:
                if blocked:
                    continue
                page = get(entry['url'])
                entry['source'] = '線上公告頁'
            inspect_candidate(entry, page, today, get, items)
        except Exception as e:
            failure(entry['url'], e)
            entry['status'] = '公告頁或修訂附件待核對'
            if isinstance(e, Invalid) and '403' in str(e) and 'source' not in entry:
                problems.append('公告頁受阻，停止本輪其餘線上公告頁請求')
                blocked = True
    try:
        report['rules'] = check_rules(baseline, tracked, get)
    except Exception as e:
        failure('整份條文', e)
    details = []
    for n in notices:
        effective = None
        try:
            effective = attachment(n, get(n['pdf']))
            require(effective, '缺少唯一明確的生效日')
        except Exception as e:
            failure(n['number'], e)
        status = timing(date.fromisoformat(n['posted']), effective, today)
        hits = matches(items, n['chapters'])
        entry = {**n, 'effective': effective.isoformat() if effective else None, 'status': status,
                 'exact': sum(kind == '章號相符' for _, kind, _ in hits)}
        entry['related'] = len(hits) - entry['exact']
        report['notices'].append(entry)
        for item, kind, chapters in hits:
            details.append([kind, n['posted'], n['issued'], entry['effective'] or '', status,
                            n['number'], n['topic'], chapters, item['給付章節'], item['批價碼'],
                            item['院內藥名'], item['健保碼'], n['url'], n['pdf']])
    for entry in report['pending']:
        if not entry.get('pdf') or not entry.get('effective'):
            continue
        for item, kind, chapters in matches(items, entry['possible_chapters']):
            details.append(['待覆核，' + kind, entry['posted'], entry['issued'], entry['effective'],
                            entry['status'], entry['number'], entry['title'], chapters, item['給付章節'],
                            item['批價碼'], item['院內藥名'], item['健保碼'], entry['url'], entry['pdf']])
    if report['rules'] and report['rules']['changed']:
        # The official consolidated file dates describe its version, not these changes.
        for item, kind, chapters in matches(items, report['rules']['changed']):
            details.append([kind, '', '', '', '整份條文有變動，公告及生效日待核對', '', '整份條文比對',
                            chapters, item['給付章節'], item['批價碼'], item['院內藥名'], item['健保碼'],
                            ORIGIN + 'np-2508-1.html', ''])
    report['exact_items'] = len({r[9] for r in details if r[0] == '章號相符'})
    report['related_only'] = len({r[9] for r in details if r[0].startswith('僅上下層')} - {r[9] for r in details if r[0] == '章號相符'})
    return report, sorted(details, key=lambda r: (r[0] != '章號相符', r[1], r[7], r[9]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--bulletin', type=Path, help='另存的健保署法規公告清單 HTML，僅供初篩')
    parser.add_argument('--pages', type=Path, help='另存的官方公告 HTML 目錄，檔名沿用 cp-…-3258-1.html')
    args = parser.parse_args()
    require(not args.out.exists(), '請指定新輸出目錄，保留上次結果')
    today = datetime.now(TZ).date()
    with (HERE / 'active/mapping.csv').open(encoding='utf-8-sig', newline='') as f:
        items = list(csv.DictReader(f))
    info = json.loads((HERE / 'active/summary.json').read_text())
    require(len(items) == info['rows'] and {i['更新日'] for i in items} == {info['report_date']},
            '院內清單與摘要不一致')
    notices = json.loads((HERE / 'nhi_notices.json').read_text())
    report, details = monitor(items, notices, today, args.baseline, bulletin=args.bulletin, pages=args.pages)
    report['checked_at'] = datetime.now(TZ).isoformat(timespec='seconds')
    report['report_date'] = info['report_date']
    if not 0 <= (today - date.fromisoformat(info['report_date'])).days <= 14:
        report['problems'].append('院內名單超過 14 天或日期異常')
    args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
    with (args.out / '院內異動核對.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['比對結果','公告日（刊登）','發文日','生效日','狀態','公告文號','主題','修訂章節',
                         '院內對應章節','院內碼','院內藥名','健保碼','官方公告','修訂附件'])
        writer.writerows([[safe_cell(cell) for cell in row] for row in details])
    (args.out / 'monitor.json').write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n')
    print('院內品項', report['rows'], '章號相符', report['exact_items'], '僅上下層', report['related_only'])
    print('未列章號', report['without_chapter'], '不代表未受影響。')
    if report.get('web_index_count'):
        print('RSS 無法取得', report['feed_warning'], '改讀法規公告首頁', report['web_index_count'], '筆')
    if report['feed'] or report.get('web_index_count') or report.get('saved_index_count'):
        print('待覆核公告', len(report['pending']))
    else:
        print('本次無有效公告清單，無法確認是否另有新公告。')
    if report['pending']:
        with (args.out / '待核對公告.csv').open('w', encoding='utf-8-sig', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(['主旨', '可能章號', '院內章號相符筆數', '公告日（刊登）', '發文日', '生效日', '狀態', '官方連結', '文號', '修訂附件'])
            for entry in report['pending']:
                writer.writerow([safe_cell(entry['title']), '、'.join(entry['possible_chapters']),
                                 entry['exact'] if entry['possible_chapters'] else '',
                                 entry['posted'] or '', entry.get('issued', ''), entry['effective'] or '',
                                 entry['status'], entry['url'], safe_cell(entry.get('number', '')), entry.get('pdf', '')])
    if report['rules'] is not None:
        print('整份條文版本', report['rules']['version'], '院內差異章號', report['rules']['changed'])
    for n in report['notices']:
        print(n['number'], '公告日', n['posted'], '發文日', n['issued'], '生效日', n['effective'] or '待核對',
              n['status'], '章號相符', n['exact'])
    for msg in report['problems']:
        print('監測不完整，請核對', msg, file=sys.stderr)
    return 2 if report['problems'] else 0


if __name__ == '__main__':
    sys.exit(main())
