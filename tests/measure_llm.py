"""Real API-nin gecikməsini və marşrut keyfiyyətini ölçür (açarı yalnız mühit dəyişənindən oxuyur, çap etmir).

İstifadə (açarı öz terminalınızda təyin edin, mənə göndərməyin):
    $env:ANTHROPIC_API_KEY = "..."
    python tests/measure_llm.py

Hər sorğunun vaxtı (san.), seçilən marşrut və sorğu göstərilir. Qayda: cavab 3 saniyəyə qədər olmalıdır,
LLM zənginin vaxt aşımı (LLM_TIMEOUT, standart 1,6 san.) ona görə kiçik saxlanılır.
"""
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import llm  # noqa: E402

SAMPLES = [
    "Evdə optik internet qoşdurmaq istəyirəm",
    "Kinon filmləri harada izləyim?",
    "İrana getmək istəyirəm",
    "Mənə bir şeir yaz",
    "Uşaq üçün ucuz plan varmı?",
    "Nömrəmi başqa operatora köçürmək olar?",
    "3 GB paket almaq istəyirəm",
    "Tələbə endirimi varmı?",
]


def main():
    if not llm.enabled():
        sys.exit("ANTHROPIC_API_KEY təyin edilməyib (və ya HP_LLM=0). Əvvəlcə açarı mühit dəyişəninə yazın.")
    times, fails = [], 0
    for m in SAMPLES:
        llm._cache.clear()
        llm.last_debug = ""
        t0 = time.time()
        r = llm.classify(m)
        dt = time.time() - t0
        times.append(dt)
        fails += r is None
        print(f"{dt:5.2f} s  {('None: ' + (llm.last_debug or 'vaxt aşımı') if r is None else r['route'] + ' | ' + r['query']):45s} {m}")
    print(f"\nortalama {statistics.mean(times):.2f} s, ən uzun {max(times):.2f} s, uğursuz {fails}/{len(SAMPLES)}")
    print("Qiymətləndirmə: sorğu 3 san.-yə qədər tam sürət balı alır. Qaydalar (~0,1 san.) + ən uzun LLM zəngi 3 san.-dən az olmalıdır.")


if __name__ == "__main__":
    main()
