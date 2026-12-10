#!/usr/bin/env bats

setup() {
    root="$(cd "$BATS_TEST_DIRNAME/../.." && pwd)"
    mkdir -p "$BATS_TEST_TMPDIR/bin" "$BATS_TEST_TMPDIR/lib/wootc" "$BATS_TEST_TMPDIR/slurp"
    cp "$root/payload/migration/wootc-apply-look" "$BATS_TEST_TMPDIR/bin/"
    cp "$root/payload/migration/lib/wootc-chooser.sh" "$BATS_TEST_TMPDIR/lib/wootc/"
    printf '{"darkMode":"true"}\n' > "$BATS_TEST_TMPDIR/slurp/slurp.json"
    export HOME="$BATS_TEST_TMPDIR" WOOTC_DRYRUN=1 XDG_CURRENT_DESKTOP=GNOME
    export WOOTC_SLURP_DIR="$BATS_TEST_TMPDIR/slurp" WOOTC_LOOK_MARKER="$BATS_TEST_TMPDIR/marker"
    export WOOTC_SELECTION="$BATS_TEST_TMPDIR/selection.json" WOOTC_HELPER_DIR="$BATS_TEST_TMPDIR/bin"
    export PATH="$BATS_TEST_TMPDIR/bin:/usr/bin:/bin"
}

@test "installed layout respects an opted-out selection" {
    cp "$root/payload/migration/wootc-selection" "$WOOTC_HELPER_DIR/"
    python3 -c 'import json,os; json.dump({"version":1,"selection":{os.environ.get("USER", "root"):{"look":{"on":False,"items":{}}}}},open(os.environ["WOOTC_SELECTION"],"w"))'
    run bash "$BATS_TEST_TMPDIR/bin/wootc-apply-look"
    [ "$status" -eq 0 ]
    [[ "$output" != *prefer-dark* ]]
    [ ! -e "$WOOTC_LOOK_MARKER" ]
}

@test "installed layout refuses recorded choices without selection helper" {
    echo '{}' > "$WOOTC_SELECTION"
    run bash "$BATS_TEST_TMPDIR/bin/wootc-apply-look"
    [ "$status" -eq 0 ]
    [[ "$output" != *prefer-dark* ]]
    [ ! -e "$WOOTC_LOOK_MARKER" ]
}

@test "installed layout migrates when there are no recorded choices" {
    run bash "$BATS_TEST_TMPDIR/bin/wootc-apply-look"
    [ "$status" -eq 0 ]
    [[ "$output" == *prefer-dark* ]]
}
