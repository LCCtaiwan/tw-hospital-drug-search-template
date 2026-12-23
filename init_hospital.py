#!/usr/bin/env python3
"""Create two independent local projects from reviewed paths. Never touches GitHub."""
import argparse
import hashlib
import html
import json
from pathlib import Path
import re
import tempfile

ROOT = Path(__file__).resolve().parent
SHARED = (
    'tools/__init__.py', 'tools/nhi/build_nhi_lookup.py','tools/nhi/update_from_official.py',
    'tools/nhi/word_history.py', 'tools/nhi/rules_source.json', 'tools/pipeline/__init__.py', 'tools/pipeline/static_release.py',
    'tools/pipeline/label_layout.py', 'tools/sources/__init__.py', 'tools/sources/official.py',
    'tools/sources/official_sources.json', 'docs/nhi-port.md',
)


def check(condition, message):
    if not condition:
        raise ValueError(message)


def materialize(owner, slug, name, target):
    check(re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?',owner) and '--' not in owner,
          '請提供有效的 GitHub 帳號或組織名稱。')
    check(re.fullmatch(r'[a-z][a-z0-9-]{1,38}[a-z0-9]',slug), '代稱限 3–40 位小寫英文字母、數字和連字號，開頭用字母。')
    check(re.fullmatch(r'[\u3400-\u9fffA-Za-z0-9（）() ．·-]{1,36}',name) and name.strip()==name, '院名限 1–36 字，請勿使用特殊符號。')
    dest = Path(target).resolve()
    check(not dest.exists() and not Path(target).is_symlink(), '輸出路徑已存在，不覆寫。')
    check(not dest.is_relative_to(ROOT) and not any((d/'.git').exists() for d in dest.parents),
          '請選擇範本及其他 Git 專案以外的新目錄。')
    check(dest.parent.is_dir(), '請先建立輸出位置的上層資料夾。')
    site, private = slug+'-drug-site', slug+'-formulary'
    url = f'https://{owner.lower()}.github.io/{site}/'
    paths = json.loads((ROOT/'files.json').read_text())
    source = ROOT/'blueprints'
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        base = Path(tmp)/'pair'
        for key, expected in paths.items():
            family, path = key.split('/',1)
            check(family in ('site','formulary') and '..' not in Path(path).parts and not Path(path).is_absolute(),
                  '清單路徑不合法。')
            origin = source/key
            check(not origin.is_symlink() and origin.resolve().is_relative_to(source.resolve()), '不接受外部檔案。')
            data = origin.read_bytes()
            check(hashlib.sha256(data).hexdigest()==expected, '範本內容與清單不一致，請取得完整版本。')
            output = base/(site if family=='site' else private)/path
            output.parent.mkdir(parents=True,exist_ok=True)
            if key=='site/web/index.html':
                data = data.replace(b'<header><h1>',('<header><p>'+html.escape(name)+'</p><h1>').encode(),1)
            if family=='formulary' and path.startswith('.github/workflows/'):
                data = data.replace(b'__PUBLIC_REPO__',f'{owner}/{site}'.encode())
                data = data.replace(b'__PRIVATE_REPO__',f'{owner}/{private}'.encode())
            output.write_bytes(data)
        for path in SHARED:
            p = base/private/path
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes((base/site/path).read_bytes())
        (base/private/'hospital.json').write_text(json.dumps({'site':url,'repository':owner+'/'+site},indent=2)+'\n')
        for repo in (site,private):
            d=base/repo
            check((d/'LICENSE').is_file() and (d/'README.md').is_file() and (d/'.github/workflows').is_dir(), '缺少必要檔案。')
            with (d/'README.md').open('a',encoding='utf-8') as f:
                f.write(f'\n本院目標庫為 `{owner}/{repo}`。預計查詢站為 [{name}]({url})，請以上線驗證結果為準。\n')
        check(not dest.exists(),'輸出位置已被使用。')
        base.rename(dest)
    return {'public':owner+'/'+site,'private':owner+'/'+private,'site':url}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='產生獨立院所雙庫。只寫本機，不連線或取得清單。')
    for key in ('owner','slug','name','out'):
        parser.add_argument('--'+key,required=True)
    options = parser.parse_args()
    try:
        print(json.dumps(materialize(options.owner,options.slug,options.name,options.out),ensure_ascii=False,indent=2))
    except (ValueError,OSError) as error:
        parser.error(str(error))
