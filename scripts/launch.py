import sys,os,webbrowser,time,socket,threading,urllib.request
from backend import bootstrap,db
import uvicorn
from dotenv import load_dotenv

def open_site(url):
    for _ in range(80):
        try:
            with urllib.request.urlopen(url+'/api/health',timeout=1) as r:
                if b'CommerceFlow' in r.read():
                    webbrowser.open(url)
                    break
        except OSError:
            time.sleep(.25)

def main():
    port=int(os.environ.get('CF_PORT','8765'))
    url=f'http://127.0.0.1:{port}'
    with socket.socket() as sock:
        if sock.connect_ex(('127.0.0.1',port))==0:
            if '--reset' in sys.argv or '--init' in sys.argv:
                sys.exit('请先关闭已运行的商流，或使用网页中的演示重置。')
            with urllib.request.urlopen(url+'/api/health',timeout=2) as r:
                if b'CommerceFlow' not in r.read():
                    sys.exit('端口已占用，请设置 CF_PORT。')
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

