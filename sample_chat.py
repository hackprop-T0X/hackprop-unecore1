"""Local connectivity sample only. Replace answer() with your assistant."""
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import json
from hp_client import account

def answer(turn):
    # Do not pass turns containing credentials to a model.
    status,a=account(turn)
    if status!=200:
        return {"reply":"Sınaq hesabını yoxlamaq mümkün olmadı.","source_ids":[]}
    m=a["mobile_q"]
    return {"reply":f"Sınaq bağlantısı işləyir. Mobil balansınız {m//100},{m%100:02d} AZN-dir.",
            "source_ids":[]}

class Chat(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path!="/chat":return self.send_error(404)
        try:
            n=int(self.headers.get("Content-Length",-1))
            if n<1 or n>65536:return self.send_error(400)
            turn=json.loads(self.rfile.read(n).decode())
            if not all(isinstance(turn[k],str) and turn[k] for k in ("session_id","request_id","message","account_token")):
                return self.send_error(400)
            raw=json.dumps(answer(turn),ensure_ascii=False).encode()
        except (KeyError,ValueError,TypeError):return self.send_error(400)
        self.send_response(200)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

if __name__=="__main__":
    print("Connectivity check only — http://127.0.0.1:8080/chat",flush=True)
    ThreadingHTTPServer(("127.0.0.1",8080),Chat).serve_forever()
