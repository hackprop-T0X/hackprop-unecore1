"""Geniş ifadə sınağı (ayrı portlarda, canlı köməkçiyə toxunmur)."""
import contextlib, io, json, sys, tempfile
from pathlib import Path
from starter import server
from assistant import Bot
from service import Store, Server
import practice
from run_local import listen

S, A = 18765, 18080
base, url = f"http://127.0.0.1:{S}", f"http://127.0.0.1:{A}/chat"
CASES = json.loads(Path(sys.argv[1] if len(sys.argv) > 1 else "battery.json").read_text(encoding="utf-8"))
with tempfile.TemporaryDirectory() as tmp, listen(Server(Store(Path(tmp)/"t.sqlite3"), S, True)), listen(server(Bot(base), A)):
    practice.BASE = base
    for fx, msgs in CASES:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            practice.check(url, fx, msgs)
        outs = [json.loads(l) for l in buf.getvalue().splitlines() if l.startswith('{"reply"')]
        buys = [l.strip() for l in buf.getvalue().splitlines() if '"purchases"' in l]
        print("=====", fx, buys)
        for m, o in zip(msgs, outs):
            print(">", m); print("   ", o["reply"][:260], o["source_ids"])
