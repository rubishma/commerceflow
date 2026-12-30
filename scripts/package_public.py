"""生成可供公开审阅的源码压缩包，只接受指定目录与扩展名。"""
from datetime import datetime
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import hashlib,json

root=Path(__file__).resolve().parents[1]
patterns=['*.md','*.bat','requirements*.txt','.env.example','.dockerignore','.gitignore',
          'Dockerfile','docker-compose.yml','backend/*.py','backend/schema.sql',
          'scripts/*.py','tests/*.py','docs/*.md','data/0[1-7]_*.xlsx','workflows/[A-E]_*.json',
          'assets/*.json','screenshots/*.png','frontend/package.json','frontend/package-lock.json',
          'frontend/index.html','frontend/model.test.mjs','frontend/tsconfig.json',
          'frontend/vite.config.js','frontend/src/*.ts','frontend/src/*.tsx','frontend/src/*.css']

def main():
    files=sorted({p for pattern in patterns for p in root.glob(pattern)})
    names=[p.relative_to(root).as_posix() for p in files]
    for p,n in zip(files,names):
        if not p.is_file() or p.is_symlink() or not p.resolve().is_relative_to(root):
            raise RuntimeError(n)
        if set(n.split('/')) & {'.env','node_modules','work','outputs','.venv'} or any(part.startswith('CommerceFlow-') for part in n.split('/')):
            raise RuntimeError(n)
    assert len([n for n in names if n.startswith('workflows/')])==5
    assert len([n for n in names if n.startswith('data/')])==7
    assert 'README.md' in names and 'frontend/package-lock.json' in names
    out=root/'outputs'
    out.mkdir(exist_ok=True)
    version=json.loads((root/'frontend/package.json').read_text('utf8'))['version']
    dest=out/datetime.now().strftime(f'CommerceFlow_v{version}_source_%Y%m%d_%H%M%S.zip')
    with ZipFile(dest,'x',ZIP_DEFLATED) as z:
        for p,n in zip(files,names):
            z.write(p,'CommerceFlow/'+n)
    with ZipFile(dest) as z:
        assert z.testzip() is None
        for p,n in zip(files,names):
            assert z.read('CommerceFlow/'+n)==p.read_bytes()
    digest=hashlib.sha256(dest.read_bytes()).hexdigest()
    dest.with_suffix('.sha256').write_text(digest+'  '+dest.name+'\n','utf8')
    print(dest,len(files),'files',digest)

if __name__=='__main__':
    main()

