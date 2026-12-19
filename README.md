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
