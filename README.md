# Carenda

Carenda — avtomobil ijarasini boshqarish platformasi. U Telegram Mini App sifatida ishlaydi: arendator (avtopark egasi) mashinalari, haydovchilari, shartnomalari va to'lov jadvallarini bitta joyda yuritadi, ijarachi esa o'z shartnomasi va to'lovlarini ko'radi. Bot to'lov muddati yaqinlashganda va o'tib ketganda eslatma yuboradi.

## Imkoniyatlar

- **Avtopark** — mashinalar va haydovchilar ro'yxati, mashina holati.
- **Shartnomalar** — oylik to'lov jadvali avtomatik tuziladi, har bir shartnomaga noyob kod beriladi, shartnomani yopish va to'lovlarni keyinga surish mumkin. To'liq to'langan shartnomada mashina ijarachiga o'tgan deb belgilansa, u ro'yxatdan va tarif limitidan chiqadi, tarixi saqlanadi.
- **To'lovlar** — to'lov qabul qilinadi; ortiqcha summa keyingi oylarga o'tadi, qolgan qarzdan ko'p summa qabul qilinmaydi. Har bir tushgan summa tarixda alohida saqlanadi, qarzdor va'da qilgan sanani yozib qo'yish mumkin.
- **Dashboard** — tushum, qarzdorlik va muddati o'tgan to'lovlar.
- **Excel eksport** — shartnoma va to'lovlarni yuklab olish.
- **Ijarachi taklif qilish** — arendator havola yoki QR kod yuboradi, ijarachi uni ochib, telefon raqamini yuborishi bilan bog'lanadi. Arendatorga xabar keladi va u begona odamni bitta tugma bilan uzadi. Shartnoma faqat bog'langan ijarachi bilan tuziladi, bitta ijarachi bir nechta arendatorga bog'lana oladi.
- **Ijarachi kabineti** — ijarachi o'z shartnomalari va to'lov jadvalini ko'radi.
- **Telegram eslatmalari** — to'lovdan oldin, to'lov kuni va muddati o'tganda. Soati, necha kun oldin va qanchalik tez-tez borishini har bir arendator Sozlamalarda o'zi tanlaydi (boshida: 09:00 Toshkent vaqti, 7 kun oldin, muddati o'tsa har kuni).
- **Obuna** — sinov muddati, tariflar, to'lov so'rovlarini superadmin tasdiqlaydi. Superadminlarning har bir amali jurnalga yoziladi: kim, qachon, nima qilgani.

## Rollar

| Rol | Kim |
|---|---|
| `superadmin` | Platforma admini: obunalar va sozlamalar |
| `arendator` | Avtopark egasi (tenant). Har bir ma'lumot o'z egasiga bog'langan |
| `ijarachi` / `user` | Mashinani ijaraga olgan mijoz |

## Texnologiyalar

| Qism | Stek |
|---|---|
| Backend | Python 3.12+, Django 6, Django REST Framework, PostgreSQL |
| Fon vazifalari | Celery + Redis (Redis bo'lmasa vazifalar darhol, shu jarayonda bajariladi) |
| Bot | aiogram 3, APScheduler |
| Frontend | Next.js 16, React 19, TypeScript, Tailwind CSS 4 |
| Deploy | Docker Compose, Caddy (avtomatik HTTPS) |

## Loyiha tuzilishi

```
.
├── carenda_backend/        Django API va Telegram bot
│   ├── apps/users/         foydalanuvchilar, Telegram auth, obunalar, superadmin
│   ├── apps/fleet/         mashinalar, haydovchilar, shartnomalar, to'lovlar, Excel
│   ├── apps/bot/           bot handlerlari, eslatmalar, Celery vazifalari
│   └── config/             sozlamalar, URL'lar, Celery
├── carenda_frontend/       Next.js Mini App
├── docker-compose.yml      to'liq stek: db, redis, backend, bot, celery, frontend
├── Caddyfile               production uchun reverse proxy
├── start.sh                lokal stekni bitta buyruq bilan ishga tushirish
└── DEPLOYMENT.md           serverga joylash bo'yicha qo'llanma
```

## Lokal ishga tushirish

### Talablar

- Python 3.12+ va [uv](https://docs.astral.sh/uv/)
- Node.js 20+
- PostgreSQL (majburiy)
- Redis (ixtiyoriy)
- `cloudflared` (Mini App'ni telefonda sinash uchun, ixtiyoriy)
- @BotFather'dan olingan bot tokeni

### 1. Sozlamalar

```bash
cp .env.example .env
```

`.env` faylida kamida `SECRET_KEY`, `DATABASE_URL`, `BOT_TOKEN` va `ADMIN_TELEGRAM_ID` ni to'ldiring. Bot `@C_arenda_bot` bo'lmasa, `BOT_USERNAME` ni ham yozing: taklif havolalari shu botga olib boradi. Backend avval `./.env`, keyin `carenda_backend/.env` ni o'qiydi (ikkinchisi ustun).

### 2. Bitta buyruq bilan

```bash
./start.sh              # backend, celery worker, bot, frontend (dev) va Cloudflare tunnel
./start.sh --no-tunnel  # faqat lokal: http://localhost:3000
./start.sh --prod       # frontendni production rejimida (build + start)
./start.sh --stop       # hammasini va ochiq qolgan tunnelni yopish
```

Tunnel ochilganda uning manzili ikkala `.env` dagi `WEBAPP_URL` ga yoziladi va botning menyu tugmasiga o'rnatiladi. Loglar `.logs/` papkasida. To'xtatish: `Ctrl+C`.

### 3. Qo'lda (alohida-alohida)

Backend:

```bash
cd carenda_backend
uv sync
uv run python manage.py migrate
uv run python manage.py runserver 0.0.0.0:8000   # API: /api/v1/, health: /api/v1/health/
uv run python manage.py runbot                   # Telegram bot + kunlik eslatmalar
uv run python manage.py seed_demo                # demo ma'lumotlar (ixtiyoriy)
```

Frontend:

```bash
cd carenda_frontend
npm install
npm run dev     # http://localhost:3000
```

`DEBUG=True` bo'lsa frontend Telegram'siz ham ishlaydi: initData bo'lmasa `Authorization: tma dev` yuboriladi va backend dev-foydalanuvchi yaratadi.

### Docker bilan

```bash
docker compose up --build
```

Frontend — `http://localhost:3000`, backend — `http://localhost:8000`.

## Testlar va lint

```bash
cd carenda_backend
uv run python manage.py test        # PostgreSQL ishlab turishi kerak
uv run ruff check .
uv run ruff format .

cd ../carenda_frontend
npm run lint
```

Testlar vaqtida Telegram'ga hech qanday so'rov ketmaydi.

## Production

Serverga joylash, HTTPS (Caddy), bot va Mini App tugmasini sozlash, zaxira nusxa olish — [DEPLOYMENT.md](DEPLOYMENT.md) da.
