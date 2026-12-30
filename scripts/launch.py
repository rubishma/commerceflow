import sys,os,webbrowser,time,socket,threading,urllib.request
from backend import bootstrap,db
import uvicorn
import json
from backend.main import app


def matching_server(url):
    try:
        check = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with check.open(url+'/api/health',timeout=2) as r:
            data=json.load(r)
            return (isinstance(data,dict) and data.get("name")=="CommerceFlow"
                    and data.get("version")==app.version and data.get("instance")==db.instance())
    except (OSError,ValueError):
        return False

def open_site(url):
    for _ in range(80):
        if matching_server(url):
            webbrowser.open(url)
            return
        time.sleep(.25)

def main():
    port=int(os.environ.get('CF_PORT','8765'))
    url=f'http://127.0.0.1:{port}'
    with socket.socket() as sock:
        if sock.connect_ex(('127.0.0.1',port))==0:
            if '--reset' in sys.argv or '--init' in sys.argv:
                sys.exit('请先关闭已运行的商流，或使用网页中的演示重置。')
            if not matching_server(url):
                sys.exit('端口已被其他版本、其他数据库或其他应用占用。请先关闭相应服务，或更换 CF_PORT。')
            if not os.environ.get('CF_NO_BROWSER'):
                webbrowser.open(url)
            return
    if '--reset' in sys.argv:
        if input('将备份并替换本机演示库，输入 RESET 确认：')!='RESET':
            return
        print('原库备份',bootstrap.reset())
    if '--init' in sys.argv:
        bootstrap.initialize()
        print('已初始化',db.path())
        return
    print('商流 · 按 Ctrl+C 停止服务',url,flush=True)
    if not os.environ.get('CF_NO_BROWSER'):
        threading.Thread(target=open_site,args=(url,),daemon=True).start()
    uvicorn.run('backend.main:app',host='127.0.0.1',port=port)

if __name__=='__main__':
    main()

