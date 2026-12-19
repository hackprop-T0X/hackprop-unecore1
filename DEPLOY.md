# Fly.io-ya yerləşdirmə

Köməkçi yalnız Python standart kitabxanasından istifadə edir. Konteynerdə `app.py` işləyir: `POST /chat`, çat səhifəsi (`/`) və `GET /healthz`.

## Addımlar (bir dəfə)

1. `flyctl` quraşdırın və daxil olun (hesab və ödəniş kartı Fly.io-nun tələbidir):
   ```
   fly auth login
   ```
2. Layihə qovluğunda tətbiqi yaradın (`fly.toml`-dakı adı dəyişə bilərsiniz):
   ```
   fly launch --no-deploy --copy-config
   ```
3. Təşkilatçıların verdiyi hesab xidməti ünvanını yazın:
   ```
   fly secrets set HP_URL=https://TESKILATCILARIN-UNVANI
   ```
4. Yerləşdirin:
   ```
   fly deploy
   ```
5. Bir maşın olduğundan əmin olun (söhbət yaddaşı prosesin yaddaşındadır):
   ```
   fly scale count 1
   ```
6. Ünvanı yoxlayın: `https://<ad>.fly.dev/healthz` cavab olaraq `{"ok": true}` verməlidir. Təhvil ünvanı: `https://<ad>.fly.dev/chat`.

## İsteğe bağlı LLM qatı

Açar yalnız Fly secrets-də saxlanır (repoya, ZIP-ə, `fly.toml`-a yazılmır):
```
fly secrets set ANTHROPIC_API_KEY=...
```
Açar yoxdursa köməkçi əvvəlki kimi, LLM-siz işləyir. Söndürmək üçün: `fly secrets unset ANTHROPIC_API_KEY` və ya `fly secrets set HP_LLM=0`.

## Vacib

- **Yalnız bir maşın.** İki maşın olsa, eyni söhbətin mesajları fərqli maşınlara düşə bilər və təklif itər.
- **HP_URL.** Təyin edilməyibsə, köməkçi `http://127.0.0.1:8765` ünvanına müraciət edəcək və hesabı oxuya bilməyəcək.
- **Veb səhifə.** Çat səhifəsi hesab xidmətinin `/practice/turn` ünvanını istifadə edir. Təşkilatçıların xidmətində məşq rejimi olmaya bilər, onda səhifə işləməz. `POST /chat` bundan asılı deyil.
- **Yeniləmə.** Kodu dəyişdikdən sonra yalnız `fly deploy` edin. Saat 22:00-dan sonra məhsulu dəyişməyin.
- **Jurnal.** Köməkçi giriş kodlarını jurnala yazmır. Yoxlama üçün: `fly logs`.

## Yerli yoxlama (Docker varsa)

```
docker build -t unecore .
docker run --rm -p 8080:8080 -e HP_URL=http://host.docker.internal:8765 unecore
```

## Railway (alternativ)

`railway.json` və `Dockerfile` hazırdır. Railway PORT dəyişənini özü verir, köməkçi onu oxuyur.

1. railway.app-da hesab açın, "New Project → Deploy from GitHub repo" (və ya `railway up`) seçin.
2. Variables bölməsində `HP_URL` dəyişənini təşkilatçıların ünvanı ilə yazın.
3. Settings → Networking → "Generate Domain" ilə açıq ünvan alın.
4. Replica sayı 1 qalmalıdır (`railway.json`-da `numReplicas: 1`).

## "Boş tətbiq" yoxlaması (yerləşdirmədən dərhal sonra)

Server qalxıb, səhifə açılır, `/chat` düzgün JSON qaytarır, səhv sorğunu rədd edir:

```
python tests/check_deploy.py https://<ad>.fly.dev
```

Hesab xidməti məşq rejimindədirsə (məsələn lokal `service.py` tuneli), tam alış axınını da yoxlamaq olar:

```
python tests/check_deploy.py https://<ad>.fly.dev --hp https://HESAB-XIDMETI
```

Çıxış kodu 0 olmalıdır (hamısı keçdi).
