"""Tətbiq: POST /chat (yoxlama üçün) və veb çat interfeysi (GET /).

Brauzer account_token-i görmür. Veb interfeysin serveri hesab xidmətindən /practice/turn ilə
dörd sahəli sorğu alır və köməkçiyə özü ötürür.
"""
import argparse
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import llm
from assistant import ADDONS, Bot, azn, pack_text
from hp_client import BASE, request

HERE = Path(__file__).resolve().parent
CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
FIXTURES = ["standard", "split", "exact", "wallet", "low", "blocked", "weekly", "offline",
            "used94", "used95", "reject_once", "lost_once"]


def answer_in_time(bot, msg, hard=None):
    """Cavabı sərt vaxt həddi ilə verir (HP_HARD, standart 2,4 san.): hesab xidməti və ya model gecikərsə, 3 saniyəlik
    limiti keçməmək üçün qısa mesaj qaytarılır. İş arxa planda başa çatır və nəticə request_id ilə yadda qalır:
    eyni request_id ilə təkrar sorğu real cavabı verir, təkrar əməliyyat icra olunmur."""
    hard = float(os.getenv("HP_HARD", "2.4")) if hard is None else hard
    box = []

    def work():
        try:
            box.append(bot.answer(msg))
        except Exception:
            box.append({"reply": "Texniki xəta baş verdi. Hesaba toxunulmadı. Bir az sonra yenidən cəhd edin və ya "
                                 "dəstəyə müraciət edin.", "source_ids": ["SUP-01"]})

    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    worker.join(hard)
    if box:
        return box[0]
    return {"reply": "Cavab gözləniləndən uzun çəkdi. Bir neçə saniyədən sonra sualınızı bir də göndərin.",
            "source_ids": ["SUP-01"]}


def short_pack(pid):
    """Qısa paket adı (məs. «3 GB / 28 gün»); GB həcmi ADDONS cədvəlindən."""
    spec = ADDONS.get(pid)
    if not spec:
        return str(pid)
    gb, days = spec[0], spec[1]
    gb_text = str(int(gb)) if float(gb).is_integer() else str(gb).replace(".", ",")
    return f"{gb_text} GB / {days} gün"


def make_handler(bot, base, ui_bot=None, ui_base=None):
    ui_bot = ui_bot or bot        # veb interfeys üçün ayrıca köməkçi və məşq xidməti (yoxdursa, eyni)
    ui_base = ui_base or base
    titles = {}
    for f in (HERE / "kb" / "jsonl").glob("*.jsonl"):
        for line in f.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            titles[r["source_id"]] = {"title": r["title"], "text": r["text"]}
    page = (HERE / "web" / "index.html").read_bytes()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def send_json(self, obj, code=200):
            body = json.dumps(obj, ensure_ascii=False, allow_nan=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            try:
                self.wfile.write(body)
            except (ConnectionError, TimeoutError):
                pass

        def read_json(self):
            try:
                size = int(self.headers.get("Content-Length", -1))
                if not 0 < size <= 65536:
                    return None
                obj = json.loads(self.rfile.read(size).decode("utf-8"))
                return obj if isinstance(obj, dict) else None
            except (ValueError, TypeError, RecursionError):
                return None

        def do_HEAD(self):
            ok = self.path in ("/", "/index.html") or self.path.split("?")[0] == "/healthz"
            self.send_response(200 if ok else 404)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(page)))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Content-Security-Policy", CSP)
                self.end_headers()
                self.wfile.write(page)
            elif self.path.split("?")[0] == "/healthz":
                out = {"ok": True}
                if "llm" in self.path:  # /healthz?llm=1: açar, model, son xəta və qısa real sınaq (açar göstərilmir)
                    out["llm"] = llm.status(probe=True)
                self.send_json(out)
            else:
                self.send_error(404)

        def do_POST(self):
            msg = self.read_json()
            if msg is None:
                return self.send_error(400)
            if self.path == "/chat":
                keys = ["session_id", "request_id", "account_token"]
                if not all(isinstance(msg.get(k), str) and msg[k].strip() for k in keys) \
                        or not isinstance(msg.get("message"), str):
                    return self.send_error(400)
                if not msg["message"].strip():
                    # boş mesaj: dəqiqləşdirici cavab (HTTP 200), hesaba və söhbət vəziyyətinə toxunulmur
                    return self.send_json({"reply": "Mesajınız boş göründü. Mobil rabitə, internet paketləri, tariflər "
                                                    "və balansla bağlı sualınızı yazın.", "source_ids": []})
                try:
                    return self.send_json(answer_in_time(bot, msg))
                except Exception:
                    # Gözlənilməz xəta: hesaba toxunulmur, istifadəçiyə aydın cavab verilir (HTTP 200).
                    return self.send_json({"reply": "Texniki xəta baş verdi. Hesaba toxunulmadı. Bir az sonra "
                                                    "yenidən cəhd edin və ya dəstəyə müraciət edin.",
                                           "source_ids": ["SUP-01"]})
            if self.path == "/ui/turn":
                return self.ui_turn(msg)
            if self.path == "/ui/start":
                return self.ui_start(msg)
            if self.path == "/ui/account":
                return self.ui_account(msg)
            if self.path == "/ui/fixtures":
                return self.send_json({"fixtures": FIXTURES})
            self.send_error(404)

        def account_view(self, sid):
            """Hesabın cari vəziyyəti (yalnız hesab xidmətindən oxunur) və gözləyən təklif."""
            code, rep = request(ui_base + "/practice/report", {"session_id": sid})
            acct = rep.get("state", {}) if code == 200 else {}
            quote = (ui_bot.sessions.get(sid) or {}).get("quote")
            out = {
                "session_id": sid,
                "account": {k: acct.get(k) for k in ("tariff", "line_status", "roaming_active", "packs")},
                "mobile": azn(acct["mobile_q"]) if "mobile_q" in acct else None,
                "wallet": azn(acct["wallet_q"]) if "wallet_q" in acct else None,
                "purchases": rep.get("purchases") if code == 200 else None,
                "quote": None,
            }
            if quote:
                out["quote"] = {"pack_id": quote["pack_id"], "title": pack_text(quote["pack_id"]),
                                "mobile": azn(quote["mobile_q"]),
                                "wallet": azn(quote["wallet_q"]),
                                "total": azn(quote["mobile_q"] + quote["wallet_q"])}
            if code == 200:
                # son qəbz (yalnız hesab xidmətinin last_receipt qeydindən) və xəbərdarlıqlar (hesab vəziyyətindən)
                rc = acct.get("last_receipt")
                if isinstance(rc, dict) and rc.get("receipt_id"):
                    out["receipt"] = {"id": rc["receipt_id"], "title": short_pack(rc["pack_id"]), "days": rc.get("days"),
                                      "total": azn(rc["price_q"]), "mobile": azn(rc["paid_mobile_q"]),
                                      "wallet": azn(rc["paid_wallet_q"])}
                alerts = []
                for pk in acct.get("packs") or []:
                    used = pk.get("used_pct")
                    if isinstance(used, int) and used >= 90:
                        alerts.append({"kind": "pack", "pack": short_pack(pk["pack_id"]), "used": used, "left": 100 - used})
                if acct.get("line_status") == "outgoing_blocked":
                    alerts.append({"kind": "blocked"})
                out["alerts"] = alerts
            return out

        def ui_start(self, msg):
            """Mesajsız yeni hesab: sessiya açır, köməkçini çağırmır, yalnız hesabı qaytarır."""
            fx = msg.get("fixture", "standard")
            code, turn = request(ui_base + "/practice/turn",
                                 {"fixture": fx if fx in FIXTURES else "standard", "message": "start"})
            if code != 200 or "session_id" not in turn:
                return self.send_json({"error": "Hesab xidməti ilə əlaqə qurulmadı (məşq rejimi lazımdır)."}, 502)
            return self.send_json(self.account_view(turn["session_id"]))

        def ui_account(self, msg):
            """Hesabın cari vəziyyəti (məsələn, cavab itəndən sonra yeniləmək üçün)."""
            sid = msg.get("session_id")
            if not isinstance(sid, str) or not sid or len(sid) > 200:
                return self.send_error(400)
            code, _ = request(ui_base + "/practice/report", {"session_id": sid})
            if code != 200:
                return self.send_json({"error": "Hesab xidməti ilə əlaqə qurulmadı."}, 502)
            return self.send_json(self.account_view(sid))

        def ui_turn(self, msg):
            text = msg.get("message")
            if not isinstance(text, str) or not text.strip() or len(text) > 2000:
                return self.send_error(400)
            payload = {"message": text}
            sid = msg.get("session_id")
            if isinstance(sid, str) and sid:
                payload["session_id"] = sid
            else:
                fx = msg.get("fixture", "standard")
                payload["fixture"] = fx if fx in FIXTURES else "standard"
            code, turn = request(ui_base + "/practice/turn", payload)
            if code != 200 or "account_token" not in turn:
                return self.send_json({"error": "Hesab xidməti ilə əlaqə qurulmadı (məşq rejimi lazımdır)."}, 502)
            result = ui_bot.answer(turn)
            out = self.account_view(turn["session_id"])
            out["reply"] = result["reply"]
            out["sources"] = [{"id": i, **titles.get(i, {"title": "", "text": ""})} for i in result["source_ids"]]
            self.send_json(out)

    return H


def embedded_practice(base):
    """Veb interfeysin məşq xidməti: HP_URL-də /practice/turn işləmirsə (məsələn, buludda), konteynerin daxilində
    yalnız 127.0.0.1-də ayrıca məşq xidməti (service.py) qaldırılır. /chat həmişə HP_URL-dən oxuyur."""
    if os.getenv("UI_EMBEDDED", "1") == "0":
        return base
    code, turn = request(base + "/practice/turn", {"fixture": "standard", "message": "start"}, timeout=3)
    if code == 200 and "session_id" in turn:
        return base
    try:
        import tempfile
        from service import Server, Store
        srv = Server(Store(Path(tempfile.mkdtemp()) / "ui.sqlite3"), 0, True)
        threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()
        url = f"http://127.0.0.1:{srv.server_address[1]}"
        print("Veb interfeys üçün daxili məşq xidməti:", url, flush=True)
        return url
    except Exception as e:  # noqa: BLE001
        print("Daxili məşq xidməti qaldırılmadı:", e, flush=True)
        return base


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=int(os.getenv("PORT", "8080")))
    p.add_argument("--host", default=os.getenv("HOST", "127.0.0.1"))
    p.add_argument("--service", default=BASE)
    args = p.parse_args()
    base = args.service.rstrip("/")
    ui_base = embedded_practice(base)

    class HTTP(ThreadingHTTPServer):
        request_queue_size = 64
        daemon_threads = True

    with HTTP((args.host, args.port), make_handler(Bot(base), base, Bot(ui_base), ui_base)) as srv:
        print(f"Çat səhifəsi: http://{args.host}:{args.port}/   API: POST /chat   Hesab xidməti: {base}", flush=True)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
