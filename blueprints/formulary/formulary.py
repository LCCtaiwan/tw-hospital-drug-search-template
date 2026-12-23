"""Map an approved hospital workbook locally. Never query by hospital identifier."""
import argparse
import csv
import hashlib
import io
import json
import os
import re
import sys
import unicodedata
import zipfile
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from openpyxl import Workbook, load_workbook
from tools.nhi.build_nhi_lookup import chapter_tokens, read_rules
from tools.nhi.word_history import read_history
from tools.sources.official import decode_rows, official_license_id
from tools.pipeline.static_release import license_code

TZ = timezone(timedelta(hours=8))
HERE = Path(__file__).resolve().parent
HEADER = ('院內碼', '院內藥名', '健保碼', '清單日期')
LIMIT = 8 * 1024**2


class Invalid(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise Invalid(message)


def safe_cell(value):
    text = str(value)
    return "'" + text if text.lstrip().startswith(('=', '+', '-', '@')) else text


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def sample(path):
    book = Workbook()
    sheet = book.active
    sheet.title = '院內品項'
    sheet.append(HEADER)
    for column, width in zip('ABCD', (22, 36, 20, 19)):
        sheet.column_dimensions[column].width = width
    for cell in sheet[1]:
        from openpyxl.styles import Font, PatternFill
        cell.font = Font(color='FFFFFF', bold=True)
        cell.fill = PatternFill('solid', fgColor='13575F')
    sheet.freeze_panes = 'A2'
    sheet.append(['DEMO001', '示範品項（請整列刪除）', 'DEMO000001', '2026-01-01'])
    for cell in sheet[2]:
        cell.number_format = '@'
    with path.open('xb') as f:
        book.save(f)


def workbook(raw, today):
    require(0 < len(raw) <= LIMIT, '清單大小須在 8 MiB 內。')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        require(sum(i.file_size for i in z.infolist()) < 64 * 1024**2 and
                not any('vbaproject' in i.filename.lower() or 'externallinks' in i.filename.lower()
                        for i in z.infolist()), '請使用沒有巨集與外部連結的 Excel。')
    book = load_workbook(io.BytesIO(raw), read_only=True, keep_links=False, data_only=False)
    try:
        require(len(book.worksheets) == 1 and len(book.sheetnames) == 1, '只接受單一工作表。')
        ws = book.worksheets[0]
        ws.reset_dimensions()
        stream = ws.iter_rows()
        require(tuple(c.value for c in next(stream, ())) == HEADER, '欄名或順序不符，請使用範本。')
        seen, rows, dates = set(), [], set()
        for n, cells in enumerate(stream, 2):
            require(n <= 20001, '超過 20,000 列。')
            if not any(c.value is not None for c in cells):
                continue
            msg = f'第 {n} 列有公式、空白、重複代碼、日期或欄位錯誤。'
            require(len(cells) == 4 and all(c.data_type not in ('f','e') for c in cells), msg)
            code, name, nhi, day = (c.value for c in cells)
            require(all(isinstance(x, str) for x in (code,name,nhi)), msg)
            code, nhi = (unicodedata.normalize('NFKC', x).strip().upper() for x in (code,nhi))
            require(code not in seen and re.fullmatch(r'[A-Z0-9._/-]{1,40}', code)
                    and re.fullmatch(r'[A-Z0-9]{10}', nhi) and nhi != 'DEMO000001'
                    and name.strip() and len(name) <= 512 and not re.search(r'[\x00-\x1f]', name), msg)
            if isinstance(day, datetime):
                day = day.date()
            if isinstance(day, str):
                day = date.fromisoformat(day.strip())
            require(isinstance(day, date) and day <= today, msg)
            dates.add(day)
            seen.add(code)
            rows.append((code, name.strip(), nhi))
        require(rows and len(dates) == 1, '清單不可為空，所有列須使用相同清單日期。')
        return dates.pop(), rows
    finally:
        book.close()


def parse_day(value):
    s = value.strip()
    if re.fullmatch(r'\d{6,7}', s):
        return date(1911+int(s[:-4]), int(s[-4:-2]), int(s[-2:]))
    return date.fromisoformat(s.replace('/', '-'))


def match(rows, raw, licenses, state, chapters, today):
    ids = defaultdict(set)
    expiry = {}
    for row in licenses:
        number = (row.get('許可證字號') or '').strip()
        key = license_code(number)
        if key and not (row.get('註銷狀態') or '').strip():
            ids[key].add(number)
            expiry[number] = row.get('有效日期')
    wanted = {r[2] for r in rows}
    hits, changes = defaultdict(list), set()
    for row in csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))):
        key = row['藥品代號'].strip().upper()
        if key not in wanted:
            continue
        start = parse_day(row['有效起日']) if row['有效起日'].strip() else date.min
        end = parse_day(row['有效迄日']) if row['有效迄日'].strip() else date.max
        require(start <= end, '健保品項效期異常。')
        if start > today:
            changes.add(start)
        if start <= today <= end:
            hits[key].append(row)
            if end < date.max:
                changes.add(end+timedelta(days=1))
    require(hits, '全表找不到有效健保品項，請確認清單。')
    results = []
    for code, name, key in rows:
        records = hits[key]
        rules, no, label = [], '', '無唯一藥證'
        status = '查無有效品項' if not records else '多筆有效品項，待核對'
        if len(records) == 1:
            row = records[0]
            rules = chapter_tokens(row['給付規定章節'])
            require(all(c in chapters for c in rules), '章節缺漏，保留前版。')
            options = ids.get(official_license_id(row['藥品代碼超連結']), set())
            status = '無唯一藥證，待核對'
            if len(options) == 1:
                no = next(iter(options))
                until = parse_day(expiry[no]) if expiry[no] else None
                if until and today <= until < date.max:
                    changes.add(until+timedelta(days=1))
                status = '唯一候選，請核對品名規格' if until and until >= today else '藥證效期待核對'
                item = state.get(no, {})
                require(not item or item.get('license_code') == license_code(no), '仿單索引與藥證不符。')
                label = {'downloaded':'已下載，請查原文','no_document':'請查官方仿單頁'}.get(
                    item.get('status'), '尚待查詢')
        results.append([code,name,key,'、'.join(rules),no,status,label])
    return results, min(changes).isoformat() if changes else None


def write_impact(target, versions, results, previous):
    """Keep chapter matches in the private report, separate from eligibility."""
    prior = {}
    if previous.is_file():
        with previous.open(encoding='utf-8-sig', newline='') as stream:
            for row in csv.DictReader(stream):
                prior[row['批價碼'], row['健保碼']] = chapter_tokens(row['給付章節'])
    items = [(code, name, key, chapters, chapter_tokens(chapters),
              prior.get((safe_cell(code), safe_cell(key)), []))
             for code, name, key, chapters, *_ in results]
    with target.open('x', encoding='utf-8-sig', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['前版','新版','公告日','生效日','變動類型','異動章節','比對結果',
                         '院內碼','院內藥名','健保碼','現行章節'])
        for i in range(len(versions)-1, 0, -1):
            before, after = versions[i-1], versions[i]
            for change in after['changes']:
                ch = change['chapter']
                prefix = [before['version'], after['version'], '待核對', '待核對', change['kind'], ch]
                if ch in ('通則', '附表'):
                    writer.writerow(prefix + ['適用範圍需人工核對', '', '', '', ''])
                    continue

                def related(c):
                    return (ch.startswith(c + '.') or c.startswith(ch + '.')
                            or ch == '第' + c.split('.')[0] + '節')

                for code, name, key, chapters, current, old in items:
                    if ch in current:
                        reason = '章號相符'
                    elif any(related(c) for c in current):
                        reason = '僅上下層，待核對'
                    elif ch in old or any(related(c) for c in old):
                        reason = '僅舊對照相符，待核對'
                    else:
                        continue
                    writer.writerow(prefix + [reason, safe_cell(code), safe_cell(name), key, chapters])


def build(raw, root, previous, out, today):
    day, rows = workbook(raw, today)
    meta = load(root/'data-state-manifest.json')
    folder = root/'official/current'
    source = load(folder/'manifest.json')
    stamp = datetime.fromisoformat(source['created_at']).astimezone(TZ).date()
    require(source['ready'] and source['snapshot_id'] == meta['official_snapshot_id']
            and not meta['partial_progress'] and meta['nhi_rules_status'] == 'ready'
            and 0 <= (today-stamp).days <= 14, '公開資料缺漏、未驗證或過期。')
    if meta['incremental_initialized']:
        require(0 <= (today-date.fromisoformat(meta['incremental_last_completed_end'])).days <= 14,
                '仿單增量游標過期。')
    else:
        require(not meta['complete'], '仿單建庫完成後須先建立增量游標。')
    rules = read_rules(root/'nhi/rules.json')
    require(rules['meta']['docx_sha256'] == meta['nhi_rules']['docx_sha256'] and
            rules['meta']['version_date'] == meta['nhi_rules_version_date'], '條文版本不一致。')
    versions, _ = read_history(root/'nhi', rules)
    require(versions, '缺少 Word 版本紀錄，請先確認公開站已建立基準。')
    inputs = {}
    for key in ('licenses','nhi_items'):
        inputs[key]=(folder/'raw'/(key+'.raw')).read_bytes()
        require(digest(inputs[key]) == source['sources'][key]['sha256'], '官方檔案指紋不符。')
    index = (root/'structured/state.json').read_bytes()
    state = json.loads(index)
    require(state['catalog_hash'] == digest(inputs['licenses']), '仿單與藥證清單版本不符。')
    version = rules['meta']['version_date']
    fingerprint = digest(''.join(digest(x) for x in (raw,*inputs.values(),index,
                            json.dumps(rules['chapters'],sort_keys=True).encode(), version.encode(),
                            json.dumps(versions,sort_keys=True).encode())).encode())
    old = previous/'summary.json'
    if old.exists():
        prior = load(old)
        require(prior['report_date'] <= day.isoformat() and prior['nhi_version'] <= version
                and prior['snapshot_date'] <= stamp.isoformat() and prior['as_of'] <= today.isoformat()
                and len(rows)*10 >= prior['rows']*9, '日期倒退或品項減少超過一成，保留前版。')
        require(digest((previous/'mapping.csv').read_bytes()) == prior['mapping_sha256'], '前次結果不一致。')
        if 'impact_sha256' in prior:
            require(digest((previous/'word-impact.csv').read_bytes()) == prior['impact_sha256'],
                    '前次異動報告不一致。')
        if prior['input_sha256'] == fingerprint and (not prior['next_review'] or today.isoformat() < prior['next_review']):
            return False
    else:
        require(not (previous/'mapping.csv').exists(), '前次摘要遺失，請核對。')
    results, review = match(rows, inputs['nhi_items'], decode_rows(inputs['licenses'],'json'),
                            state['items'], rules['chapters'], today)
    out.mkdir(parents=True, exist_ok=False)
    with (out/'mapping.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['批價碼','院內藥名','健保碼','給付章節','候選藥證','覆核狀態','仿單','更新日','院方查詢站'])
        site = load(HERE/'hospital.json')['site']
        for row in results:
            writer.writerow([safe_cell(x) for x in row] + [day.isoformat(),site+'?q='+row[2]+'&tab=nhi'])
    write_impact(out/'word-impact.csv', versions, results, previous/'mapping.csv')
    summary = dict(word_versions=len(versions), impact_sha256=digest((out/'word-impact.csv').read_bytes()),
                   rows=len(rows),report_date=day.isoformat(),as_of=today.isoformat(),
                   snapshot_date=stamp.isoformat(),nhi_version=version,next_review=review,
                   input_sha256=fingerprint,mapping_sha256=digest((out/'mapping.csv').read_bytes()),
                   without_chapter=sum(not r[3] for r in results))
    (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    return True


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--sample',type=Path)
    parser.add_argument('--xlsx',type=Path,default=HERE/'inbox/formulary.xlsx')
    parser.add_argument('--data',type=Path)
    parser.add_argument('--out',type=Path)
    args = parser.parse_args()
    try:
        if args.sample:
            sample(args.sample)
        else:
            require(args.data and args.out, '請指定公開資料與新輸出目錄。')
            require(not args.xlsx.is_symlink() and args.xlsx.stat().st_size <= LIMIT, '請提供一般 Excel 檔案。')
            changed = build(args.xlsx.read_bytes(),args.data,HERE/'active',args.out,datetime.now(TZ).date())
            print('已建立待覆核結果。' if changed else '來源未變，未跨效期，沿用上次結果。')
    except Invalid as e:
        sys.exit(str(e))
    except Exception as e:
        sys.exit('處理中止，保留原對照。請核對清單格式及資料來源。'+type(e).__name__)
