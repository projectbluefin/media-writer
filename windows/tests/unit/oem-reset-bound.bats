#!/usr/bin/env bats
# oem-reset-bound.bats - the OEM handoff reset needs its own QGA bound.
#
# E2E nightly 47612266654 (#237) ran the reset on a fresh Windows install
# under the 60s QGA default. The guest did not answer within that minute,
# `timeout 60` killed the client and the run aborted with a bare exit 124
# that did not name the step. The reset must use a longer bound, retry once
# (every step of it is safe to repeat) and then fail with its own message.

setup() {
    REPO_ROOT="$(cd "$BATS_TEST_DIRNAME/../.." && pwd)"
    E2E="$REPO_ROOT/tests/e2e/run-e2e.sh"
    CALLS="$BATS_TEST_TMPDIR/calls"
    STORAGE_DIR="$BATS_TEST_TMPDIR"
    RUN_ID=test-run
    : > "$CALLS"
    step() { :; }
    pass() { echo "PASS $*"; }
    warn() { echo "WARN $*"; }
    fail() { echo "FAIL $*"; }
    # Stub the guest: the reset script answers with RESET_RC, every other
    # call (ESP and firmware sweeps) is a clean no-op.
    qga_powershell() {
        case "$1" in
            *"prior OEM task survived reset"*)
                echo "reset ${WOOTC_QGA_CALL_TIMEOUT:-default}" >> "$CALLS"
                local rc="${RESET_RC%% *}"
                RESET_RC="${RESET_RC#* }"
                return "$rc" ;;
            *) echo "NO-ESP" ;;
        esac
    }
    eval "$(extract_function reset_oem_attempt "$E2E")"
}

# The reset body embeds multi-line PowerShell whose own blocks close with a
# `}` in column 0, so `sed '/^name()/,/^}/p'` stops inside a quoted string.
# Take the first `^}$` at which the extracted text parses as shell instead.
extract_function() {
    local name="$1" file="$2" start end body
    start=$(grep -n "^$name() {" "$file" | head -1 | cut -d: -f1)
    [ -n "$start" ] || { echo "no $name() in $file" >&2; return 1; }
    for end in $(awk -v s="$start" 'NR > s && /^}$/ { print NR }' "$file"); do
        body=$(sed -n "${start},${end}p" "$file")
        if bash -n <<< "$body" 2>/dev/null; then
            printf '%s\n' "$body"
            return 0
        fi
    done
    echo "no parseable end for $name() in $file" >&2
    return 1
}

@test "run-e2e.sh is syntactically valid" {
    run bash -n "$E2E"
    [ "$status" -eq 0 ]
}

@test "the reset runs with a bound longer than the 60s QGA default" {
    RESET_RC="0 0"
    run reset_oem_attempt
    [ "$status" -eq 0 ]
    [ "$(wc -l < "$CALLS")" -eq 1 ]
    bound=$(awk '{print $2}' "$CALLS")
    [ "$bound" != default ]
    [ "$bound" -gt 60 ]
}

@test "a timed-out reset is retried once and then succeeds" {
    RESET_RC="124 0"
    run reset_oem_attempt
    [ "$status" -eq 0 ]
    [ "$(wc -l < "$CALLS")" -eq 2 ]
    [[ "$output" == *WARN* ]]
}

@test "a reset that never finishes fails with a named message, not a bare 124" {
    RESET_RC="124 124"
    run reset_oem_attempt
    [ "$status" -eq 1 ]
    [ "$(wc -l < "$CALLS")" -eq 2 ]
    [[ "$output" == *FAIL* ]]
    [[ "$output" == *124* ]]
}
