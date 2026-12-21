#!/usr/bin/env bash
# ==============================================================================
# Carenda — bitta buyruq bilan to'liq lokal ishga tushirish
#
#   ./start.sh            backend + celery worker + bot + frontend (dev) + Cloudflare tunnel
#   ./start.sh --prod     frontendni production rejimida (build + start) ishga tushiradi
#   ./start.sh --no-tunnel  tunnelsiz, faqat lokal (http://localhost:3000)
#
# To'xtatish: Ctrl+C — barcha jarayonlar birga to'xtaydi.
# Loglar: .logs/ papkasida (backend.log, bot.log, frontend.log, tunnel.log, worker.log)
#
# Sozlanadigan o'zgaruvchilar (ixtiyoriy):
#   PG_CONTAINER=my_postgres  REDIS_CONTAINER=redis_container
# ==============================================================================

set -uo pipefail
set -m  # har bir fon jarayoni o'z process group'iga ega bo'ladi — to'xtatishda bolalari ham o'ladi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$ROOT/carenda_backend"
FRONTEND_DIR="$ROOT/carenda_frontend"
LOG_DIR="$ROOT/.logs"
PG_CONTAINER="${PG_CONTAINER:-my_postgres}"
REDIS_CONTAINER="${REDIS_CONTAINER:-redis_container}"

PROD=0
TUNNEL=1
for arg in "$@"; do
    case "$arg" in
        --prod) PROD=1 ;;
        --no-tunnel) TUNNEL=0 ;;
        -h|--help) sed -n 2,15p "$0"; exit 0 ;;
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

wait_for_port() {  # port, soniya, nom
    local i
    for ((i = 0; i < $2; i++)); do
        port_open "$1" && return 0
        sleep 1
    done
    return 1
}

# --- Jarayonlarni boshqarish ---------------------------------------------------
NAMES=()
PIDS=()
LOGS=()
TAIL_PID=""
CLEANED=0

start_service() {  # nom, log fayl, papka, buyruq...
    local name="$1" log="$2" dir="$3"
    shift 3
    (cd "$dir" && exec "$@") >"$log" 2>&1 &
    NAMES+=("$name"); PIDS+=("$!"); LOGS+=("$log")
}

cleanup() {
    [ "$CLEANED" -eq 1 ] && return
    CLEANED=1
    echo ""
    info "Barcha xizmatlar to'xtatilmoqda..."
    [ -n "$TAIL_PID" ] && kill "$TAIL_PID" 2>/dev/null
    local i
    for ((i = ${#PIDS[@]} - 1; i >= 0; i--)); do
        kill -TERM -- "-${PIDS[$i]}" 2>/dev/null || kill -TERM "${PIDS[$i]}" 2>/dev/null
    done
    sleep 2
    for ((i = 0; i < ${#PIDS[@]}; i++)); do
        kill -KILL -- "-${PIDS[$i]}" 2>/dev/null
    done
    ok "To'xtatildi. Xayr!"
}
trap 'cleanup; exit 0' INT TERM
trap cleanup EXIT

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

for port in 8000 3000; do
    if port_open "$port"; then
        die "Port $port band: $(lsof -nP -iTCP:"$port" -sTCP:LISTEN 2>/dev/null | awk 'NR==2{print $1" (PID "$2")"}'). Avval uni to'xtating."
    fi
done

mkdir -p "$LOG_DIR"
rm -f "$LOG_DIR"/*.log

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
        sleep 1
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

# --- 3. Cloudflare tunnel (backend'dan OLDIN: WEBAPP_URL .env ga yozilishi kerak) ---
TUNNEL_URL=""
if [ "$TUNNEL" -eq 1 ]; then
    info "Cloudflare vaqtinchalik tunneli ochilmoqda..."
    # trycloudflare.com ba'zan bo'sh javob qaytaradi ("invalid UUID length: 0") —
    # bu Cloudflare tomonidagi vaqtinchalik nosozlik, shuning uchun bir necha marta urinamiz.
    TUNNEL_ATTEMPTS=4
    for ((attempt = 1; attempt <= TUNNEL_ATTEMPTS; attempt++)); do
        start_service "tunnel" "$LOG_DIR/tunnel.log" "$ROOT" cloudflared tunnel --url http://localhost:3000
        TUNNEL_PID="${PIDS[${#PIDS[@]}-1]}"
        tunnel_died=0
        for ((i = 0; i < 45; i++)); do
            if ! kill -0 "$TUNNEL_PID" 2>/dev/null; then tunnel_died=1; break; fi
            TUNNEL_URL=$(grep -o 'https://[-a-zA-Z0-9.]*\.trycloudflare\.com' "$LOG_DIR/tunnel.log" | head -n 1 || true)
            [ -n "$TUNNEL_URL" ] && break
            sleep 1
        done
        [ -n "$TUNNEL_URL" ] && break
        # Muvaffaqiyatsiz urinishni ro'yxatdan olib tashlash (aks holda kuzatuvchi
        # o'lik jarayonni "kutilmaganda to'xtadi" deb hisoblaydi).
        kill "$TUNNEL_PID" 2>/dev/null || true
        last=$((${#PIDS[@]} - 1))
        NAMES=("${NAMES[@]:0:$last}"); PIDS=("${PIDS[@]:0:$last}"); LOGS=("${LOGS[@]:0:$last}")
        if [ "$attempt" -lt "$TUNNEL_ATTEMPTS" ]; then
            reason=$([ "$tunnel_died" -eq 1 ] && echo "to'xtab qoldi" || echo "45 soniyada havola bermadi")
            warn "cloudflared $reason (urinish $attempt/$TUNNEL_ATTEMPTS) — $((attempt * 3)) soniyadan keyin qayta urinamiz..."
            sleep $((attempt * 3))
        fi
    done
    if [ -z "$TUNNEL_URL" ]; then
        cat "$LOG_DIR/tunnel.log"
        die "Cloudflare tunneli $TUNNEL_ATTEMPTS urinishda ham ochilmadi. Birozdan keyin qayta urining yoki: ./start.sh --no-tunnel"
    fi
    ok "Tunnel: ${BOLD}$TUNNEL_URL${NC}"

    # WEBAPP_URL ni .env larga yozish va bot menyu tugmasini yangilash.
    # .env.production ataylab o'zgartirilmaydi — u server uchun.
    TUNNEL_URL="$TUNNEL_URL" ROOT="$ROOT" python3 - <<'PY'
import json, os, re, urllib.request
from pathlib import Path

root = Path(os.environ["ROOT"])
url = os.environ["TUNNEL_URL"]

for p in (root / "carenda_backend/.env", root / ".env"):
    if not p.exists():
        continue
    txt = p.read_text(encoding="utf-8")
    if re.search(r"^WEBAPP_URL=", txt, flags=re.M):
        txt = re.sub(r"^WEBAPP_URL=.*$", f"WEBAPP_URL={url}", txt, flags=re.M)
    else:
        txt = txt.rstrip("\n") + f"\nWEBAPP_URL={url}\n"
    p.write_text(txt, encoding="utf-8")
    print(f"   WEBAPP_URL yangilandi: {p.relative_to(root)}")

token = None
for p in (root / "carenda_backend/.env", root / ".env"):
    if p.exists():
        m = re.search(r"^(?:BOT_TOKEN|TELEGRAM_BOT_TOKEN)=['\"]?([^'\"\s]+)", p.read_text(encoding="utf-8"), re.M)
        if m:
            token = m.group(1)
            break

if not token or token.startswith("dev_"):
    print("   ⚠️  BOT_TOKEN topilmadi — bot menyu tugmasi yangilanmadi.")
else:
    api = f"https://api.telegram.org/bot{token}"
    try:
        with urllib.request.urlopen(f"{api}/getMe", timeout=10) as r:
            username = json.load(r)["result"]["username"]
        body = json.dumps({"menu_button": {"type": "web_app", "text": "Carenda", "web_app": {"url": url}}}).encode()
        req = urllib.request.Request(f"{api}/setChatMenuButton", data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            if json.load(r).get("ok"):
                print(f"   🤖 @{username} menyu tugmasi yangi havolaga ulandi.")
    except Exception as e:
        print(f"   ⚠️  Telegram menyu tugmasini yangilab bo'lmadi: {e}")
PY
fi

# --- 4. Backend ---------------------------------------------------------------
info "Migratsiyalar qo'llanmoqda..."
(cd "$BACKEND_DIR" && uv run python manage.py migrate --noinput) >"$LOG_DIR/migrate.log" 2>&1 \
    || { tail -n 30 "$LOG_DIR/migrate.log"; die "Migratsiya xatosi (to'liq log: .logs/migrate.log)."; }

info "Django backend ishga tushirilmoqda (port 8000)..."
# Only Next.js talks to Django (it proxies /api/v1), so bind to localhost: a public :8000
# would bypass the proxy chain that throttling trusts (NUM_PROXIES).
if [ "$PROD" -eq 1 ]; then
    (cd "$BACKEND_DIR" && uv run python manage.py collectstatic --noinput) >"$LOG_DIR/collectstatic.log" 2>&1 || true
    start_service "backend" "$LOG_DIR/backend.log" "$BACKEND_DIR" uv run gunicorn config.wsgi:application --bind 127.0.0.1:8000 --workers 3 --timeout 120
else
    start_service "backend" "$LOG_DIR/backend.log" "$BACKEND_DIR" uv run python manage.py runserver 127.0.0.1:8000
fi
wait_for_port 8000 60 || { tail -n 30 "$LOG_DIR/backend.log"; die "Backend 60 soniyada ishga tushmadi."; }
ok "Backend: http://localhost:8000/api/v1/"

if [ "$REDIS_UP" -eq 1 ]; then
    # Redis bor bo'lsa vazifalar navbatga tushadi — ularni bajaradigan worker kerak (to'lov kvitansiyalari va h.k.).
    info "Celery worker ishga tushirilmoqda..."
    start_service "worker" "$LOG_DIR/worker.log" "$BACKEND_DIR" uv run celery -A config worker -l info -c 2
fi

# --- 5. Telegram bot ----------------------------------------------------------
BOT_CHECK=$(ROOT="$ROOT" python3 - <<'PY'
import json, os, re, urllib.error, urllib.request
from pathlib import Path
m = re.search(r"^(?:BOT_TOKEN|TELEGRAM_BOT_TOKEN)=['\"]?([^'\"\s]*)",
              (Path(os.environ["ROOT"]) / "carenda_backend/.env").read_text(encoding="utf-8"), re.M)
token = m.group(1) if m else ""
if not token:
    print("ERR carenda_backend/.env da BOT_TOKEN yo'q")
else:
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/getMe", timeout=10) as r:
            print("OK @" + json.load(r)["result"]["username"])
    except urllib.error.HTTPError as e:
        print(f"ERR Telegram tokenni rad etdi ({e.code}) — @BotFather dan tokenni qayta nusxalang")
    except Exception as e:
        print(f"WARN Telegram'ga ulanib bo'lmadi ({e}) — bot baribir ishga tushiriladi")
PY
)
case "$BOT_CHECK" in
    ERR*)
        warn "Bot ishga tushirilmadi: ${BOT_CHECK#ERR }"
        BOT_LABEL="ishga tushmadi (BOT_TOKEN xato)"
        ;;
    *)
        [ "${BOT_CHECK%% *}" = WARN ] && warn "${BOT_CHECK#WARN }"
        info "Telegram bot ishga tushirilmoqda ${BOT_CHECK#OK }..."
        start_service "bot" "$LOG_DIR/bot.log" "$BACKEND_DIR" uv run python manage.py runbot
        BOT_LABEL="ishlamoqda ${BOT_CHECK#OK } (09:00 kunlik eslatmalar bilan)"
        ;;
esac

# --- 6. Frontend --------------------------------------------------------------
if [ ! -d "$FRONTEND_DIR/node_modules" ]; then
    info "Frontend paketlari o'rnatilmoqda..."
    (cd "$FRONTEND_DIR" && $PKG install) >"$LOG_DIR/install.log" 2>&1 || die "Paket o'rnatish xatosi (.logs/install.log)."
fi

if [ "$PROD" -eq 1 ]; then
    info "Frontend production build qilinmoqda (bir necha daqiqa)..."
    (cd "$FRONTEND_DIR" && $PKG run build) >"$LOG_DIR/build.log" 2>&1 \
        || { tail -n 30 "$LOG_DIR/build.log"; die "Frontend build xatosi (.logs/build.log)."; }
    FRONT_CMD=start
else
    FRONT_CMD=dev
fi
info "Next.js frontend ishga tushirilmoqda (port 3000, $FRONT_CMD)..."
if [ "$PKG" = bun ]; then
    start_service "frontend" "$LOG_DIR/frontend.log" "$FRONTEND_DIR" bun run "$FRONT_CMD" -p 3000
else
    start_service "frontend" "$LOG_DIR/frontend.log" "$FRONTEND_DIR" npm run "$FRONT_CMD" -- -p 3000
fi
wait_for_port 3000 90 || { tail -n 30 "$LOG_DIR/frontend.log"; die "Frontend 90 soniyada ishga tushmadi."; }
ok "Frontend: http://localhost:3000"

# --- 7. Xulosa va kuzatuv -----------------------------------------------------
echo ""
echo -e "${GREEN}================================================================================${NC}"
echo -e " ${BOLD}${GREEN}🎉 Carenda to'liq ishga tushdi${NC}"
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

# Biror xizmat yiqilsa — xabar berib, hammasini to'xtatamiz.
while sleep 2; do
    for ((i = 0; i < ${#PIDS[@]}; i++)); do
        if ! kill -0 "${PIDS[$i]}" 2>/dev/null; then
            echo ""
            echo -e "${RED}❌ '${NAMES[$i]}' kutilmaganda to'xtadi. Oxirgi loglar:${NC}"
            tail -n 25 "${LOGS[$i]}"
            exit 1
        fi
    done
done
