#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
runtime="$root/.local"
pg="${KINASE_PG_BIN:-$(pg_config --bindir)}"
nginx="${KINASE_NGINX:-$(command -v nginx || true)}"
if [[ -z "$nginx" && -x "$runtime/tools/nginx" ]]; then
  nginx="$runtime/tools/nginx"
fi
python="${KINASE_PYTHON:-python3}"
mkdir -p "$runtime"
chmod 700 "$runtime"

if [[ "${1:-start}" == stop ]]; then
  if [[ -s "$runtime/nginx.pid" && -n "$nginx" ]]; then
    "$nginx" -p "$runtime/" -c "$runtime/nginx.conf" -s quit
  fi
  if [[ -s "$runtime/gunicorn.pid" ]]; then
    kill -TERM "$(cat "$runtime/gunicorn.pid")" 2>/dev/null || true
  fi
  if "$pg/pg_ctl" -D "$runtime/pg" status >/dev/null 2>&1; then
    "$pg/pg_ctl" -D "$runtime/pg" -m fast -w stop
  fi
  exit
fi

if [[ "${1:-start}" != start ]]; then
  printf '用法：%s [start|stop]\n' "$0" >&2
  exit 2
fi
if [[ -z "$nginx" ]]; then
  printf '需安装 Nginx，或通过 KINASE_NGINX 指向可执行文件。\n' >&2
  exit 1
fi

"$python" scripts/configure.py
set -a
source .env
set +a
pg_port="${KINASE_PG_PORT:-55432}"
api_port="${KINASE_API_PORT:-58000}"
web_port="${WEB_PORT:-8080}"

if [[ ! -x .venv/bin/gunicorn ]]; then
  "$python" -m venv .venv
  .venv/bin/pip install -r backend/requirements.txt
fi
npm --prefix frontend ci --no-audit --no-fund
npm --prefix frontend run build

if [[ ! -f "$runtime/pg/PG_VERSION" ]]; then
  "$pg/initdb" -D "$runtime/pg" -U kinase_admin -A scram-sha-256 --locale=C.UTF-8 \
    --encoding=UTF8 --pwfile=<(printf '%s\n' "$POSTGRES_PASSWORD")
fi
if ! "$pg/pg_ctl" -D "$runtime/pg" status >/dev/null 2>&1; then
  "$pg/pg_ctl" -D "$runtime/pg" -l "$runtime/postgres.log" -w start \
    -o "-h 127.0.0.1 -p $pg_port -k '$runtime'"
fi
export ADMIN_DATABASE_URL="postgresql://kinase_admin:$POSTGRES_PASSWORD@127.0.0.1:$pg_port/kinase"
export DATABASE_URL="postgresql://kinase_web:$APP_DB_PASSWORD@127.0.0.1:$pg_port/kinase"
if ! "$pg/psql" "${ADMIN_DATABASE_URL%/*}/postgres" -Atc "SELECT 1 FROM pg_database WHERE datname='kinase'" | grep -qx 1; then
  "$pg/psql" "${ADMIN_DATABASE_URL%/*}/postgres" -v ON_ERROR_STOP=1 -c 'CREATE DATABASE kinase'
fi
PYTHONPATH=backend .venv/bin/python -m kinase.admin bootstrap
if [[ ! -s "$runtime/gunicorn.pid" ]] || ! kill -0 "$(cat "$runtime/gunicorn.pid")" 2>/dev/null; then
  .venv/bin/gunicorn --chdir backend --bind "127.0.0.1:$api_port" --workers 2 --threads 2 \
    --error-logfile "$runtime/gunicorn.log" --access-logfile "$runtime/gunicorn-access.log" \
    --pid "$runtime/gunicorn.pid" --daemon wsgi:app
else
  kill -HUP "$(cat "$runtime/gunicorn.pid")"
fi
curl -fsS --retry 15 --retry-connrefused "http://127.0.0.1:$api_port/api/v1/health" >/dev/null
"$python" - "$runtime" "$web_port" "$api_port" <<'PY'
from pathlib import Path
import sys

runtime, web, api = sys.argv[1:]
root = Path.cwd()
server = (root / "deploy/nginx.conf").read_text().replace(
    "listen 80;", f"listen 127.0.0.1:{int(web)};"
).replace("http://backend:8000", f"http://127.0.0.1:{int(api)}").replace(
    "/usr/share/nginx/html", f'"{root / "frontend/dist"}"'
)
Path(runtime, "nginx.conf").write_text(f"""
pid "{runtime}/nginx.pid";
error_log "{runtime}/nginx.log";
events {{}}
http {{
    access_log "{runtime}/nginx-access.log";
    client_body_temp_path body;
    proxy_temp_path proxy;
    fastcgi_temp_path fastcgi;
    uwsgi_temp_path uwsgi;
    scgi_temp_path scgi;
    types {{
        text/html html;
        text/css css;
        application/javascript js;
    }}
    {server}
}}
""")
PY
"$nginx" -p "$runtime/" -c "$runtime/nginx.conf" -t
if [[ ! -s "$runtime/nginx.pid" ]] || ! kill -0 "$(cat "$runtime/nginx.pid")" 2>/dev/null; then
  "$nginx" -p "$runtime/" -c "$runtime/nginx.conf"
else
  "$nginx" -p "$runtime/" -c "$runtime/nginx.conf" -s reload
fi
curl -fsS --retry 15 --retry-connrefused "http://127.0.0.1:$web_port/api/v1/health"
printf '已启动 http://127.0.0.1:%s/\n' "$web_port"
