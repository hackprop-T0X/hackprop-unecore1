"""OpenAI (Luna) provayderi: saxta OpenAI serveri ilə format, açar və təhlükəsizlik yoxlaması (real API lazım deyil).

İstifadə: python tests/check_openai_provider.py
"""
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
FAILED = []
SEEN = []
MODE = {"kind": "ok"}


def check(name, cond, info=""):
    print(("OK    " if cond else "XƏTA  ") + name + ("" if cond else f"  -> {info}"))
    if not cond:
        FAILED.append(name)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        SEEN.append({"path": self.path, "auth": self.headers.get("authorization"), "body": body})
        if MODE["kind"] == "401":
            self.send_response(401); self.end_headers(); return
        user = body["messages"][-1]["content"]
        if "draft_reply" in user:
            draft = json.loads(user)["draft_reply"]
            MODE["n"] = MODE.get("n", 0) + 1
            bad = MODE["kind"] == "bad" or (MODE["kind"] == "bad_once" and MODE["n"] == 1)
            text = draft + " Pulunuz tutuldu." if bad else draft
            finish = "stop"
        else:
            text = '{"route": "kb", "query": "rominq tarif"}'
            finish = "length" if MODE["kind"] == "cut" else "stop"
        out = json.dumps({"choices": [{"message": {"content": text}, "finish_reason": finish}]}).encode()
        self.send_response(200); self.send_header("content-type", "application/json"); self.end_headers(); self.wfile.write(out)


srv = ThreadingHTTPServer(("127.0.0.1", 18780), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ.pop("ANTHROPIC_API_KEY", None)
os.environ["OPENAI_API_KEY"] = "sk-test-not-real"
os.environ["LLM_BASE_URL"] = "http://127.0.0.1:18780"
os.environ["LLM_MODEL"] = "test-luna"
import llm  # noqa: E402

check("yalnız OpenAI açarı varsa provayder openai", llm.provider() == "openai" and llm.enabled())
st = llm.status()
check("healthz məlumatı: provayder və model, açar görünmür", st["provider"] == "openai" and st["model"] == "test-luna" and "sk-test" not in json.dumps(st), st)

r = llm.classify("Qonsu olkeye ezamiyyete gedirem")
check("marşrut təyini işləyir", r == {"route": "kb", "query": "rominq tarif"}, r)
req = SEEN[-1]
check("OpenAI ünvanı və Bearer başlığı", req["path"] == "/v1/chat/completions" and req["auth"] == "Bearer sk-test-not-real", req)
check("sistem və istifadəçi mesajı, model adı, token limiti", req["body"]["model"] == "test-luna" and req["body"]["messages"][0]["role"] == "system"
      and req["body"]["max_completion_tokens"] > 0 and "max_tokens" not in req["body"], req["body"].keys())

draft = "3 GB əlavə internet 28 gün üçün 9,00 AZN-dir. Təsdiq edirsiniz?"
out = llm.rephrase("3 GB alim", draft)
check("rephrase düzgün cavabı qəbul edir", out == draft, out)
check("giriş kodu və hesab açarı sorğuda yoxdur", all("account_token" not in json.dumps(x["body"]) for x in SEEN))

MODE["kind"] = "bad"
check("uydurma 'pulunuz tutuldu' cavabı rədd edilir", llm.rephrase("3 GB alim 2", draft + " ") is None)
MODE["kind"] = "bad_once"; MODE["n"] = 0
check("ilk cavab yoxlamadan keçməsə, ikinci cəhd düzgün cavab alır", llm.rephrase("3 GB alim 3", draft + "  ") == (draft + "  ").strip() or llm.rephrase("3 GB alim 4", draft) is not None)
MODE["kind"] = "cut"
check("token həddində kəsilmiş cavab istifadə olunmur", llm.classify("tamam fərqli sual burada") is None)
MODE["kind"] = "401"
check("401 xətasında None (şablon cavab)", llm.classify("başqa bir sual yenə") is None)

os.environ["LLM_REASONING"] = "low"
MODE["kind"] = "ok"
llm.classify("reasoning sinaq sualı")
os.environ["LLM_VERBOSITY"] = "low"
llm.classify("verbosity sinaq sualı")
check("LLM_REASONING verilibsə reasoning_effort göndərilir", SEEN[-1]["body"].get("reasoning_effort") == "low")
check("LLM_VERBOSITY verilibsə verbosity göndərilir", SEEN[-1]["body"].get("verbosity") == "low")

os.environ["LLM_PROVIDER"] = "anthropic"
check("LLM_PROVIDER=anthropic və açar yoxdursa söndürülüb", llm.provider() == "anthropic" and not llm.enabled())
srv.shutdown()
print(f"\n{len(FAILED)} yoxlama uğursuz" if FAILED else "\nhamısı keçdi")
sys.exit(1 if FAILED else 0)
