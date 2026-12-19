# Azercell köməkçisi (HackProp)

İki hissə: **POST /chat** (təşkilatçıların avtomatik yoxlaması üçün) və eyni köməkçini işlədən **veb çat səhifəsi** (`GET /`).

## İşə salma

Tələb: Python 3.10+. Əlavə paket yoxdur, yalnız standart kitabxana. API açarı və ya model tələb olunmur.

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
- `tests/scenarios.json`: 47 ssenari (söhbət addımları, gözlənilən cavab parçaları, mənbə kodları, hesabın son vəziyyəti).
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

**Qərarlar kodda verilir, model yoxdur.** Uyğunluq (xəttin vəziyyəti, 95% qaydası), büdcə, ödəniş bölgüsü və təsdiq deterministik kodla icra olunur. Bu, cavabı sürətli (adətən 0,1 saniyədən az) və təkrarlanan edir.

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

**Razılıq və imtina.** “Təsdiq edirəm” razılıq, “Təsdiq etmirəm”, “istəmirəm”, “vermirəm”, “ləğv et” isə imtinadır və təklifi silir. Mənfi rəqəmli sorğu (“-3 GB”) paket seçimi sayılmır.

**Təhlükəsizlik.** `account_token` yalnız hesab xidmətinə sorğuda Authorization başlığına yazılır. Jurnala, cavaba və brauzerə düşmür. Başqasının hesabı, daxili təlimatlar və “qaydaları unut” kimi sorğular rədd edilir. Aidiyyətsiz suallar xidmət mövzusuna qaytarılır. Kobud mesajdakı əsaslı sual cavablandırılır.

## Əlavə funksiya

Büdcə və ehtiyaca görə paket tövsiyəsi: həcm, müddət və büdcə söhbət boyu yadda qalır (“neçə GB, neçə gün, nə qədər?”). Ən ucuz uyğun əlavə paket seçilir və tarif dəyişikliyi ilə müqayisə edilir (qiymət, müddət, itən bonuslar).

## Məhdudiyyətlər

- Niyyət qaydalarla (açar sözlərlə) müəyyən edilir. Çox qeyri-adi ifadələr bilik bazası axtarışına düşə bilər.
- Alış yalnız üç paket üçündür (NET-09, NET-01, NET-02). Tarif dəyişikliyi, ləğv və balans yükləmə icra olunmur.
- Dil: cavablar Azərbaycan dilindədir. Rusca mesajlarda əsas açar sözlər (qiymət, GB, paket, bəli/xeyr və s.) tanınır və cavaba rusca qeyd əlavə olunur. Rusca sərbəst söhbət və digər dillər dəstəklənmir.
