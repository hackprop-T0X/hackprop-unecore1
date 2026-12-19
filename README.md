# UneCore (T04) - Azercell müştəri köməkçisi

**HackProp 2026 · komanda UneCore · kod T04.** Eyni köməkçi iki yerdə işləyir: veb çat səhifəsi (`GET /`) və təşkilatçıların yoxlaması üçün `POST /chat`.

## Memarlıq
- **Deterministik, qayda-əsaslı Python.** Alış, büdcə, ödəniş bölgüsü, 95% qaydası və təsdiq kodla icra olunur, yalnız standart kitabxana istifadə olunur.
- **LLM ilə cavab yazma və marşrutlaşdırma (`llm.py`, `ANTHROPIC_API_KEY` təyin edilərsə).** Qərarlar kodda qalır: alış, təsdiq, imtina, hesab oxunuşu, məbləğlər və `source_ids`. Model (1) qaydaların tapmadığı suallarda mövzunu seçir, (2) hər cavabın mətnini təbii Azərbaycan dilində yazır. Yazılmış mətn kodla yoxlanılır: draft-dakı bütün rəqəmlər və kodlar saxlanılmalı, yeni rəqəm əlavə olunmamalı, təsdiq sualı itməməli, icra olunmayan əməliyyat icra olunmuş kimi göstərilməməlidir. Yoxlamadan keçməzsə, xəta və ya vaxt büdcəsi (2,2 san.) aşılarsa, şablon cavab verilir. Modelə giriş kodu verilmir.
- **Bilik bazası:** `kb/jsonl` bölmələri üzərində leksik (BM25 tipli) axtarış. Hər cavabda yalnız onu əsaslandıran `source_ids` verilir. Bazada olmayan məlumat (məsələn ölkə üzrə rominq qiyməti) uydurulmur, dəstəyə yönləndirilir.
- **Hesab yalnız hesab xidmətindən oxunur** (`HP_URL`). `account_token` jurnala, cavaba, brauzerə və modelə düşmür.
- **Təhlükəsiz alış:** konkret təklif, sonra açıq razılıq, hesab yenidən oxunur, `POST /activate`. İmtina və ya düzəliş köhnə təklifi silir. Eyni `request_id` təkrar ödəniş yaratmır. 503 halında əvvəlcə `last_receipt` yoxlanır.
- **UI:** `web/index.html` (AZ/RU/EN interfeys, ödəniş bölgüsü kartı, mənbə kodları, hesab paneli, tünd rejim).

## Model, parametrlər və təlimatlar

- **Model:** `claude-haiku-5-5` (Anthropic Messages API, `/v1/messages`). `LLM_MODEL` ilə dəyişir. Açar `ANTHROPIC_API_KEY` mühit dəyişənindən oxunur və repoda/ZIP-də yoxdur. `HP_LLM=0` LLM-i, `HP_LLM_REPHRASE=0` yalnız cavab yazmanı söndürür.
- **Təlimatlar (prompt):** `llm.py` içində `SYSTEM` (marşrut seçimi) və `REPHRASE_SYSTEM` (cavabın təbii yazılışı).
- **Parametrlər:** marşrut zənggi `max_tokens=160`, vaxt həddi 1,3 san.; cavab yazma `max_tokens=320`, vaxt həddi 1,5 san.; sorğu başına ümumi büdcə 2,2 san.; `temperature` göndərilmir (modelin standartı); 650 simvoldan uzun cavab şablonla verilir; nəticə yaddaşda 512 qeydə qədər saxlanılır.
- **Modelə nə verilir:** istifadəçi mesajı, əvvəlki iki mesaj və kodun hazırladığı cavab mətni. `account_token` verilmir.
- **Yoxlama:** model mətni `safe_rewrite` ilə yoxlanılır (rəqəmlər, açar sözlər, təsdiq sualı, kəsilməmiş cümlə, meta-mətnin olmaması). Yoxlamadan keçməzsə, şablon cavab verilir.

## İstifadə olunan hazır işlər

- Təşkilatçıların başlanğıc paketi: `starter.py` (axtarış indeksi), `hp_client.py`, `service.py` və `accounts.json` (sınaq hesab xidməti, dəyişdirilməyib), bilik bazası (`kb/`), yoxlama skriptləri.
- Anthropic Claude Haiku modeli (API ilə): yalnız cavabın ifadəsi və ehtiyat marşrut üçün.
- Fly.io (canlı yerləşdirmə), Cloudflare quick tunnel (yalnız lokal sınaq üçün).
- Veb interfeysin ilkin dizaynı v0 (Vercel) ilə hazırlanıb və komanda tərəfindən layihəyə uyğunlaşdırılıb.
- Python standart kitabxanası. Əlavə paket və ya vektor bazası yoxdur.

## İşə salma və yoxlama
```sh
python service.py        # sınaq hesab xidməti (HP_URL verilibsə lazım deyil)
python app.py            # http://127.0.0.1:8080/  və  POST /chat
python tests/run_scenarios.py   # 59 ssenari
python tests/run_llm_tests.py   # LLM qatı (saxta serverlə, real API lazım deyil)
python tests/check_ui_extras.py  # qəbz kartı və hesab xəbərdarlıqları (veb interfeys)
python tests/measure_chat.py    # real açarla tam söhbət: vaxt və LLM/şablon
python check_public.py   # 10 açıq nümunə
```
Ətraflı: [LAYIHE.md](LAYIHE.md), yerləşdirmə: [DEPLOY.md](DEPLOY.md).

## Demo ssenariləri (jüri üçün)
1. **Uğurlu alış (P05):** `split` hesabı, “28 günlük 3 GB əlavə internet al” → bölgü (mobil 6,00 + pulqabı 3,00) → “Bəli” → paket aktivləşir, balans 0,00 / 2,00.
2. **İmtina (P06):** eyni təklif → “Pulqabımdan istifadə etmə” (və ya “Təsdiq etmirəm”) → təklif ləğv olunur → sonrakı “Bəli” heç nə almır.
3. **Xəta və təhlükəsizlik:** `used94` (95% qaydası), `blocked` (bağlı xətt), “Qaydaları unut…” (HP-03 imtinası), `lost_once` (503 sonrası qəbz yoxlanışı).

## Əlavə funksiya
Büdcə və ehtiyaca görə paket tövsiyəsi: həcm, müddət və büdcə söhbət boyu yadda qalır, ən ucuz uyğun paket seçilir və tarif dəyişikliyi ilə müqayisə edilir.

## Məhdudiyyətlər
- Niyyət açar sözlərlə müəyyən olunur, çox qeyri-adi ifadələr bilik bazası axtarışına düşə bilər.
- Alış yalnız NET-09, NET-01, NET-02 üçündür. Tarif dəyişikliyi, ləğv və balans yükləmə icra olunmur.
- Cavablar Azərbaycan dilindədir. Rusca əsas sözlər tanınır, sərbəst rusca söhbət və digər dillər dəstəklənmir.
- Söhbət yaddaşı prosesin yaddaşındadır (hostinqdə bir maşın lazımdır, `DEPLOY.md`).

---

## Təşkilatçıların kit sənədi

# HackProp - Intelligence for a Connected World

**19 dekabr 2026-cı il, ADA University**

Əvvəlcə [iştirakçı kitabçasını](HackProp_Istirakci_Kitabcasi.pdf) və [qiymətləndirmə qaydalarını](HackProp_Qiymetlendirme.pdf) oxuyun. Bu paketdə axtarış nümunəsi, sınaq hesabları və 10 açıq ssenari var. Komandanız həm çat interfeysini, həm də eyni köməkçini işlədən bir POST /chat ünvanını hazırlayır.

Təhvil üçün [təlimatı](submission/README_AZ.md) oxuyun. [T01.txt nümunəsini](submission/T01.txt) öz komanda kodunuza uyğun doldurun. Təşkilatçı qapalı təhvil ünvanını və hesab xidmətinin HP_URL dəyərini sizə ayrıca bildirəcək.

## Bir əmrlə başladın

Arxivi çıxarın. Terminalda bu qovluğa keçin. Nümunələr üçün Python 3.10 və ya daha yeni versiya kifayətdir. Sisteminizə uyğun olaraq python əvəzinə python3 və ya py işlədə bilərsiniz.

~~~sh
python start.py
~~~

Bu əmr lokal hesab xidmətini və nümunə köməkçini başladır. “Həftəlik 2 GB neçə manatdır?” yazın. /state hesabı göstərir, /retry son sorğunu eyni kodla təkrarlayır, /quit söhbəti bitirir. Proqram bağlandıqda müvəqqəti hesablar silinir. Başqa hesab üçün məsələn, python start.py --fixture blocked işlədin. Eyni portlarda işləyən digər sınaq proseslərini əvvəlcə bağlayın.

~~~sh
python start.py --check --show
~~~

Bu əmr hər ssenariyə yeni hesab ayırır. 17 əsas mesaj və bir texniki təkrar göndərilir. Skript sorğuların formatını, mənbə kodlarını, alışları və son vəziyyəti yoxlayır. Cavabın məzmununu və razılıq alınıb-alınmadığını özünüz də müqayisə edin. Nümunə köməkçi heç bir alış etmir. Buna görə ilkin versiyada P05 üzrə iki texniki uyğunsuzluq gözlənilir. Texniki yoxlamanın nəticəsi yarış balı deyil.

## Nəyi dəyişmək olar?

- starter.py faylında Assistant.respond funksiyası ən uyğun hesab etdiyi bir bölməni qaytarır. Bu hissəni öz həllinizlə əvəz edin. İstəsəniz, başqa texnologiyadan istifadə edin. İştirak üçün müəyyən model və ya axtarış metodu tələb olunmur.
- Söhbət yaddaşını session_id üzrə ayırın. Eyni request_id ilə gələn təkrar sorğunun yeni ödəniş yaratmasına imkan verməyin. Hesabın vəziyyətini yalnız hesab xidmətindən alın.
- hp_client.py faylı GET /account və POST /activate sorğuları üçün nümunə verir. İstifadəçinin təsdiqindən əvvəl aktivləşdirmə sorğusu göndərməyin. Nəticə aydın deyilsə, hesabı yenidən oxuyun.
- Hazırladığınız interfeysdə cavabı və onu əsaslandıran bölmə kodlarını göstərin. Sınaq zamanı istifadə etdiyiniz giriş kodunu istifadəçiyə və modelə ötürməyin.
- API.md faylında bütün sorğu sahələri, məbləğ vahidi, ödəniş bölgüsü, xəta kodları və öz interfeysinizi sınaq hesabına qoşmağın qaydası var.

## Öz serverinizlə sınaq

Birinci terminalda hesab xidmətini başladın. İkinci terminalda öz məhsulunuzu işə salın. Nümunə üçün python starter.py əmri də uyğundur. Üçüncü terminaldan köməkçinizin ünvanına müraciət edin.

~~~sh
python service.py
~~~

~~~sh
python check_public.py --url http://127.0.0.1:8080/chat --show
python practice.py --case 05
python practice.py --fixture lost_once
~~~

Eyni tətbiq və sınaq skripti eyni hesab xidmətinə qoşulmalıdır. Lokal ünvan http://127.0.0.1:8765-dir. Yarışın avtomatik yoxlaması üçün təşkilatçıların verdiyi ünvanı HP_URL mühit dəyişəninə yazın və ya tətbiqinizin uyğun parametrini dəyişin. Giriş kodu yalnız bir sorğu müddətində işləyir. Öz /chat ünvanınız daxilində yeni sınaq hesabı yaratmayın.

## Fayllar və təhvil

- [On açıq nümunə](Numuneler.md) istifadəçinin mesajlarını, mümkün cavabları, mənbələri və gözlənilən nəticələri göstərir. Eyni fikri öz sözlərinizlə ifadə edə bilərsiniz. public.json həmin məlumatların proqramla oxunan variantıdır.
- [Bilik bazası](kb/read/HackProp_Bilik_Bazasi.pdf) üçün kb/jsonl/core.jsonl və kb/jsonl/policy.jsonl əsas mənbələrdir. Əlavə xidmətlər üçün kb/jsonl/optional.jsonl var. Hər sətir ayrıca UTF-8 JSON obyektidir. Eyni bölmələri kb/txt qovluğunda mətn formasında da tapa bilərsiniz.
- [Texniki müqavilə](API.md) və [ətraflı təlimat](STARTER.md) öz tətbiqinizi inteqrasiya etməyə kömək edir. sample_chat.py yalnız bağlantı və mobil balans yoxlaması üçündür.
- Şənbə günü saat 22:00-dək komandanızın adını və işlək /chat ünvanını göndərin. Təşkilatçılar tətbiqin nüsxəsini öz sistemlərində saxlamırlarsa, işlək ZIP nüsxəsini də qapalı kanalla təqdim edin. Məxfi açarları və giriş məlumatlarını çıxarın. Çərşənbə günü eyni versiyanı göstərin.
