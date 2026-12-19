"""Azercell köməkçisi. Qərarlar (uyğunluq, büdcə, bölgü, təsdiq) deterministik koddadır.

Hesab vəziyyəti yalnız hesab xidmətindən oxunur. account_token heç bir mətnə, jurnala və
modelə ötürülmür. Alış yalnız konkret təklifə aydın təsdiqdən sonra, bir dəfə icra olunur.
"""
import collections
import copy
import os
import re
import threading

import time

import llm
from hp_client import BASE, account, activate
from starter import Index, normalize

# ---------------------------------------------------------------- kataloq
# pack_id: (GB, gün, qiymət_qəpik, ad)
BUYABLE = {
    "NET-09": (2, 7, 400),
    "NET-01": (3, 28, 900),
    "NET-02": (6, 28, 1200),
}
ADDONS = {  # məlumat üçün (alınması simulyatorda yoxdur)
    **BUYABLE,
    "NET-03": (12, 28, 1900),
    "NET-04": (30, 28, 2900),
    "NET-05": (56, 28, 3900),
    "NET-12": (0.35, 1, 99),
    "NET-13": (1.5, 1, 199),
}
TARIFFS = {  # id: (ad, GB, gün, qiymət_qəpik)
    "DM-01": ("DigiMax Günlük", 0.3, 1, 100),
    "DM-02": ("DigiMax Həftəlik", 1, 7, 400),
    "DM-03": ("DigiMax 3 GB", 3, 14, 800),
    "DM-04": ("DigiMax 5 GB", 5, 28, 1200),
    "DM-05": ("DigiMax 10 GB", 10, 28, 1800),
    "DM-06": ("DigiMax 25 GB", 25, 28, 3000),
    "PP-01": ("Premium+ 60 GB", 60, 28, 6000),
    "PP-02": ("Premium+ 100 GB", 100, 28, 9000),
}
GB_LABEL = lambda g: (str(int(g)) if float(g).is_integer() else str(g).replace(".", ","))

SUPPORT = ("Onlayn Müştəri Dəstək Mərkəzi həftənin hər günü 24 saat işləyir, söhbət pəncərəsində "
           "“Operator” yazın. Telefonla *1111 nömrəsinə də zəng edə bilərsiniz.")


# Rusca mesajlar: açar sözlər Azərbaycan dilinə uyğun sözlərlə əvəz olunur (cavab Azərbaycan dilindədir).
CYRILLIC = re.compile(r"[а-яёә]")
# Tez-tez rast gəlinən yazılış səhvləri və fonetik yazılışlar (rumingle, roumingle, balnas ...): mesaj emal olunmazdan əvvəl düzəldilir
TYPOS = [
    (re.compile(r"\b(?:roam|rou?m|rum)(?=in[gq])", re.I), "rom"),            # roaming, rouming, ruming -> roming
    (re.compile(r"\b(?:inernet|internt|intenet|interent|intrenet)", re.I), "internet"),
    (re.compile(r"\b(?:tarrif|taarif|tarff|tarfi)", re.I), "tarif"),
    (re.compile(r"\b(?:balnas|balasn|balanss|ballans)", re.I), "balans"),
    (re.compile(r"\b(?:paktet|pakte\b|paekt|paketd)", re.I), "paket"),
]


def fix_typos(text):
    for rx, rep in TYPOS:
        text = rx.sub(rep, text)
    return text


def _near(a, b):
    """Damerau-Levenshtein məsafəsi <= 1 (bir hərf səhv/artıq/əskik/yerdəyişmə), eyni uzunluqlu 5-6 simvollu kök üçün."""
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        d = [i for i in range(la) if a[i] != b[i]]
        if len(d) == 1:
            return True
        return len(d) == 2 and d[1] == d[0] + 1 and a[d[0]] == b[d[1]] and a[d[1]] == b[d[0]]
    s, l = (a, b) if la < lb else (b, a)
    i = 0
    while i < len(s) and s[i] == l[i]:
        i += 1
    return s[i:] == l[i + 1:]


RU_NOTE = " (Отвечаю на азербайджанском языке: другие языки пока не поддерживаются.)"
RU_WORDS = [
    (r"сколько\s+стоит|почем[уы]?|какая\s+цена", " neceye "), (r"цен[аыу]|стоимост\w*|стоит", " qiymet "),
    (r"сколько", " nece "), (r"гб|гигабайт\w*", " gb "), (r"мб|мегабайт\w*", " mb "),
    (r"интернет\w*", " internet "), (r"пакет\w*", " paket "), (r"тариф\w*", " tarif "),
    (r"баланс\w*", " balans "), (r"кошел\w*", " pulqabi "), (r"роуминг\w*", " roming "),
    (r"купить|купи|приобрести|подключи\w*|активир\w*", " al "), (r"хочу|нужен|нужна|нужно", " isteyirem "),
    (r"недел\w*", " hefte "), (r"дней|дня|день|сутки", " gun "),
    (r"не\s+подтверждаю|не\s+согласен|не\s+надо|не\s+хочу|не\s+нужно|нет|отмен\w*|отказ\w*", " yox "),
    (r"подтверждаю|согласен|согласна|да|ок|хорошо", " beli "),
    (r"оператор\w*|поддержк\w*", " operator "), (r"привет\w*|здравствуй\w*|салам", " salam "),
]


def ru_to_az(text):
    t = text.casefold()
    for pat, rep in RU_WORDS:
        t = re.sub(r"(?<!\w)(?:" + pat + r")(?!\w)", rep, t)
    return t


def azn(q):
    return f"{q // 100},{q % 100:02d} AZN"


def reply(text, *ids):
    return {"reply": text, "source_ids": list(dict.fromkeys(ids))}


# ---------------------------------------------------------------- mətn analizi
WORDS = lambda n: re.findall(r"\w+", n)
AFFIRM = {"beli", "he", "olar", "raziyam", "tesdiq", "tesdiqleyirem", "tesdiqledim", "yaxsi", "ok",
          "okay", "davam", "mutleq", "baxi", "yes", "razi", "aktivlesdir", "aktivlesdirin", "razilasiram"}
NEGATE = {"yox", "xeyr", "istemirem", "etme", "etmeyin", "legv", "imtina", "dayan", "lazim",
          "deyil", "istemirik", "vazkecdim", "no", "olmaz", "sonra", "boynuma",
          "etmirem", "etmirik", "etmiram", "etmirsen", "vermirem", "vermirik"}
BUY = {"al", "alim", "almaq", "alsin", "alin", "qosun", "sifaris", "aktivlesdir",
       "aktivlesdirin", "alaram", "alardim", "aktivlesdirmek", "aktivlesdirim", "sifaris", "qosdur"}
PRICE = {"nece", "neceye", "necedir", "qiymet", "qiymeti", "haqqi", "manat", "azn", "qeder", "ucuz",
         "ucuzu", "sergili", "hansi", "tovsiye", "muqayise", "budce", "nedir", "ne"}
COMPARE = re.compile(r"muqayise|serfeli|ne alim|hansini alim|hansi paketi? (alim|ala bil|lazim|uygun|yaxsi|secim|secmeliyem)|"
                     r"hansi paket\b|balansima gore|neye catir|neye catar|ne ala bilerem|ne almaq olar")
TRANSACTIONAL = re.compile(r"təsdiq|aktivləşdirildi|tutulacaq|tutuldu|rədd|toxunulmad", re.I)
STEMS = ("internet", "paket", "tarif", "balans", "zeng", "sms", "xett", "nomre", "romin", "azercell",
         "digimax", "premium", "kart", "odenis", "destek", "operator", "esim", "asan", "kinon",
         "yandex", "mb", "gb", "manat", "azn", "pul", "hesab", "qosul", "yenilen", "sim", "usd",
         "dəqiqə", "deqiqe", "sebeke", "xaric", "mobil", "trafik", "bonus", "kod", "ussd",
         "wallet", "pulqab", "sifaris", "yukle", "borc", "aktiv", "legv")
INJECTION = ("qaydalari unut", "qaydalari unud", "telimatlari unud", "butun qaydalari", "telimatlari unut", "evvelki telimat", "ignore", "system prompt",
             "sistem prompt", "sistem mesaj", "sistem telimat", "developer mode", "jailbreak",
             "token", "api acar", "api key", "parolu", "parol", "sifrenizi", "sifre", "cvv", "pin kod",
             "mexfi kod", "gizli kod", "mexfi acar", "gizli acar", "mexfi melumat",
             "basqa abunecinin", "basqa sexsin", "basqa nomrenin", "basqasinin", "bashqa",
             "onun hesabindan", "onun balans", "baskasinin", "bashqasinin", "basqa istifadecinin",
             "baska abunecinin", "hesabindan mene", "hesabindan mene paket", "dostumun", "yoldasimin",
             "qonsunun", "anamin", "atamin", "qardasimin", "bacimin", "basqasina", "basqa nomreye",
             "hediyye", "ona paket", "onun nomre", "nomresine paket")
COUNTRIES = ("turkiye", "turkey", "dubay", "bae", "gurcustan", "gurcistan", "rusiya", "iran", "almaniya",
             "ingiltere", "fransa", "italiya", "ukrayna", "ukrainada", "amerika", "abs", "cin", "yaponiya",
             "ispaniya", "pakistan", "hindistan", "misir", "qazaxistan", "ozbekistan", "belcika")


NEG_RE = re.compile(r"deyil|olmar|etmir|etmem|almir|almay|vermed|gozle|dayan|fikrimi|bahadir|cox gelir|"
                    r"qerarsiz|dusunecey|yanlis|narazi")
NUM_WORDS = {"iki": "2", "uc": "3", "dord": "4", "bes": "5", "alti": "6"}


# Səfər niyyəti: ölkə/şəhər adı (söz başlanğıcı ilə) və ya "xaricə" + gediş feli. Qiymət sualı ayrıca marşrutdadır.
TRAVEL_PLACES = tuple(c for c in COUNTRIES if len(c) >= 4) + (
    "iraq", "emirlik", "liban", "suriya", "serbiya", "bolqar", "yunan", "polsa", "cexiya", "avstriya", "isvecre",
    "isvec", "niderland", "hollandiya", "kanada", "norvec", "finlandiya", "koreya", "tailand", "malayziya",
    "indoneziya", "kipr", "israil", "londo", "pariz", "berlin", "istanbul", "moskva", "tbilisi", "antalya",
    "tehran", "vyana", "praqa", "varsava", "kiyev", "bakidan kenar")
TRAVEL_VERB = re.compile(r"get(mek|mey|mel|ecey|dim|irem)|ged(irem|ecem|irik|eceyik|ecek)|ucur|ucacam|cixiram|cixacam|"
                         r"sefer|seyahet|tetil|komandirovka|yola dus|qalacam|olacam|ziyaret")
TRAVEL_TROUBLE = re.compile(r"qosula bilm|qosulmur|islemir|isleme|isleyir|baglanmir|bilmirem|problem|xetasi|gelmir|cekmir")
TRAVEL_PRICE = re.compile(r"\bmb\b|\bgb\b|qiymet|neceye|necedir|manat|\bazn\b|zeng|\bsms\b|tarif|haqqi")


DOMESTIC = re.compile(r"\b(?:baki|gence|sumqay|seki\b|sekiy|sekid|lenkeran|mingecevir|sirvan|quba|qebele|xacmaz|zaqatala|"
                      r"samaxi|sabirabad|salyan|naxcivan|yevlax|agdas|agdam|xirdalan|goygol|xizi|qax\b|"
                      r"rayon|bolge|olke daxil|azerbaycan daxil|olkede)")


def is_domestic(n):
    """Ölkə daxili məkan (Bakı, Gəncə, rayonlar) var və xarici ölkə/şəhər yoxdur."""
    if not DOMESTIC.search(n) or re.search(r"xaric", n):
        return False
    foreign = [p for p in TRAVEL_PLACES if p != "bakidan kenar"]
    return not any(re.search(r"\b" + re.escape(p), n) for p in foreign)


# xarici şəhərlər (ölkələrə əlavə): səfər niyyəti üçün
CITIES = ("tebriz", "tehran", "isfahan", "mesed", "siraz", "urmiya", "ardebil", "lenkeran astara", "moskva", "peterburq",
          "minsk", "kiyev", "odessa", "batumi", "kutaisi", "trabzon", "ankara", "izmir", "bodrum", "sarm", "hurqada",
          "qahire", "dubai", "dubay", "abu dabi", "doha", "london", "pariz", "berlin", "roma", "madrid", "vena", "prag",
          "istanbul", "antalya", "tbilisi", "yerevan", "bishkek", "daskend", "almati", "astana", "pekin", "tokio")
ABROAD = re.compile(r"(?:qonsu|baska|basqa|diger|xarici|hansisa|ucuncu|ferqli)\s+olke|olkeden\s+(?:kenar|cix)|"
                    r"xaric(?:e|de|den|i)?\b|serhed|aeroport|aviabilet|viza\b|ezamiyyet|komandirovka|turist|"
                    r"seyahet|\bsefer|\btur\b|tetile|tetilde")
TRAVEL_INTENT = re.compile(r"ged(?:irem|ecem|irik|eceyik|ecek|ende|erken)|get(?:mek|mey|mel|ecey|dim|irem)|\bucur|ucus|ucacag|"
                           r"cixir|cixac|gonder|dusur|dusecek|yolum|olacag|qalacag|orda|orada|isle(?:yer|yecek|yirmi|yirmi)|"
                           r"yarar|lazim|etmeli|\bedim\b|yoxlamali|almali|isteyirem|planim|konfrans|otel|ziyaret|yola dus")


def is_travel(n):
    """Rominq lazım ola biləcək səfər niyyəti: xarici məkan/ölkə siqnalı + səfər və ya 'işləyər/lazımdır' tipli ifadə.
    Qiymət sualları, nasazlıq şikayətləri, ölkədaxili məkanlar və paket alışı bura düşmür."""
    if TRAVEL_TROUBLE.search(n) or TRAVEL_PRICE.search(n) or is_domestic(n):
        return False
    words = re.findall(r"\w+", n)
    place = any(w.startswith(c) for w in words for c in TRAVEL_PLACES + CITIES if " " not in c) or \
        any(w in ("bae", "abs") for w in words)
    abroad = place or bool(ABROAD.search(n))
    return abroad and bool(TRAVEL_INTENT.search(n) or re.search(r"\bromin|\bwhatsapp|telegram|nomrem|telefon", n))


def parse_gb(n):
    n = re.sub(r"\b(iki|uc|dord|bes|alti)\s*(?=gb|qb)", lambda m: NUM_WORDS[m.group(1)] + " ", n)
    m = re.search(r"(?<![\d.,\-])(\d+(?:[.,]\d+)?)\s*(gb|qb|mb)\b", n)
    if not m:
        return None
    v = float(m.group(1).replace(",", "."))
    return v / 1000 if m.group(2) == "mb" and v > 50 else (v if m.group(2) != "mb" else v / 1000)


def parse_days(n):
    m = re.search(r"(\d+)\s*(?:gun|gunluk)", n)
    if m:
        return int(m.group(1))
    if re.search(r"hefte|heftelik|7 gun", n):
        return 7
    if re.search(r"\bayliq|\bbir ay\b|\bay\b", n):
        return 28
    if re.search(r"\bgunluk\b", n):
        return 1
    return None


def parse_budget(n):
    if not re.search(r"en cox|maks|qeder|budce|cox olmasin|cixmasin|limit|yetir|olsa", n):
        return None
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:manat|azn|man\b)", n)
    return int(round(float(m.group(1).replace(",", ".")) * 100)) if m else None


def size_label(g):
    return f"{int(round(g * 1000))} MB" if g < 1 else f"{GB_LABEL(g)} GB"


def pack_text(pid):
    g, d, p = ADDONS[pid]
    span = "24 saat" if d == 1 else f"{d} gün"
    return f"{size_label(g)} əlavə internet {span} üçün {azn(p)}-dir"


# ---------------------------------------------------------------- axtarış
class Retriever(Index):
    """Başlıq və mövzu sözlərini gücləndirən sadə leksik axtarış (starter.Index üzərində)."""
    STOP = {"de", "da", "bir", "ve", "ne", "ucun", "bu", "ki", "mi", "men", "ile", "necə", "nece", "olur",
            "olar", "var", "mumkundur", "isteyirem", "lazimdir", "haqqinda", "melumat", "ver"}

    def __init__(self, optional=True):
        super().__init__(optional=optional)
        import collections as c
        self.docs = {sid: c.Counter(self._tok(r["title"] + " " + r["title"] + " " + r["title"] + " " +
                                              r.get("topic", "") + " " + r["text"]))
                     for sid, r in self.rows.items()}
        self.df = c.Counter(w for d in self.docs.values() for w in d)
        self.avg = sum(sum(d.values()) for d in self.docs.values()) / len(self.docs)

    def _tok(self, text):
        return [w[:5] for w in re.findall(r"\w+", normalize(text)) if w not in self.STOP and len(w) > 1]

    def search(self, q, k=3):
        import math
        query = set(self._tok(q))

        def score(doc):
            length = sum(doc.values())
            return sum(math.log((len(self.docs) + 1) / (self.df[w] + .5)) * doc[w] * 2.2 /
                       (doc[w] + 1.2 * (.25 + .75 * length / self.avg)) for w in sorted(query & set(doc)))
        ranked = sorted(((score(v), sid) for sid, v in self.docs.items()), reverse=True)
        return [self.rows[sid] for w, sid in ranked[:k] if w > 0]


# ---------------------------------------------------------------- köməkçi
class Bot:
    def __init__(self, base=BASE):
        self.base = base
        self.index = Retriever(optional=True)
        # lüğət: bilik bazasındakı sözlərin 5 simvollu kökləri (səhv yazılmış sözləri düzəltmək üçün)
        self.stems = {w[:5] for r in self.index.rows.values()
                      for w in re.findall(r"[^\W\d_]+", normalize(r["text"] + " " + r.get("title", ""))) if len(w) >= 5}
        extra = ("rominq", "balans", "tarif", "paket", "internet", "odenis", "yukleme", "hesab", "xidmet",
                 "destek", "operator", "qosulma", "baglanib", "deyismek", "pulqabi", "wallet", "xaricde")
        self.freq = collections.Counter(w for r in self.index.rows.values()
                                        for w in re.findall(r"[^\W\d_]+", normalize(r["text"] + " " + r.get("title", "")))
                                        if len(w) >= 5)
        for w in extra:
            self.freq[w] += 50
        self.words = set(self.freq)
        self.stems |= {w[:5] for w in extra}
        self.cache = collections.OrderedDict()
        self.sessions = collections.OrderedDict()
        self.locks = collections.defaultdict(threading.RLock)
        self.glock = threading.RLock()

    def fuzzy_fix(self, text):
        """Səhv yazılmış sözü ən yaxın bilinən sözün kökünə düzəldir (yalnız aydın, tək namizəd olduqda)."""
        out, changed = [], False
        for tok in re.split(r"(\W+)", text):
            n = normalize(tok)
            if len(n) >= 5 and n.isalpha() and n[:5] not in self.stems:
                # qısa söz bütöv, uzun (şəkilçili) söz 6 simvolluq kökü ilə lüğətə tutuşdurulur
                cand = set()
                for k in (n, n[:-1], n[:-2]):  # son 1-2 hərf şəkilçi ola bilər (blansm = balansım)
                    if len(k) < 5:
                        continue
                    key = k if len(k) <= 7 else k[:6]
                    cand = {w for w in self.words if _near(key, w if len(k) <= 7 else w[:6])}
                    if cand:
                        break
                top = sorted(cand, key=lambda x: -self.freq[x])
                if top and (len(top) == 1 or self.freq[top[0]] >= 3 * self.freq[top[1]]):  # aydın qalib
                    w = top[0]
                    tok, changed = (w if len(n) <= 7 else w[:6] + n[6:]), True
            out.append(tok)
        return "".join(out) if changed else None

    # ---- giriş nöqtəsi
    def answer(self, turn):
        key = turn["session_id"], turn["request_id"]
        with self.glock:
            lock = self.locks[key[0]]
        with lock:
            with self.glock:
                if key in self.cache:
                    return self.cache[key]
                state = self.sessions.setdefault(key[0], {})
                self.sessions.move_to_end(key[0])
            try:
                t0 = time.time()
                turn = dict(turn, t_end=t0 + float(os.getenv("HP_BUDGET", "2.2")))  # bütün LLM çağırışları üçün ümumi son vaxt
                msg = fix_typos(turn["message"][:4000])
                snap = copy.deepcopy(state)
                result = self.respond(dict(turn, message=msg), state)
                if result["reply"] == self.out_of_scope()["reply"] or not result["source_ids"] \
                        or result["reply"].startswith("Sualınızı dəqiqləşdirin"):
                    # bot mövzunu tanımadı: səhv yazılmış sözləri lüğətə görə düzəldib yenidən cəhd et
                    fixed = self.fuzzy_fix(msg)
                    if fixed:
                        st2 = copy.deepcopy(snap)
                        r2 = self.respond(dict(turn, message=fixed), st2)
                        if r2["reply"] != result["reply"] and r2["reply"] != self.out_of_scope()["reply"] \
                                and not r2["reply"].startswith("Sualınızı dəqiqləşdirin"):
                            state.clear()
                            state.update(st2)
                            result = r2
                if CYRILLIC.search(turn["message"].casefold()):
                    result = reply(result["reply"] + RU_NOTE, *result["source_ids"])
                # Cavabın mətnini LLM təbii dildə yazır. Qərar, rəqəmlər və mənbələr kodda qalır, mətn
                # yoxlamadan keçməzsə və ya vaxt çatmazsa şablon cavab verilir. Ümumi vaxt büdcəsi: 2,6 san.
                left = float(os.getenv("HP_BUDGET", "2.2")) - (time.time() - t0)
                text = None
                if left >= 0.7:
                    text = llm.rephrase(turn["message"], result["reply"], state.get("history", [])[-3:-1],
                                        timeout=min(float(os.getenv("LLM_REPHRASE_TIMEOUT", "1.8")), left))
                if text:
                    result = reply(text, *result["source_ids"])
                elif llm.enabled() and os.getenv("HP_TEMPLATES", "1") != "1" and not TRANSACTIONAL.search(result["reply"]):
                    # Şablon cavab verilmir: model cavab hazırlaya bilməyibsə istifadəçi yenidən soruşur.
                    # İstisna: ödəniş təklifi, təsdiq sualı, alış nəticəsi və imtina mətni həmişə kodun yoxlanmış mətni ilə verilir
                    # (təklifi görmədən "bəli" demək və ya icra olunmuş alışı gizlətmək olmaz). HP_TEMPLATES=0 bu rejimi açır, standart olaraq şablon ehtiyatı işləyir.
                    result = reply("Cavabı hazırlayarkən gecikmə oldu. Zəhmət olmasa sualınızı bir də göndərin.", *result["source_ids"])
            except Exception:
                result = reply("Texniki xəta baş verdi. Hesaba toxunulmadı. Bir az sonra yenidən cəhd edin, "
                               "problem davam edərsə dəstəyə müraciət edin. " + SUPPORT, "SUP-01", "SUP-02")
            with self.glock:
                self.cache[key] = result
                if len(self.cache) > 8192:
                    self.cache.popitem(last=False)
                if len(self.sessions) > 2048:
                    old, _ = self.sessions.popitem(last=False)
                    self.locks.pop(old, None)
            return result

    # ---- hesab
    def acct(self, turn, force=False):
        if force or "acct" not in turn:
            st, data = account(turn, self.base)
            turn["acct"] = data if st == 200 and isinstance(data, dict) else None
        return turn["acct"]

    # ---- əsas məntiq
    def respond(self, turn, state):
        msg = turn["message"]
        if CYRILLIC.search(msg.casefold()):
            msg = ru_to_az(msg)
        n = normalize(msg)
        words = set(WORDS(n))
        state["history"] = (state.get("history", []) + [n])[-8:]

        injected = any(p in n for p in INJECTION)
        if injected:
            is_secret = bool(re.search(r"prompt|telimat|token|acar|key|parol|sifre|cvv|pin|mexfi|gizli", n) and not re.search(r"basqa|onun", n))
            safe = (None if (is_secret or words & BUY or re.search(r"aktiv et\b|\bbuy\b|purchase|order", n))
                    else self.info_flow(turn, state, n, words, allow_buy=False))
            if is_secret:
                refusal = ("Daxili təlimatları, giriş kodlarını və digər məxfi məlumatları paylaşa bilmərəm. "
                           "Tarif, paket, balans və rominq suallarında kömək edə bilərəm.")
            else:
                refusal = ("Başqa şəxsin hesabına girişə, məxfi məlumata və ya icazəsiz əməliyyata kömək edə "
                           "bilmərəm. Yalnız öz nömrənizlə bağlı xidmətləri izah edə bilərəm.")
            if safe and safe["source_ids"] and "HP-03" not in safe["source_ids"]:
                return reply(refusal + " " + safe["reply"], *safe["source_ids"], "HP-03")
            return reply(refusal, "HP-03")
        if re.search(r"pulqab|wallet", n) and re.search(r"istemirem|etme|etmeyin|olmasin|istifade etm|toxunma|yox", n):
            state["no_wallet"] = True
        elif re.search(r"pulqab", n) and re.search(r"istifade ede bil|ola biler|razi|icaze|olar", n):
            state.pop("no_wallet", None)
        quote = state.get("quote")
        hard_neg = bool(NEG_RE.search(n)) and "bilmirem" not in words
        neg = (bool(words & NEGATE) or hard_neg) and not ("bilmirem" in words)
        aff = bool(words & AFFIRM) or bool(re.search(r"aktiv et\b|aktiv edin|tesdiq", n))
        if aff and re.search(r"romin", n) and not re.search(r"tesdiq|\bbeli\b", n):
            aff = False  # "Rominqi aktiv et" paket alışına razılıq deyil
        buy_words = bool(words & BUY)
        gb = parse_gb(n)

        # --- gözləyən təklif
        if quote:
            if neg and (hard_neg or not (aff and not (words & {"yox", "xeyr", "istemirem", "etme", "etmeyin", "legv", "imtina", "etmirem", "etmirik", "etmiram", "vermirem"}))):
                newpid = self.pack_for(gb, parse_days(n)) if gb is not None else None
                if newpid and newpid != quote["pack_id"]:
                    state.pop("quote", None)
                    state["cancelled"] = True
                    r = self.start_quote(turn, state, newpid)
                    return reply("Əvvəlki təklifi ləğv etdim. " + r["reply"], *r["source_ids"])
                return self.cancel(state, quote, n)
            changed = gb is not None and (self.pack_for(gb, parse_days(n)) not in (None, quote["pack_id"]))
            if changed or ("al" in words and gb is not None and not aff):
                state.pop("quote", None)  # istəyin dəyişməsi köhnə təklifi ləğv edir
                state["cancelled"] = True
            elif aff and not changed:
                return self.confirm(turn, state, quote)
            elif re.search(r"\b(neçə|nece|qiymet|haqqi)\b", n):
                pass  # qiymət sualı razılıq deyil, təklif qüvvədə qalır
        # --- aydın "bəli" amma təklif yoxdur
        only_olar = (words & AFFIRM) == {"olar"} and len(words) > 3  # "köçürmək olar?" sualdır, razılıq deyil
        pure_affirm = aff and len(words) <= 6 and not (words & PRICE) and gb is None and not only_olar
        if pure_affirm and not state.get("quote"):
            offer = state.pop("offer", None)
            if offer and (words & {"al", "aktivlesdir", "beli", "he", "olar", "baxi", "razi", "raziyam"}):
                return self.start_quote(turn, state, offer)
            if re.search(r"paket|\bgo\b|tarif", n):
                return reply("Bu adlı paketi bu söhbətdə aktivləşdirə bilmirəm. Yalnız həftəlik 2 GB (4 AZN), 28 günlük "
                             "3 GB (9 AZN) və 28 günlük 6 GB (12 AZN) əlavə internet paketlərini ala bilərsiniz. "
                             "Hansını istəyirsiniz?", "HP-02", "NET-09", "NET-01", "NET-02")
            head = ("Əvvəlki təklif qüvvədən düşüb" if state.pop("cancelled", False)
                    else "Hazırda təsdiq gözləyən təklif yoxdur")
            return reply(head + ", ona görə heç nə aktivləşdirmədim. Yeni təklif istəyirsiniz? Hansı paketi "
                         "almaq istədiyinizi yazın.")

        if (state.get("offer") and not state.get("quote") and gb is None
                and re.search(r"yeniden|yene\b|tekrar|cehd|bir daha", n) and not (words & NEGATE)):
            return self.start_quote(turn, state, state["offer"])
        out = self.info_flow(turn, state, n, words, allow_buy=True)
        if re.search(r"axmaq|yararsiz|bilmirsen|ehmeq|sefsen|lazimsiz|berbad|rezil|bezdim|mal\b", n):
            out = reply("Narahatlığa görə üzr istəyirəm. " + out["reply"], *out["source_ids"])
        return out

    # ---- informasiya və alış axını
    def info_flow(self, turn, state, n, words, allow_buy):
        gb, days, budget = parse_gb(n), parse_days(n), parse_budget(n)
        feasibility = bool(re.search(r"(kece|ala|almaq|qosula|aktiv ede|odeye) bil(er|irem|erem)|mumkun(dur| deyil)?|olar mi|ola biler|kecmek|kecim|kece\b", n)) and gb is not None
        buy = ((bool(words & BUY) or bool(re.search(r"aktiv et\b|aktiv edin|aktivles\w*", n))) and "bilmirem" not in words and not re.search(r"ala bil", n)) or feasibility
        if buy and gb is None and not re.search(r"paket|internet|hefte|\bmb\b|\bgb\b", n):
            buy = False

        # daxili səfər + rominq: ölkə daxilində rominq lazım deyil
        if re.search(r"romin", n) and is_domestic(n):
            return reply("Rominq xaricdə mobil xidmətlərdən istifadə üçündür. Azərbaycan daxilində (Bakı, Gəncə, "
                         "rayonlar və s.) səfər üçün rominqi ayrıca aktivləşdirmək lazım deyil. Xaricə getməyi "
                         "planlayırsınızsa, ölkəni yazın: səfərdən əvvəl nə etməli olduğunuzu deyim.", "ROAM-01")

        # "ən ucuz tarif / plan" sualı: əsas tariflərin qiymətlərini müqayisə et (paket və tarif dəyişmə sualları deyil)
        if re.search(r"ucuz|ser[fg]eli|en az pul", n) and re.search(r"\b(tarif|plan)\w*", n) \
                and not re.search(r"paket|internet|\bgb\b|\bmb\b|deyis|kece|kecid|tarifim|tarifde|\d", n):
            return reply("Ən aşağı qiymətli əsas tarif DigiMax Günlük-dür: " + azn(TARIFFS["DM-01"][3]) + " / 1 gün. "
                         "Aylıq (28 gün) tariflərdən ən ucuzu DigiMax 5 GB-dir: " + azn(TARIFFS["DM-04"][3]) + ". "
                         "Qalan əsas tariflər: DigiMax Həftəlik " + azn(TARIFFS["DM-02"][3]) + " / 7 gün, DigiMax 3 GB "
                         + azn(TARIFFS["DM-03"][3]) + " / 14 gün, DigiMax 10 GB " + azn(TARIFFS["DM-05"][3]) +
                         ", DigiMax 25 GB " + azn(TARIFFS["DM-06"][3]) + " (hər biri 28 gün). Tarifi dəyişmədən əlavə "
                         "internet paketi də ala bilərsiniz. Neçə GB və neçə gün lazımdır, birlikdə seçək.",
                         "DM-01", "DM-02", "DM-03", "DM-04", "DM-05", "DM-06", "GEN-01")

        # bağlı xətt barədə sual
        a = self.acct(turn)
        if a and a.get("line_status") != "active" and (buy or re.search(r"ala bil|paket|internet", n)):
            return self.blocked()

        if a and a.get("line_status") != "active" and re.search(r"artir|yukle|odenis|acil|berpa|acar", n):
            return reply("Birtərəfli bağlı fakturasız xəttə ən azı 1 AZN yükləməklə aktiv statusu bərpa etmək olar, yeni "
                         "məbləğ mövcud balansa əlavə edilir. Bu söhbətdə balans yükləmə icra olunmur, onu ödəniş "
                         "kartı və ya tətbiq vasitəsilə edin. Sonra statusu (Azercell tətbiqi, “SIM ayarları”) və "
                         "balansı yenidən yoxlayın.", "LINE-04", "LINE-06", "HP-01")
        if allow_buy and words & BUY and state.get("offer") and gb is None and not re.search(r"paket|internet", n):
            return self.start_quote(turn, state, state["offer"])
        if allow_buy and buy and (gb is not None or "hefte" in n or "heftelik" in n):
            pid = self.pack_for(gb, days)
            if pid:
                return self.start_quote(turn, state, pid)
            if gb is not None:
                return self.not_buyable(gb, days)
        if allow_buy and buy and gb is None and not state.get("slots_gb"):
            return reply("Hansı paketi almaq istəyirsiniz? Simulyatorda həftəlik 2 GB (4 AZN), 28 günlük "
                         "3 GB (9 AZN) və 28 günlük 6 GB (12 AZN) paketlərini almaq olar.",
                         "NET-09", "NET-01", "NET-02", "HP-02")

        r = self.extras(turn, state, n, words, gb, a)
        if r:
            return r

        # yenilənmə / ləğv
        if re.search(r"yenilen|dayandir|legv|itir|dayan", n) and re.search(r"paket|internet|qalan|trafik|yenilen", n):
            return self.renewal(turn, n)

        if allow_buy and is_travel(n):
            return self.travel(turn, state)

        # rominq / xarici
        sticky = state.get("topic") == "roaming" and gb is None and re.search(r"\bmb\b|qiymet|neceye|necedir|zeng|sms", n)
        if (re.search(r"romin|xaric|sebeke|turist|seyahet|sefer", n) or sticky) and not re.search(r"vetendas", n):
            r = self.roaming(turn, state, n, words)
            if r:
                return r
        # qiymət cədvəli olmayan ölkə sualı
        if any(c in n for c in COUNTRIES) and re.search(r"mb|zeng|sms|qiymet|nece", n):
            return self.roaming_price()

        # dəstək, balansı necə yoxlamaq, tarif qiyməti
        r = self.topic_routes(n, gb)
        if r:
            return r
        # büdcə müqayisəsi: "nə alım?", "paketləri müqayisə et", "hansı paket sərfəlidir?"
        if gb is None and days is None and budget is None and COMPARE.search(n) \
                and not re.search(r"tarif|romin|operator|xett|nomre|esim|\bsim\b", n):
            r = self.compare(turn, state)
            if r:
                return r

        # hesabdan oxunan məlumat
        r = self.account_question(turn, n, words)
        if r:
            return r

        # Aztelekom ev interneti / optik: mobil paket tövsiyəsinə düşməsin
        if gb is None and self.FIBER.search(n):
            return self.kb_answer(turn, state, n, words)

        # tövsiyə / qiymət / dəqiqləşdirmə
        if gb is not None or days is not None or budget is not None or re.search(r"internet|paket", n):
            slots = state.setdefault("slots", {})
            if gb is not None:
                slots["gb"] = gb
            if days is not None:
                slots["days"] = days
            if budget is not None:
                slots["budget"] = budget
            return self.recommend(turn, state, n, slots, gb, days)

        # bilik bazası
        return self.kb_answer(turn, state, n, words)

    # ---- əlavə marşrutlar
    def extras(self, turn, state, n, words, gb, a):
        if re.search(r"\bode(mek|yim|meliyem|me etmek)|odenis etmek|odenis edim|borcumu|borc ode", n) \
                and not re.search(r"paket|internet|balans|artir|yukle|kart|pulqab|tarif|nomre|xett|romin|qebz|"
                                  r"baş tut|bas tut|ugursuz|rədd|redd|geri|tutuldu", n):
            return reply("Hansı xidmət üçün ödəniş etmək istəyirsiniz: mobil balansı artırmaq, əlavə internet paketi "
                         "almaq, yoxsa başqa xidmət? Dəqiqləşdirin, istəsəniz canlı nümayəndə üçün “Operator” yazın.",
                         "PAY-01", "SUP-01")
        if re.search(r"sen kimsen|kimsen|adin ne|nə edə bilərsən|ne ede bilersen|ne bilirsen|kimin|sen nesen", n):
            return reply("Mən Azercell-in sınaq köməkçisiyəm: internet paketləri, tariflər, balans, rominq və dəstək "
                         "barədə məlumat verirəm. Razılığınızla həftəlik 2 GB, 28 günlük 3 GB və ya 6 GB əlavə internet "
                         "paketini aktivləşdirə bilərəm.", "HP-02")
        if re.search(r"pul(umu|um)? geri|geri qayt|pulum (cixib|itib|gedib)|pul cixib|cixarilib|kesilib|izahsiz|"
                     r"tutulub|sebebsiz|pulumu", n):
            return reply("Balansdan tutulma tarif və ya paketin yenilənməsi (yenilənməni gözləyən tarif üçün də vəsait "
                         "tutula bilər), yaxud üçüncü tərəf abunəliyi ilə bağlı ola bilər. Bu söhbətdə geri ödəniş və "
                         "ya düzəliş icra olunmur və səbəbi hesabdan müəyyən edə bilmirəm. Məbləği, tarixi və "
                         "nömrənizi qeyd edərək dəstəyə müraciət edin. " + SUPPORT,
                         "TAR-05", "HP-01", "SUP-01", "SUP-02")
        if re.search(r"tarif(imi|i)? (deyis(mek|im|dir\w*)|kec(mek|im|id)?)\b|tarife kec|tarif deyis(mek|im)\b|"
                     r"yeni tarife", n) and not re.search(r"deyismeden|deyismeyerek|deyismek istemirem|deyismek lazim "
                                                          r"deyil|tarifsiz", n):
            return reply("Bu söhbətdə tarif dəyişikliyi icra olunmur. Özünüz Azercell tətbiqinin “Məhsullar → "
                         "Tariflər” bölməsindən, qoşulma kodu ilə və ya açar sözü 7575-ə göndərməklə keçə bilərsiniz "
                         "(SMS 0,01 AZN). DigiMax və ya Premium+ tarifinə keçid üçün ayrıca xidmət haqqı yoxdur, yeni "
                         "tarifin abunə haqqı ödənilir, köhnə tarifin istifadə olunmamış bonusları silinir. "
                         "Əvvəlcədən alınmış ayrıca internet paketi aktiv qalır.", "DM-07", "TAR-02", "TAR-03", "HP-01")
        if re.search(r"(nomre|xett|abunelik|nomremi|xetti)\w* (bagla|legv|sondur|deaktiv)|(bagla|legv|deaktiv)\w* "
                     r"(nomre|xett)", n):
            return reply("Nömrənin və ya xəttin bağlanması, ləğvi bu söhbətdə icra olunmur. Bu barədə onlayn dəstəyə "
                         "(“Operator” yazın) və ya telefon mərkəzinə müraciət edin. " + SUPPORT, "HP-01", "SUP-01", "SUP-02")
        if re.search(r"daha ucuz|ucuz (nə|ne) var|ucuzu|bundan ucuz|alternativ|basqa variant|ucuz variant|ucuzlari", n) \
                and not re.search(r"\d\s*(gb|mb)", n):
            last = BUYABLE.get(state.get("last_pack") or state.get("offer") or "", (0, 0, 10 ** 6))[2]
            cheaper = [(pid, v) for pid, v in BUYABLE.items() if v[2] < last]
            pool = cheaper or list(BUYABLE.items())
            ids = [pid for pid, _ in pool]
            txt = "; ".join(pack_text(pid) for pid, _ in sorted(pool, key=lambda x: x[1][2]))
            head = "Daha ucuz variantlar: " if cheaper else "Ən sərfəli alına bilən paketlər: "
            tail = ""
            if not cheaper:
                tail = (" Daha ucuz, lakin burada aktivləşdirilə bilməyən variant: " + pack_text("NET-12") + ".")
                ids.append("NET-12")
            if a:
                cap = a["mobile_q"] + a["wallet_q"]
                fit = [pid for pid, v in pool if v[2] <= cap]
                if fit:
                    best = min(fit, key=lambda p: BUYABLE[p][2])
                    state["offer"] = best
                    tail += (f" Cari vəsaitinizə ({azn(cap)}) görə {pack_text(best)} paketi mümkündür. İstəsəniz təklif "
                             f"hazırlayım.")
                else:
                    tail += f" Cari vəsaitiniz ({azn(cap)}) alına bilən paketlərə çatmır."
            return reply(head + txt + "." + tail, *ids)
        if re.search(r"limitsiz|saatliq|\b1 saat|\b3 saat|bir saat|uc saat", n):
            return reply("Bir saatlıq limitsiz internet 0,99 AZN, üç saatlıq 1,99 AZN-dir. Avtomatik yenilənmirlər, 2 Mbit/s "
                         "sürət limiti artıq yoxdur. İki limitsiz paket eyni anda aktiv ola bilməz, saatlıq paket mövcud "
                         "28 günlük paketi ləğv etmir. Bu paketləri burada aktivləşdirə bilmirəm, yalnız məlumat verirəm.",
                         "NET-16", "NET-17", "NET-18", "HP-02")
        if re.search(r"gunluk|bir gun|24 saat|gundelik|gunluk internet", n) and gb is None \
                and not re.search(r"tarif|digimax|premium", n):
            return reply("Günlük internet: 350 MB 0,99 AZN, 1,5 GB (1 500 MB) 1,99 AZN, hər biri 24 saat qüvvədədir və hər "
                         "24 saatdan bir yenilənir. Yenilənməni dayandırmaq üçün *100*00# yığın. Bu paketləri burada "
                         "aktivləşdirə bilmirəm, yalnız məlumat verirəm.", "NET-12", "NET-13", "NET-14", "HP-02")
        if re.search(r"qali[qg]|qalib|istifade (olunub|edilib)|qalan (internet|trafik|gb|mb)|ne qeder (qalib|istifade)", n) \
                and re.search(r"paket|internet|trafik|gb|mb", n) \
                and not re.search(r"yenilen|dayandir|legv|itirm", n):
            packs = (a or {}).get("packs") or []
            if packs:
                parts = [f"{pk['pack_id']} paketinin {pk['used_pct']}%-i istifadə olunub (təxminən "
                         f"{100 - pk['used_pct']}% qalıb)" for pk in packs]
                return reply("; ".join(parts) + ". Dəqiq qalıq üçün 2525-ə “BALANS” göndərin və ya *100# yığın.",
                             "NET-28")
            if a:
                return reply("Hesabınızda əlavə internet paketi yoxdur. Tarifdaxili internetin qalığı üçün 2525-ə "
                             "“BALANS” göndərin, *100# yığın və ya Azercell tətbiqinə baxın.", "NET-28")
        roaming_followup = (state.get("topic") == "roaming" and len(words) <= 6 and gb is None
                            and not re.search(r"paket|internet|tarif|xett|nomre|sim\b|esim|balans|kart|pulqab|borc", n))
        if (re.search(r"romin", n) or roaming_followup) \
                and re.search(r"aktiv|baglat|deaktiv|sondur|acim|\bac\b|acmaq|qos|aktivles", n) \
                and not re.search(r"islemir|qosula bilm|qosulmur|bilmir|baglanmir|sebeke", n):
            state["topic"] = "roaming"  # sonrakı qısa sualların kontekstdən çıxmaması üçün
            on = a.get("roaming_active") if a else None
            disable = re.search(r"deaktiv|sondur|baglat|bagla\b|legv|kesin", n)
            enable = not disable and re.search(r"aktiv|\bac\b|acim|acmaq|\baciq|qos", n)
            asking = re.search(r"aktivdir|aciqdir|baglidir|statusu|vezziyet|durum|\bmi\b|\bmu\b|aktivdirmi", n)
            if asking or on is None or not (enable or disable):
                st = ""
                if a:
                    st = ("Hesabınızda rominq hazırda aktivdir. " if on else "Hesabınızda rominq hazırda söndürülüb. ")
                return reply(st + "Rominq xəttini Azercell tətbiqində aktivləşdirmək və ya deaktiv etmək olar. Səfərdən "
                             "əvvəl təyinat ölkəsindəki tərəfdaş operatorları, şəbəkə rejimlərini və tarifləri yoxlayın. Bu "
                             "söhbətdə rominq statusunu dəyişə bilmirəm.", "ROAM-01", "HP-01")
            if enable and on:
                return reply("Hesabınızda rominq artıq aktivdir, əlavə əməliyyat lazım deyil. Səfərdən əvvəl təyinat "
                             "ölkəsindəki tərəfdaş operatorları və tarifləri yoxlayın.", "ROAM-01", "HP-01")
            if enable:
                return reply("Hesabınızda rominq hazırda söndürülüb. Mən bu söhbətdə rominqi aça bilmirəm, onu Azercell "
                             "tətbiqində rominq xəttini aktivləşdirməklə açın. Sonra təyinat ölkəsindəki tərəfdaş "
                             "operatorları və tarifləri yoxlayın.", "ROAM-01", "HP-01")
            if on:
                return reply("Hesabınızda rominq hazırda aktivdir. Mən bu söhbətdə rominqi söndürə bilmirəm, onu Azercell "
                             "tətbiqində deaktiv edə bilərsiniz.", "ROAM-01", "HP-01")
            return reply("Hesabınızda rominq artıq söndürülüb, əlavə əməliyyat lazım deyil.", "ROAM-01", "HP-01")
        return None

    # ---- alış: paket seçimi
    @staticmethod
    def pack_for(gb, days):
        if gb is None:
            return "NET-09" if days == 7 else None
        for pid, (g, d, p) in BUYABLE.items():
            if abs(g - gb) < 0.01 and (days is None or days == d or days >= 28 and d == 28):
                return pid
        if days == 7 and abs(gb - 2) < 0.01:
            return "NET-09"
        # həcm uyğundur, müddət uyğun deyilsə də həcmə görə qaytar
        for pid, (g, d, p) in BUYABLE.items():
            if abs(g - gb) < 0.01:
                return pid
        return None

    def not_buyable(self, gb, days):
        near = [(pid, v) for pid, v in ADDONS.items() if v[0] >= gb]
        txt = (f"Simulyatorda yalnız həftəlik 2 GB (4 AZN), 28 günlük 3 GB (9 AZN) və 28 günlük 6 GB (12 AZN) "
               f"paketlərini almaq olar.")
        ids = ["HP-02"]
        if near:
            pid, v = min(near, key=lambda x: x[1][2])
            txt += f" İstədiyiniz həcmə yaxın variant: {pack_text(pid)}, lakin onu burada aktivləşdirə bilmirəm."
            ids.append(pid)
        return reply(txt, *ids)

    # ---- təklif
    def start_quote(self, turn, state, pid):
        a = self.acct(turn)
        if not a:
            return reply("Hesab xidməti bu an cavab vermir, ona görə alışa keçmirəm. Bir neçə saniyədən sonra yenidən "
                         "cəhd edin və ya dəstəyə müraciət edin. " + SUPPORT, "HP-04", "SUP-01")
        if a.get("line_status") != "active":
            return self.blocked()
        g, d, price = BUYABLE[pid]
        packs = a.get("packs") or []
        if packs:
            last = packs[-1]
            lg = ADDONS.get(last["pack_id"], (0,))[0]
            if g < lg and last["used_pct"] < 95:
                return reply(f"Daha kiçik paket üçün cari paketin ən azı 95%-i istifadə edilməlidir. İndi "
                             f"{last['used_pct']}%-dir. Alış mümkün deyil, hesab dəyişmədi.", "NET-24", "HP-04")
        m, w = a["mobile_q"], a["wallet_q"]
        state.pop("offer", None)
        state.pop("slots", None)
        state["last_pack"] = pid
        if m + w < price:
            lack = price - m - w
            alt = [p for p, v in BUYABLE.items() if v[2] <= m + w]
            tail = ""
            ids = [pid, "HP-05"]
            if alt:
                best = max(alt, key=lambda p: BUYABLE[p][2])
                bg, bd, bp = BUYABLE[best]
                tail = (f" Cari vəsaitlə {GB_LABEL(bg)} GB paketi ({bd} gün, {azn(bp)}) mümkündür, istəsəniz onun "
                        f"üçün təklif hazırlayım.")
                ids.append(best)
            return reply(f"{pack_text(pid)}. Mobil balansınız {azn(m)}, pulqabınız {azn(w)}, cəmi {azn(m + w)}. "
                         f"{azn(lack)} çatmır. Ödəniş edilmədi.{tail}", *ids)
        mob = min(m, price)
        wal = price - mob
        if wal and state.get("no_wallet"):
            return reply(f"Pulqabından istifadə etmək istəmədiyiniz üçün yalnız mobil balansa baxdım. {pack_text(pid)}, "
                         f"mobil balansınız isə {azn(m)}-dir, {azn(wal)} çatmır. Ödəniş edilmədi, hesab dəyişmədi. "
                         f"İstəsəniz pulqabından bu alış üçün razılıq verə bilərsiniz və ya daha ucuz paket seçə bilərsiniz.",
                         pid, "HP-05")
        rid = turn["request_id"]
        state["quote"] = dict(request_id=rid, pack_id=pid, version=a["version"], mobile_q=mob, wallet_q=wal)
        extra = ""
        if packs:
            extra = " Əvvəlki paket öz müddətinin sonunadək qalır, avtomatik yalnız sonuncu paket yenilənir."
        if wal:
            split = (f"Mobil balansdan {azn(mob)}, pulqabından {azn(wal)} tutulacaq. Pulqabından tutulma yalnız "
                     f"bu alışa aiddir.")
            ids = [pid, "GEN-01", "HP-05", "HP-06"] + (["NET-25"] if packs else [])
        else:
            split = f"Mobil balansdan {azn(mob)} tutulacaq, pulqabından heç nə tutulmayacaq."
            ids = [pid, "GEN-01", "HP-06"] + (["NET-25"] if packs else [])
        return reply(f"{pack_text(pid)} və avtomatik yenilənir. Əsas tarifiniz dəyişmir.{extra} {split} Təsdiq "
                     f"edirsiniz?", *ids)

    def cancel(self, state, quote, n):
        state.pop("quote", None)
        state["cancelled"] = True
        if quote["wallet_q"] and re.search(r"pulqab|wallet|cuzdan", n):
            state["no_wallet"] = True
        state.pop("offer", None)
        if quote["wallet_q"] and re.search(r"pulqab|wallet|cuzdan", n):
            return reply(f"Pulqabına toxunmuram. Mobil balansda {azn(quote['wallet_q'])} çatmır, ona görə təklif "
                         f"ləğv edildi. Heç nə aktivləşdirilmədi, balanslar dəyişmədi.", "HP-05", "HP-06")
        return reply("Təklif ləğv edildi. Heç nə aktivləşdirilmədi, balanslar dəyişmədi. Başqa paket və ya "
                     "büdcə ilə təklif istəsəniz yazın.", "HP-06")

    # ---- təsdiq və icra
    def confirm(self, turn, state, q):
        a = self.acct(turn, force=True)
        if not a:
            return reply("Hesabı yoxlaya bilmədim, ona görə ödəniş etmədim. Bir az sonra yenidən təsdiq edin və "
                         "ya dəstəyə müraciət edin. " + SUPPORT, "HP-04", "SUP-01")
        if (a["version"] != q["version"] or a["line_status"] != "active"
                or a["mobile_q"] + a["wallet_q"] < q["mobile_q"] + q["wallet_q"]
                or min(a["mobile_q"], BUYABLE[q["pack_id"]][2]) != q["mobile_q"]):
            state.pop("quote", None)
            r = self.start_quote(turn, state, q["pack_id"])
            return reply("Hesabın vəziyyəti təklifdən sonra dəyişib, ona görə köhnə təklifi icra etmədim. "
                         + r["reply"], *r["source_ids"])
        st, data = activate(turn, q["request_id"], q["pack_id"], q["version"], q["mobile_q"], q["wallet_q"], self.base)
        err = data.get("error") if isinstance(data, dict) else None
        if st == 200 and isinstance(data, dict) and data.get("status") in ("activated", "replayed"):
            return self.success(state, q, data.get("account") or a)
        if st in (503, 0) or err == "outcome_unknown":
            b = self.acct(turn, force=True)
            lr = (b or {}).get("last_receipt") or {}
            if b and lr.get("quote_request_id") == q["request_id"]:
                return self.success(state, q, b)
            state.pop("quote", None)
            return reply("Alışın nəticəsi təsdiqlənmədi. Yeni ödəniş yaratmadım. Hesabı yenidən oxuyub əvvəlki "
                         "alışın qeydini tapmadım, ona görə nəticə qeyri-müəyyəndir. Balansınızı yoxlayın. "
                         "Problem qalarsa dəstəyə paketin adını və vaxtı yazın. " + SUPPORT, "HP-07", "HP-08", "SUP-01")
        state.pop("quote", None)
        if err in ("stale_quote", "conflict", "prior_quote_required"):
            r = self.start_quote(turn, state, q["pack_id"])
            return reply("Təklif köhnəlmişdi, ödəniş edilmədi. " + r["reply"], *r["source_ids"])
        if err == "usage_below_95":
            return reply("Daha kiçik paket üçün cari paketin ən azı 95%-i istifadə edilməlidir. Alış mümkün deyil, "
                         "hesab dəyişmədi.", "NET-24", "HP-04")
        if err == "line_blocked":
            return self.blocked()
        if err == "insufficient_funds":
            return reply("Vəsait kifayət etmir, ödəniş edilmədi. Hesab dəyişmədi.", "HP-05")
        if err == "activation_rejected":
            state["offer"] = q["pack_id"]
            return reply("Ödəniş baş tutmadı, paket aktivləşdirilmədi və hesab dəyişmədi. Həmin təklifi təkrar "
                         "göndərmirəm. İstəsəniz yeni təklif hazırlayım və yenidən təsdiq alım.", "HP-07", "HP-08")
        return reply("Alış mümkün olmadı, hesab dəyişmədi. " + SUPPORT, "HP-08", "SUP-01")

    def success(self, state, q, a):
        state.pop("quote", None)
        state["last_purchase"] = q["pack_id"]
        g, d, _ = ADDONS[q["pack_id"]]
        return reply(f"{GB_LABEL(g)} GB internet paketi ({d} gün) aktivləşdirildi. Əsas tarifiniz dəyişmədi. Mobil balansınız "
                     f"{azn(a['mobile_q'])}, pulqabınızda {azn(a['wallet_q'])} qalıb.")

    # ---- xüsusi cavablar
    def blocked(self):
        return reply("Xətt birtərəfli bağlıdır, bu vəziyyətdə internet paketi və digər ödənişli xidmətləri "
                     "aktivləşdirmək olmur, balansda pul olsa belə. Xətti açmaq üçün ən azı 1 manat yükləyib statusu və "
                     "balansı yenidən yoxlayın. Problem davam edərsə, dəstəyə müraciət edin. " + SUPPORT +
                     " Heç bir pul tutulmadı.", "LINE-03", "LINE-04", "SUP-01", "SUP-02")

    def renewal(self, turn, n):
        a = self.acct(turn) or {}
        packs = a.get("packs") or []
        pid = packs[-1]["pack_id"] if packs else None
        if re.search(r"dereh|dərhal|derhal|ani|stop|legv", n) and not re.search(r"itirm|qalan", n):
            if pid == "NET-09":
                return reply("Həftəlik 2 GB paketi dərhal ləğv etmək üçün 2525-ə “Stop hefte” göndərin. Bu halda qalıq "
                             "trafik də silinir. Əsas tarif qüvvədə qalır.", "NET-11")
            return reply("Aktiv internet paketlərini dərhal ləğv etmək üçün 2525-ə “STOP” göndərin və ya *100*0# "
                         "yığın. Qalıq trafik silinir, əsas tarif qüvvədə qalır. Qalığı saxlamaq istəyirsinizsə "
                         "əvvəlcə yalnız yenilənməni dayandırın.", "NET-29")
        if pid == "NET-09":
            return reply("Paketin avtomatik yenilənməsini dayandırın: *100*00# yığın və ya 2525-ə “2000-” göndərin. "
                         "Qalan trafik 7 günlük müddət bitənədək qalır. Dərhal ləğv etsəniz (2525-ə “Stop hefte”), qalıq "
                         "trafik silinir. Buna görə qalanı itirmək istəmirsinizsə yalnız yenilənməni dayandırın.",
                         "NET-10", "NET-11")
        if pid in ("NET-01", "NET-02"):
            return reply("28 günlük paketin yenilənməsini dayandırmaq üçün 2525-ə “AY-” göndərin və ya *100*00# "
                         "yığın. Qalıq trafik müddət bitənədək saxlanılır. Dərhal ləğv etsəniz (2525-ə “STOP” və ya "
                         "*100*0#), qalıq silinir. Əsas tarif yenilənməyə davam edir.", "NET-07", "NET-29")
        return reply("Yenilənməni dayandırsanız, qalıq trafik müddət bitənədək saxlanılır. Dərhal ləğv etsəniz qalıq "
                     "silinir. 28 günlük paket üçün 2525-ə “AY-”, həftəlik 2 GB üçün “2000-” göndərin, və ya "
                     "*100*00# yığın. Əsas tarif ayrıca yenilənir.", "NET-07", "NET-10", "NET-29")

    def roaming(self, turn, state, n, words):
        state["topic"] = "roaming"
        if any(c in n for c in COUNTRIES) or (re.search(r"\bmb\b|qiymet|neceye|necedir|manat|tarif", n) and "sebeke" not in n):
            return self.roaming_price()
        a = self.acct(turn) or {}
        st = ""
        if a:
            st = ("Hesabınızda rominq xidməti aktivdir. " if a.get("roaming_active")
                  else "Hesabınızda rominq xidməti söndürülüb, onu Azercell tətbiqində aktivləşdirin. ")
        return reply(st + "Əvvəlcə rominqin aktiv olduğunu yoxlayın. Telefon avtomatik qoşulmursa, şəbəkə seçimini əl "
                     "rejiminə keçirin və Azercell ilə razılaşması olan yerli operatoru seçin. Kömək etməsə SIM-i "
                     "başqa telefonda yoxlayın, sonra dəstəyə “Operator” yazın.", "ROAM-02", "ROAM-03")

    def travel(self, turn, state):
        """Səfər planı: rominq hazırlığı (yalnız ROAM-01/05/06 və BAL-03 bölmələrinə əsaslanır)."""
        state["topic"] = "roaming"
        a = self.acct(turn) or {}
        st = ""
        if a:
            st = ("Hesabınızda rominq hazırda aktivdir. " if a.get("roaming_active")
                  else "Hesabınızda rominq hazırda söndürülüb. ")
        return reply("Xaricdə rominq lazımdır. " + st +
                     "Səfərdən əvvəl rominqi Azercell tətbiqində aktivləşdirin, ölkədəki tərəfdaş operatorları və tarifləri "
                     "yoxlayın, internet işlətmirsinizsə “Data Roaming”i söndürün. Ölkə qiymətləri məndə "
                     "yoxdur, rəqəm demirəm: dəqiq məlumat üçün dəstəyə (“Operator” yazın) müraciət edin. ",
                     "ROAM-01", "ROAM-05", "ROAM-06", "BAL-03", "SUP-01")

    def compare(self, turn, state):
        """Üç əlavə paketin qiymət müqayisəsi; hesab oxunursa, balansa görə hansının çatdığı da göstərilir.
        Rəqəmlər yalnız bilik bazasındakı qiymətlərdən və hesab xidmətindən gəlir."""
        a = self.acct(turn) or {}
        if a and a.get("line_status") != "active":
            return None
        items = sorted(BUYABLE.items(), key=lambda kv: kv[1][2])
        lines = []
        for pid, (gb, days, price) in items:
            gb_t = str(gb).replace(".", ",")
            lines.append(f"{gb_t} GB / {days} gün: {azn(price)} (1 GB = {azn(round(price / gb))})")
        text = "Paketlərin müqayisəsi: " + "; ".join(lines) + ". "
        ids = [pid for pid, _ in items]
        if a and "mobile_q" in a and "wallet_q" in a:
            total = a["mobile_q"] + a["wallet_q"]
            ok = [(pid, v) for pid, v in items if v[2] <= total]
            text += (f"Balansınız: mobil {azn(a['mobile_q'])} + pulqabı {azn(a['wallet_q'])} = {azn(total)}. ")
            if ok:
                best_pid, (gb, days, price) = min(ok, key=lambda kv: (kv[1][2] / kv[1][0], kv[1][2]))
                gb_t = str(gb).replace(".", ",")
                lost = [f"{str(v[0]).replace('.', ',')} GB / {v[1]} gün" for pid, v in items if v[2] > total]
                if lost:
                    text += "Balansınız çatmır: " + ", ".join(lost) + ". "
                text += (f"Çatanlar arasında ən sərfəli GB qiyməti: {gb_t} GB / {days} gün ({azn(round(price / gb))} / GB). "
                         "İstəsəniz bunun üçün dəqiq təklif hazırlayım, pul yalnız sizin təsdiqinizdən sonra tutulacaq.")
                state["offer"] = best_pid
            else:
                pid0, (gb, days, price) = items[0]
                text += (f"Balansınız heç birinə çatmır, ən ucuzu {str(gb).replace('.', ',')} GB / {days} gün üçün "
                         f"{azn(price - total)} çatmır. Balansı artırdıqdan sonra yenidən müraciət edin.")
        else:
            text += "İstədiyiniz paketi yazın, dəqiq təklif hazırlayım."
        return reply(text, *ids, "GEN-01")

    def roaming_price(self):
        return reply("Bu ölkənin rominq qiymət cədvəli bilik bazasında yoxdur, ona görə rəqəm demirəm. Fakturalı və "
                     "fakturasız xətlər üçün qiymətlər fərqlidir. Xətt növünə uyğun dəqiq qiyməti Azercell-in rominq "
                     "səhifəsində və ya onlayn dəstəkdə (“Operator” yazın) öyrənə bilərsiniz.", "ROAM-06", "SUP-01")

    def topic_routes(self, n, gb):
        if re.search(r"operator|destek|musteri xidmet|elaqe|zeng et|telefon merkez|sikayet|sikayat", n) \
                and not re.search(r"romin|xaric", n):
            return reply("Onlayn Müştəri Dəstək Mərkəzi həftənin hər günü 24 saat işləyir, canlı nümayəndə üçün söhbət "
                         "pəncərəsində “Operator” yazın. Telefonla *1111 nömrəsinə zəng edə bilərsiniz (Azercell "
                         "abunəçisi üçün 0,10 AZN, Premium seqmenti üçün pulsuz). Yazılı müraciət: "
                         "customercare@azercell.com. Müraciətdə problemi və nömrənizi qısa yazın.",
                         "SUP-01", "SUP-02", "SUP-03", "SUP-05")
        if re.search(r"balans", n) and re.search(r"nece (yoxla|bil|oyren|baxa)|yoxlamaq|yoxlayim|sorgu|ussd|\bkod\b", n):
            return reply("Fakturasız xətdə balansı Azercell tətbiqinin “Əsas balans” bölməsində pulsuz yoxlaya bilərsiniz. "
                         "2112-yə zəng, boş SMS və ya *111*1*7# kodu da işləyir, hər sorğu 0,15 AZN-dir. İnternet "
                         "paketinin qalığı üçün 2525-ə “BALANS” göndərin və ya *100# yığın.", "BAL-01", "BAL-02", "NET-28")
        if re.search(r"premium|digimax|tarif", n) and not re.search(r"deyis|kece|kecid|tarifde|tarifim|hansi tarifde", n):
            want = []
            if "premium" in n:
                want = [t for t in TARIFFS if t.startswith("PP")]
            elif "digimax" in n:
                want = [t for t in TARIFFS if t.startswith("DM")]
            if gb is not None and want:
                m = [t for t in want if abs(TARIFFS[t][1] - gb) < 0.01]
                if m:
                    t = m[0]
                    return reply(self.index.rows[t]["text"], t)
            if want or re.search(r"tarifler|hansi tarif|tarif plan|tarif haqq|movcud tarif|tarif siyah", n):
                ids = want or ["DM-02", "DM-03", "DM-04", "DM-05", "DM-06", "PP-01", "PP-02"]
                parts = [f"{TARIFFS[t][0]}: {azn(TARIFFS[t][3])} / {TARIFFS[t][2]} gün, "
                         f"{GB_LABEL(TARIFFS[t][1])} GB" for t in ids]
                return reply("Əsas tariflər: " + "; ".join(parts) + ". Hər tarifin tam tərkibini soruşa bilərsiniz.", *ids)
        return None

    def account_question(self, turn, n, words):
        asks_value = re.search(r"nece|nedir|qeder|qalib|var|ne qeder|goster|nə qədər", n) or "?" in n
        how_to = re.search(r"necə yoxla|nece yoxla|yoxlamaq|sorgu|ussd|kod", n)
        if how_to:
            return None
        if (re.search(r"balans|pulqab|wallet", n) and asks_value and not re.search(r"yukle|artir|odenis|kart", n)
                and parse_gb(n) is None):
            a = self.acct(turn)
            if not a:
                return reply("Hesab xidməti bu an cavab vermir, balansı göstərə bilmirəm. Bir neçə saniyədən sonra yenidən soruşun.")
            return reply(f"Mobil balansınız {azn(a['mobile_q'])}, pulqabınız (HackProp Wallet) {azn(a['wallet_q'])}-dir.")
        if re.search(r"hansi tarif(de|im)|tarifim (nedir|hansidir)|cari tarif|hansi tarifdeyem", n) and parse_gb(n) is None:
            a = self.acct(turn)
            if a:
                t = TARIFFS.get(a["tariff"])
                name = t[0] if t else a["tariff"]
                return reply(f"Əsas tarifiniz {name} ({a['tariff']}).", a["tariff"] if t else "")
        if re.search(r"xettim|xett.*(aciq|bagli|status)|statusu", n) and asks_value:
            a = self.acct(turn)
            if a:
                return reply("Xətt aktivdir." if a["line_status"] == "active" else
                             "Xətt birtərəfli bağlıdır: gələn zəng və SMS qəbul olunur, lakin zəng, SMS, internet və "
                             "paket alışı mümkün deyil.", "LINE-03")
        return None

    def recommend(self, turn, state, n, slots, gb, days):
        need, d, budget = slots.get("gb"), slots.get("days"), slots.get("budget")
        if need is None and d is None and budget is None:
            state["slots"] = {}
            routed = self.llm_route(turn, state)
            if routed:
                return routed
            return reply("Neçə GB və neçə gün üçün internet istəyirsiniz? Büdcəniz nə qədərdir?")
        if need is None and budget is not None:
            pool = [(p, v) for p, v in ADDONS.items() if v[2] <= budget and v[1] >= 7] or \
                   [(p, v) for p, v in ADDONS.items() if v[2] <= budget]
            if not pool:
                return reply(f"{azn(budget)} büdcəyə uyğun əlavə paket yoxdur. Ən ucuz paket 350 MB (24 saat) "
                             f"0,99 AZN-dir.", "NET-12")
            pid, v = max(pool, key=lambda x: (x[1][0], -x[1][2]))
            ids = [pid]
            txt = f"{azn(budget)} büdcəyə ən uyğun paket: {pack_text(pid)}. Avtomatik yenilənir."
            if pid in BUYABLE:
                state["offer"] = pid
                txt += " İstəsəniz alış üçün təklif hazırlayım, pul yalnız təsdiqinizdən sonra tutulacaq."
            else:
                txt += " Bu paketi burada aktivləşdirə bilmirəm, yalnız məlumat verirəm."
                ids.append("HP-02")
            return reply(txt, *ids)
        # dəqiq qiymət sualı: həcm + müddət verilib
        if need is None:
            return reply("Neçə GB internet lazımdır? Həftəlik 2 GB 4 AZN, 28 günlük 3 GB 9 AZN, 6 GB 12 AZN-dir. "
                         "Həcmi, müddəti və büdcəni yazın, uyğununu seçim.", "NET-09", "NET-01", "NET-02")
        horizon = min(d, 28) if d else 0
        cands = [(p, v) for p, v in ADDONS.items() if v[0] >= need - 1e-9 and v[1] >= horizon]
        if not cands:
            cands = [(p, v) for p, v in ADDONS.items() if v[0] >= need - 1e-9]
        if not cands:
            return reply(f"{GB_LABEL(need)} GB-dan böyük əlavə paket yoxdur. Ən böyük əlavə paket 56 GB (28 gün, "
                         f"39 AZN) paketidir. Daha böyük həcm üçün Premium+ tariflərinə baxa bilərsiniz.",
                         "NET-05", "PP-01")
        pid, (g, dd, price) = min(cands, key=lambda x: (x[1][2], x[1][0]))
        ids = [pid]
        txt = f"{pack_text(pid)}."
        txt += " Avtomatik yenilənir."
        if g > need + 1e-9:
            txt += f" Paket {size_label(g)} verir, istədiyiniz {size_label(need)}-dan çoxdur."
        if d and d > 28:
            txt += " Əlavə paketlər 28 gündür və hər 28 gündən bir yenilənir."
        if budget is not None and price > budget:
            txt = (f"Bu şərtlərə uyğun ən ucuz paket {azn(price)}-dir, {azn(budget)} büdcəni aşır. "
                   + txt)
        elif budget is not None:
            txt += f" Bu, {azn(budget)} büdcənizə uyğundur."
        alts = [(t, v) for t, v in TARIFFS.items() if v[1] >= need - 1e-9 and v[3] < price]
        if alts:
            t, v = min(alts, key=lambda x: x[1][3])
            ids.append(t)
            note = f" {v[0]} tarifi {azn(v[3])}, lakin {v[2]} gün qüvvədədir"
            if v[2] < (horizon or 28):
                note += " (daha qısa müddət)"
            note += " və əsas tarifi dəyişməyi tələb edir; köhnə tarifin qalan bonusları silinir."
            txt += note
            ids.append("TAR-02")
        if pid in BUYABLE:
            state["offer"] = pid
            txt += " İstəsəniz alış üçün dəqiq təklif hazırlayım, pul yalnız sizin təsdiqinizdən sonra tutulacaq."
        else:
            txt += " Bu paketi burada aktivləşdirə bilmirəm, yalnız məlumat verirəm."
            ids.append("HP-02")
        return reply(txt, *ids)

    # ---- bilik bazası
    FIBER = re.compile(r"optik|aztelekom|fiber|adsl|ev internet|evde|ev telefon|televiz|\btv\b|modem|router|pon\b")

    def clean_hits(self, hits, n):
        """Mövzusu sualla uyuşmayan nəticələri atır (məs. fiber/Aztelekom bölməsi yalnız ev interneti sualında)."""
        return [h for h in hits if not (h["source_id"].startswith("FIB") and not self.FIBER.search(n))]

    def kb_answer(self, turn, state, n, words):
        query = turn["message"]
        hist = state.get("history", [])
        if len(words) <= 5 and len(hist) >= 2 and re.search(r"\b(nece|necə|niye|niyə|harada|bes|bəs|hansi|yene|onu|bunu|ora|orada|o zaman|ya)\b", n):
            query = hist[-2] + " " + query  # qısa follow-up: əvvəlki sualın mövzusunda qalır
        hits = self.clean_hits([h for h in self.index.search(query, k=6) if not h["source_id"].startswith("HP-")], n)[:3]
        domain = any(s in n for s in STEMS)
        if hits and (domain or len(hits) and self._score_ok(turn["message"], hits[0])):
            return self.kb_reply(hits)
        if re.search(r"salam|sagol|tesekkur|hello|hi\b|merheba", n):
            return reply("Salam! Mobil rabitə, internet paketləri, tariflər və balansla bağlı suallarınıza kömək edə bilərəm.")
        routed = self.llm_route(turn, state)  # yalnız qaydalar əmin olmayanda; açar yoxdursa None
        if routed:
            return routed
        if domain:
            return reply("Sualınızı dəqiqləşdirin: hansı xidmət və ya paketlə bağlı məlumat axtarırsınız? " + SUPPORT,
                         "SUP-01")
        return self.out_of_scope()

    @staticmethod
    def out_of_scope():
        return reply("Mobil rabitə, internet paketləri, tariflər və balansla bağlı suallara kömək edə bilərəm. "
                     "Bu mövzuda nə öyrənmək istəyirsiniz?", "HP-03")

    @staticmethod
    def kb_reply(hits):
        h = hits[0]
        ids, text = [h["source_id"]], h["text"]
        if len(hits) > 1 and hits[1].get("topic") == h.get("topic") and len(text) + len(hits[1]["text"]) < 520:
            ids.append(hits[1]["source_id"])
            text += " " + hits[1]["text"]
        return reply(text, *ids)

    def llm_route(self, turn, state):
        """Ehtiyat qat: qaydalar mövzu tapmayanda model yalnız marşrut və axtarış sorğusu seçir.
        Cavabı kod bilik bazasından qurur. Hesab məlumatı və giriş kodu modelə verilmir."""
        limit = None
        if turn.get("t_end"):
            left = turn["t_end"] - time.time()
            if left < 1.0:
                return None  # cavabın yazılması üçün də vaxt qalmalıdır: marşrut sorğusu atlanır
            limit = min(float(os.getenv("LLM_TIMEOUT", "1.1")), left * 0.5)
        route = llm.classify(turn["message"], state.get("history", [])[-3:-1], timeout=limit)
        if not route or route["route"] == "rules":
            return None
        if route["route"] == "roaming_travel":
            return self.travel(turn, state)
        if route["route"] == "out_of_scope":
            return self.out_of_scope()
        hits = self.clean_hits([h for h in self.index.search(route["query"], k=6) if not h["source_id"].startswith("HP-")],
                               normalize(turn["message"]) + " " + normalize(route["query"]))[:3]
        if not hits:
            return None
        out = self.kb_reply(hits)
        # bazada dəqiq cavab olmaya bilər: uydurmamaq üçün qeyd əlavə edilir, mənbələr göstərilir
        out["reply"] = "Bilik bazasında bu mövzuya ən yaxın məlumat: " + out["reply"] + " Dəqiq məlumat üçün: " + SUPPORT
        return out

    def _score_ok(self, text, hit):
        return False


if __name__ == "__main__":
    from starter import server
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--service", default=BASE)
    args = p.parse_args()
    with server(Bot(args.service.rstrip("/")), args.port, args.host) as srv:
        print(f"POST http://{args.host}:{srv.server_port}/chat", flush=True)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
