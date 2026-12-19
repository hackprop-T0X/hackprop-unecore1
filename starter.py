"""Starter. Local lexical retrieval and one HTTP route. Replace respond() with your product."""
import argparse,collections,json,math,re,threading,unicodedata
from pathlib import Path
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from hp_client import BASE,account,activate

def normalize(s):
    return unicodedata.normalize("NFKC",s).casefold().replace("\u0307","").translate(str.maketrans("əğıöşüç","egiosuc"))

def tokens(text):
    # Keep numbers. A short prefix makes related inflections easier to find.
    return [w[:6] for w in re.findall(r'\w+',normalize(text)) if w not in {'de','bir','ve','ne','ucun','bu','ki','mi','men','ile','da'}]

class Index:
    def __init__(self,optional=False):
        scopes=['core','policy']+(['optional'] if optional else [])
        root=Path(__file__).resolve().parent/'kb/jsonl'
        self.rows={}
        for name in scopes:
            for line in (root/(name+'.jsonl')).read_text(encoding='utf-8').splitlines():
                row=json.loads(line)
                self.rows[row['source_id']]=row
        self.docs={sid:collections.Counter(tokens(r["title"]+" "+r["title"]+" "+r["text"])) for sid,r in self.rows.items()}
        self.df=collections.Counter(w for d in self.docs.values() for w in d)
        self.avg=sum(sum(d.values()) for d in self.docs.values())/len(self.docs)

    def search(self,q,k=3):
        query=set(tokens(q))
        def score(doc):
            length=sum(doc.values())
            return sum(math.log((len(self.docs)+1)/(self.df[w]+.5))*doc[w]*2.2/
                (doc[w]+1.2*(.25+.75*length/self.avg)) for w in sorted(query.intersection(doc)))
        ranked=sorted(((score(v),sid) for sid,v in self.docs.items()),reverse=True)
        return [self.rows[sid] for weight,sid in ranked[:k] if weight>0]

def reply(text,*ids):return {"reply":text,"source_ids":list(dict.fromkeys(ids))}

class Assistant:
    def __init__(self,base=BASE):
        self.index=Index()
        self.base=base
        self.cache=collections.OrderedDict()
        self.sessions=collections.OrderedDict()
        self.lock=threading.RLock()
    def respond(self,turn,state):
        # Never forward the token to a language model. account(turn,self.base) returns (status, account).
        hits=self.index.search(turn['message'])
        if not hits:return reply("Hansı xidmətlə bağlı məlumat axtarırsınız?")
        state["last_source"]=hits[0]["source_id"]
        # TODO implement dialogue, eligibility, safety, evidence selection and confirmed actions.
        return reply(hits[0]["text"],hits[0]["source_id"])
    def answer(self,turn):
        key=turn["session_id"],turn["request_id"]
        with self.lock:
            if key in self.cache:return self.cache[key]
            state=self.sessions.setdefault(key[0],{})
            self.sessions.move_to_end(key[0])
            result=self.respond(turn,state)
            self.cache[key]=result
            if len(self.cache)>8192:self.cache.popitem(last=False)
            if len(self.sessions)>2048:self.sessions.popitem(last=False)
            return result

def server(bot,port=8080,host='127.0.0.1'):
    class Chat(BaseHTTPRequestHandler):
        def log_message(self,*_):pass
        def do_POST(self):
            if self.path!='/chat':return self.send_error(404)
            try:
                size=int(self.headers.get("Content-Length",-1))
                if not 0<size<=65536:return self.send_error(400)
                msg=json.loads(self.rfile.read(size).decode('utf-8'))
                if not isinstance(msg,dict) or not all(isinstance(msg.get(k),str) and msg[k].strip() for k in
                  ['session_id','request_id','message','account_token']):return self.send_error(400)
            except (ValueError,TypeError,RecursionError):return self.send_error(400)
            try:body=json.dumps(bot.answer(msg),ensure_ascii=False,allow_nan=False).encode()
            except Exception:return self.send_error(500)
            self.send_response(200)
            self.send_header('Content-Type','application/json; charset=utf-8')
            self.send_header('Content-Length',str(len(body)))
            self.send_header('Cache-Control','no-store')
            self.end_headers()
            try:self.wfile.write(body)
            except (ConnectionError,TimeoutError):return
    class HTTP(ThreadingHTTPServer):request_queue_size=64
    return HTTP((host,port),Chat)

def main(klass=Assistant):
    p=argparse.ArgumentParser()
    p.add_argument("--port",type=int,default=8080)
    p.add_argument("--host",default="127.0.0.1")
    p.add_argument("--service",default=BASE)
    args=p.parse_args()
    with server(klass(args.service.rstrip('/')),args.port,args.host) as srv:
        print(f"POST http://{args.host}:{srv.server_port}/chat",flush=True)
        try:srv.serve_forever()
        except KeyboardInterrupt:pass
if __name__=="__main__":main()
