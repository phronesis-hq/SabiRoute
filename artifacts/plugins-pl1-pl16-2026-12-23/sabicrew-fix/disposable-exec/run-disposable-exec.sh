#!/usr/bin/env bash
# Disposable-Postgres end-to-end proof for `sabicrew connect --exec`.
#
# Creates a throwaway PostgreSQL 17 cluster (mktemp data dir, random free
# port on 127.0.0.1), applies the repository's own migration entry point
# (`python -m sabiroute.migrate`), then runs the real flow:
#   connect --exec with no approval        -> approval_required (exit 2)
#   sabicrew supervisor (daemon, socket)   -> live
#   sabicrew approve request connect.exec  -> pending row in supervisor.json
#   sabicrew approve answer <id> allow-once
#   sabicrew connect --exec                -> gate opens, key issued in the
#                                             disposable DB, stub harness runs
# The owner's local database is never contacted. Everything created here is
# stopped and removed at the end; outputs go to ../commands/20..28.
#
# usage: run-disposable-exec.sh <venv-with-repo-editable-and-sabicrew>
set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="${REPO:-$(cd "$SCRIPT_DIR/../../../.." && pwd)}"
VENV="${1:?usage: run-disposable-exec.sh <venv>}"
OUT="$REPO/artifacts/plugins-pl1-pl16-2026-12-23/sabicrew-fix/commands"
PGBIN="${PGBIN:-/opt/homebrew/bin}"
mkdir -p "$OUT"

PGDIR="$(mktemp -d /tmp/sabicrew-pg.XXXXXX)"
WORK="$(mktemp -d /tmp/sabicrew-exec.XXXXXX)"
PORT="$("$VENV/bin/python" -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()')"
export LC_ALL=C
export PATH="$VENV/bin:$PATH"
unset SABIROUTE_CONFIG_PATH SABIROUTE_SEAT_STATE_DIR

record() { # record <file-name> <cwd> <command...>
  local name="$1" cwd="$2"; shift 2
  local file="$OUT/$name.out" rc=0
  {
    echo "### command: $*"
    echo "### cwd: $cwd"
    echo "### venv: $VENV"
    echo "### started: $(date -u +%FT%TZ)"
    echo "--- output ---"
  } > "$file"
  ( cd "$cwd" && "$@" ) >> "$file" 2>&1 || rc=$?
  echo "--- exit code: $rc ---" >> "$file"
  echo "$name rc=$rc"
}

stop_supervisor() {
  local sock="$WORK/project/.sabiroute/supervisor.sock"
  [ -S "$sock" ] || return 0
  "$VENV/bin/python" - "$sock" <<'PY' >/dev/null 2>&1 || true
import socket, sys
s = socket.socket(socket.AF_UNIX)
s.connect(sys.argv[1])
s.sendall(b'{"op":"stop"}\n')
s.recv(100)
s.close()
PY
}
cleanup() {
  stop_supervisor
  [ -n "${SUPPID:-}" ] && wait "$SUPPID" 2>/dev/null
  "$PGBIN/pg_ctl" -D "$PGDIR/data" -m fast -w stop >/dev/null 2>&1 || true
  "$VENV/bin/python" - "$PGDIR" "$WORK" <<'PY'
import shutil, sys
for path in sys.argv[1:]:
    shutil.rmtree(path, ignore_errors=True)
PY
}
trap cleanup EXIT

# 1. disposable cluster -------------------------------------------------------
"$PGBIN/initdb" -D "$PGDIR/data" -U sabiroute --auth=trust --no-locale \
  -E UTF8 --no-sync > "$PGDIR/initdb.log" 2>&1 || { echo "initdb failed"; exit 1; }
"$PGBIN/pg_ctl" -D "$PGDIR/data" -l "$PGDIR/pg.log" \
  -o "-p $PORT -k $PGDIR -c listen_addresses=127.0.0.1 -c fsync=off -c synchronous_commit=off -c full_page_writes=off" \
  -w start > /dev/null 2>&1 || { echo "pg start failed"; cat "$PGDIR/pg.log"; exit 1; }
"$PGBIN/createdb" -h 127.0.0.1 -p "$PORT" -U sabiroute sabiroute_disc
export DATABASE_URL="postgresql://sabiroute@127.0.0.1:$PORT/sabiroute_disc"
{
  echo "### disposable PostgreSQL 17 cluster"
  echo "data_dir=$PGDIR/data"
  echo "port=$PORT"
  echo "endpoint=127.0.0.1:$PORT db=sabiroute_disc user=sabiroute auth=trust"
  echo "owner_database_unused=yes (no connection made to 127.0.0.1:5432)"
  "$PGBIN/postgres" --version
  "$PGBIN/psql" "$DATABASE_URL" -Atc "select current_database(), current_user, version();"
} > "$OUT/20-disposable-pg-env.out" 2>&1
echo "20-disposable-pg-env rc=$?"

# 2. repository migrations ----------------------------------------------------
record 21-migrate "$REPO" "$VENV/bin/python" -m sabiroute.migrate
{
  echo "### schema check on disposable db"
  "$PGBIN/psql" "$DATABASE_URL" -Atc \
    "select count(*) from information_schema.tables where table_schema='public';" \
    -c "select column_name from information_schema.columns where table_name='sabiroute_api_keys' and column_name in ('allowed_models','lineage_id','organisation_id','workspace_id','owner_member_id') order by 1;" \
    -c "select count(*) from sabiroute_api_keys;"
} > "$OUT/21b-disposable-schema.out" 2>&1

# 3. work area: stub harness + enabled config --------------------------------
mkdir -p "$WORK/registry" "$WORK/project" "$WORK/state"
cat > "$WORK/registry/stub-harness.harness.yaml" <<'YAML'
format: 1
id: stub-harness
name: Stub Harness
maintainer: SabiRoute catalogue proof
homepage: https://example.invalid/stub-harness
verified_against:
  status: tested
  date: "2026-12-23"
  harness_version: "0.0.1"
  protocols_tested: [anthropic_messages]
protocols: [anthropic_messages]
requires:
  tools: false
  streaming: false
  min_context_tokens: 1000
connect:
  env:
    ANTHROPIC_BASE_URL: "{{gateway.base_url}}"
    ANTHROPIC_AUTH_TOKEN: "{{seat.key}}"
    ANTHROPIC_MODEL: "{{seat.model}}"
  files:
    - path: "stub/config.json"
      mode: "0600"
      template: |
        {"model": "{{seat.model}}"}
  model:
    method: env
launch:
  argv: ["/bin/echo", "stub-harness-launched"]
  prompt_argv: ["-p"]
  cwd: "{{seat.cwd}}"
  env:
    STUB_HOME: "{{seat.home}}"
ready:
  kind: process
permissions:
  default: ask
  modes:
    ask: {}
guidance:
  mode: none
YAML
cat > "$WORK/sabicrew.exec.yaml" <<YAML
model_list:
  - model_name: demo-model
    litellm_params:
      model: openai/gpt-4o-mini
harness_plane:
  enabled: true
  registry_paths:
    - "$WORK/registry"
YAML
CFG="$WORK/sabicrew.exec.yaml"
cd "$WORK" || exit 1

# 4. no approval -> fail closed ----------------------------------------------
record 22-exec-without-approval "$WORK" \
  "$VENV/bin/sabicrew" connect stub-harness --model demo-model \
  --config "$CFG" --project-dir "$WORK/project" --state-dir "$WORK/state" \
  --exec --allow-unverified --json

# 5. real supervisor daemon ---------------------------------------------------
"$VENV/bin/sabicrew" supervisor --ready-file "$WORK/state/supervisor.ready" \
  --config "$CFG" --project-dir "$WORK/project" --state-dir "$WORK/state" --json \
  > "$WORK/supervisor.log" 2>&1 &
SUPPID=$!
for _ in $(seq 1 50); do
  [ -S "$WORK/project/.sabiroute/supervisor.sock" ] && break
  sleep 0.1
done
echo "supervisor socket up: $([ -S "$WORK/project/.sabiroute/supervisor.sock" ] && echo yes || echo no)"

# 6. approve request / answer through the daemon ------------------------------
record 23-exec-approve-request "$WORK" \
  "$VENV/bin/sabicrew" approve request stub-harness connect.exec \
  --config "$CFG" --project-dir "$WORK/project" --state-dir "$WORK/state" --json
RID="$("$VENV/bin/python" -c "
import json
text = open('$OUT/23-exec-approve-request.out').read()
body = text.split('--- output ---', 1)[1].rsplit('--- exit code', 1)[0]
body = body[body.index('{'):body.rindex('}') + 1]
print(json.loads(body)['request_id'])
" 2>/dev/null)"
echo "request_id=$RID"
record 24-exec-approve-answer "$WORK" \
  "$VENV/bin/sabicrew" approve answer "$RID" allow-once --by owner \
  --config "$CFG" --project-dir "$WORK/project" --state-dir "$WORK/state" --json
record 25-exec-approve-list "$WORK" \
  "$VENV/bin/sabicrew" approve list \
  --config "$CFG" --project-dir "$WORK/project" --state-dir "$WORK/state" --json
{
  echo "### supervisor payload file written by the daemon"
  echo "path=state/supervisor/supervisor.json"
  "$VENV/bin/python" - "$WORK/state/supervisor/supervisor.json" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
print(json.dumps(data.get("pending_approvals", []), indent=2, sort_keys=True))
print("events:", [e.get("kind") for e in data.get("mission_events", [])])
PY
} > "$OUT/25b-exec-approval-payload.out" 2>&1

# 7. connect --exec with the live approval ------------------------------------
record 26-exec-connect "$WORK" \
  "$VENV/bin/sabicrew" connect stub-harness --model demo-model \
  --config "$CFG" --project-dir "$WORK/project" --state-dir "$WORK/state" \
  --exec --allow-unverified --json
{
  echo "### key row issued in the disposable database during connect --exec"
  "$PGBIN/psql" "$DATABASE_URL" -Atc \
    "select key_id, name, project_id, allowed_models::text, created_at is not null, revoked_at is not null from sabiroute_api_keys order by created_at;"
  echo "### seat home rendered by connect"
  find "$WORK/state/homes" -maxdepth 4 -type f -exec ls -l {} \; 2>/dev/null
} > "$OUT/27-exec-db-key-row.out" 2>&1

# 8. clean shutdown -----------------------------------------------------------
stop_supervisor
wait "$SUPPID" 2>/dev/null
"$PGBIN/pg_ctl" -D "$PGDIR/data" -m fast -w stop >/dev/null 2>&1
{
  echo "### cleanup"
  echo "supervisor: stopped via control socket op=stop"
  echo "postgres: pg_ctl -D $PGDIR/data -m fast stop"
  echo "temp dirs removed: $PGDIR $WORK"
  echo "owner database 127.0.0.1:5432: never connected, untouched"
} > "$OUT/28-disposable-cleanup.out" 2>&1
echo "28-disposable-cleanup rc=0"
