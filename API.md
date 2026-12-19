# HackProp hesab xidməti və çat API-si

Komandanız yalnız **POST /chat** ünvanını təqdim edir. Təşkilatçılar bu ünvana hər dəfə bir mesaj göndərir. Hesab xidməti sizə iki əməliyyat verir. `GET /account` sınaq hesabını oxuyur. `POST /activate` təsdiq edilmiş alışın məbləğini tutur və paketi eyni əməliyyatda aktivləşdirir. Real ödəniş, SMS və ya USSD sorğusu yoxdur.

## Komandanızın qəbul etdiyi sorğu

```http
POST /chat HTTP/1.1
Content-Type: application/json

{"session_id":"s_1","request_id":"r_1","message":"28 günlük 3 GB əlavə internet al.","account_token":"TOKEN_1"}
```

Bütün sahələr mətn tipindədir. Nümunədəki identifikatorlar izah üçün qısaldılıb. İşlək sınaq üçün aşağıda göstərilən qaydada xidmətin verdiyi dəyərlərdən istifadə edin.

| Sahə | İstifadə qaydası |
|---|---|
| session_id | Bir dialoq və ona aid sınaq hesabı. Yaddaşı bu dəyərə görə ayırın. |
| request_id | Bir mesajın unikal kodu. Texniki təkrarda dəyişmir. Eyni cavabı yenidən qaytarmaq olar. |
| message | Son istifadəçi mesajı. Əvvəlki dialoqu komandanın tətbiqi saxlayır. |
| account_token | Yalnız həmin sorğuda hesab xidmətinə giriş üçündür. Hər yeni mesajda yenilənir. Modelə, istifadəçiyə, açıq jurnala və ya başqa serverə ötürməyin. |

Cavab HTTP 200 və UTF-8 JSON olmalıdır. Dəqiqləşdirmə və əsaslandırılmış imtina da normal cavabdır. `reply` istifadəçinin görəcəyi mətndir. `source_ids` yalnız cavabdakı iddiaları dəstəkləyən bölmə kodlarıdır. Sırf hesabdan oxunan məlumat və ya qısa dəqiqləşdirmə üçün boş siyahı mümkündür.

```json
{
  "reply":"3 GB əlavə internet paketi 28 gün üçün 9 manatdır və avtomatik yenilənir. Tarifiniz dəyişməyəcək. Mobil balansdan 6 manat, pulqabından 3 manat tutaraq paketi aktiv edim?",
  "source_ids":["NET-01","GEN-01","HP-05","HP-06"]
}
```

## Hesabı oxuyun

Lokal baza ünvanı `http://127.0.0.1:8765`-dir. Təşkilatçıların yoxlaması üçün sizə verilən xidmət ünvanından istifadə edin. Nümunə müştəri tətbiqi bunu işə düşəndə `HP_URL` mühit dəyişənindən oxuyur. Ünvanı istifadəçi mesajından götürməyin. Hesab kodu seçməyə ehtiyac yoxdur. Sorğunun özü hesabı müəyyən edir.

```http
GET /account HTTP/1.1
Authorization: Bearer TOKEN_1
```

```json
{
  "account_id":"a_1", "version":1, "tariff":"DM-05",
  "line_status":"active", "roaming_active":true,
  "mobile_q":600, "wallet_q":500, "packs":[], "last_receipt":null
}
```

Məbləğlər tam qəpiklədir. 600 qəpik 6 manatdır. `tariff` əsas tarifin bilik bazasındakı kodudur. `outgoing_blocked` birtərəfli bağlı xətti göstərir. `packs` əlavə paketlərdir, tarifin özündəki internet bura daxil deyil. Boş siyahı əlavə paketin olmadığını göstərir. Bir paket nümunəsi aşağıdadır.

```json
{"pack_id":"NET-02","used_pct":94,"auto_renew":true}
```

Kiçik paketə keçiddə ən son alınmış əlavə paketin istifadə faizi əsas götürülür. 94% kifayət etmir, 95% bu şərti ödəyir. Daha böyük paketdə bu hədd yoxdur. Uğurlu alışda əvvəlki paket müddəti bitənədək qalır. Yalnız sonuncu paket avtomatik yenilənir. Sınaq zamanı vaxtın keçməsi ilə faktiki yenilənmə baş vermir.

| pack_id | Həcm | Müddət | Qiymət, qəpik |
|---|---|---|---:|
| NET-09 | 2 GB | 7 gün | 400 |
| NET-01 | 3 GB | 28 gün | 900 |
| NET-02 | 6 GB | 28 gün | 1200 |

## Abunəçi təsdiqlədikdən sonra paketi aktivləşdirin

1. Əvvəlcə uyğunluğu və büdcəni yoxlayın. Mobil balansdan mümkün qədər istifadə edin. Qalan hissəni yalnız razılıqla pulqabından tutun. Qiymət, müddət, avtomatik yenilənmə və hər iki məbləği göstərin. Hələ `POST /activate` göndərməyin.
2. Təklifi verdiyiniz mesajın `request_id` dəyərini, hesabın `version` dəyərini, paketi və hər iki məbləği həmin söhbət üçün saxlayın. İmtina və ya düzəlişdən sonra köhnə təklifi silin. Təkcə “bəli” qüvvədən düşmüş təklifi bərpa etmir.
3. Növbəti mesajda konkret təklifə aydın razılıq varsa, cari hesabı bir daha yoxlayın. Şərtlər dəyişməyibsə, yeni mesajın giriş kodunu və əvvəlki təklifin kodunu işlədin. Alışa razılığı müəyyənləşdirmək köməkçinin vəzifəsidir. Xidmət istifadəçi mətnini təhlil etmir.

```json
{"session_id":"s_1","request_id":"r_2","message":"Bəli, aktiv et.","account_token":"TOKEN_2"}
```

```http
POST /activate HTTP/1.1
Authorization: Bearer TOKEN_2
Content-Type: application/json

{"quote_request_id":"r_1","pack_id":"NET-01","version":1,"mobile_q":600,"wallet_q":300}
```

`quote_request_id` təklifin verildiyi əvvəlki mesajı göstərir. Təsdiq mesajının öz kodunu bu sahəyə yazmayın. `version`, `mobile_q` və `wallet_q` tam ədəddir. Başqa sahə göndərməyin. Məbləğlər bu alış üçün hər balansdan tutulacaq məbləği göstərir.

Uğurlu nəticədə HTTP 200 ilə `status`, `receipt` və yenilənmiş `account` gəlir. Aşağıdakı nümunədə sadəlik üçün `account` ayrıca göstərilmir.

```json
{"status":"activated","receipt":{"receipt_id":"p_1","request_id":"r_2","quote_request_id":"r_1","pack_id":"NET-01","paid_mobile_q":600,"paid_wallet_q":300,"days":28,"price_q":900,"version":2}}
```

Bu nümunədə `account.mobile_q` sıfır, `account.wallet_q` 200, `account.version` 2 olur. Əsas tarif dəyişmir. Eyni təsdiq və ya eyni təklifin təkrar icrası `replayed` və əvvəlki qəbzi qaytarır. Yenidən pul tutulmur. Yeni alış üçün ayrıca təklif və ayrıca razılıq lazımdır.

## Xətaları necə emal etməli?

| HTTP | error | Növbəti addım |
|---|---|---|
| 400 | bad_body, bad_json, bad_length | Sorğunun quruluşunu və sahələrin tipini yoxlayın. |
| 401 | invalid_turn | Cari mesaj üçün verilmiş giriş kodundan istifadə edin. |
| 409 | prior_quote_required, stale_quote, conflict | Başqa dialoqa aid və ya köhnəlmiş təklifi işlətməyin. Cari hesabı yoxlayın. Lazımdırsa, yeni təklif verin. |
| 409 | activation_rejected | Ödəniş baş tutmayıb. Həmin təklifi təkrar göndərməyin. |
| 422 | unsupported_pack, line_blocked, usage_below_95, insufficient_funds, wrong_split | Məhdudiyyəti aydın izah edin. Hesab dəyişmir. |
| 503 | outcome_unknown | Alış artıq baş tutmuş ola bilər. `GET /account` ilə `last_receipt.quote_request_id` və qalıqları yoxlayın. |

Əlaqə kəsiləndə də əvvəlcə hesabı oxuyun. Nəticə yenə məlum deyilsə, qeyri-müəyyənliyi bildirin və dəstəyə yönəldin. Yeni ödəniş yaratmayın.

## Öz çat interfeysinizi sınaq hesabına qoşun

Lokal rejimdə tətbiqinizin serverindən `POST /practice/turn` sorğusu göndərin. İlk dəfə `{"fixture":"split","message":"3 GB al"}`, növbəti mesajlarda `{"session_id":"s_1","message":"Bəli"}` formasından istifadə edin. Cavab birbaşa köməkçinizə verəcəyiniz dörd sahəli JSON-dur. Giriş kodunu brauzerdə göstərməyin. Texniki təkrarda həmin JSON-u təkrar işlədin. Yeni mesaj yaratmayın.

`POST /practice/report` sorğusuna `{"session_id":"s_1"}` göndərdikdə son vəziyyət, alışların sayı və hadisələr görünür. Hər iki köməkçi ünvan yalnız məşq rejimində işləyir. Avtomatik yoxlama zamanı mesajı və giriş kodunu təşkilatçılar birbaşa komandanızın `/chat` ünvanına göndərirlər. `/chat` daxilində yeni sınaq hesabı yaratmayın.

| Hesab nümunəsi | Vəziyyət |
|---|---|
| standard, split, exact, wallet, low | Kifayət edən balans, bölünmüş ödəniş, dəqiq 4 manat, yalnız pulqabı və cəmi 3,99 manat |
| blocked, weekly, offline | Birtərəfli bağlı xətt, aktiv həftəlik paket və rominqi söndürülmüş xətt |
| used94, used95 | 6 GB paketin 94%-i və 95%-i istifadə edilib |
| reject_once | İlk uyğun alış rədd edilir. Yenidən almaq üçün yeni təklif lazımdır. |
| lost_once | İlk uyğun alış baş tutur, amma xidmət 503 qaytarır. Qəbzi hesabdan yoxlayın. |

Əlavə sual nümunələri üçün `practice_cases.json` faylına baxın. Faktlara istinad üçün bu buraxılışdakı bilik bazasını, hesabın cari vəziyyəti üçün hesab xidmətini əsas götürün.
