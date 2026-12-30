"""SQLite 单进程本地应用，每个请求或节点独立提交。"""
import os, sqlite3
from contextlib import contextmanager
from pathlib import Path
from dotenv import load_dotenv

ROOT=Path(__file__).resolve().parents[1]
load_dotenv(ROOT/'.env')

def path():
    return Path(os.environ.get('CF_DB') or ROOT/'work/commerce.db').absolute()

def instance():
    """仅用于本地启动器确认目录和数据库一致，不在健康检查中暴露路径。"""
    import hashlib
    paths = [os.path.normcase(str(p.resolve())) for p in (ROOT, path())]
    return hashlib.sha256("\n".join(paths).encode()).hexdigest()[:20]

@contextmanager
def connect():
    path().parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(path(),timeout=25)
    c.row_factory=sqlite3.Row
    try:
        c.execute('PRAGMA foreign_keys=ON')
        with c:
            yield c
    finally:
        c.close()

def init():
    with connect() as c:
        c.executescript((ROOT/'backend/schema.sql').read_text('utf8'))
        c.execute('CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT)')
        for name in ('content','flows'):
            if (ROOT/f'backend/{name}.py').exists():
                from importlib import import_module
                mod=import_module('backend.'+name)
                mod.init(c)

