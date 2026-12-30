"""工作台和计时台账。运行记录和模拟样例分组查询。"""
from fastapi import APIRouter
from pydantic import BaseModel, Field
from . import db

router=APIRouter(prefix='/api')

def pct(x,y):
    return round(100*x/y,1) if y else None

def listing(c,sql):
    return [dict(row) for row in c.execute(sql)]

@router.get('/dashboard')
def dashboard():
    with db.connect() as c:
        def count(table,where='1'):
            return c.execute(f'SELECT COUNT(*) FROM {table} WHERE {where}').fetchone()[0]
        reviewed=count('contents',"status in ('已通过','已归档','已驳回','待修改')")
        finished=count('flow_runs',"status in ('成功','失败')")
        return dict(products=count('products'),
            pending=count('products',"not exists (select 1 from contents where contents.sku=products.sku)"),
            review=count('contents',"status='待审核'"),
            rejected=count('contents',"status in ('已驳回','待修改')"),
            generated=count('contents'),
            passed=pct(count('contents',"status in ('已通过','已归档')"),reviewed),
            success=pct(count('flow_runs',"status='成功'"),finished),
            errors=c.execute('select coalesce(sum(blocked+warnings),0) from imports').fetchone()[0],
            imports=listing(c,'select * from imports order by updated desc'),
            trend=listing(c,"""select substr(created_at,1,10) day,count(*) total,
            sum(case when status in ('已通过','已归档') then 1 else 0 end) passed from contents group by 1 order by 1 desc limit 14""")[::-1],
            categories=listing(c,'select category name,count(*) value from products group by category order by value desc'),
            recent=listing(c,'select id,kind,source,status,started_at,ms,error from flow_runs order by id desc limit 6'),
            period=c.execute('select max(day) from orders').fetchone()[0])

class Baseline(BaseModel):
    minutes:float|None=Field(None,gt=0,le=1440)
    input_price:float|None=Field(None,ge=0,le=1000000)
    output_price:float|None=Field(None,ge=0,le=1000000)

@router.put('/metrics')
def save_baseline(values:Baseline):
    with db.connect() as c:
        c.execute("insert or replace into settings values ('baseline',?)",(values.model_dump_json(),))
    return metrics()

@router.get('/metrics')
def metrics():
    with db.connect() as c:
        row=c.execute("select value from settings where key='baseline'").fetchone()
        b=Baseline.model_validate_json(row[0]) if row else Baseline()
        runs,ok=c.execute("""select count(*),sum(status='成功') from flow_runs where source!='seed'
            and status in ('成功','失败')""").fetchone()
        n,edits,first,reviewed,regen,distinct=c.execute("""select count(*),coalesce(sum(edits),0),
            sum(first_review='已通过'),sum(coalesce(first_review,'')!=''),sum(regenerated),
            count(distinct sku) from contents where seed=0""").fetchone()
        jobs=listing(c,"""select j.id,j.mode,j.created_at,j.elapsed_ms,j.status,j.timing_complete,
            count(i.id) total,sum(i.status='已完成') done,sum(i.status='失败') failed
            from jobs j left join job_items i on j.id=i.job_id where j.seed=0 group by j.id order by j.id desc""")
        final=[j for j in jobs if j['status'] in ('已完成','部分失败','失败','已取消')]
        for j in jobs:
            j['timed'] = bool(j['timing_complete'] and (j['elapsed_ms'] or 0)>0 and j['status'] not in ('运行中','已暂停'))
        missing_times=[j['id'] for j in final if not j['timed']]
        ms=sum(j['elapsed_ms'] for j in final if j['timed'])
        complete=bool(final) and not missing_times
        units=sum(j['done'] or 0 for j in final)
        calls,tin,tout,missing=c.execute("""select count(*),sum(input_tokens),sum(output_tokens),
             sum(input_tokens is null or output_tokens is null) from ai_calls""").fetchone()
        cost=None
        if calls and not missing and b.input_price!=None and b.output_price!=None:
            cost=round((tin*b.input_price+tout*b.output_price)/1000000,6)
        return dict(baseline=b,flows=runs,success=pct(ok,runs),generated=n,products=distinct,
            edits=edits,first=pct(first,reviewed),regenerated=pct(regen,n),calls=calls,
            input_tokens=tin,output_tokens=tout,missing=missing or 0,cost=cost,
            timing_gaps=missing_times,measured_ms=ms if any(j['timed'] for j in final) else None,
            elapsed=ms if complete else None,avg=round(ms/units,2) if units and complete else None,units=units,
            saved=round((units*b.minutes-ms/60000)/60,3) if units and b.minutes and complete else None,
            jobs=jobs,task_success=pct(sum(j['status']=='已完成' for j in final),len(final)),
            samples=c.execute('select count(*) from contents where seed=1').fetchone()[0])

