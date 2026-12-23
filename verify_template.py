"""Generate two throwaway hospitals and verify the privacy boundary without a network."""
from pathlib import Path
import json
import re
import subprocess
import sys
import tempfile
from init_hospital import materialize, ROOT

def verify(where):
    for short in ('north','south'):
        name = '假想院所'+short
        owner = 'example-'+short
        out = where/short
        pair = materialize(owner,short,name,out)
        site,private = out/(short+'-drug-site'),out/(short+'-formulary')
        assert name in (site/'web/index.html').read_text()
        assert not (site/'active').exists() and not (private/'active').exists()
        assert not list(out.rglob('*.xlsx')) and not list(out.rglob('*.csv'))
        assert not list(out.rglob('.git'))
        assert json.loads((private/'hospital.json').read_text())['site'] == pair['site']
        for p in out.rglob('*'):
            if p.is_file():
                assert not p.is_symlink(),p
                raw=p.read_bytes().lower()
                assert not any(x in raw for x in (b'__private_repo__',b'__public_repo__')),p
                if p.suffix in ('.py','.yml','.json','.html','.js'):
                    assert not re.search(rb'/(?:users|home)/[a-z0-9_-]+/', raw),p
                    for host in re.findall(rb'https://([a-z0-9-]+)\.github\.io/',raw):
                        assert host == owner.encode(),p
        for p in (private/'.github/workflows').glob('*.yml'):
            s=p.read_text()
            assert 'github.event.repository.private == true' in s and pair['private'] in s
            assert 'repository: '+pair['public'] in s and 'ref: main' not in s
        sync = (private/'.github/workflows/formulary.yml').read_text()
        assert '/nhi/word-history.json' in sync and '/nhi/versions/*.txt' in sync
        assert 'active/word-impact.csv' in sync and 'word-impact.csv; do' in sync
        assert (site/'tools/nhi/word_history.py').read_bytes() == (private/'tools/nhi/word_history.py').read_bytes()
        assert not (site/'nhi/versions').exists() and not (site/'data-state-manifest.json').exists()
        assert not (site/'approved-app.json').exists()
        for p in (site/'.github/workflows').glob('*.yml'):
            s=p.read_text()
            assert pair['private'] not in s and 'DRIVE_' not in s and 'inbox/' not in s
        for args in [(owner,short,name,out),('../bad',short,name,where/'escape'),
                     (owner,'../../bad',name,where/'escape'),(owner,short,'<script>',where/'escape')]:
            try:
                materialize(*args)
            except ValueError:
                pass
            else:
                raise AssertionError('未攔截重複輸出或不安全參數')
        if short=='north':
            subprocess.run([sys.executable,'-B','-m','unittest','discover','-s','tests'],cwd=private,check=True)
    print('PASS · 兩院獨立產物、輸入限制及私人流程')

if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('驗證時不可關閉 assert')
    with tempfile.TemporaryDirectory() as tmp:
        verify(Path(tmp))
