#!/usr/bin/env bash
# Verification driver for the SabiCrew catalogue hotfix (2026-12-23).
#
# Runs the literal README commands from a clean checkout against a fresh
# temporary venv whose path is given in $1. Each command's exact argv, exit
# code and output are written to commands/<nn>-<name>.out.
set -u

VENV="${1:?usage: verify.sh <venv-dir>}"
OUT="$(cd "$(dirname "$0")" && pwd)/commands"
REPO="$(cd "$(dirname "$0")/../../.." && pwd)"
BIN="$VENV/bin"
WORK="$(dirname "$VENV")/work"
mkdir -p "$WORK"
export PATH="$BIN:$PATH"
unset SABIROUTE_CONFIG_PATH SABIROUTE_SEAT_STATE_DIR

run() {
    local name="$1"; shift
    local file="$OUT/$name.out"
    {
        echo "### command: $*"
        echo "### cwd: $(pwd)"
        echo "### venv python: $("$BIN/python" --version 2>&1)"
        echo "### started: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
        echo "--- output ---"
        "$@" 2>&1
        local rc=$?
        echo "--- exit code: $rc ---"
    } > "$file"
    echo "$name: rc=$(grep -o 'exit code: [0-9]*' "$file" | tail -1 | awk '{print $3}')"
}

cat > "$WORK/sabicrew.local.yaml" <<'YAML'
model_list:
  - model_name: demo-model
    litellm_params:
      model: openai/gpt-4o-mini
harness_plane:
  enabled: true
YAML
mkdir -p "$WORK/project"

# --- README verification commands ------------------------------------------
"$BIN/sabiroute" --version > "$OUT/00-versions.out" 2>&1
{
    echo "### python: $("$BIN/python" --version 2>&1)"
    echo "### pip: $("$BIN/pip" --version 2>&1)"
    echo "### installed:"
    "$BIN/pip" list --format=freeze 2>/dev/null | grep -i -E '^(sabiroute|sabicrew|pyyaml|liteLLM|pydantic)=' || true
    echo "### sabiroute --version:"
    cat "$OUT/00-versions.out"
} > "$OUT/00-env.out"

run 01-sabicrew-version sabicrew --version
run 02-sabiroute-plugins sabiroute plugins
run 03-sabiroute-plugins-index-check sabiroute plugins index --check

(
    cd "$WORK" || exit 1
    run 04-sabicrew-connect-print sabicrew connect claude-code --model demo-model --config sabicrew.local.yaml --print
    run 05-sabicrew-connect-print-json sabicrew connect claude-code --model demo-model --config sabicrew.local.yaml --print --json
    run 06-sabicrew-ps sabicrew ps --config sabicrew.local.yaml
)

# --- dist-only (no gateway) still refuses closed, --version still works ----
DIST_ONLY="$(dirname "$VENV")/dist-only"
if [ -d "$DIST_ONLY" ]; then
    (
        cd "$WORK" || exit 1
        PATH="$DIST_ONLY/bin:$PATH"
        run 07-distonly-sabicrew-version sabicrew --version
        run 08-distonly-sabicrew-connect sabicrew connect claude-code --model demo-model --print
    )
fi

# --- update / uninstall / reinstall ----------------------------------------
run 09-uninstall "$BIN/pip" uninstall -y sabicrew
run 10-version-after-uninstall bash -c 'command -v sabicrew || true; sabicrew --version'
mkdir -p "$WORK/copied"
cp -R "$REPO/plugins/sabicrew" "$WORK/copied/sabicrew"
run 11-copied-folder-install "$BIN/pip" install "$WORK/copied/sabicrew"
run 12-version-after-reinstall sabicrew --version

# --- test suites -----------------------------------------------------------
(
    cd "$REPO" || exit 1
    run 13-pytest-packaging-and-plugin "$REPO/.venv/bin/python" -m pytest -q \
        tests/test_sc_t7_01_packaging.py tests/test_sabicrew_plugin.py \
        tests/test_rem_wave2_plugin_discovery.py tests/test_sc_t7_02_plugin_index.py
)

echo "DONE -> $OUT"
