"""Şablon cavab söndürülübsə (HP_TEMPLATES yoxdur) və LLM əlçatmazdırsa: adi suallara şablon göstərilmir,
ödəniş təklifi və təsdiq mətni isə həmişə kodun yoxlanmış mətni ilə verilir.

İstifadə: python tests/check_no_template.py
"""
import json
import os
import sys
import tempfile
import threading
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["ANTHROPIC_API_KEY"] = "test-key"
os.environ["LLM_BASE_URL"] = "http://127.0.0.1:9"  # LLM əlçatmazdır
os.environ["HP_TEMPLATES"] = "0"  # şablonsuz rejim açıqdır
from app import make_handler  # noqa: E402
from assistant import Bot  # noqa: E402
from http.server import ThreadingHTTPServer  # noqa: E402
from run_local import listen  # noqa: E402
from service import Server, Store  # noqa: E402

SVC, APP = 18781, 18782
FAILED = []


def check(name, cond, info=""):
    print(("OK    " if cond else "XƏTA  ") + name + ("" if cond else f"  -> {info}"))
    if not cond:
        FAILED.append(name)


def post(path, body):
    req = urllib.request.Request(f"http://127.0.0.1:{APP}{path}", json.dumps(body).encode(), {"content-type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=30).read())


with tempfile.TemporaryDirectory() as tmp, listen(Server(Store(Path(tmp) / "t.sqlite3"), SVC, True)):
    base = f"http://127.0.0.1:{SVC}"
    http = ThreadingHTTPServer(("127.0.0.1", APP), make_handler(Bot(base), base))
    threading.Thread(target=http.serve_forever, daemon=True).start()
    try:
        sid = post("/ui/start", {"fixture": "split"})["session_id"]
        d = post("/ui/turn", {"session_id": sid, "message": "Evdə optik internet necə qoşulur?"})
        check("adi suala şablon verilmir, yenidən soruşmaq xahişi var", "bir də göndərin" in d["reply"] and "Aztelekom" not in d["reply"], d["reply"])
        check("mənbələr saxlanılır", bool(d.get("sources")), d.get("sources"))
        d = post("/ui/turn", {"session_id": sid, "message": "28 günlük 3 GB əlavə internet al"})
        check("ödəniş təklifi kodun mətni ilə verilir (təsdiq sualı görünür)", "Təsdiq" in d["reply"] and "9,00 AZN" in d["reply"], d["reply"])
        check("təklif mərhələsində pul tutulmayıb", d.get("purchases") == 0, d.get("purchases"))
        d = post("/ui/turn", {"session_id": sid, "message": "Bəli, aktiv et"})
        check("alış nəticəsi gizlədilmir", "aktivləşdirildi" in d["reply"] and d.get("purchases") == 1, d["reply"])
    finally:
        http.shutdown()
print(f"\n{len(FAILED)} yoxlama uğursuz" if FAILED else "\nhamısı keçdi")
sys.exit(1 if FAILED else 0)
