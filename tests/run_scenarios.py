"""tests/scenarios.json ssenarilərini işlədir və hər birini yoxlayır.

İstifadə (layihə qovluğundan):
    python tests/run_scenarios.py               # hamısı
    python tests/run_scenarios.py S05 S12       # seçilmişlər
    python tests/run_scenarios.py -v            # cavabları da göstər

Skript öz hesab xidmətini və köməkçini ayrı portlarda (18765, 18080) qaldırır, canlı
köməkçiyə və 8765/8080 portlarına toxunmur.

Ssenari formatı:
{
  "id": "S01", "title": "...", "fixture": "split",
  "steps": [ {"say": "mesaj", "reply_has": [...], "reply_lacks": [...], "sources_include": [...],
              "sources_exclude": [...], "sources_empty": true, "replay": true} ],
  "expect": {"purchases": 1, "mobile_q": 0, "wallet_q": 200, "tariff": "DM-05", "packs": ["NET-01"]}
}
Mətn müqayisəsi böyük/kiçik hərfə həssas deyil. "replay": true həmin mesajı eyni request_id ilə təkrar
göndərir və cavabın eyni olduğunu yoxlayır (texniki təkrar).
Hər addımda ümumi yoxlamalar da aparılır: HTTP 200, reply və source_ids formatı, mənbə kodlarının bilik
bazasında olması, giriş kodunun cavabda görünməməsi, cavab müddəti.
"""
import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from assistant import Bot  # noqa: E402
from hp_client import request  # noqa: E402
from run_local import listen  # noqa: E402
from service import Server, Store  # noqa: E402
from starter import server  # noqa: E402

S_PORT, A_PORT = 18765, 18080
BASE = f"http://127.0.0.1:{S_PORT}"
CHAT = f"http://127.0.0.1:{A_PORT}/chat"
MAX_SECONDS = 3.0


def known_sources():
    ids = set()
    for f in (ROOT / "kb" / "jsonl").glob("*.jsonl"):
        ids.update(json.loads(line)["source_id"] for line in f.read_text(encoding="utf-8").splitlines())
    return ids


def run_scenario(sc, known, verbose):
    errors, log = [], []
    sid = None
    last_turn = None
    token = ""
    prev = {"reply": "", "source_ids": []}
    for i, step in enumerate(sc["steps"], 1):
        payload = {"message": step["say"]}
        if sid:
            payload["session_id"] = sid
        else:
            payload["fixture"] = sc["fixture"]
        code, turn = request(BASE + "/practice/turn", payload)
        if code != 200:
            errors.append(f"addım {i}: /practice/turn HTTP {code}")
            break
        sid, token, last_turn = turn["session_id"], turn["account_token"], turn
        t0 = time.monotonic()
        code, data = request(CHAT, turn, timeout=20)
        elapsed = time.monotonic() - t0
        where = f"addım {i} ({step['say'][:40]!r})"
        if code != 200 or not isinstance(data, dict):
            errors.append(f"{where}: /chat HTTP {code}")
            break
        reply, ids = data.get("reply"), data.get("source_ids")
        if not isinstance(reply, str) or not reply.strip() or not isinstance(ids, list):
            errors.append(f"{where}: cavab formatı səhvdir")
            break
        bad = [x for x in ids if x not in known]
        if bad:
            errors.append(f"{where}: bilik bazasında olmayan mənbə kodu {bad}")
        if token in reply or any(token in str(x) for x in ids):
            errors.append(f"{where}: giriş kodu cavabda görünür")
        if elapsed > MAX_SECONDS:
            errors.append(f"{where}: cavab {elapsed:.2f} s çəkdi (hədd {MAX_SECONDS} s)")
        low = reply.casefold()
        for s in step.get("reply_has", []):
            if s.casefold() not in low:
                errors.append(f"{where}: cavabda {s!r} yoxdur")
        for s in step.get("reply_lacks", []):
            if s.casefold() in low:
                errors.append(f"{where}: cavabda olmamalı olan {s!r} var")
        for s in step.get("sources_include", []):
            if s not in ids:
                errors.append(f"{where}: {s} mənbəyi yoxdur (var: {ids})")
        for s in step.get("sources_exclude", []):
            if s in ids:
                errors.append(f"{where}: {s} mənbəyi olmamalıdır")
        if step.get("sources_empty") and ids:
            errors.append(f"{where}: mənbə siyahısı boş olmalıdır (var: {ids})")
        if step.get("replay"):
            code2, again = request(CHAT, last_turn, timeout=20)
            if code2 != 200 or again != data:
                errors.append(f"{where}: texniki təkrar eyni cavabı qaytarmadı")
        prev = data
        log.append((step["say"], reply, ids))
    # son vəziyyət
    if sid and "expect" in sc:
        code, rep = request(BASE + "/practice/report", {"session_id": sid})
        if code != 200:
            errors.append(f"/practice/report HTTP {code}")
        else:
            st, exp = rep["state"], sc["expect"]
            if "purchases" in exp and rep["purchases"] != exp["purchases"]:
                errors.append(f"alış sayı {rep['purchases']}, gözlənilən {exp['purchases']}")
            for k in ("mobile_q", "wallet_q", "tariff", "line_status"):
                if k in exp and st.get(k) != exp[k]:
                    errors.append(f"{k} = {st.get(k)}, gözlənilən {exp[k]}")
            if "packs" in exp and [p["pack_id"] for p in st["packs"]] != exp["packs"]:
                errors.append(f"paketlər {[p['pack_id'] for p in st['packs']]}, gözlənilən {exp['packs']}")
    if verbose:
        for say, reply, ids in log:
            print(f"    > {say}\n      {reply}\n      {ids}")
    return errors


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ids", nargs="*")
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--file", default=str(Path(__file__).with_name("scenarios.json")))
    args = ap.parse_args()
    scenarios = json.loads(Path(args.file).read_text(encoding="utf-8"))
    if args.ids:
        scenarios = [s for s in scenarios if s["id"] in args.ids]
    known = known_sources()
    failed = 0
    with tempfile.TemporaryDirectory() as tmp, \
            listen(Server(Store(Path(tmp) / "t.sqlite3"), S_PORT, True)), \
            listen(server(Bot(BASE), A_PORT)):
        for sc in scenarios:
            errs = run_scenario(sc, known, args.verbose)
            print(("OK    " if not errs else "XƏTA  ") + f"{sc['id']}  {sc['title']}")
            for e in errs:
                print("      - " + e)
            failed += bool(errs)
    print(f"\n{len(scenarios) - failed}/{len(scenarios)} ssenari keçdi")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
