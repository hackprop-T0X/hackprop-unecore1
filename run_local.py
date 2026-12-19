"""Single-command local launch of the starter and a disposable account service."""
import argparse,sys,tempfile,threading
from pathlib import Path
from contextlib import contextmanager
from starter import server
from assistant import Bot as Assistant
from practice import check
from check_public import exercise
from service import Store,Server

@contextmanager
def listen(http):
    with http:
        thread=threading.Thread(target=http.serve_forever,kwargs={'poll_interval':.05},daemon=True)
        thread.start()
        try:yield
        finally:http.shutdown();thread.join()

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--check',action='store_true',help='Run ten practice cases')
    p.add_argument('--show',action='store_true')
    p.add_argument('--fixture',default='split')
    p.add_argument('--host-only',action='store_true')
    args=p.parse_args()
    base='http://127.0.0.1:8765'
    url='http://127.0.0.1:8080/chat'
    with tempfile.TemporaryDirectory() as tmp,listen(Server(Store(Path(tmp)/'local.sqlite3'),8765,True)),listen(server(Assistant(base))):
        print('POST',url,'   GET',base+'/account')
        if args.check:
            exercise(url,base,args.show)
        elif args.host_only:
            try:threading.Event().wait()
            except KeyboardInterrupt:pass
        else:
            import practice
            practice.BASE=base
            check(url,args.fixture)
if __name__=='__main__':main()
