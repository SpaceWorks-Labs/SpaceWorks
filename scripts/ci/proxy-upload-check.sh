#!/usr/bin/env bash
# An upload through the shipped API-only nginx and the SaaS Caddy: 9 MiB reaches the app whole, 11 MiB is refused
# (decision 2402). The app is a stub that answers with the number of bytes it received. Needs Docker and openssl.
#   bash scripts/ci/proxy-upload-check.sh
set -euo pipefail
export MSYS_NO_PATHCONV=1
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
WORK="$(mktemp -d)"
NAME="sw-proxy-check-$$"
cleanup() {
  docker rm -f "$NAME-app" "$NAME-edge" >/dev/null 2>&1 || true
  docker network rm "$NAME" >/dev/null 2>&1 || true
  rm -rf "$WORK"
}
trap cleanup EXIT

cat >"$WORK/stub.py" <<'PY'
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        answer = str(len(body)).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)

    do_GET = do_POST


for port in (80, 9000):
    threading.Thread(target=ThreadingHTTPServer(("", port), Handler).serve_forever, daemon=True).start()
ThreadingHTTPServer(("", 8000), Handler).serve_forever()
PY
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj "//CN=app.space-works.tech" \
  -keyout "$WORK/spaceworks.key" -out "$WORK/spaceworks.crt" 2>/dev/null
head -c $((9 * 1024 * 1024)) /dev/zero >"$WORK/nine"
head -c $((11 * 1024 * 1024)) /dev/zero >"$WORK/eleven"

docker network create "$NAME" >/dev/null
docker run -d --name "$NAME-app" --network "$NAME" --network-alias backend --network-alias live \
  --network-alias frontend --network-alias minio -v "$WORK/stub.py:/stub.py:ro" python:3.12-alpine python /stub.py >/dev/null

failed=0
send() {  # label, file, url, expected status, expected body or empty, extra curl arguments
  local label="$1" file="$2" url="$3" status="$4" body="$5" got
  shift 5
  got="$(curl -sk -o "$WORK/answer" -w '%{http_code}' -H 'Content-Type: application/octet-stream' -H 'Expect:' \
    --data-binary "@$WORK/$file" "$@" "$url" || true)"
  if [[ "$got" == "$status" && ( -z "$body" || "$(cat "$WORK/answer")" == "$body" ) ]]; then
    echo "PASS $label: $got"
  else
    echo "FAIL $label: expected $status $body, got $got $(head -c 200 "$WORK/answer" 2>/dev/null)"
    failed=1
  fi
}
check() {  # label, base url, curl arguments
  local label="$1" base="$2"
  shift 2
  for _ in $(seq 30); do curl -sk -o /dev/null "$@" "$base/api/v1/health" && break; sleep 1; done
  send "$label, 9 MiB arrives whole" nine "$base/api/v1/upload-check" 200 $((9 * 1024 * 1024)) "$@"
  send "$label, 11 MiB is refused" eleven "$base/api/v1/upload-check" 413 "" "$@"
}

docker run -d --name "$NAME-edge" --network "$NAME" -p 127.0.0.1::80 \
  -v "$ROOT/deploy/nginx.api-only.conf:/etc/nginx/conf.d/default.conf:ro" nginx:1.30.9-alpine >/dev/null
check "API-only nginx" "http://127.0.0.1:$(docker port "$NAME-edge" 80 | head -1 | sed 's/.*://')"
docker rm -f "$NAME-edge" >/dev/null

docker run -d --name "$NAME-edge" --network "$NAME" -p 127.0.0.1::443 \
  -v "$ROOT/deploy/Caddyfile.saas:/etc/caddy/Caddyfile:ro" -v "$WORK:/etc/caddy/certs:ro" caddy:2.11.9-alpine >/dev/null
port="$(docker port "$NAME-edge" 443 | head -1 | sed 's/.*://')"
check "SaaS Caddy" "https://app.space-works.tech:$port" --resolve "app.space-works.tech:$port:127.0.0.1"

exit "$failed"
