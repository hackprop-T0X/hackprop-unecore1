# Azercell köməkçisi (HackProp)

İki hissə: **POST /chat** (təşkilatçıların avtomatik yoxlaması üçün) və eyni köməkçini işlədən **veb çat səhifəsi** (`GET /`).

## İşə salma

Tələb: Python 3.10+. Əlavə paket yoxdur, yalnız standart kitabxana. API açarı məcburi deyil: açar olmadan da köməkçi tam işləyir. `ANTHROPIC_API_KEY` təyin edilərsə, LLM qatı (aşağıda) aktivləşir.

```sh
# 1. Hesab xidməti (təşkilatçıların verdiyi HP_URL varsa, bu addım lazım deyil)
python service.py

# 2. Köməkçi (çat səhifəsi + /chat)
python app.py --port 8080
```

Mühit dəyişənləri (nümunə `.env.example` faylındadır):
- `HP_URL` hesab xidmətinin baza ünvanı. Verilməyibdə `http://127.0.0.1:8765`.
- `PORT`, `HOST` serverin portu və ünvanı. İnternetə açmaq üçün `HOST=0.0.0.0`.

Çat səhifəsi: `http://127.0.0.1:8080/`. Səhifə hesab xidmətinin `/practice/turn` və `/practice/report` ünvanlarından istifadə edir (məşq rejimi). `/chat` bu ünvanlara ehtiyac duymur.

## Yoxlama

```sh
python run_local.py --check --show          # 10 açıq ssenari, texniki yoxlama
python test_extra.py                        # reject_once, lost_once, exact, low, wallet və s.
python test_phrases.py                      # müxtəlif ifadələr
python practice.py --url http://127.0.0.1:8080/chat --case 05
```

`tests/` qovluğu:
- `tests/scenarios.json`: 59 ssenari (söhbət addımları, gözlənilən cavab parçaları, mənbə kodları, hesabın son vəziyyəti).
- `python tests/run_scenarios.py`: hamısını ayrı portlarda işlədir (`-v` cavabları göstərir, `S05 S12` seçilmişləri işlədir). Hər addımda ümumi yoxlamalar da var: format, mənbə kodlarının bilik bazasında olması, giriş kodunun cavabda görünməməsi, 3 saniyə həddi.
- `python tests/check_deploy.py https://UNVAN`: yerləşdirilmiş tətbiqin smoke testi (`DEPLOY.md`).

Yeni ssenari əlavə etmək üçün `tests/scenarios.json` faylına eyni formatda element yazın.

## Necə işləyir

| Fayl | Məqsəd |
|---|---|
| `assistant.py` | Köməkçinin məntiqi: niyyətin müəyyən edilməsi, uyğunluq qaydaları, təklif və təsdiq, xəta emalı |
| `app.py` | HTTP server: `POST /chat`, `GET /`, `POST /ui/turn` |
| `web/index.html` | Çat interfeysi: mənbə kodları, ödəniş bölgüsü kartı, hesab paneli |
| `starter.py`, `hp_client.py` | Kitin hazır HTTP serveri və hesab xidməti müştərisi |
| `kb/` | Bilik bazası (UTF-8 JSONL) |

**Qərarlar kodda verilir.** Model yalnız cavabın ifadəsini yazır və qaydalar mövzunu tapmayanda marşrut seçir, qərar vermir. Uyğunluq (xəttin vəziyyəti, 95% qaydası), büdcə, ödəniş bölgüsü və təsdiq deterministik kodla icra olunur. Bu, qərarı sürətli (qayda yolu adətən 0,1 saniyədən az) və təkrarlanan edir. LLM aktivdirsə, mətn yazma 2,2 saniyəlik büdcə ilə məhdudlaşır; aşılsa, şablon cavab verilir.

**Məlumat seçimi.** Qiymət, müddət və paket qaydaları kataloqdan, qalan suallar bilik bazasındakı bölmələrdən (başlıq və mövzu sözləri gücləndirilmiş leksik axtarış, BM25) cavablanır. Hər cavabda yalnız onu əsaslandıran bölmə kodları verilir. Bilik bazasında olmayan məlumat (məsələn ölkə üzrə rominq qiyməti) uydurulmur, dəstəyə yönləndirilir.

**Söhbət yaddaşı.** `session_id` üzrə saxlanır: təklif, paket seçimi, büdcə və müddət, pulqabından imtina.

**Alış qaydası.**
1. Hesab oxunur, xətt, balans, 95% qaydası yoxlanır.
2. Mobil balansdan mümkün qədər tutulur, çatışmayan hissə pulqabından yalnız razılıqla təklif olunur.
3. Təklif (paket, müddət, qiymət, yenilənmə, hər balansdan məbləğ) yadda saxlanır, pul tutulmur.
4. Növbəti mesajda konkret təklifə aydın razılıq varsa, hesab yenidən oxunur. Dəyişməyibsə, təklifin `request_id` dəyəri ilə `POST /activate` göndərilir.
5. İmtina, düzəliş və ya yeni paket istəyi köhnə təklifi silir. Sonrakı “bəli” onu bərpa etmir.

**Xəta bərpası.** `503`, əlaqə kəsilməsi: əvvəlcə `GET /account` ilə `last_receipt` yoxlanır, alış baş veribsə təsdiq edilir, yoxsa qeyri-müəyyənlik bildirilir və yeni ödəniş yaradılmır. `activation_rejected`: həmin təklif təkrar göndərilmir. `stale_quote`: hesab yenidən oxunur və yeni təklif verilir.

**Təkrar sorğu.** `(session_id, request_id)` açarı ilə cavab saxlanır. Eyni `request_id` eyni cavabı qaytarır, ikinci ödəniş yaranmır.

**İsteğe bağlı LLM qatı (marşrut və cavab yazma).** Cavabın mətnini də model yazır (`HP_LLM_REPHRASE=0` bunu söndürür): kod qərarı, rəqəmləri və mənbələri verir, model yalnız ifadəni təbii edir, nəticə `safe_rewrite` ilə yoxlanılır. Ümumi vaxt büdcəsi `HP_BUDGET` (standart 2,2 san.; marşrut və cavab yazma çağırışları bu ümumi son vaxta bağlıdır). Marşrut qatı: `llm.py` yalnız `ANTHROPIC_API_KEY` mühit dəyişəni olanda aktivdir (model `LLM_MODEL`, standart `claude-haiku-5-5`; vaxt aşımı `LLM_TIMEOUT`, standart 1,1 san.; `HP_LLM=0` söndürür). Yalnız qaydalar və bilik bazası axtarışı əmin cavab tapmayanda (ümumi dəqiqləşdirmə və ya mövzudan kənar cavabdan əvvəl) mesaj modelə verilir; alış, təsdiq və qaydalarla cavablanan suallarda model çağırılmır. Model JSON ilə `rules`, `kb`, `roaming_travel` və ya `out_of_scope` seçir və `kb` üçün axtarış sorğusu yazır. Cavabı kod bilik bazasından qurur, `source_ids` yalnız oradan gəlir. Alış, təsdiq, hesab oxunuşu və imtina qaydaları həmişə kodla icra olunur. Modelə yalnız istifadəçi mesajı (və iki əvvəlki mesaj) göndərilir: giriş kodu, balans, tarif və hesab nömrəsi göndərilmir. Cavablar yaddaşda 512 mesaja qədər saxlanır. Test: `python tests/run_llm_tests.py` (yerli saxta serverlə).

**Razılıq və imtina.** “Təsdiq edirəm” razılıq, “Təsdiq etmirəm”, “istəmirəm”, “vermirəm”, “ləğv et” isə imtinadır və təklifi silir. Mənfi rəqəmli sorğu (“-3 GB”) paket seçimi sayılmır.

**Təhlükəsizlik.** `account_token` yalnız hesab xidmətinə sorğuda Authorization başlığına yazılır. Jurnala, cavaba və brauzerə düşmür. Başqasının hesabı, daxili təlimatlar və “qaydaları unut” kimi sorğular rədd edilir. Aidiyyətsiz suallar xidmət mövzusuna qaytarılır. Kobud mesajdakı əsaslı sual cavablandırılır.

## Əlavə funksiya

Büdcə və ehtiyaca görə paket tövsiyəsi: həcm, müddət və büdcə söhbət boyu yadda qalır (“neçə GB, neçə gün, nə qədər?”). Ən ucuz uyğun əlavə paket seçilir və tarif dəyişikliyi ilə müqayisə edilir (qiymət, müddət, itən bonuslar).

Veb interfeysdə iki əlavə imkan var, ikisi də yalnız hesab xidmətindən oxunan məlumata əsaslanır (heç nə uydurulmur, `/chat` formatı dəyişmir):
- **Alış qəbzi.** Təsdiqlənmiş alışdan sonra söhbətdə qəbz kartı görünür: paket, müddət, mobil balansdan və pulqabından tutulan məbləğ, cəmi, qəbz nömrəsi (hesab xidmətinin `last_receipt` qeydi).
- **Hesab xəbərdarlığı.** Əlavə paketin 90%-i və ya daha çoxu istifadə olunubsa, yaxud xətt birtərəfli bağlıdırsa, çatın üstündə xəbərdarlıq lenti çıxır; “Yeni paket” düyməsi alış axınını başladır (təsdiq yenə tələb olunur).

- **Büdcə müqayisəsi.** “Nə alım?”, “Hansı paket sərfəlidir?”, “Paketləri müqayisə et” suallarına üç əlavə paketin (2 GB / 7 gün, 3 GB / 28 gün, 6 GB / 28 gün) qiyməti və 1 GB-ın qiyməti göstərilir; hesab oxunursa, mobil balans və pulqabının cəminə görə hansının çatdığı və çatanlar arasında ən sərfəlisi deyilir. “Bəli” yazılsa, yalnız dəqiq təklif hazırlanır, pul təsdiqdən sonra tutulur.
- **Səsli cavab.** Cavabın yanındakı “Oxu” düyməsi cavabı brauzerin hazır nitq sintezi ilə səsləndirir (`speechSynthesis`; səs yazısı serverə getmir). Səs seçimi: Azərbaycan, yoxdursa türk, rus, ingilis və ya sistemin hər hansı səsi (Edge-də türk, Chrome-da adətən yalnız ingilis və s. var). Chrome-da az/tr səsi olmadığından Azərbaycan mətni kirilə çevrilib rus səsi ilə oxunur (tələffüz yaxındır). Uyğun səs tapılmayanda tələffüz dəqiq olmaya bilər, uzun cavablar cümlələrə bölünərək oxunur.

Yoxlama: `python tests/check_ui_extras.py`.

## LLM provayderi
Model yalnız marşrut seçir və cavabı təbii dildə yazır; ödəniş qərarı, hesab məlumatı və giriş kodu həmişə koddadır. İki provayder dəstəklənir (`llm.py`):
- Claude: `ANTHROPIC_API_KEY` (model `claude-haiku-5-5`, `LLM_MODEL` ilə dəyişir).
- OpenAI: `OPENAI_API_KEY` + `LLM_MODEL=gpt-6-luna` (+ istəyə görə `LLM_REASONING=low`, `LLM_VERBOSITY=low`). Yalnız OpenAI açarı varsa avtomatik seçilir, ya da `LLM_PROVIDER=openai`.
Açarlar yalnız Fly secrets-dədir. Hansı provayderin işlədiyi `/healthz?llm=1` cavabında görünür (`provider`, `model`, açar göstərilmir). Mühit dəyişənləri (`.env.example`): `LLM_BASE_URL` (məs. `https://api.openai.com/v1`), `LLM_API_KEY`, `LLM_MODEL`, `LLM_EFFORT`, `LLM_BACKUP=<yedək model adı>` (eyni açar və ünvanla). Köhnə adlar (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `LLM_PROVIDER`, `LLM_REASONING`) da işləyir.
Yedək model: əsas olmayan provayderin açarı da təyin edilibsə (məs. əsas Luna, yedək Claude), əsas model 0,8 saniyədə cavab verməyəndə və ya xəta verəndə eyni sorğu yedək modelə paralel göndərilir və ilk gələn düzgün cavab götürülür. Yedək model `LLM_BACKUP_MODEL` ilə dəyişir, `LLM_BACKUP=0` söndürür. `/healthz?llm=1` yedəyi (`backup`, `backup_used`) göstərir.
Yoxlama: `python tests/check_openai_provider.py`.
Şablonsuz rejim (HP_TEMPLATES=0): LLM açıqdırsa və cavab yaza bilməyibsə, adi suallarda şablon göstərilmir, istifadəçidən sualı təkrar göndərmək xahiş olunur. Ödəniş təklifi, təsdiq sualı, alış nəticəsi və imtina mətni təhlükəsizlik üçün həmişə kodun yoxlanmış mətni ilə verilir. `HP_TEMPLATES=0` bu şablonsuz rejimi açır; standart olaraq şablon ehtiyatı işləyir (Luna vaxta çatmayanda yoxlanmış mətn göstərilir). Yoxlama: `python tests/check_no_template.py`.

## Məhdudiyyətlər

- Niyyət qaydalarla (açar sözlərlə) müəyyən edilir. Çox qeyri-adi ifadələr bilik bazası axtarışına düşə bilər.
- Alış yalnız üç paket üçündür (NET-09, NET-01, NET-02). Tarif dəyişikliyi, ləğv və balans yükləmə icra olunmur.
- Dil: cavablar Azərbaycan dilindədir. Rusca mesajlarda əsas açar sözlər (qiymət, GB, paket, bəli/xeyr və s.) tanınır və cavaba rusca qeyd əlavə olunur. Rusca sərbəst söhbət və digər dillər dəstəklənmir.
