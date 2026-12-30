"""演示初始化与重置，重置前保留时间戳备份。"""
from datetime import datetime
import os, sqlite3, subprocess, sys, tempfile
from pathlib import Path
from . import db

def initialize():
    from . import catalog,content,flows
    db.init()
    with db.connect() as c:
        if c.execute("select 1 from settings where key='ready'").fetchone():
            return
    catalog.seed()
    content.seed()
    flows.seed()
    with db.connect() as c:
        c.execute("insert into settings values ('ready','1')")

def reset():
    target=db.path()
    target.parent.mkdir(exist_ok=True,parents=True)
    backup=None
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        tmp=Path(folder)/'fresh.db'
        subprocess.run([sys.executable,'-m','backend.bootstrap'],cwd=db.ROOT,
            env={**os.environ,'CF_DB':str(tmp),'CF_AI_MODE':'offline'},check=True,timeout=180)
        if target.exists():
            backup=target.with_name(target.name+datetime.now().strftime('.%Y%m%d%H%M%S%f.bak'))
            with db.connect() as old:
                dest=sqlite3.connect(backup)
                try:
                    old.backup(dest)
                finally:
                    dest.close()
        source=sqlite3.connect(tmp)
        try:
            with db.connect() as c:
                source.backup(c)
        finally:
            source.close()
    return backup.name if backup else None

if __name__=='__main__':
    if '--reset' in sys.argv:
        print('Backup:',reset())
    else:
        initialize()

