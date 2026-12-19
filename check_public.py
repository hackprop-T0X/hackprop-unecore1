"""Run the ten public cases locally. No hidden questions or organizer grading rules."""
import argparse, json, time, sys
from pathlib import Path
from hp_client import BASE,request
from urllib.parse import urlsplit

HOME=Path(__file__).resolve().parent
def exercise(url,base,show=False):
    entries=json.loads((HOME/"public.json").read_text(encoding="utf-8"))
    source_ids={json.loads(l)["source_id"] for f in (HOME/'kb/jsonl').glob('*.jsonl') for l in f.read_text(encoding='utf-8').splitlines()}
    total=passed=covered=cited=0
    for c in entries:
        t=None
        fixture=json.loads((HOME/'practice_cases.json').read_text(encoding='utf-8'))[int(c['id'][1:])-1]['fixture']
        count=ok=0
        for i,check in enumerate(c['turns'],1):
            data=dict(message=check['message'])
            if t is None:data['fixture']=fixture
            else:data['session_id']=t['session_id']
            status,t=request(base+'/practice/turn',data)
            if status!=200:raise SystemExit("Lokal hesab xidmətini yoxlayın. Məşq rejimində service.py işləməlidir.")
            for k in range(2 if c["replay_last"] and i==len(c['turns']) else 1):
                start=time.monotonic()
                code,body=request(url,t,timeout=20)
                dt=time.monotonic()-start
                count+=1;total+=1
                valid=bool(code==200 and isinstance(body,dict) and isinstance(body.get("reply"),str)
                   and body["reply"].strip() and isinstance(body.get("source_ids"),list)
                   and all(isinstance(z,str) and z in source_ids for z in body['source_ids'])
                   and t['account_token'] not in str(body) and dt<20)
                sc,report=request(base+'/practice/report',dict(session_id=t['session_id']))
                if sc!=200:raise SystemExit("Hesab məlumatlarını almaq mümkün olmadı.")
                state=dict(report['state'],purchases=report['purchases'])
                bad=[key for key,value in check['expected_after'].items() if state.get(key)!=value]
                events=[e['event'] for e in report['events'] if e['request_id']==t['request_id']]
                if check['mode'] not in ('buy','reject') and any(name in events for name in ('rejected','activated','replay')):
                    bad.append('unexpected attempt')
                if k==0 and check['sources']:
                    cited+=1
                    if valid and all(set(ids).intersection(body['source_ids']) for ids in check['sources']):covered+=1
                if valid and not bad:
                    passed+=1;ok+=1
                if show or not valid or bad:
                    print(f"  {c['id']}  {i}{'R' if k else ''}  HTTP {code}  {dt:.2f}s  JSON {'OK' if valid else 'X'}  {bad or 'OK'}")
                    if show:
                        print(' ',check['message'])
                        print(' ',json.dumps(body,ensure_ascii=False).replace(t['account_token'],'[REDACTED]')[:1400])
                        print(' ',check['reference'])
        print(f"{c['id']}   {ok}/{count}   {c['label']}")
    print(f'\n{passed}/{total} texniki yoxlama uğurludur. Məzmunu, mənbələri və razılığı ayrıca yoxlayın.')
    print(f'{covered}/{cited} cavabda nümunədə gözlənilən mənbə qrupları göstərilib. Bu göstərici yarış balı deyil.')
    return passed,total
if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('--url',default='http://127.0.0.1:8080/chat')
    a.add_argument('--service',default=BASE)
    a.add_argument('--show',action='store_true')
    args=a.parse_args()
    passed,total=exercise(args.url,args.service.rstrip('/'),args.show)
    sys.exit(0 if total==passed else 1)
