#!/bin/bash
# chooser <user> <category> [item] -> 0 migrate, 1 the user turned it off.
# A helper that runs but breaks fails open: a broken helper never drops a
# migration. A helper that is NOT INSTALLED fails closed when the user recorded
# choices: those choices cannot be read, and migrating anyway would ignore an
# opt-out. With no recorded choices, everything is on (the chooser default).
chooser() {
    local rc=0 selection home
    if command -v wootc-selection >/dev/null 2>&1; then
        wootc-selection "$@" >/dev/null 2>&1 || rc=$?
        return $(( rc == 1 ))
    fi
    selection="${WOOTC_SELECTION:-}"
    if [[ -z "$selection" ]]; then
        home="${WOOTC_SELECTION_HOME:-$(getent passwd "$1" 2>/dev/null | cut -d: -f6)}"
        [[ -n "$home" ]] && selection="$home/.config/wootc/migration-selection.json"
    fi
    if [[ -n "$selection" && -e "$selection" ]]; then
        printf '[%s] WARNING: wootc-selection is not installed, but %s recorded migration choices; %s is skipped to respect them\n' \
            "${0##*/}" "$1" "$2" >&2
        return 1
    fi
    return 0
}
