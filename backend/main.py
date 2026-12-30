from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI,HTTPException,Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from . import db,bootstrap,catalog,content,flows,metrics

@asynccontextmanager
async def lifespan(app):
    bootstrap.initialize()
    flows.recover()
    if hasattr(content,'recover'):
        content.recover()
    yield

app=FastAPI(title='商流 CommerceFlow',version='1.3.0',lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware,allowed_hosts=['127.0.0.1','localhost','api','host.docker.internal','testserver','[::1]'])
active=0
resetting=False

@app.middleware("http")
async def local_only(request:Request,call_next):
    global active,resetting
    origin=request.headers.get('origin')
    if request.method not in ('GET','HEAD','OPTIONS') and origin and urlsplit(origin).netloc!=request.headers.get('host'):
        return JSONResponse({'detail':'仅接受同源写入'},403)
    if int(request.headers.get('content-length','0') or 0)>12*1024*1024:
        return JSONResponse({'detail':'请求超过 12 MB'},413)
    reset=request.url.path=='/api/reset' and request.method=='POST'
    if resetting or (reset and active):
        return JSONResponse({'detail':'系统忙，请稍后再试'},409)
    active+=1
    if reset:
        resetting=True
    try:
        response=await call_next(request)
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['Referrer-Policy']='no-referrer'
        if request.url.path.startswith('/api/'):
            response.headers['Cache-Control']='no-store'
        return response
    finally:
        active-=1
        if reset:
            resetting=False

@app.get('/api/proof')
def proof():
    import json
    return json.loads((db.ROOT/'assets/proof.json').read_text('utf8'))

@app.get('/api/health')
def health():
    return {'ok':True,'name':'CommerceFlow','version':app.version,'instance':db.instance()}

@app.post('/api/reset')
def reset(data:dict):
    if data.get('confirm')!='RESET':
        raise HTTPException(400,'请确认重置')
    with db.connect() as c:
        busy=c.execute("select 1 from jobs where status in ('运行中','已暂停')").fetchone()
    if flows.busy() or busy:
        raise HTTPException(409,'请先完成或取消正在执行的任务')
    return {'backup':bootstrap.reset()}

for module in (catalog,content,flows,metrics):
    app.include_router(module.router)
for folder in ('screenshots',):
    app.mount('/'+folder,StaticFiles(directory=db.ROOT/folder))
dist=db.ROOT/'frontend/dist'
if dist.exists():
    app.mount('/',StaticFiles(directory=dist,html=True))

