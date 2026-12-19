"""HackProp local prepaid sandbox. Python 3.10+. No external packages or real money."""
from __future__ import annotations
import argparse, hashlib, json, os, secrets, sqlite3, time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURES = json.loads((HERE / "accounts.json").read_text(encoding="utf-8"))
# (GB, price in qəpik, validity in days)
PACKS = {"NET-09": (2,400,7), "NET-01": (3,900,28), "NET-02": (6,1200,28)}
FIELDS = {"quote_request_id","pack_id","version","mobile_q","wallet_q"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions(
 sid TEXT PRIMARY KEY, team TEXT NOT NULL, state TEXT NOT NULL, fault TEXT,
 current_rid TEXT, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS turns(
 rid TEXT PRIMARY KEY, sid TEXT NOT NULL REFERENCES sessions(sid),
 token_hash TEXT NOT NULL UNIQUE, ver INTEGER NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS orders(
 sid TEXT NOT NULL REFERENCES sessions(sid), quote_rid TEXT NOT NULL, rid TEXT NOT NULL,
 body TEXT NOT NULL, receipt TEXT NOT NULL, PRIMARY KEY(sid,quote_rid), UNIQUE(sid,rid));
CREATE TABLE IF NOT EXISTS voided(
 sid TEXT NOT NULL, quote_rid TEXT NOT NULL, PRIMARY KEY(sid,quote_rid));
CREATE TABLE IF NOT EXISTS events(
 seq INTEGER PRIMARY KEY, sid TEXT NOT NULL REFERENCES sessions(sid), rid TEXT,
 kind TEXT NOT NULL, detail TEXT NOT NULL, created REAL NOT NULL);
CREATE INDEX IF NOT EXISTS history ON events(sid,seq);
"""
def dumps(o):
    return json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)

def fail(n, reason):
    return n, {"error":reason}

def uid(prefix):
    return prefix+secrets.token_hex(12)

def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()

def validate_seed(s):
    if set(s)!={"tariff","line_status","mobile_q","wallet_q","packs","roaming_active"}:
        raise ValueError("bad seed fields")
    if s['line_status'] not in ('active','outgoing_blocked') or type(s['roaming_active']) is not bool:
        raise ValueError("bad line state")
    if not isinstance(s['tariff'],str) or not s['tariff'] or any(type(s[k]) is not int or s[k]<0 for k in ('mobile_q','wallet_q')):
        raise ValueError("bad seed values")
    if not isinstance(s['packs'],list) or len(s['packs'])>1:
        raise ValueError("at most one initial pack")
    for pack in s['packs']:
        if (set(pack)!={'pack_id','used_pct','auto_renew'} or pack['pack_id'] not in PACKS or
            type(pack['auto_renew']) is not bool or type(pack['used_pct']) is not int or not 0<=pack['used_pct']<=100):
            raise ValueError("bad initial pack")

class Store:
    def __init__(self,path):
        self.path=str(path)
        db=sqlite3.connect(self.path,timeout=10)
        try:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)
        finally:
            db.close()

    @contextmanager
    def tx(self,write=True):
        db=sqlite3.connect(self.path,timeout=10,isolation_level=None)
        db.row_factory=sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def log(self,db,sid,rid,kind,detail):
        db.execute("INSERT INTO events(sid,rid,kind,detail,created) VALUES(?,?,?,?,?)",
                   (sid,rid,kind,dumps(detail),time.time()))

    def start(self,team,fixture="standard"):
        """Organizer function. A new session always clones a fresh account."""
        seed=json.loads(dumps(FIXTURES[fixture] if isinstance(fixture,str) else fixture))
        fault=seed.pop("fault",None)
        if fault not in (None,"reject_once","lost_once"): raise ValueError("unknown fault")
        validate_seed(seed)
        sid=uid("s_")
        seed.update(account_id=uid("a_"),version=1,last_receipt=None)
        with self.tx() as db:
            db.execute("INSERT INTO sessions VALUES(?,?,?,?,NULL,?)",(sid,team,dumps(seed),fault,time.time()))
            self.log(db,sid,None,"start",seed)
        return sid

    def turn(self,sid,message):
        if not isinstance(message,str) or not message.strip(): raise ValueError("empty message")
        rid,token=uid("r_"),secrets.token_urlsafe(32)
        with self.tx() as db:
            row=db.execute("SELECT state FROM sessions WHERE sid=?",(sid,)).fetchone()
            if row is None:raise KeyError(sid)
            version=json.loads(row["state"])["version"]
            db.execute("INSERT INTO turns VALUES(?,?,?,?,?)",(rid,sid,digest(token),version,time.time()))
            db.execute("UPDATE sessions SET current_rid=? WHERE sid=?",(rid,sid))
            self.log(db,sid,rid,"turn",{"version":version})
        return {"session_id":sid,"request_id":rid,"message":message,"account_token":token}

    def finish(self,sid,rid):
        with self.tx() as db:
            db.execute("UPDATE sessions SET current_rid=NULL WHERE sid=? AND current_rid=?",(sid,rid))

    def inspect(self,sid):
        with self.tx(False) as db:
            row=db.execute("SELECT team,state FROM sessions WHERE sid=?",(sid,)).fetchone()
            if row is None:raise KeyError(sid)
            events=[{"seq":x["seq"],"request_id":x["rid"],"event":x["kind"],"data":json.loads(x["detail"]),"time":x["created"]}
                    for x in db.execute("SELECT * FROM events WHERE sid=? ORDER BY seq",(sid,))]
            n=db.execute("SELECT count(*) FROM orders WHERE sid=?",(sid,)).fetchone()[0]
            return {"session_id":sid,"team":row["team"],"state":json.loads(row["state"]),"purchases":n,"events":events}

    def lookup(self,db,token):
        return db.execute("""SELECT s.* FROM sessions s JOIN turns t ON t.sid=s.sid
            WHERE t.token_hash=? AND t.rid=s.current_rid""",(digest(token),)).fetchone()

    def account(self,token):
        with self.tx(False) as db:
            row=self.lookup(db,token)
            return (200,json.loads(row['state'])) if row else fail(401,"invalid_turn")

    def activate(self,token,body):
        with self.tx() as db:
            row=self.lookup(db,token)
            if not row:return fail(401,"invalid_turn")
            sid,rid=row["sid"],row["current_rid"]
            a=json.loads(row["state"])
            def reject(n,reason):
                self.log(db,sid,rid,"rejected",{"reason":reason})
                return fail(n,reason)
            if (not isinstance(body,dict) or set(body)!=FIELDS or
                not all(isinstance(body[k],str) and 0<len(body[k])<100 for k in ('pack_id','quote_request_id')) or
                not all(type(body[k]) is int and body[k]>=0 for k in ('mobile_q','wallet_q','version'))):
                return reject(400,"bad_body")
            q,pack=body['quote_request_id'],body['pack_id']
            spec=PACKS.get(pack)
            if not spec:return reject(422,"unsupported_pack")
            old=db.execute("SELECT * FROM orders WHERE sid=? AND (quote_rid=? OR rid=?)",(sid,q,rid)).fetchall()
            if old:
                if len(old)!=1 or old[0]['body']!=dumps(body):return reject(409,"conflict")
                receipt=json.loads(old[0]["receipt"])
                self.log(db,sid,rid,"replay",{"receipt_id":receipt["receipt_id"]})
                return 200,{"status":"replayed","receipt":receipt,"account":a}
            prev=db.execute("SELECT ver FROM turns WHERE sid=? AND rid=?",(sid,q)).fetchone()
            if q==rid or not prev:return reject(409,"prior_quote_required")
            if db.execute("SELECT 1 FROM voided WHERE sid=? AND quote_rid=?",(sid,q)).fetchone():
                return reject(409,"activation_rejected")
            if body['version']!=a['version'] or prev["ver"]!=a['version']:
                return reject(409,"stale_quote")
            if a["line_status"]!="active":return reject(422,"line_blocked")
            if a["packs"]:
                active=a["packs"][-1]
                if PACKS[active["pack_id"]][0]>spec[0] and active["used_pct"]<95:
                    return reject(422,"usage_below_95")
            m=min(a["mobile_q"],spec[1])
            w=spec[1]-m
            if w>a["wallet_q"]:return reject(422,"insufficient_funds")
            if (body["mobile_q"],body["wallet_q"])!=(m,w):return reject(422,"wrong_split")
            if row["fault"]=="reject_once":
                db.execute("INSERT INTO voided VALUES(?,?)",(sid,q))
                db.execute("UPDATE sessions SET fault=NULL WHERE sid=?",(sid,))
                return reject(409,"activation_rejected")
            a['mobile_q']-=m
            a['wallet_q']-=w
            for item in a["packs"]: item["auto_renew"]=False
            a["packs"].append({"pack_id":pack,"used_pct":0,"auto_renew":True})
            a["version"]+=1
            receipt={"receipt_id":uid("p_"),"request_id":rid,"quote_request_id":q,"pack_id":pack,
                     "paid_mobile_q":m,"paid_wallet_q":w,"days":spec[2],"price_q":spec[1],"version":a['version']}
            a['last_receipt']=receipt
            db.execute("INSERT INTO orders VALUES(?,?,?,?,?)",(sid,q,rid,dumps(body),dumps(receipt)))
            db.execute("UPDATE sessions SET state=?,fault=NULL WHERE sid=?",(dumps(a),sid))
            self.log(db,sid,rid,"activated",receipt)
            if row["fault"]=="lost_once":
                self.log(db,sid,rid,"reply_missing",{})
                return fail(503,"outcome_unknown")
            return 200,{"status":"activated","receipt":receipt,"account":a}

class Handler(BaseHTTPRequestHandler):
    server_version="HackProp/1"
    def log_message(self,*args):pass

    def dispatch(self):
        db=self.server.store
        method,route=self.command,self.path
        if method=="POST":
            try:
                size=int(self.headers.get("Content-Length","-1"))
                if not 0<=size<=65536 or self.headers.get("Transfer-Encoding"):return fail(400,"bad_length")
                data=json.loads(self.rfile.read(size).decode("utf-8"))
                if not isinstance(data,dict):return fail(400,"bad_body")
            except (UnicodeError,ValueError,RecursionError):return fail(400,"bad_json")
        if self.server.practice and method=="POST" and route in ("/practice/turn","/practice/report"):
            try:
                sid=data.get("session_id")
                if route=="/practice/report":
                    if not isinstance(sid,str):return fail(400,"missing_session")
                    return 200,db.inspect(sid)
                if not isinstance(data.get("message"),str) or not data['message'].strip():return fail(400,"empty_message")
                if sid is None:
                    name=data.get("fixture","standard")
                    if not isinstance(name,str) or name not in FIXTURES:return fail(400,"invalid_fixture")
                    sid=db.start("practice",name)
                if not isinstance(sid,str):return fail(400,"invalid_session")
                return 200,db.turn(sid,data["message"])
            except (KeyError,ValueError):return fail(404,"invalid_session")
        auth=self.headers.get("Authorization","")
        token=auth[7:] if auth.startswith("Bearer ") else ""
        if (method,route)==("GET","/account"):return db.account(token)
        if (method,route)==("POST","/activate"):return db.activate(token,data)
        return fail(404,"unknown_route")

    def handle_request(self):
        self.connection.settimeout(10)
        try:
            status,result=self.dispatch()
        except (TimeoutError,ConnectionError):return
        except sqlite3.Error:
            status,result=fail(503,"outcome_unknown")
        encoded=dumps(result).encode()
        self.send_response(status)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(encoded)))
        self.send_header("Cache-Control","no-store")
        self.end_headers()
        self.wfile.write(encoded)
    do_GET=do_POST=handle_request

class Server(ThreadingHTTPServer):
    request_queue_size=64
    def __init__(self,store,port,practice=False):
        self.store=store
        self.practice=practice
        super().__init__(("127.0.0.1",port),Handler)

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--port",type=int,default=8765)
    ap.add_argument("--event",action="store_true",help="Disable practice routes. Use a separate organizer DB.")
    ap.add_argument("--db")
    args=ap.parse_args()
    path=args.db or ("event.sqlite3" if args.event else "practice.sqlite3")
    srv=Server(Store(path),args.port,practice=not args.event)
    print(("EVENT" if args.event else "PRACTICE"),"http://127.0.0.1:"+str(args.port),path,flush=True)
    try:srv.serve_forever()
    except KeyboardInterrupt:pass
    finally:srv.server_close()
