#!/usr/bin/env bash
# ==============================================================================
# Carenda — bitta buyruq bilan to'liq lokal ishga tushirish
#
#   ./start.sh            backend + celery worker + bot + frontend (dev) + Cloudflare tunnel
#   ./start.sh --prod     frontendni production rejimida (build + start) ishga tushiradi
#   ./start.sh --no-tunnel  tunnelsiz, faqat lokal (http://localhost:3000)
#   ./start.sh --stop     hammasini to'xtatadi va ochiq qolgan tunnelni ham yopadi
#
# To'xtatish: Ctrl+C. Tunnel yana 30 daqiqa ochiq turadi: shu vaqtda qayta ishga tushirilsa,
# manzil o'zgarmaydi, ya'ni botdagi eski tugmalar ham ishlayveradi.
# Loglar: .logs/ papkasida (backend.log, bot.log, frontend.log, tunnel.log, worker.log)
#
# Sozlanadigan o'zgaruvchilar (ixtiyoriy):
#   PG_CONTAINER=my_postgres  REDIS_CONTAINER=redis_container  TUNNEL_KEEP_MIN=30
# ==============================================================================

set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$ROOT/carenda_backend"
FRONTEND_DIR="$ROOT/carenda_frontend"
LOG_DIR="$ROOT/.logs"
PG_CONTAINER="${PG_CONTAINER:-my_postgres}"
REDIS_CONTAINER="${REDIS_CONTAINER:-redis_container}"
TUNNEL_KEEP_MIN="${TUNNEL_KEEP_MIN:-30}"

PROD=0
TUNNEL=1
STOP=0
for arg in "$@"; do
    case "$arg" in
        --prod) PROD=1 ;;
        --no-tunnel) TUNNEL=0 ;;
        --stop) STOP=1 ;;
        -h|--help) sed -n 2,17p "$0"; exit 0 ;;
        *) echo "Noma'lum parametr: $arg (yordam: ./start.sh --help)"; exit 1 ;;
    esac
done

GREEN='\033[0;32m'; BLUE='\033[0;34m'; CYAN='\033[0;36m'
YELLOW='\033[1;33m'; RED='\033[0;31m'; BOLD='\033[1m'; NC='\033[0m'

info() { echo -e "${BLUE}▶${NC} $*"; }
ok()   { echo -e "${GREEN}✅${NC} $*"; }
warn() { echo -e "${YELLOW}⚠️  $*${NC}"; }
die()  { echo -e "${RED}❌ $*${NC}"; exit 1; }

# Django is secure by default (DEBUG off). Local development turns it on here; --prod
# keeps it off, which also needs a strong SECRET_KEY (settings refuse to start without one).
if [ "$PROD" -eq 1 ]; then
    export DEBUG=False
    python3 - "$ROOT/.env" "$BACKEND_DIR/.env" <<'PY'
import re, secrets, sys
files = [f for f in sys.argv[1:] if __import__("os").path.exists(f)]
def weak(v):
    v = v.strip().strip("'\"")
    return v.startswith("django-insecure") or len(v) < 40 or len(set(v)) < 10
texts = {f: open(f).read() for f in files}
keys = [m.group(1) for t in texts.values() for m in [re.search(r"^SECRET_KEY=(.*)$", t, re.M)] if m]
if not keys or any(weak(k) for k in keys):
    new = secrets.token_urlsafe(50)
    for f, t in texts.items():
        if re.search(r"^SECRET_KEY=", t, re.M):
            t = re.sub(r"^SECRET_KEY=.*$", f"SECRET_KEY={new}", t, flags=re.M)
        else:
            t = t.rstrip("\n") + f"\nSECRET_KEY={new}\n"
        open(f, "w").write(t)
    print("   🔑 Zaif SECRET_KEY o'rniga yangi kuchli kalit .env fayllarga yozildi.")
PY
else
    export DEBUG="${DEBUG:-True}"
fi

port_open() { nc -z 127.0.0.1 "$1" >/dev/null 2>&1; }

# Oddiy "sleep" paytida bosilgan Ctrl+C ba'zan yo'qoladi: bash uni sleep'niki deb o'ylaydi.
nap() { sleep "$1" & wait $!; }

wait_for_port() {  # port, soniya, [jarayon: o'lib qolsa kutilmaydi]
    local end=$((SECONDS + $2))
    while [ "$SECONDS" -lt "$end" ]; do
        port_open "$1" && return 0
        [ -z "${3:-}" ] || kill -0 "$3" 2>/dev/null || return 1
        nap 0.1
    done
    return 1
}

is_process() {  # pid, buyruq satridagi matn (eski PID boshqa dasturga o'tib ketgan bo'lishi mumkin)
    [ -n "${1:-}" ] && ps -o command= -p "$1" 2>/dev/null | grep -qF -- "$2"
}

# --- Jarayonlarni boshqarish ---------------------------------------------------
NAMES=()
PIDS=()
LOGS=()
TAIL_PID=""
MIGRATE_PID=""
CLEANED=0
PID_FILE="$LOG_DIR/start.pid"

# "set -m" ostida ochilgan fon jarayoni o'z process group'iga ega bo'ladi: to'xtatishda uning
# bolalari ham o'ladi. Boshqa paytda u o'chiq turadi, aks holda Ctrl+C skriptga yetib bormaydi.
start_service() {  # nom, log fayl, papka, buyruq...  (shu nomli xizmat bo'lsa, o'rnini egallaydi)
    local name="$1" log="$2" dir="$3" i
    shift 3
    set -m
    (cd "$dir" && exec "$@") >>"$log" 2>&1 &
    set +m
    for ((i = 0; i < ${#NAMES[@]}; i++)); do
        if [ "${NAMES[$i]}" = "$name" ]; then PIDS[$i]=$!; return; fi
    done
    NAMES+=("$name"); PIDS+=("$!"); LOGS+=("$log")
}

service_pid() {  # nom
    local i
    for ((i = 0; i < ${#NAMES[@]}; i++)); do
        [ "${NAMES[$i]}" = "$1" ] && echo "${PIDS[$i]}"
    done
}

stop_groups() {  # pid... — yumshoq to'xtatadi, 3 soniyada tugamaganini majburan
    local pid n alive
    for pid in "$@"; do kill -TERM -- "-$pid" 2>/dev/null; done
    for ((n = 0; n < 30; n++)); do
        alive=0
        for pid in "$@"; do kill -0 -- "-$pid" 2>/dev/null && alive=1; done
        [ "$alive" -eq 0 ] && return
        nap 0.1
    done
    for pid in "$@"; do kill -KILL -- "-$pid" 2>/dev/null; done
}

cleanup() {
    [ "$CLEANED" -eq 1 ] && return
    CLEANED=1
    trap : INT TERM HUP  # ikkinchi Ctrl+C to'xtatishni yarmida uzib qo'ymasin
    echo ""
    info "Barcha xizmatlar to'xtatilmoqda..."
    [ -n "$TAIL_PID" ] && kill "$TAIL_PID" 2>/dev/null
    [ -n "$MIGRATE_PID" ] && kill -TERM -- "-$MIGRATE_PID" 2>/dev/null
    [ "${#PIDS[@]}" -gt 0 ] && stop_groups "${PIDS[@]}"
    rm -f "$PID_FILE"
    leave_tunnel
    ok "To'xtatildi. Xayr!"
}

# --- Cloudflare tunnel ----------------------------------------------------------
# Har bir yangi trycloudflare tunneli yangi manzil beradi: botdagi eski tugmalar o'ladi (ERROR
# 1033), yangi manzil esa DNS'da bir zumda paydo bo'lmaydi. Shuning uchun tunnel start.sh dan
# alohida yashaydi va keyingi ishga tushirishda qayta ishlatiladi.
TUNNEL_LOG="$LOG_DIR/tunnel.log"
TUNNEL_STATE="$LOG_DIR/tunnel.state"  # "pid manzil yopuvchi_pid"
TUNNEL_TARGET="http://localhost:3000"
CLOSER_MARK="carenda-tunnel-yopuvchi"
TUNNEL_PID=""
TUNNEL_URL=""

start_tunnel() {
    set -m
    nohup cloudflared tunnel --url "$TUNNEL_TARGET" </dev/null >"$TUNNEL_LOG" 2>&1 &
    TUNNEL_PID=$!
    set +m
    disown "$TUNNEL_PID" 2>/dev/null
}

stop_tunnel() {
    is_process "$TUNNEL_PID" "tunnel --url $TUNNEL_TARGET" && stop_groups "$TUNNEL_PID"
    rm -f "$TUNNEL_STATE"
    TUNNEL_PID=""
    TUNNEL_URL=""
}

# Ochilgan tunnelning manzilini kutadi. trycloudflare.com ba'zan bo'sh javob qaytaradi ("invalid
# UUID length: 0") — bu Cloudflare tomonidagi vaqtinchalik nosozlik, shuning uchun bir necha
# marta urinamiz.
await_tunnel_url() {
    local attempts=4 attempt end reason
    for ((attempt = 1; attempt <= attempts; attempt++)); do
        end=$((SECONDS + 45))
        reason="45 soniyada havola bermadi"
        while [ "$SECONDS" -lt "$end" ]; do
            # "api.trycloudflare.com" xato matnida uchraydi, u tunnel manzili emas
            TUNNEL_URL=$(grep -oE 'https://[-a-zA-Z0-9.]+\.trycloudflare\.com' "$TUNNEL_LOG" 2>/dev/null \
                | grep -v '//api\.' | head -n 1)
            if [ -n "$TUNNEL_URL" ]; then
                echo "$TUNNEL_PID $TUNNEL_URL" >"$TUNNEL_STATE"
                return 0
            fi
            if ! kill -0 "$TUNNEL_PID" 2>/dev/null; then reason="to'xtab qoldi"; break; fi
            nap 0.1
        done
        stop_tunnel
        [ "$attempt" -eq "$attempts" ] && return 1
        warn "cloudflared $reason (urinish $attempt/$attempts) — $((attempt * 3)) soniyadan keyin qayta urinamiz..."
        nap $((attempt * 3))
        start_tunnel
    done
}

# Manzilga tashqaridan so'rov yuboradi va HTTP kodni qaytaradi (530 = tunnel o'lgan, 000 = javob
# yo'q). Manzil to'g'ridan-to'g'ri Cloudflare DNS'idan so'raladi: oddiy DNS "bunday nom yo'q"
# javobini 1 daqiqa eslab qoladi va yangi manzil kech ko'rinadi.
tunnel_http() {  # yo'l
    local host="${TUNNEL_URL#https://}" dns ip
    dns=$(dig +short +time=2 +tries=1 NS trycloudflare.com 2>/dev/null | head -n 1)
    if ip=$(dig +short +time=2 +tries=1 "@${dns:-1.1.1.1}" "$host" A 2>/dev/null); then
        ip=$(echo "$ip" | grep -E '^[0-9.]+$' | head -n 1)
        [ -n "$ip" ] || { echo 000; return; }
        curl -s -o /dev/null -m 6 -w '%{http_code}' --resolve "$host:443:$ip" "$TUNNEL_URL$1"
    else  # tarmoq begona DNS serverlarga yo'l qo'ymaydi
        curl -s -o /dev/null -m 6 -w '%{http_code}' "$TUNNEL_URL$1"
    fi
}

tunnel_connected() {  # cloudflared'ning o'zi aytadi: Cloudflare bilan aloqa bormi
    local metrics
    metrics=$(grep -oE '127\.0\.0\.1:[0-9]+/metrics' "$TUNNEL_LOG" 2>/dev/null | head -n 1)
    [ "$(curl -s -o /dev/null -m 2 -w '%{http_code}' "http://${metrics%/metrics}/ready")" = 200 ]
}

tunnel_refused() {  # Cloudflare tunnelni o'chirgan: oxirgi ulanishdan keyin kamida 2 marta rad etgan
    [ "$(awk '/Registered tunnel connection/ {n = 0}
              /Serve tunnel error error="control stream/ {n++}
              END {print n + 0}' "$TUNNEL_LOG" 2>/dev/null)" -ge 2 ]
}

adopt_tunnel() {  # oldingi ishga tushirishdan qolgan tunnel tirik bo'lsa, o'shani oladi
    local pid url closer
    [ -f "$TUNNEL_STATE" ] && read -r pid url closer <"$TUNNEL_STATE"
    is_process "${closer:-}" "$CLOSER_MARK" && kill -TERM -- "-$closer" 2>/dev/null
    is_process "${pid:-}" "tunnel --url $TUNNEL_TARGET" || return 1
    TUNNEL_PID="$pid"
    TUNNEL_URL="${url:-}"
    local n
    for ((n = 0; n < 5; n++)); do
        case "$(tunnel_http /)" in
            000|530) tunnel_refused && break; nap 2 ;;  # Mac endi uyg'ongan bo'lsa, o'zi ulanadi
            *) echo "$pid $url" >"$TUNNEL_STATE"; return 0 ;;
        esac
    done
    stop_tunnel
    return 1
}

leave_tunnel() {  # Ctrl+C dan keyin: manzil saqlanib turadi, lekin abadiy emas
    [ -n "$TUNNEL_PID" ] || return 0
    if [ -z "$TUNNEL_URL" ] || ! is_process "$TUNNEL_PID" "tunnel --url $TUNNEL_TARGET"; then
        stop_tunnel
        return 0
    fi
    set -m
    nohup bash -c 'sleep "$1"; ps -o command= -p "$2" | grep -qF "tunnel --url" && kill "$2"' \
        "$CLOSER_MARK" $((TUNNEL_KEEP_MIN * 60)) "$TUNNEL_PID" </dev/null >/dev/null 2>&1 &
    echo "$TUNNEL_PID $TUNNEL_URL $!" >"$TUNNEL_STATE"
    disown $! 2>/dev/null
    set +m
    info "Tunnel $TUNNEL_KEEP_MIN daqiqa ochiq turadi: shu vaqtda qayta ishga tushirsangiz, manzil o'zgarmaydi. Hoziroq yopish: ./start.sh --stop"
}

if [ "$STOP" -eq 1 ]; then
    running=$(cat "$PID_FILE" 2>/dev/null)
    if is_process "$running" start.sh; then
        info "Ishlab turgan start.sh to'xtatilmoqda..."
        kill -TERM "$running"
        for _ in $(seq 100); do kill -0 "$running" 2>/dev/null || break; nap 0.1; done
    fi
    if [ -f "$TUNNEL_STATE" ]; then
        read -r TUNNEL_PID TUNNEL_URL closer <"$TUNNEL_STATE"
        is_process "${closer:-}" "$CLOSER_MARK" && kill -TERM -- "-$closer" 2>/dev/null
        stop_tunnel
    fi
    ok "Hammasi to'xtatildi."
    exit 0
fi

# --- Telegram -------------------------------------------------------------------
BOT_TOKEN=""
for f in "$BACKEND_DIR/.env" "$ROOT/.env"; do
    [ -n "$BOT_TOKEN" ] || [ ! -f "$f" ] ||
        BOT_TOKEN=$(sed -nE "s/^(TELEGRAM_)?BOT_TOKEN=['\"]?([^'\"[:space:]]+).*/\2/p" "$f" | head -n 1)
done

# curl — chunki python.org'dan o'rnatilgan python3 da sertifikatlar bo'lmasligi mumkin. Token
# "ps" ro'yxatida ko'rinmasligi uchun stdin orqali beriladi.
telegram() {  # metod, JSON
    printf 'url = "https://api.telegram.org/bot%s/%s"\n' "$BOT_TOKEN" "$1" |
        curl -s -m 10 --retry 2 -K - -H "Content-Type: application/json" --data "$2"
}

set_menu_button() {
    case "$BOT_TOKEN" in ""|dev_*) return ;; esac
    case "$(telegram setChatMenuButton "{\"menu_button\": {\"type\": \"web_app\", \"text\": \"Carenda\", \"web_app\": {\"url\": \"$TUNNEL_URL\"}}}")" in
        *'"ok":true'*) return 0 ;;
        *) warn "Botning menyu tugmasini yangilab bo'lmadi. Botga /start yuborib, yangi kelgan tugmadan oching." ;;
    esac
}

# --- 1. Talablarni tekshirish --------------------------------------------------
echo -e "\n${BOLD}${BLUE}🚀 Carenda ishga tushirilmoqda${NC}\n"

# IDE terminallari (PyCharm va h.k.) ko'pincha ~/.local/bin ni PATH ga qo'shmaydi
for d in "$HOME/.local/bin" "$HOME/.cargo/bin" /opt/homebrew/bin /usr/local/bin; do
    [ -d "$d" ] && case ":$PATH:" in *":$d:"*) ;; *) PATH="$PATH:$d" ;; esac
done
export PATH

command -v uv >/dev/null || die "'uv' topilmadi: https://docs.astral.sh/uv/"
command -v nc >/dev/null || die "'nc' (netcat) topilmadi."
if command -v bun >/dev/null; then PKG=bun; elif command -v npm >/dev/null; then PKG=npm; else die "'bun' yoki 'npm' topilmadi."; fi
if [ "$TUNNEL" -eq 1 ] && ! command -v cloudflared >/dev/null; then
    die "'cloudflared' topilmadi: brew install cloudflared  (yoki ./start.sh --no-tunnel)"
fi
[ -f "$BACKEND_DIR/.env" ] || die "carenda_backend/.env topilmadi (.env.example dan nusxa oling)."

if is_process "$(cat "$PID_FILE" 2>/dev/null)" start.sh; then
    die "Carenda allaqachon ishlayapti. To'xtatish: ./start.sh --stop"
fi
for port in 8000 3000; do
    if port_open "$port"; then
        die "Port $port band: $(lsof -nP -iTCP:"$port" -sTCP:LISTEN 2>/dev/null | awk 'NR==2{print $1" (PID "$2")"}'). Avval uni to'xtating."
    fi
done

mkdir -p "$LOG_DIR"
find "$LOG_DIR" -maxdepth 1 -name '*.log' ! -name tunnel.log -delete  # tunnel.log ochiq tunnelniki
echo $$ >"$PID_FILE"
trap 'cleanup; exit 0' INT TERM HUP
trap cleanup EXIT

# --- 2. PostgreSQL va Redis ---------------------------------------------------
docker_container_exists() {
    command -v docker >/dev/null && docker inspect "$1" >/dev/null 2>&1
}

ensure_docker() {
    command -v docker >/dev/null || return 1
    docker info >/dev/null 2>&1 && return 0
    info "Docker Desktop ishga tushirilmoqda..."
    open -a Docker 2>/dev/null || return 1
    local i
    for ((i = 0; i < 60; i++)); do
        docker info >/dev/null 2>&1 && return 0
        nap 1
    done
    return 1
}

if ! port_open 5432; then
    ensure_docker || die "PostgreSQL (5432) ishlamayapti va Docker ishga tushmadi."
    docker_container_exists "$PG_CONTAINER" || die "PostgreSQL (5432) ishlamayapti va '$PG_CONTAINER' konteyneri topilmadi."
    info "PostgreSQL konteyneri ($PG_CONTAINER) ishga tushirilmoqda..."
    docker start "$PG_CONTAINER" >/dev/null || die "'$PG_CONTAINER' ishga tushmadi."
    wait_for_port 5432 30 || die "PostgreSQL 30 soniyada javob bermadi."
fi
ok "PostgreSQL: 127.0.0.1:5432"

if ! port_open 6379 && docker_container_exists "$REDIS_CONTAINER"; then
    info "Redis konteyneri ($REDIS_CONTAINER) ishga tushirilmoqda..."
    docker start "$REDIS_CONTAINER" >/dev/null && wait_for_port 6379 15
fi
if port_open 6379; then
    REDIS_UP=1
    ok "Redis: 127.0.0.1:6379"
else
    REDIS_UP=0
    warn "Redis yo'q — kesh xotirada, Celery vazifalari darhol (eager) bajariladi."
fi

# --- 3. Bir-birini kutmaydigan ishlar bir vaqtda boshlanadi -----------------------
MIGRATED="$LOG_DIR/migrated"
if [ ! -f "$MIGRATED" ] || [ -n "$(find "$BACKEND_DIR/uv.lock" "$BACKEND_DIR"/apps/*/migrations -newer "$MIGRATED" 2>/dev/null | head -n 1)" ]; then
    NEW_MIGRATIONS=1
else
    NEW_MIGRATIONS=0
fi
set -m
(cd "$BACKEND_DIR" && exec uv run python manage.py migrate --noinput) >"$LOG_DIR/migrate.log" 2>&1 &
MIGRATE_PID=$!
set +m

finish_migrate() {
    [ -n "$MIGRATE_PID" ] || return 0
    wait "$MIGRATE_PID" || { MIGRATE_PID=""; tail -n 30 "$LOG_DIR/migrate.log"; die "Migratsiya xatosi (to'liq log: .logs/migrate.log)."; }
    MIGRATE_PID=""
    touch "$MIGRATED"
}

if [ -n "$BOT_TOKEN" ]; then
    telegram getMe '{}' >"$LOG_DIR/getme.json" 2>/dev/null &
    GETME_PID=$!
fi

start_frontend() {
    if [ ! -d "$FRONTEND_DIR/node_modules" ]; then
        info "Frontend paketlari o'rnatilmoqda..."
        (cd "$FRONTEND_DIR" && $PKG install) >"$LOG_DIR/install.log" 2>&1 || die "Paket o'rnatish xatosi (.logs/install.log)."
    fi
    local cmd=dev
    if [ "$PROD" -eq 1 ]; then
        info "Frontend production build qilinmoqda (bir necha daqiqa)..."
        (cd "$FRONTEND_DIR" && $PKG run build) >"$LOG_DIR/build.log" 2>&1 \
            || { tail -n 30 "$LOG_DIR/build.log"; die "Frontend build xatosi (.logs/build.log)."; }
        cmd=start
    fi
    if [ "$PKG" = bun ]; then
        start_service "frontend" "$LOG_DIR/frontend.log" "$FRONTEND_DIR" bun run "$cmd" -p 3000
    else
        start_service "frontend" "$LOG_DIR/frontend.log" "$FRONTEND_DIR" npm run "$cmd" -- -p 3000
    fi
}
[ "$PROD" -eq 1 ] || start_frontend  # frontendga tunnel manzili kerak emas

# --- 4. Tunnel manzili (backend'dan OLDIN: WEBAPP_URL .env ga yozilishi kerak) --------
# .env.production ataylab o'zgartirilmaydi — u server uchun.
save_webapp_url() {
    TUNNEL_URL="$TUNNEL_URL" python3 - "$BACKEND_DIR/.env" "$ROOT/.env" <<'PY'
import os, re, sys
from pathlib import Path

line = f"WEBAPP_URL={os.environ['TUNNEL_URL']}"
for p in map(Path, sys.argv[1:]):
    if not p.exists():
        continue
    old = p.read_text(encoding="utf-8")
    if re.search(r"^WEBAPP_URL=", old, flags=re.M):
        new = re.sub(r"^WEBAPP_URL=.*$", line, old, flags=re.M)
    else:
        new = old.rstrip("\n") + f"\n{line}\n"
    if new != old:
        p.write_text(new, encoding="utf-8")
PY
}

if [ "$TUNNEL" -eq 1 ]; then
    if adopt_tunnel; then
        ok "Tunnel: ${BOLD}$TUNNEL_URL${NC} (manzil o'zgarmadi)"
    else
        info "Cloudflare vaqtinchalik tunneli ochilmoqda..."
        start_tunnel
        await_tunnel_url || { cat "$TUNNEL_LOG"; die "Cloudflare tunneli ochilmadi. Birozdan keyin qayta urining yoki: ./start.sh --no-tunnel"; }
        ok "Tunnel: ${BOLD}$TUNNEL_URL${NC} (yangi manzil)"
    fi
    save_webapp_url
elif adopt_tunnel; then
    stop_tunnel  # oldingi ishga tushirishdan qolgan
fi

# --- 5. Backend, worker va bot ------------------------------------------------------
# Yangi migratsiya bo'lsa, backend uni kutadi; bo'lmasa, tekshiruv yonma-yon tugaydi.
[ "$NEW_MIGRATIONS" -eq 1 ] && { info "Yangi migratsiyalar qo'llanmoqda..."; finish_migrate; }

# Only Next.js talks to Django (it proxies /api/v1), so bind to localhost: a public :8000
# would bypass the proxy chain that throttling trusts (NUM_PROXIES).
start_backend() {
    if [ "$PROD" -eq 1 ]; then
        (cd "$BACKEND_DIR" && uv run python manage.py collectstatic --noinput) >"$LOG_DIR/collectstatic.log" 2>&1 || true
        start_service "backend" "$LOG_DIR/backend.log" "$BACKEND_DIR" uv run gunicorn config.wsgi:application --bind 127.0.0.1:8000 --workers 3 --timeout 120
    else
        start_service "backend" "$LOG_DIR/backend.log" "$BACKEND_DIR" uv run python manage.py runserver 127.0.0.1:8000
    fi
}
info "Backend, bot va frontend ishga tushirilmoqda..."
start_backend

if [ "$REDIS_UP" -eq 1 ]; then
    # Redis bor bo'lsa vazifalar navbatga tushadi — ularni bajaradigan worker kerak (to'lov kvitansiyalari va h.k.).
    start_service "worker" "$LOG_DIR/worker.log" "$BACKEND_DIR" uv run celery -A config worker -l info -c 2
fi

BOT_LABEL=""
if [ -z "$BOT_TOKEN" ]; then
    warn "Bot ishga tushirilmadi: carenda_backend/.env da BOT_TOKEN yo'q"
    BOT_LABEL="ishga tushmadi (BOT_TOKEN yo'q)"
else
    wait "$GETME_PID"
    BOT_NAME=$(sed -nE 's/.*"username": ?"([^"]+)".*/@\1/p' "$LOG_DIR/getme.json")
    if [ -z "$BOT_NAME" ] && grep -qE '"error_code": ?(401|404)' "$LOG_DIR/getme.json"; then
        warn "Bot ishga tushirilmadi: Telegram tokenni rad etdi — @BotFather dan tokenni qayta nusxalang"
        BOT_LABEL="ishga tushmadi (BOT_TOKEN xato)"
    else
        [ -n "$BOT_NAME" ] || warn "Telegram'ga ulanib bo'lmadi — bot baribir ishga tushiriladi"
        start_service "bot" "$LOG_DIR/bot.log" "$BACKEND_DIR" uv run python manage.py runbot
        BOT_LABEL="ishlamoqda ${BOT_NAME} (09:00 kunlik eslatmalar bilan)"
    fi
    rm -f "$LOG_DIR/getme.json"
fi

wait_for_port 8000 60 "$(service_pid backend)" || { tail -n 30 "$LOG_DIR/backend.log"; die "Backend ishga tushmadi."; }
finish_migrate
ok "Backend: http://localhost:8000/api/v1/"

# --- 6. Frontend --------------------------------------------------------------------
[ "$PROD" -eq 0 ] || start_frontend
wait_for_port 3000 90 "$(service_pid frontend)" || { tail -n 30 "$LOG_DIR/frontend.log"; die "Frontend ishga tushmadi."; }
ok "Frontend: http://localhost:3000"
if [ "$PROD" -eq 0 ]; then
    # Sahifalar birinchi so'rovda yig'iladi: buni foydalanuvchi ochishidan oldin qilib qo'yamiz.
    (for page in / /client /login; do curl -s -o /dev/null -m 60 "http://localhost:3000$page"; done) &
fi

# --- 7. Xulosa ----------------------------------------------------------------------
echo ""
echo -e "${GREEN}================================================================================${NC}"
echo -e " ${BOLD}${GREEN}🎉 Carenda $SECONDS soniyada ishga tushdi${NC}"
echo -e "${GREEN}================================================================================${NC}"
echo -e " ${BOLD}📱 Frontend:${NC}  http://localhost:3000"
echo -e " ${BOLD}🔌 Backend:${NC}   http://localhost:8000/api/v1/"
[ -n "$TUNNEL_URL" ] && echo -e " ${BOLD}🌐 Tunnel:${NC}    ${CYAN}$TUNNEL_URL${NC}  (Telegram'da bot → \"Carenda\" tugmasi)"
echo -e " ${BOLD}🤖 Bot:${NC}       $BOT_LABEL"
echo -e " ${BOLD}📄 Loglar:${NC}    .logs/*.log"
echo -e " ℹ️  To'xtatish: ${BOLD}Ctrl+C${NC}"
echo -e "${GREEN}================================================================================${NC}\n"

tail -n 0 -F "${LOGS[@]}" &
TAIL_PID=$!
disown "$TAIL_PID" 2>/dev/null

# --- 8. Kuzatuv ---------------------------------------------------------------------
# Kutish soniyalar emas, tekshiruvlar soni bilan o'lchanadi: Mac uxlaganda soat sakrab ketadi.
OPENING=1     # nechanchi tekshiruv: yangi manzil internetda ochildimi (0 = ochilgan)
LOST=0        # ketma-ket nechta tekshiruvda aloqa yo'q
NEXT_CHECK=0

reopen_tunnel() {
    warn "Cloudflare tunnelni yopgan (odatda Mac uxlaganda). Yangi manzil olinmoqda..."
    stop_tunnel
    start_tunnel
    if ! await_tunnel_url; then
        warn "Yangi tunnel ochilmadi, 1 daqiqadan keyin yana urinamiz."
        NEXT_CHECK=$((SECONDS + 60))
        return
    fi
    ok "Tunnel: ${BOLD}$TUNNEL_URL${NC} (yangi manzil)"
    save_webapp_url
    stop_groups "$(service_pid backend)"  # manzil sozlamalarga ishga tushishda o'qiladi
    start_backend
    OPENING=1
    LOST=0
}

# Mac uzoq uxlasa, Cloudflare tunnelni o'chiradi, cloudflared esa buni bilmay qayta ulanaveradi:
# jarayon tirik, Mini App esa ochilmaydi. Shuning uchun jarayon emas, aloqaning o'zi tekshiriladi.
watch_tunnel() {
    [ "$SECONDS" -ge "$NEXT_CHECK" ] || return 0
    if [ "$OPENING" -gt 0 ]; then
        if [ "$(tunnel_http /api/v1/health/)" = 200 ]; then
            OPENING=0
            set_menu_button
            ok "Mini App tayyor: Telegram'da ochish mumkin."
        elif [ "$OPENING" -ge 90 ]; then
            OPENING=0
            set_menu_button
            warn "Yangi manzil hali ochilmayapti. Birozdan keyin Mini App'ni qayta ochib ko'ring."
        else
            OPENING=$((OPENING + 1))
        fi
        return 0
    fi

    NEXT_CHECK=$((SECONDS + 5))
    if tunnel_connected; then
        [ "$LOST" -eq 0 ] || ok "Tunnel yana ulandi, manzil o'zgarmadi."
        LOST=0
        return 0
    fi
    LOST=$((LOST + 1))
    [ "$LOST" -gt 1 ] || warn "Tunnel uzildi, qayta ulanishi kutilmoqda..."
    if ! kill -0 "$TUNNEL_PID" 2>/dev/null || tunnel_refused || [ "$LOST" -ge 12 ]; then
        # Internet yo'q bo'lsa, yangi tunnel ham ochilmaydi
        curl -s -o /dev/null -m 3 https://api.trycloudflare.com && reopen_tunnel
    fi
}

# Biror xizmat yiqilsa — xabar berib, hammasini to'xtatamiz.
while nap 1; do
    for ((i = 0; i < ${#PIDS[@]}; i++)); do
        if ! kill -0 "${PIDS[$i]}" 2>/dev/null; then
            echo ""
            echo -e "${RED}❌ '${NAMES[$i]}' kutilmaganda to'xtadi. Oxirgi loglar:${NC}"
            tail -n 25 "${LOGS[$i]}"
            exit 1
        fi
    done
    [ "$TUNNEL" -eq 0 ] || watch_tunnel
done
