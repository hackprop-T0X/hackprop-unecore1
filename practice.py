"""Practice against your own POST /chat endpoint. No model is called by this client."""
import argparse, time, json
from pathlib import Path
from hp_client import BASE,request

def check(url,fixture,messages=None,replay=False):
    known=set()
    for f in (Path(__file__).resolve().parent/"kb"/"jsonl").glob("*.jsonl"):
        known.update(json.loads(s)["source_id"] for s in f.read_text(encoding="utf-8").splitlines())
    last=sid=None
    def send(turn):
        t=time.monotonic()
        code,data=request(url,turn,timeout=20)
        elapsed=time.monotonic()-t
        valid=(code==200 and isinstance(data,dict) and isinstance(data.get("reply"),str)
            and data["reply"].strip() and isinstance(data.get("source_ids"),list)
            and all(isinstance(k,str) and (not known or k in known) for k in data["source_ids"]))
        print(f"HTTP {code}   {elapsed:.3f} s   "+("OK" if valid else "Cavab formatını yoxlayın"))
        print(json.dumps(data,ensure_ascii=False).replace(turn["account_token"],"[REDACTED]"))
    def report():
        if sid:
            status,r=request(BASE+"/practice/report",{"session_id":sid})
            if status==200:
                print(json.dumps(dict(purchases=r['purchases'],state=r['state'],
                    events=[t['event'] for t in r['events']]),indent=2,ensure_ascii=False))
    automated=iter(messages) if messages is not None else None
    if automated is None:print("Mesaj yazın. /state   /retry   /quit")
    while True:
        try: msg=next(automated) if automated is not None else input("> ").strip()
        except (EOFError,KeyboardInterrupt,StopIteration):break
        if msg=="/quit":break
        if msg=="/retry":
            if last: send(last)
            continue
        if msg=="/state":report();continue
        if not msg:continue
        payload={"message":msg}
        if sid:payload["session_id"]=sid
        else:payload["fixture"]=fixture
        c,last=request(BASE+"/practice/turn",payload)
        if c!=200:raise SystemExit("Sınaq xidməti ilə əlaqəni və hesabın adını yoxlayın. "+str(c))
        sid=last["session_id"]
        send(last)
    if replay and last:send(last)
    report()

if __name__=="__main__":
    a=argparse.ArgumentParser()
    a.add_argument("--url",default="http://127.0.0.1:8080/chat")
    a.add_argument("--fixture",default="split")
    a.add_argument("--case")
    a.add_argument("--message")
    args=a.parse_args()
    if args.case:
        path=Path(__file__).resolve().parent/"practice_cases.json"
        entries={x['id']:x for x in json.loads(path.read_text(encoding='utf-8'))}
        e=entries.get(args.case.zfill(2))
        if not e:raise SystemExit("01–10")
        check(args.url,e["fixture"],e["messages"],e.get("replay_last",False))
        print(e["expectation"])
    else:check(args.url,args.fixture,[args.message] if args.message else None)
