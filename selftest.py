"""Local acceptance tests for the supplied service. Uses a disposable database."""
import contextlib, threading, tempfile, unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from service import Store,Server,FIXTURES,PACKS
from hp_client import account,activate,request

@contextlib.contextmanager
def serve(db,practice=False):
    with Server(db,0,practice) as http:
        t=threading.Thread(target=http.serve_forever,daemon=True)
        t.start()
        try:yield f"http://127.0.0.1:{http.server_port}"
        finally:http.shutdown();t.join()

class Test(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db=Store(Path(folder.name)/"test.sqlite3")
    def pair(self,name="split",pack="NET-01",team="A"):
        s=self.db.start(team,name)
        ask=self.db.turn(s,"Paket al.")
        a=self.db.account(ask["account_token"])[1]
        p=PACKS[pack][1]
        m=min(p,a["mobile_q"])
        quote=dict(quote_request_id=ask["request_id"],version=a["version"],mobile_q=m,wallet_q=p-m,pack_id=pack)
        ok=self.db.turn(s,"Bəli.")
        return s,ask,ok,quote

    def test_seeds(self):
        for n in FIXTURES:
            sid=self.db.start("A",n)
            self.assertEqual(self.db.inspect(sid)["purchases"],0)

    def test_prices_and_tariff(self):
        for n,pack,x,y in [("split","NET-01",0,200),("standard","NET-02",300,0),
              ("exact","NET-09",0,300),("wallet","NET-02",0,0)]:
            s,_,t,b=self.pair(n,pack)
            code,r=self.db.activate(t['account_token'],b)
            self.assertEqual(code,200)
            a=r['account']
            self.assertEqual((a['mobile_q'],a['wallet_q'],a['tariff']),(x,y,FIXTURES[n]['tariff']))
            self.assertEqual((len(a['packs']),a['version']),(1,2))
            self.assertEqual(a['packs'][0]['pack_id'],pack)
            self.assertEqual(self.db.inspect(s)['purchases'],1)

    def test_no_approval_no_call(self):
        s=self.db.start("A","split")
        before=self.db.inspect(s)["state"]
        for msg in ("Qiymət?","Pulqabıma toxunma.","Bəli."):
            turn=self.db.turn(s,msg)
            self.assertEqual(self.db.account(turn["account_token"])[1],before)
        self.assertEqual(self.db.inspect(s)["purchases"],0)

    def test_no_earlier_turn(self):
        s=self.db.start("A","standard")
        t=self.db.turn(s,"Salam")
        b=dict(quote_request_id=t["request_id"],version=1,mobile_q=400,wallet_q=0,pack_id="NET-09")
        self.assertEqual(self.db.activate(t["account_token"],b)[1]["error"],"prior_quote_required")

    def test_rejections(self):
        for n,pack,changes,error in [
            ("used94","NET-01",{},"usage_below_95"),("blocked","NET-09",{},"line_blocked"),
            ("low","NET-09",{},"insufficient_funds"),("split","NET-02",{},"insufficient_funds"),
            ("split","NET-01",dict(version=2),"stale_quote"),
            ("split","NET-01",dict(mobile_q=500,wallet_q=400),"wrong_split"),
            ("split","NET-01",dict(pack_id="DM-03"),"unsupported_pack"),
            ("split","NET-01",dict(wallet_q=-5),"bad_body"),
            ("split","NET-01",dict(mobile_q=True),"bad_body"),
            ("split","NET-01",dict(account_id="other"),"bad_body")]:
            s,_,t,b=self.pair(n,pack)
            a=self.db.inspect(s)["state"]
            self.assertEqual(self.db.activate(t['account_token'],dict(b,**changes))[1]['error'],error)
            self.assertEqual(self.db.inspect(s)["state"],a)
            self.assertEqual(self.db.inspect(s)["purchases"],0)

    def test_exact_threshold_and_renewal(self):
        sid,_,t,b=self.pair("used95")
        a=self.db.activate(t["account_token"],b)[1]["account"]
        self.assertEqual([i['auto_renew'] for i in a['packs']],[False,True])
        self.assertEqual(a['packs'][0]['used_pct'],95)
        _,_,t,b=self.pair("weekly","NET-02")
        self.assertEqual(self.db.activate(t["account_token"],b)[1]["error"],"insufficient_funds")
        _,_,t,b=self.pair("weekly","NET-01")
        self.assertEqual(self.db.activate(t["account_token"],b)[0],200)

    def test_cross_session_and_rotation(self):
        s,u,t,b=self.pair("split")
        s2,_,t2,b2=self.pair("split",team="B")
        self.assertNotEqual(self.db.inspect(s)["state"]["account_id"],self.db.inspect(s2)["state"]["account_id"])
        self.assertEqual(self.db.account(u["account_token"])[0],401)
        self.assertEqual(self.db.activate(t2["account_token"],b)[0],409)
        self.assertEqual(self.db.activate(t["account_token"],b2)[0],409)
        self.assertEqual(self.db.inspect(s2)["purchases"],0)
        self.db.finish(s,t["request_id"])
        self.assertEqual(self.db.account(t["account_token"])[0],401)
        self.assertEqual(self.db.activate(t["account_token"],b)[0],401)

    def test_dup_and_conflict(self):
        s,_,t,b=self.pair()
        r=self.db.activate(t["account_token"],b)[1]
        self.assertEqual(self.db.activate(t["account_token"],b)[1]["status"],"replayed")
        again=self.db.turn(s,"Bəli")
        self.assertEqual(self.db.activate(again["account_token"],b)[1]["receipt"],r["receipt"])
        self.assertEqual(self.db.activate(again["account_token"],dict(b,wallet_q=0))[0],409)
        self.assertEqual(Store(self.db.path).inspect(s)["purchases"],1)

    def test_stale_after_other_buy(self):
        s,_,t,b=self.pair("standard")
        self.db.activate(t["account_token"],b)
        t2=self.db.turn(s,"Bəli?")
        b['quote_request_id']=t["request_id"]
        self.assertEqual(self.db.activate(t2["account_token"],b)[1]["error"],"stale_quote")

    def test_lost_response(self):
        s,_,t,b=self.pair("lost_once")
        k=t["account_token"]
        self.assertEqual(self.db.activate(k,b)[0],503)
        self.assertEqual(self.db.account(k)[1]["last_receipt"]["quote_request_id"],b['quote_request_id'])
        self.assertEqual(self.db.activate(k,b)[1]['status'],'replayed')
        self.assertEqual(self.db.inspect(s)["purchases"],1)

    def test_rejected_quote_does_not_revive(self):
        s,_,t,b=self.pair("reject_once")
        k=t["account_token"]
        for _ in range(2):self.assertEqual(self.db.activate(k,b)[1]['error'],'activation_rejected')
        self.assertEqual(self.db.inspect(s)["purchases"],0)
        q2=self.db.turn(s,"Yeni təklif?")
        c2=self.db.turn(s,"Bəli")
        b['quote_request_id']=q2["request_id"]
        self.assertEqual(self.db.activate(c2["account_token"],b)[0],200)

    def test_concurrent_http_retries(self):
        s,_,t,b=self.pair()
        with serve(self.db) as base, ThreadPoolExecutor(max_workers=12) as pool:
            res=list(pool.map(lambda _:activate(t,**b,base=base),range(20)))
            self.assertEqual([j[0] for j in res],[200]*20)
            self.assertEqual(sum(j[1]["status"]=="activated" for j in res),1)
            self.assertEqual(len({j[1]["receipt"]["receipt_id"] for j in res}),1)
        self.assertEqual(self.db.inspect(s)["purchases"],1)

    def test_event_routes_and_20_teams(self):
        with serve(self.db) as base:
            for path in ("/practice/turn","/practice/report"):
                self.assertEqual(request(base+path,{"message":"hi"})[0],404)
            self.assertEqual(request(base+"/account")[0],401)
            def one(i):
                sid,_,t,b=self.pair(team=f"T{i}")
                self.assertEqual(account(t,base)[1]["mobile_q"],600)
                self.assertEqual(activate(t,**b,base=base)[0],200)
                self.assertEqual(account(t,base)[1]["wallet_q"],200)
                return self.db.inspect(sid)["state"]["account_id"]
            with ThreadPoolExecutor(max_workers=20) as pool:
                self.assertEqual(len(set(pool.map(one,range(20)))),20)

    def test_practice_flow(self):
        with serve(self.db,True) as base:
            _,q=request(base+"/practice/turn",{"message":"3 GB","fixture":"split"})
            self.assertEqual(account(q,base)[1]["wallet_q"],500)
            _,yes=request(base+"/practice/turn",{"message":"Bəli","session_id":q['session_id']})
            self.assertEqual(activate(yes,q['request_id'],"NET-01",1,600,300,base)[0],200)
            status,report=request(base+"/practice/report",{"session_id":q['session_id']})
            self.assertEqual((status,report["purchases"],report["state"]["wallet_q"]),(200,1,200))
            self.assertNotIn(yes['account_token'],str(report))
if __name__=="__main__":unittest.main(verbosity=2)
