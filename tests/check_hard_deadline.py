"""Cavab heç vaxt 3 saniyəni keçməməlidir: hesab xidməti 6 saniyə gecikəndə belə /chat vaxtında cavab verir.

İstifadə: python tests/check_hard_deadline.py
"""
import json
import os
import sys
import threading
import time
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.pop("ANTHROPIC_API_KEY", None)
os.environ.pop("OPENAI_API_KEY", None)
FAILED = []
DELAY = {"s": 6.0}


def check(name, cond, info=""):
    print(("OK    " if cond else "XƏTA  ") + name + ("" if cond else f"  -> {info}"))
    if not cond:
        FAILED.append(name)


class Slow(BaseHTTPRequestHandler):  # çox yavaş hesab xidməti
    def log_message(self, *a):
        pass

    def do_GET(self):
        time.sleep(DELAY["s"])
        try:
            self.send_response(200); self.send_header("content-type", "application/json"); self.end_headers()
            self.wfile.write(b'{"mobile_q": 100, "wallet_q": 0, "line_status": "active", "tariff": "DM-05"}')
        except OSError:
            pass


threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", 18790), Slow).serve_forever, daemon=True).start()
from app import make_handler  # noqa: E402
from assistant import Bot  # noqa: E402


def run(env_acct_timeout):
    os.environ["HP_ACCT_TIMEOUT"] = env_acct_timeout
    base = "http://127.0.0.1:18790"
    http = ThreadingHTTPServer(("127.0.0.1", 18791), make_handler(Bot(base), base))
    threading.Thread(target=http.serve_forever, daemon=True).start()
    rid = str(uuid.uuid4())
    body = json.dumps({"request_id": rid, "session_id": "s-" + rid, "account_token": "T", "message": "Mobil balansım nə qədərdir?"}).encode()
    t = time.time()
    r = json.loads(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:18791/chat", body, {"content-type": "application/json"}), timeout=30).read())
    dt = time.time() - t
    http.shutdown()
    return dt, r


dt, r = run("1.0")
check("hesab xidməti 6 san. gecikəndə cavab 3 saniyədən tez gəlir (qısa hesab limiti + 1 təkrar)", dt < 2.4, round(dt, 2))
check("cavab boş deyil və giriş kodu yoxdur", bool(r.get("reply")) and "token" not in json.dumps(r).lower(), r)
dt, r = run("30")
check("hesab limiti uzun olsa da sərt limit 3 saniyədən əvvəl cavab verir", dt < 3.0, round(dt, 2))
check("sərt limitdə aydın mesaj verilir", "bir də göndərin" in r["reply"], r)
print(f"\n{len(FAILED)} yoxlama uğursuz" if FAILED else "\nhamısı keçdi")
sys.exit(1 if FAILED else 0)
