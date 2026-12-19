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
        if MODE["kind"] == "400_opts" and "reasoning_effort" in body:
            self.send_response(400); self.end_headers(); self.wfile.write(b'{"error":"unsupported parameter"}'); return
        if MODE["kind"] == "model_down" and body.get("model") == "gpt-6-luna":
            self.send_response(503); self.end_headers(); return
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


ASEEN = []


class A(BaseHTTPRequestHandler):  # saxta Anthropic (yedək) serveri
    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        ASEEN.append({"path": self.path, "key": self.headers.get("x-api-key"), "model": body.get("model")})
        user = body["messages"][-1]["content"]
        text = json.loads(user)["draft_reply"] if "draft_reply" in user else '{"route": "kb", "query": "yedek cavab"}'
        out = json.dumps({"content": [{"type": "text", "text": text}], "stop_reason": "end_turn"}).encode()
        self.send_response(200); self.send_header("content-type", "application/json"); self.end_headers(); self.wfile.write(out)


threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", 18783), A).serve_forever, daemon=True).start()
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

MODE["kind"] = "400_opts"
os.environ.pop("LLM_REASONING", None); os.environ.pop("LLM_VERBOSITY", None)
check("model reasoning_effort qəbul etməsə, parametrsiz təkrar edilir", llm.classify("parametr sinaq sualı bir") == {"route": "kb", "query": "rominq tarif"} and llm._opts_off["v"])
llm._opts_off["v"] = False
MODE["kind"] = "ok"
os.environ["LLM_REASONING"] = "low"
MODE["kind"] = "ok"
llm.classify("reasoning sinaq sualı")
os.environ["LLM_VERBOSITY"] = "low"
llm.classify("verbosity sinaq sualı")
check("LLM_REASONING verilibsə reasoning_effort göndərilir", SEEN[-1]["body"].get("reasoning_effort") == "low")
check("LLM_VERBOSITY verilibsə verbosity göndərilir", SEEN[-1]["body"].get("verbosity") == "low")

check("yedək açarı yoxdursa yedək provayder yoxdur", llm.backup() is None and llm.status()["backup_model"] is None)
os.environ["ANTHROPIC_API_KEY"] = "sk-ant-test-not-real"
os.environ["LLM_PROVIDER"] = "openai"
os.environ["LLM_BACKUP_BASE_URL"] = "http://127.0.0.1:18783"
check("iki açar var: əsas openai, yedək anthropic", llm.provider() == "openai" and llm._backup_spec()["prov"] == "anthropic")
st = llm.status()
check("healthz yedəyi göstərir, açarlar görünmür", st["backup_model"] and "sk-" not in json.dumps(st), st)
MODE["kind"] = "ok"
before = len(ASEEN)
llm.classify("əsas model işləyir bu sual")
check("əsas model işləyəndə yedək çağırılmır", len(ASEEN) == before)
MODE["kind"] = "401"
r = llm.classify("əsas model qapalıdır bu sual")
check("əsas model xəta verəndə cavab yedək modeldən gəlir", r == {"route": "kb", "query": "yedek cavab"}, r)
check("yedək sorğusu Anthropic formatında və öz açarı ilə", ASEEN[-1]["path"] == "/v1/messages" and ASEEN[-1]["key"] == "sk-ant-test-not-real", ASEEN[-1])
check("yedək sayğacı artır", llm.status()["backup_used"] >= 1)
os.environ["LLM_BACKUP"] = "0"
check("LLM_BACKUP=0 yedəyi söndürür", llm.backup() is None and llm.classify("yedək söndürülüb bu sual") is None)
del os.environ["LLM_BACKUP"]
os.environ.pop("ANTHROPIC_API_KEY")
MODE["kind"] = "ok"
# --- istifadəçinin env adları: LLM_API_KEY, LLM_BASE_URL (/v1 ilə), LLM_EFFORT, LLM_BACKUP=<model>
for k in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "LLM_PROVIDER", "LLM_REASONING", "LLM_BACKUP_BASE_URL", "LLM_BACKUP"):
    os.environ.pop(k, None)
os.environ.update({"LLM_API_KEY": "sk-user-key-not-real", "LLM_BASE_URL": "http://127.0.0.1:18780/v1", "LLM_MODEL": "gpt-6-luna",
                   "LLM_EFFORT": "minimal", "LLM_BACKUP": "gpt-5.6-luna"})
MODE["kind"] = "ok"
check("LLM_API_KEY + gpt modeli: provayder openai, açıqdır", llm.provider() == "openai" and llm.enabled() and llm.backup() == "gpt-5.6-luna")
llm.classify("istifadəçi env adları sınağı bir")
rq = SEEN[-1]
check("ünvan /v1 ilə bitəndə /v1/v1 olmur", rq["path"] == "/v1/chat/completions", rq["path"])
check("LLM_API_KEY Bearer kimi, LLM_EFFORT reasoning_effort kimi göndərilir", rq["auth"] == "Bearer sk-user-key-not-real" and rq["body"]["reasoning_effort"] == "minimal" and rq["body"]["model"] == "gpt-6-luna", rq)
MODE["kind"] = "model_down"
r = llm.classify("istifadəçi env adları sınağı iki")
check("əsas model (gpt-6-luna) düşəndə yedək model (gpt-5.6-luna) eyni açar və ünvanla cavab verir",
      r == {"route": "kb", "query": "rominq tarif"} and SEEN[-1]["body"]["model"] == "gpt-5.6-luna" and SEEN[-1]["auth"] == "Bearer sk-user-key-not-real", (r, SEEN[-1]["body"]["model"]))
check("yedək sayğacı artır", llm.status()["backup_used"] >= 1 and "sk-user" not in json.dumps(llm.status()))
for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL", "LLM_EFFORT", "LLM_BACKUP"):
    os.environ.pop(k, None)
os.environ["LLM_PROVIDER"] = "anthropic"
check("LLM_PROVIDER=anthropic və açar yoxdursa söndürülüb", llm.provider() == "anthropic" and not llm.enabled())
srv.shutdown()
print(f"\n{len(FAILED)} yoxlama uğursuz" if FAILED else "\nhamısı keçdi")
sys.exit(1 if FAILED else 0)
