"""Müvəqqəti izləyici: köməkçini, hesab xidmətini və tunelləri sağ saxlayır.

İstifadə (layihə qovluğundan):
    python watchdog.py                                  # hər şeyi özü qaldırır
    python watchdog.py --chat-url https://A.trycloudflare.com --hp-url https://B.trycloudflare.com
        # artıq işləyən tunelləri "övladlığa götürür" (ünvanları bilirsinizsə)
    python watchdog.py --no-hp-tunnel                   # yalnız köməkçi + onun tuneli
    python watchdog.py --no-service                     # hesab xidməti kənardadır (HP_URL təşkilatçıdadır)

Ctrl+C ilə dayandırın: yalnız bu skriptin özü başlatdığı proseslər söndürülür.

Məhdudiyyət: tunel yenidən başlayanda ünvan dəyişir. Skript T04.txt-də url sətrini yeniləyir və ekrana
böyük xəbərdarlıq yazır, amma təşkilatçıya verilmiş ünvanı dəyişə bilmir. Kompüter yatarsa/söndürülərsə,
skript də dayanır. Daimi həll hostinqdir (DEPLOY.md).
"""
import argparse
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOGS = ROOT / ".watchdog"
SVC_PORT = int(os.environ.get("SERVICE_PORT", "8765"))
APP_PORT = int(os.environ.get("PORT", "8080"))
FAILS_BEFORE_RESTART = 6  # ardıcıl uğursuz yoxlama; ünvan yalnız bundan sonra dəyişdirilir
URL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def port_open(port):
    with socket.socket() as s:
        s.settimeout(1.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def http_ok(url, timeout=15):
    """Server cavab verirsə (4xx də olar) sağdır; 5xx və şəbəkə xətası sağ deyil."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status < 500
    except urllib.error.HTTPError as e:
        return e.code < 500
    except Exception:
        return False


def find_cloudflared(arg):
    for c in (arg, os.environ.get("CLOUDFLARED"), shutil.which("cloudflared")):
        if c and Path(c).exists():
            return str(c)
    return None


class Managed:
    """Yalnız özümüzün başlatdığımız proses."""

    def __init__(self, name, cmd, env=None):
        self.name, self.cmd, self.env, self.proc = name, cmd, env, None

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self, logfile=None):
        LOGS.mkdir(exist_ok=True)
        out = open(logfile or (LOGS / f"{self.name}.log"), "w", encoding="utf-8", errors="replace")
        self.proc = subprocess.Popen(self.cmd, cwd=ROOT, env={**os.environ, **(self.env or {})},
                                     stdout=out, stderr=subprocess.STDOUT, creationflags=FLAGS)
        log(f"{self.name} başladıldı (pid {self.proc.pid})")

    def stop(self):
        if self.alive():
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()


class Tunnel(Managed):
    def __init__(self, name, exe, port, url=None):
        super().__init__(name, [exe, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}"])
        self.url = url
        self.adopted = url is not None

    def start_and_wait(self):
        LOGS.mkdir(exist_ok=True)
        lf = LOGS / f"{self.name}.log"
        self.start(lf)
        self.adopted = False
        for _ in range(60):
            time.sleep(1)
            if not self.alive():
                return None
            m = URL_RE.search(lf.read_text(encoding="utf-8", errors="replace"))
            if m:
                self.url = m.group(0)
                return self.url
        return None


def write_team_file(chat_url):
    # Repodakı T04.txt (Fly ünvanı) ilə toqquşmamaq üçün ayrıca fayla yazılır.
    p = ROOT / "T04.local.txt"
    lines = p.read_text(encoding="utf-8").splitlines() if p.exists() else ["team=T04", "name=UneCore", "build=T04.zip"]
    new, done = [], False
    for ln in lines:
        if ln.startswith("url="):
            ln, done = f"url={chat_url}/chat", True
        new.append(ln)
    if not done:
        new.insert(2, f"url={chat_url}/chat")
    p.write_text("\n".join(new) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--interval", type=int, default=20, help="yoxlama aralığı (san.)")
    ap.add_argument("--cloudflared")
    ap.add_argument("--chat-url", help="artıq işləyən köməkçi tuneli (övladlığa götürmək üçün)")
    ap.add_argument("--hp-url", help="artıq işləyən hesab xidməti tuneli")
    ap.add_argument("--no-service", action="store_true")
    ap.add_argument("--no-hp-tunnel", action="store_true")
    ap.add_argument("--no-tunnel", action="store_true", help="tunel yoxdur (hostinqdə istifadə üçün)")
    args = ap.parse_args()

    py = sys.executable
    env = {"PYTHONUTF8": "1"}
    service = None if args.no_service else Managed("service", [py, "-X", "utf8", "service.py"], env)
    app = Managed("app", [py, "-X", "utf8", "app.py"], env)
    exe = None if args.no_tunnel else find_cloudflared(args.cloudflared)
    if not args.no_tunnel and not exe:
        sys.exit("cloudflared tapılmadı. --cloudflared YOL verin, CLOUDFLARED dəyişənini təyin edin "
                 "və ya --no-tunnel ilə işlədin.")
    chat_t = None if args.no_tunnel else Tunnel("tunnel-chat", exe, APP_PORT, args.chat_url)
    hp_t = None if (args.no_tunnel or args.no_hp_tunnel or args.no_service) else Tunnel("tunnel-hp", exe, SVC_PORT, args.hp_url)
    mine = [x for x in (service, app, chat_t, hp_t) if x]
    log("İzləyici işə düşdü. Dayandırmaq üçün Ctrl+C.")
    try:
        while True:
            if service and not port_open(SVC_PORT):
                if not service.alive():
                    service.start()
                    time.sleep(2)
            if not port_open(APP_PORT) or not http_ok(f"http://127.0.0.1:{APP_PORT}/healthz"):
                if app.alive():
                    log("app cavab vermir, yenidən başladılır")
                    app.stop()
                app.start()
                time.sleep(2)
            for t in (chat_t, hp_t):
                if not t:
                    continue
                healthy = t.url and http_ok(t.url + ("/healthz" if t is chat_t else "/"))
                if healthy:
                    t.fails = 0
                    continue
                t.fails = getattr(t, "fails", 0) + 1
                if t.fails < FAILS_BEFORE_RESTART:
                    log(f"{t.name}: yoxlama uğursuz ({t.fails}/{FAILS_BEFORE_RESTART}), ünvanı qorumaq üçün hələ yenilənmir")
                    continue
                t.fails = 0
                old = t.url
                t.stop()
                new = t.start_and_wait()
                if not new:
                    log(f"{t.name} qalxmadı, növbəti dövrədə təkrar yoxlanacaq")
                    continue
                if new != old:
                    log("=" * 60)
                    log(f"DİQQƏT: {t.name} ünvanı dəyişdi: {old} -> {new}")
                    if t is chat_t:
                        write_team_file(new)
                        log("T04.local.txt yeniləndi (tunel ünvanı). Təşkilatçıya YENİ ünvanı bildirin.")
                    else:
                        log("Hesab xidməti ünvanı yalnız simulyasiya üçündür, təşkilatçıya bildirmək lazım deyil.")
                    log("=" * 60)
            time.sleep(args.interval)
    except KeyboardInterrupt:
        log("Dayandırılır: yalnız özümüzün başlatdığımız proseslər söndürülür.")
    finally:
        for x in mine:
            x.stop()


if __name__ == "__main__":
    main()
