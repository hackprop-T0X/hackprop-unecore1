"""Əlavə hesab halları üçün yoxlama (lokal)."""
import json, tempfile, threading, io, contextlib
from pathlib import Path
from starter import server
from assistant import Bot
from service import Store, Server
import practice
from run_local import listen

CASES = [
 ("used95", ["Hazırkı paketimdən 3 GB-lıq əlavə paketə keçə bilərəm?", "Bəli"], False),
 ("reject_once", ["28 günlük 3 GB əlavə internet al.", "Bəli", "Bəli", "yenidən cəhd et, 3 GB al", "Bəli"], False),
 ("lost_once", ["28 günlük 3 GB əlavə internet al.", "Bəli"], True),
 ("exact", ["Həftəlik 2 GB al"], False),
 ("exact", ["Həftəlik 2 GB al", "Bəli"], False),
 ("low", ["Həftəlik 2 GB al"], False),
 ("wallet", ["28 günlük 3 GB al", "Bəli, razıyam"], False),
 ("standard", ["Mənə 12 GB al", "Balansım nə qədərdir?"], False),
]
base = "http://127.0.0.1:8765"
url = "http://127.0.0.1:8080/chat"
with tempfile.TemporaryDirectory() as tmp, listen(Server(Store(Path(tmp)/"t.sqlite3"), 8765, True)), listen(server(Bot(base))):
    practice.BASE = base
    for fx, msgs, replay in CASES:
        print("=====", fx, msgs)
        practice.check(url, fx, msgs, replay)
