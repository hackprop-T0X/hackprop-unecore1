"""Veb interfeysin əlavə funksiyaları: son qəbz və hesab xəbərdarlıqları (/ui/start, /ui/turn).

İstifadə: python tests/check_ui_extras.py
Öz hesab xidmətini və tətbiqi ayrı portlarda qaldırır, canlı xidmətlərə toxunmur.
"""
import json
import sys
import tempfile
import threading
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import os
os.environ.pop("ANTHROPIC_API_KEY", None)
from app import make_handler  # noqa: E402
from assistant import Bot  # noqa: E402
from http.server import ThreadingHTTPServer  # noqa: E402
from run_local import listen  # noqa: E402
from service import Server, Store  # noqa: E402

SVC, APP = 18771, 18772
FAILED = []


def check(name, cond, info=""):
    print(("OK    " if cond else "XƏTA  ") + name + ("" if cond else f"  -> {info}"))
    if not cond:
        FAILED.append(name)


def post(path, body):
    req = urllib.request.Request(f"http://127.0.0.1:{APP}{path}", json.dumps(body).encode(),
                                 {"content-type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=30).read())


with tempfile.TemporaryDirectory() as tmp, listen(Server(Store(Path(tmp) / "t.sqlite3"), SVC, True)):
    base = f"http://127.0.0.1:{SVC}"
    bot = Bot(base)
    http = ThreadingHTTPServer(("127.0.0.1", APP), make_handler(bot, base))
    threading.Thread(target=http.serve_forever, daemon=True).start()
    try:
        s = post("/ui/start", {"fixture": "used94"})
        check("94% paket: xəbərdarlıq var", s.get("alerts") == [{"kind": "pack", "pack": "6 GB / 28 gün", "used": 94, "left": 6}], s.get("alerts"))
        s = post("/ui/start", {"fixture": "blocked"})
        check("birtərəfli bağlı xətt: xəbərdarlıq var", s.get("alerts") == [{"kind": "blocked"}], s.get("alerts"))
        s = post("/ui/start", {"fixture": "standard"})
        check("standart hesab: xəbərdarlıq yoxdur, qəbz yoxdur", s.get("alerts") == [] and "receipt" not in s, s)
        s = post("/ui/start", {"fixture": "split"})
        sid = s["session_id"]
        post("/ui/turn", {"session_id": sid, "message": "28 günlük 3 GB əlavə internet al"})
        d = post("/ui/turn", {"session_id": sid, "message": "Bəli, aktiv et"})
        r = d.get("receipt") or {}
        check("alışdan sonra qəbz: paket, məbləğlər, nömrə",
              r.get("title") == "3 GB / 28 gün" and r.get("total") == "9,00 AZN" and r.get("mobile") == "6,00 AZN"
              and r.get("wallet") == "3,00 AZN" and str(r.get("id", "")).startswith("p_"), r)
        check("qəbz məbləğləri hesabla uyğun (6 + 3 = 9)", d.get("mobile") == "0,00 AZN" and d.get("wallet") == "2,00 AZN" and d.get("purchases") == 1, d)
        check("giriş kodu cavabda görünmür", "token" not in json.dumps(d).lower())
        d2 = post("/ui/turn", {"session_id": sid, "message": "Mobil balansım nə qədərdir?"})
        check("alış olmayan növbəti mesajda qəbz id-si dəyişmir", (d2.get("receipt") or {}).get("id") == r.get("id"))
        check("heç bir yeni alış olmayıb", d2.get("purchases") == 1, d2.get("purchases"))
    finally:
        http.shutdown()

print(f"\n{len(FAILED)} yoxlama uğursuz" if FAILED else "\nhamısı keçdi")
sys.exit(1 if FAILED else 0)
