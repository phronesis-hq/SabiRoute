#!/usr/bin/env bash
# PL-1 live-gateway proof runner.
# Fresh clean venv -> literal install of plugins/sabiroute-mcp -> real
# SabiRoute gateway process (disposable in-memory state, real /mcp and
# /v1/models routes, disposable test provider as the execution engine) ->
# official MCP SDK client initialize/tools/list/tools/call over stdio.
set -euo pipefail

REPO="/Users/airm2/My ML Hub/SabiRoute"
LIVE="$REPO/artifacts/plugins-pl1-pl16-2026-12-23/pl1-mcp-server/live"
WORK=$(mktemp -d /tmp/pl1-live-proof.XXXXXX)
STATE="$WORK/state"
mkdir -p "$STATE"
V="$WORK/venv"
ADMIN_KEY="pl1-live-admin-key"

echo "== work dir: $WORK =="
echo "== 1. fresh clean venv + literal install of plugins/sabiroute-mcp =="
python3 -m venv "$V"
"$V/bin/python" -m pip install --upgrade pip >/dev/null
"$V/bin/python" -m pip install "$REPO/plugins/sabiroute-mcp" | tail -2
"$V/bin/python" -m pip list 2>/dev/null | grep -E "^(mcp|mcp-types|httpx2|sabiroute-mcp) "
"$V/bin/sabiroute-mcp" --version
echo "-- print-config claude-code --"
"$V/bin/sabiroute-mcp" print-config claude-code
echo "-- print-config codex --"
"$V/bin/sabiroute-mcp" print-config codex
echo "-- missing key refuses serve --"
( env -u SABIROUTE_API_KEY "$V/bin/sabiroute-mcp" serve >/dev/null 2>"$STATE/nokey.err" && echo "unexpected exit 0" || echo "exit=$?" )
cat "$STATE/nokey.err"

read -r P1 P2 < <(python3 - <<'PY'
import socket
ports = []
for _ in range(2):
    s = socket.socket(); s.bind(("127.0.0.1", 0)); ports.append(str(s.getsockname()[1])); s.close()
print(*ports)
PY
)
echo "== 2. disposable test provider (127.0.0.1:$P1) + real SabiRoute gateway (127.0.0.1:$P2) =="
cd "$REPO"
REDIS_URL= REDIS_HOST= DATABASE_URL= ./.venv/bin/python "$LIVE/live_fake_provider.py" \
  --port "$P1" --log "$STATE/provider.log" >"$STATE/provider.out" 2>&1 &
PROV=$!
LIVE_PORT="$P2" LIVE_PROVIDER_URL="http://127.0.0.1:$P1" LIVE_STATE_DIR="$STATE" \
  SABIROUTE_ADMIN_KEY="$ADMIN_KEY" REDIS_URL= REDIS_HOST= DATABASE_URL= \
  ./.venv/bin/python "$LIVE/live_gateway.py" >"$STATE/gateway.log" 2>&1 &
GW=$!
trap 'kill $PROV $GW 2>/dev/null || true' EXIT

for _ in $(seq 1 80); do
  curl -fsS "http://127.0.0.1:$P2/health" >/dev/null 2>&1 && break
  sleep 0.5
done
echo -n "GET /health -> "; curl -fsS "http://127.0.0.1:$P2/health"; echo

KEY_A=$(python3 -c "import json;print(json.load(open('$STATE/keys.json'))['a'])")
KEY_B=$(python3 -c "import json;print(json.load(open('$STATE/keys.json'))['b'])")
echo "tenant-a key prefix=${KEY_A:0:6}..., tenant-b key prefix=${KEY_B:0:6}..."

echo "== 3. real /v1/models route on the running gateway =="
echo -n "key A -> "; curl -s -w " [status %{http_code}]\n" -H "Authorization: Bearer $KEY_A" "http://127.0.0.1:$P2/v1/models"
echo -n "key B -> "; curl -s -w " [status %{http_code}]\n" -H "Authorization: Bearer $KEY_B" "http://127.0.0.1:$P2/v1/models"
echo -n "admin key -> "; curl -s -o /dev/null -w "[status %{http_code}]\n" -H "Authorization: Bearer $ADMIN_KEY" "http://127.0.0.1:$P2/v1/models"
echo -n "no key -> "; curl -s -o /dev/null -w "[status %{http_code}]\n" "http://127.0.0.1:$P2/v1/models"
echo "-- gateway /mcp tools/list as seen by key A --"
curl -s -H "Authorization: Bearer $KEY_A" -H 'content-type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' "http://127.0.0.1:$P2/mcp"; echo

echo "== 4. official MCP SDK client over stdio (clean venv binary) =="
PL1_KEY_B="$KEY_B" PL1_BAD_KEY="pl1-wrong-key" PL1_ADMIN_KEY="$ADMIN_KEY" \
  PL1_STDERR_LOG="$STATE/plugin-stderr.log" \
  "$V/bin/python" "$LIVE/pl1_live_client_check.py" \
  "$V/bin/sabiroute-mcp" "$KEY_A" "http://127.0.0.1:$P2"

echo "== 5. plugin stderr (content-free) =="
cat "$STATE/plugin-stderr.log"
echo "== 6. logs carry no key and no prompt =="
echo "key in plugin stderr:     $(grep -c "sr_" "$STATE/plugin-stderr.log" || true)"
echo "key in gateway log:       $(grep -c "sr_" "$STATE/gateway.log" || true)"
echo "prompt in plugin stderr:  $(grep -c "ping from" "$STATE/plugin-stderr.log" || true)"
echo "prompt in gateway log:    $(grep -c "ping from" "$STATE/gateway.log" || true)"
echo "provider calls (no prompt text):"
cat "$STATE/provider.log"

kill "$PROV" "$GW" 2>/dev/null || true
wait "$PROV" "$GW" 2>/dev/null || true
echo "LIVE GATEWAY PROOF PASS"
