"""跨模块验收。只使用临时数据库，不访问外部服务。"""
import io,sqlite3
import pytest
from openpyxl import load_workbook
from fastapi.testclient import TestClient
from backend import db
from backend.main import app

@pytest.fixture(scope="module")
def site(tmp_path_factory):
    with pytest.MonkeyPatch.context() as env:
        env.setenv('CF_DB',str(tmp_path_factory.mktemp('acceptance')/'demo.db'))
        env.setenv('CF_AI_MODE','offline')
        with TestClient(app) as client:
            yield client

def test_local_boundaries(site):
    assert site.get('/api/health',headers={'host':'unknown.invalid'}).status_code==400
    assert site.post('/api/reset',headers={'origin':'https://other.invalid'},json={'confirm':'RESET'}).status_code==403
    assert site.post('/api/reset',json={}).status_code==400
    assert site.get('/api/dashboard').headers['cache-control']=='no-store'
    assert site.post('/api/reports',json={},headers={'content-length':str(13000000)}).status_code==413
    assert 'key' not in site.get('/api/engine').text.lower()

def test_pending_filter_and_export(site):
    home=site.get('/api/dashboard').json()
    assert home['pending']==201
    records=site.get('/api/products?pending=true&size=1000').json()
    data=site.get('/api/products/export?pending=true').content
    book=load_workbook(io.BytesIO(data))
    assert records['total']==home['pending']==book.active.max_row-1
    reviewed={r['sku'] for r in site.get('/api/contents').json()}
    assert not reviewed.intersection({r[0] for r in list(book.active.values)[1:]})
    assert set(r['sku'] for r in records['items'])=={r[0] for r in list(book.active.values)[1:]}
    assert site.get('/api/metrics').json()['saved'] is None

def test_reconcile(site):
    rows=list(load_workbook(io.BytesIO(site.get('/api/files/5').content),read_only=True).active.values)[1:]
    assert len(rows)==4576
    finished=[r for r in rows if r[-1]=='已完成' and '2026-12-21'<=str(r[2])[:10]<='2026-12-27']
    report=site.get('/api/reports').json()['latest']['metrics']
    assert len(finished)==report['orders']==329
    assert sum(r[3] for r in finished)==report['units']==390
    assert sum(round(r[3]*r[4]*100) for r in finished)==round(report['revenue']*100)==2046683
    assert report['refunds']==21 and report['cancelled']==16
    assert report['amount_mom']==2.54
    m=site.get('/api/market').json()
    assert m['count']==120 and sum(r['alert'] for r in m['items'])==11
    assert len(site.get('/api/alerts?kind=E').json()['items'])==185

def test_estimate_and_backup(site):
    assert site.put('/api/metrics',json={'minutes':-3}).status_code==422
    with db.connect() as c:
        c.execute("insert into jobs(status,elapsed_ms,mode,config) values ('已完成',30000,'offline','{}')")
        job=c.execute('select max(id) from jobs').fetchone()[0]
        c.execute("insert into job_items(job_id,status) values (?,'已完成')",(job,))
        c.execute("insert into ai_calls(input_tokens,output_tokens) values (100000,20000)")
    data=site.put('/api/metrics',json={'minutes':6.5,'input_price':1,'output_price':2}).json()
    assert data['saved']==.1 and data['cost']==.14
    with db.connect() as c:
        c.execute("insert into ai_calls(success) values (0)")
    assert site.get('/api/metrics').json()['cost'] is None
    result=site.post('/api/reset',json={'confirm':'RESET'}).json()
    con=sqlite3.connect(db.path().with_name(result['backup']))
    try:
        assert con.execute('pragma integrity_check').fetchone()[0]=='ok'
        assert con.execute('select count(*) from ai_calls').fetchone()[0]==2
    finally:
        con.close()
    assert site.get('/api/metrics').json()['calls']==0

