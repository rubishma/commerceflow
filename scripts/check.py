"""本机环境自查，不打印凭据。"""
import sys,sqlite3,shutil,os
from pathlib import Path
from importlib.metadata import version,PackageNotFoundError

root=Path(__file__).resolve().parents[1]
print('Python',sys.version.split()[0],'SQLite',sqlite3.sqlite_version)
failed=sys.version_info[:2]<(3,11)
for spec in (root/'requirements.txt').read_text('utf8').splitlines():
    if not spec.strip():continue
    name,pin=spec.split('==')
    try: actual=version(name)
    except PackageNotFoundError: actual='未安装'; failed=True
    print(name,actual,'' if actual==pin else '测试版本 '+pin)
print('Node',bool(shutil.which('node')),'npm',bool(shutil.which('npm')))
for name in ['frontend/dist/index.html','backend/schema.sql','assets/proof.json','screenshots/dashboard.png']:
    ok=(root/name).exists()
    print(name,'OK' if ok else '未找到')
    failed|=not ok
for name,glob,n in [('data','*.xlsx',7),('workflows','*.json',5)]:
    count=len(list((root/name).glob(glob)))
    print(name,count)
    failed|=count<n
sys.exit(int(failed))

