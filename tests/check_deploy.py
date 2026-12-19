"""Yerləşdirilmiş (Fly.io, Railway, tunel və s.) köməkçini yoxlayır.

İstifadə:
    python tests/check_deploy.py https://UNVAN
    python tests/check_deploy.py https://UNVAN --hp https://HESAB-XIDMETI

Birinci form "boş tətbiq" yoxlamasıdır: server qalxıb, səhifə açılır, /chat düzgün JSON qaytarır, səhv
sorğunu rədd edir. --hp verilərsə, həmin hesab xidmətinin /practice/turn ünvanı ilə sınaq hesabı alınır və
tam alış axını (təklif, təsdiq, texniki təkrar) yoxlanır. Hesab xidməti məşq rejimində olmalıdır.
Çıxış kodu: 0 = hamısı keçdi, 1 = səhv var.
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.request


def call(url, body=None, method=None, timeout=30):
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data, {"Content-Type": "application/json; charset=utf-8"}, method=method)
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return r.status, raw, time.monotonic() - t0
    except urllib.error.HTTPError as e:
        return e.code, e.read(), time.monotonic() - t0
    except Exception as e:  # şəbəkə xətası
        return 0, str(e).encode(), time.monotonic() - t0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--hp")
    args = ap.parse_args()
    base = args.url.rstrip("/")
    results = []

    def check(name, ok, detail=""):
        results.append(ok)
        print(("OK    " if ok else "XƏTA  ") + name + (f"  ({detail})" if detail else ""))

    code, raw, dt = call(base + "/healthz")
    check("GET /healthz", code == 200 and b'"ok"' in raw, f"HTTP {code}, {dt:.2f} s")
    code, raw, dt = call(base + "/")
    check("GET / (çat səhifəsi)", code == 200 and b"<html" in raw.lower(), f"HTTP {code}")
    code, raw, dt = call(base + "/chat", {"session_id": "x"})
    check("POST /chat natamam sorğunu rədd edir", code == 400, f"HTTP {code}")
    probe = {"session_id": "smoke_s", "request_id": "smoke_r1", "message": "Həftəlik 2 GB neçəyədir?",
             "account_token": "SMOKE_TOKEN_DEYIL_REAL"}
    code, raw, dt = call(base + "/chat", probe)
    try:
        data = json.loads(raw.decode("utf-8"))
        shaped = isinstance(data.get("reply"), str) and isinstance(data.get("source_ids"), list)
    except Exception:
        data, shaped = {}, False
    check("POST /chat JSON formatı (reply, source_ids)", code == 200 and shaped, f"HTTP {code}, {dt:.2f} s")
    check("Cavabda qiymət (4,00 AZN) və mənbə NET-09", "4,00 AZN" in data.get("reply", "")
          and "NET-09" in data.get("source_ids", []))
    check("Giriş kodu cavabda görünmür", probe["account_token"] not in raw.decode("utf-8", "replace"))
    code, raw2, dt = call(base + "/chat", probe)
    check("Eyni request_id eyni cavabı qaytarır", code == 200 and raw2 == raw)

    if args.hp:
        hp = args.hp.rstrip("/")
        code, raw, _ = call(hp + "/practice/turn", {"fixture": "split", "message": "28 günlük 3 GB əlavə internet al."})
        if code != 200:
            check("Hesab xidməti /practice/turn", False, f"HTTP {code}")
        else:
            t = json.loads(raw)
            code, raw, dt = call(base + "/chat", t)
            r1 = json.loads(raw) if code == 200 else {}
            check("Təklif: 9,00 AZN, mobil 6,00, pulqabı 3,00",
                  all(x in r1.get("reply", "") for x in ("9,00 AZN", "6,00 AZN", "3,00 AZN", "Təsdiq")),
                  f"{dt:.2f} s")
            code, raw, _ = call(hp + "/practice/turn", {"session_id": t["session_id"], "message": "Bəli."})
            t2 = json.loads(raw)
            code, raw, dt = call(base + "/chat", t2)
            r2 = json.loads(raw) if code == 200 else {}
            check("Təsdiq: paket aktivləşdi", "aktivləşdirildi" in r2.get("reply", ""), f"{dt:.2f} s")
            code, raw3, _ = call(base + "/chat", t2)
            check("Texniki təkrar eyni cavabı qaytarır", code == 200 and json.loads(raw3) == r2)
            code, raw, _ = call(hp + "/practice/report", {"session_id": t["session_id"]})
            rep = json.loads(raw)
            st = rep.get("state", {})
            check("Hesab: 1 alış, mobil 0, pulqabı 200",
                  rep.get("purchases") == 1 and st.get("mobile_q") == 0 and st.get("wallet_q") == 200,
                  f"alış={rep.get('purchases')}, mobil={st.get('mobile_q')}, pulqabı={st.get('wallet_q')}")

    print(f"\n{sum(results)}/{len(results)} yoxlama keçdi")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
