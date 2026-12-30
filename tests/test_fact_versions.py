from fastapi.testclient import TestClient
from backend.main import app
import io, json, time
from openpyxl import load_workbook
from backend import db, catalog

def run():
    with TestClient(app) as client:
        def status(ids):
            r=client.get('/api/contents/export.xlsx?ids='+','.join(map(str,ids)))
            if r.status_code==200:
                assert len(list(load_workbook(io.BytesIO(r.content)).active.values))==len(ids)+1
            return r.status_code
        sku='CF-0321'
        path='/api/products/'+sku
        rows=client.post('/api/import/products/commit',files={'file':('new.xlsx',(db.ROOT/'data'/catalog.FILES[1]).read_bytes())}).raise_for_status().json()
        assert rows['imported']==10
        price=client.get('/api/products?skus='+sku).json()['items'][0]['price']
        def create():
            job=client.post('/api/jobs',json={'skus':[sku,'CF-0322']}).raise_for_status().json()
            for _ in range(200):
                j=client.get('/api/jobs/'+str(job['id'])).json()
                if j['status']=='已完成': break
                time.sleep(.05)
            return [i['content_id'] for i in j['items']]
        ids=create()
        out={'price':price,'unapproved':status(ids)}
        def approve(selected):
            return client.post('/api/review',json={'ids':selected,'status':'已通过'}).status_code
        assert approve(ids)==200
        out['approved']=status(ids)
        client.put(path,json={'stock':18}).raise_for_status()
        out['stock_change']=status(ids)
        client.put(path,json={'price':round(price+1,2)}).raise_for_status()
        out['different_price']=status(ids)
        client.put(path,json={'price':price}).raise_for_status()
        out['old_export_after_revert']=status(ids)
        out['old_single_after_revert']=status(ids[:1])
        out['unaffected_sku']=status(ids[1:])
        out['stale_flag']=client.get('/api/contents/'+str(ids[0])).json().get('stale')
        fresh=create()
        out['new_approval']=approve(fresh)
        out['new_export']=status(fresh)
        return out

def test_fact_revision(tmp_path,monkeypatch):
    monkeypatch.setenv('CF_DB',str(tmp_path/'facts.db'))
    monkeypatch.setenv('CF_AI_MODE','offline')
    result=run()
    print(json.dumps(result,ensure_ascii=False))
    assert result['old_export_after_revert']==result['old_single_after_revert']==409
    assert result['stale_flag'] is True and result['unapproved']==409 and result['different_price']==409
    assert result['stock_change']==result['approved']==result['unaffected_sku']==200
    assert result['new_approval']==result['new_export']==200

def test_stale_before_first_approval_and_inflight(tmp_path,monkeypatch):
    monkeypatch.setenv('CF_DB',str(tmp_path/'inflight.db'))
    monkeypatch.setenv('CF_AI_MODE','offline')
    with TestClient(app) as api:
        row=api.get('/api/contents?status=待审核').json()[0]
        sku=row['sku']
        orig=row['facts']['color']
        def roundtrip():
            for color in ['薄荷绿',orig]:
                api.put('/api/products/'+sku,json={'color':color}).raise_for_status()
        rid=api.post('/api/flows/n8n/A/start',json={'skus':[sku]}).raise_for_status().json()['id']
        url=f'/api/flows/n8n/A/{rid}/steps/'
        for n in range(1,7):
            api.post(url+str(n)).raise_for_status()
        roundtrip()
        res=api.post(url+'7')
        assert res.status_code>=400 or res.json()['status']=='失败'
        assert api.post('/api/review',json={'ids':[row['id']],'status':'已通过'}).status_code==409
        assert not [r for r in api.get('/api/contents?sku='+sku).json() if not r['seed']]


def test_approved_copy_rechecks_and_inventory_does_not_revoke(tmp_path,monkeypatch):
    monkeypatch.setenv('CF_DB',str(tmp_path/'copy.db'))
    monkeypatch.setenv('CF_AI_MODE','offline')
    with TestClient(app) as api:
        row=api.get('/api/contents?status=已通过').json()[0]
        url='/api/contents/'+str(row['id'])+'/approved?version='
        sku=row['sku']
        assert api.get(url+str(row['version']-1)).status_code==409
        api.put('/api/products/'+sku,json={'stock':57,'note':'已盘点'}).raise_for_status()
        assert api.get(url+str(row['version'])).json()==row['body']
        api.put('/api/products/'+sku,json={'price':123.66}).raise_for_status()
        assert api.get(url+str(row['version'])).status_code==409
        db.init()
        assert api.get(url+str(row['version'])).status_code==409

