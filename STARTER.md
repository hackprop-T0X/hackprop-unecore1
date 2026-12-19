# HackProp - Intelligence for a Connected World

**19 dekabr 2026-cı il, ADA University**  
Təşkilatçılar    ADA University, Azercell və ADA University Foundation

Əvvəlcə [iştirakçı kitabçasını](HackProp_Istirakci_Kitabcasi.pdf) oxuyun. Hazırlayacağınız məhsulun çat interfeysi və bir `POST /chat` ünvanı olmalıdır. Eyni köməkçi hər ikisinə cavab verməlidir. Sınaq hesabını və paket alışını idarə edən xidməti hazır veririk. Nümunə kodunu dəyişmək və ya istənilən başqa texnologiyadan istifadə etmək olar.

## İlk bağlantı

Nümunələr Python 3.10 və daha yeni versiyalarla işləyir. Əlavə paket tələb olunmur. Arxivi çıxarın. Aşağıdakı əmrləri həmin qovluqda ayrı-ayrı terminallarda başladın. Sisteminizdə uyğun əmri seçin (`python`, `python3` və ya `py`).

**1. Hesab xidmətini başladın.**

```sh
python service.py
```

Xidmət bu kompüterdə 8765 portunda işləyir. Sınaqların vəziyyəti `practice.sqlite3` faylında saxlanır.

**2. Bağlantı nümunəsini başladın.**

```sh
python sample_chat.py
```

Bu nümunə yalnız hesabı oxuyur və mobil balansı qaytarır. Öz köməkçinizi yazarkən `answer` funksiyasını əvəz edin və ya öz serverinizi qoşun. Çat interfeysini komandanız hazırlayır.

**3. Mesaj göndərin.**

```sh
python practice.py --message "Mobil balansım nə qədərdir?"
```

`split` hesabında 6 manat mobil balans və 5 manat pulqabı qalığı var. Nümunə cavabında 6,00 AZN görməlisiniz. Lokal sınaq üçün heç bir modelə və ya ödənişli xidmətə sorğu göndərilmir.

## Öz məhsulunuzu yoxlayın

```sh
python practice.py --url http://127.0.0.1:8080/chat --case 05
python practice.py --url http://127.0.0.1:8080/chat --fixture used95
python selftest.py
```

İlk əmr təklif, təsdiq və eyni sorğunun təkrarını yoxlamağa kömək edir. İkinci əmr yeni dialoq açır. `/state` hesabı göstərir, `/retry` son sorğunu təkrarlayır, `/quit` söhbəti bitirir. Hər yeni sınaq üçün yeni hesab yaradılır. Son əmr yalnız təqdim olunmuş hesab xidmətini yoxlayır.

`practice_cases.json` faylında 10 açıq nümunə var. `practice.py` cavabı, vaxtı, hesabı və gözlənilən nəticəni göstərir. Ekrandakı OK işarəsi JSON formatına və bölmə kodlarına aiddir. Cavabın məzmununu və əməliyyatları ayrıca yoxlayın.

## Materiallar

- [API qaydaları və tam alış nümunəsi](API.md) sorğu sahələrini, təsdiqi, xəta kodlarını və öz çatınızı qoşmağı izah edir.
- [Bilik bazasının PDF nüsxəsi](kb/read/HackProp_Bilik_Bazasi.pdf) bütün xidmətləri bir kitabçada göstərir.
- `kb/jsonl/core.jsonl` və `kb/jsonl/policy.jsonl` ümumi sınaqlar üçün 95 məlumat bölməsi və 8 qaydadır. `kb/jsonl/optional.jsonl` əlavə funksiyalar üçün 58 bölmədir. Bütün fayllar UTF-8 formatındadır.
- Hər JSONL sətrində `source_id`, `title`, `text`, `topic`, `scope`, `references` və PDF-dəki `page` var. Axtarış zamanı mənbə kodunu saxlayın. `kb/txt` qovluğunda eyni məlumatlar sadə mətn formasındadır. Bir formatı seçmək kifayətdir.
- `accounts.json` sınaq hesablarını, `hp_client.py` isə xidmətə müraciət nümunələrini verir. Yoxlama zamanı hesabdakı məbləğlər dəyişə bilər. Məbləğləri kodda sabit yazmayın.

## Təhvil

Şənbə günü saat 22:00-dək komandanızın adını və təşkilatçıların qoşula biləcəyi tam `POST /chat` ünvanını göndərin. Tətbiqin nüsxəsi təşkilatçılarda saxlanmırsa, işlək nüsxəni də qapalı kanalla ZIP faylında göndərin. Bütün kodu, interfeysi, model parametrlərini və təlimatlarını, məlumatları və ya indeksləri, asılılıqların versiyalarını və işə salma qaydasını daxil edin. API açarlarını, giriş məlumatlarını, sınaq jurnallarını və real şəxsi məlumatları arxivə əlavə etməyin.

Yoxlamadan əvvəl hesab xidməti üçün təşkilatçıların bildirdiyi ünvanı seçin. `localhost` yalnız öz kompüterinizdən əlçatandır. Modellər üçün yetərli vəsait saxlayın. Çərşənbə günü şənbə versiyasını yeni sınaq hesabı ilə nümayiş etdirin.
