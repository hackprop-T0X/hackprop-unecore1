"""Optional Python helper for the two account operations and local test clients."""
import json, os, urllib.request, urllib.error, http.client

BASE=os.getenv("HP_URL","http://127.0.0.1:8765").rstrip("/")

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):return None

def request(url,body=None,bearer="",timeout=10):
    headers={"Accept":"application/json"}
    raw=None
    if body is not None:
        raw=json.dumps(body,ensure_ascii=False,allow_nan=False).encode("utf-8")
        headers['Content-Type']="application/json"
    if bearer:headers["Authorization"]="Bearer "+bearer
    req=urllib.request.Request(url,raw,headers)
    opener=urllib.request.build_opener(NoRedirect())
    try:
        with opener.open(req,timeout=timeout) as r:
            payload=r.read(262145)
            if len(payload)>262144:return 502,{"error":"oversize_reply"}
            return r.status,json.loads(payload.decode("utf-8"))
    except urllib.error.HTTPError as e:
        with e:
            try:return e.code,json.loads(e.read(8192).decode("utf-8"))
            except ValueError:return e.code,{"error":"non_json_http_error"}
    except (OSError,ValueError,RecursionError,http.client.HTTPException):
        return 0,{"error":"transport_or_json_error"}

def account(turn,base=BASE):
    # Cavab 3 saniyəni keçməsin deyə qısa limit; şəbəkə/server xətasında (kod 0 və ya 5xx) bir dəfə təkrar cəhd.
    # 401/403 kimi cavablarda təkrar mənasızdır.
    limit=float(os.getenv("HP_ACCT_TIMEOUT","1.0"))
    st,data=request(base+"/account",bearer=turn["account_token"],timeout=limit)
    if st==0 or st>=500:
        st,data=request(base+"/account",bearer=turn["account_token"],timeout=limit)
    return st,data

def activate(turn,quote_request_id,pack_id,version,mobile_q,wallet_q,base=BASE):
    return request(base+"/activate",dict(quote_request_id=quote_request_id,pack_id=pack_id,
                   version=version,mobile_q=mobile_q,wallet_q=wallet_q),turn['account_token'])
