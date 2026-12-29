#!/bin/bash
# Copyright (c) 2026 distal-eng (AI-generated; see NOTICE)
# SPDX-License-Identifier: Apache-2.0
#
# stop_game.sh — cleanly stop a CrossOver/Wine game session without orphaning
# background Windows services.
#
#   Docs/tools/stop_game.sh [OPTIONS]
#
# Teardown order (deliberately never signals wineserver while clients exist):
#   1. SIGTERM Steam processes under \Steam\ (excluding game/launcher exes). Wait up to 20s.
#   2. SIGTERM all remaining Windows-side processes (C:\ rows, known/--exe names, winewrapper.exe).
#      Wait up to 20s.
#   3. Do NOT signal wineserver — wait up to 30s for it to exit cleanly on its own.
#   4. SIGKILL client survivors only; invoke `wineserver -k` ONLY when zero clients remain.
#
# Uses `ps -Ao pid,ppid,command` with /usr/bin/awk and /usr/bin/grep (never pgrep/pkill -f),
# excludes this script's ancestor and descendant PID trees, and signals PIDs strictly by number.
#
# Exit codes: 0 clean end state, 1 Windows-side process still alive, 2 CLI usage error.

set -u

CX_ROOT_ARG=""
BOTTLE_ARG=""
MODE="stop"
LABEL="session"
EXTRA_EXES=()

usage() {
    printf '%s\n' \
        'usage: stop_game.sh [--cx-root DIR] [--bottle DIR] [--exe NAME]...' \
        '                    [--sweep] [--label TAG]' \
        '       stop_game.sh -h|--help' \
        '' \
        'Stops all running CrossOver Steam and Wine/Windows client processes' \
        '(Steam -> clients -> wineserver self-exit -> survivor cleanup).' \
        '--bottle selects the bottle used to resolve the Step 4 wineserver binary.'
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --cx-root)
            [ "$#" -ge 2 ] && [ -n "$2" ] || { echo "stop_game: --cx-root requires a value" >&2; usage >&2; exit 2; }
            CX_ROOT_ARG="$2"
            shift 2
            ;;
        --bottle)
            [ "$#" -ge 2 ] && [ -n "$2" ] || { echo "stop_game: --bottle requires a value" >&2; usage >&2; exit 2; }
            BOTTLE_ARG="$2"
            shift 2
            ;;
        --exe)
            [ "$#" -ge 2 ] && [ -n "$2" ] || { echo "stop_game: --exe requires an executable name" >&2; usage >&2; exit 2; }
            case "$2" in
                *[!A-Za-z0-9._-]*)
                    echo "stop_game: invalid --exe basename: $2" >&2
                    exit 2
                    ;;
            esac
            EXTRA_EXES+=("$2")
            shift 2
            ;;
        --sweep)
            MODE="sweep"
            LABEL="sweep"
            shift
            ;;
        --label)
            [ "$#" -ge 2 ] && [ -n "$2" ] || { echo "stop_game: --label requires a value" >&2; usage >&2; exit 2; }
            LABEL="$2"
            shift 2
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "stop_game: unknown option: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

resolve_cx_root() {
    if [ -n "$CX_ROOT_ARG" ]; then
        printf '%s' "$CX_ROOT_ARG"
        return 0
    fi
    if [ -n "${CX_ROOT:-}" ]; then
        printf '%s' "$CX_ROOT"
        return 0
    fi
    local cand=""
    for cand in \
        "${HOME:-}/Applications/CrossOver.app/Contents/SharedSupport/CrossOver" \
        "/Applications/CrossOver.app/Contents/SharedSupport/CrossOver"; do
        if [ -n "$cand" ] && [ -d "$cand/bin" ]; then
            printf '%s' "$cand"
            return 0
        fi
    done
    printf '%s' "/Applications/CrossOver.app/Contents/SharedSupport/CrossOver"
}

resolve_bottle_dir() {
    if [ -n "$BOTTLE_ARG" ]; then
        printf '%s' "$BOTTLE_ARG"
        return 0
    fi
    if [ -n "${CX_BOTTLE_DIR:-}" ]; then
        printf '%s' "$CX_BOTTLE_DIR"
        return 0
    fi
    local bname="${CX_BOTTLE:-Steam}"
    if [ -n "${CX_BOTTLE_PATH:-}" ]; then
        if [ -f "$CX_BOTTLE_PATH/cxbottle.conf" ]; then
            printf '%s' "$CX_BOTTLE_PATH"
        else
            printf '%s' "$CX_BOTTLE_PATH/$bname"
        fi
        return 0
    fi
    printf '%s' "${HOME:-}/Library/Application Support/CrossOver/Bottles/$bname"
}

normalize_cx_root() {
    local _ncr="$1"
    while [ -n "$_ncr" ] && [ "$_ncr" != "/" ] && [ "${_ncr%/}" != "$_ncr" ]; do
        _ncr="${_ncr%/}"
    done
    if [ -d "$_ncr/Contents/SharedSupport/CrossOver" ]; then
        printf '%s' "$_ncr/Contents/SharedSupport/CrossOver"
    else
        printf '%s' "$1"
    fi
}

RESOLVED_CX_ROOT="$(resolve_cx_root)"
RESOLVED_CX_ROOT="$(normalize_cx_root "$RESOLVED_CX_ROOT")"
CXBIN="$RESOLVED_CX_ROOT/bin"
PREFIX="$(resolve_bottle_dir)"

# Build escaped ERE for named Windows executables (default common titles + user --exe args + winewrapper.exe)
EXE_NAMES=(
    "DOOMTheDarkAges.exe"
    "idTechLauncher.exe"
    "DOOMx64vk.exe"
    "DOOMEternalx64vk.exe"
    "3DMarkSolarBayExtreme.exe"
    "3DMarkSteelNomad.exe"
    "hl2.exe"
    "winewrapper.exe"
)
if [ "${#EXTRA_EXES[@]}" -gt 0 ]; then
    for ex in "${EXTRA_EXES[@]}"; do
        EXE_NAMES+=("$ex")
    done
fi

NAME_ERE=""
for ex in "${EXE_NAMES[@]}"; do
    esc="${ex//./\\.}"
    if [ -z "$NAME_ERE" ]; then
        NAME_ERE="$esc"
    else
        NAME_ERE="$NAME_ERE|$esc"
    fi
done

ps_rows() {
    /bin/ps -Ao pid,ppid,command
}

ancestors() {
    local pid=$$ chain=""
    while [ -n "$pid" ] && [ "$pid" -gt 1 ] 2>/dev/null; do
        chain="$chain $pid"
        pid=$(/bin/ps -o ppid= -p "$pid" 2>/dev/null | /usr/bin/tr -d ' ')
    done
    printf '%s ' $chain
}

ANC=" $(ancestors)"

# Exclude this script, every ancestor in $ANC, and the entire transitive ppid
# descendant tree of $$ (forked pipeline subshells, awk, grep, ps) so passing
# --exe <NAME> on the CLI can never match or signal our own subshells.
filtered_ps_rows() {
    ps_rows | /usr/bin/awk -v self="$$" -v anc="$ANC" '
        NR == 1 && $1 == "PID" { next }
        {
            pid[NR] = $1
            ppid[NR] = $2
            line[NR] = $0
            rows = NR
        }
        END {
            excl[self] = 1
            n = split(anc, a, /[[:space:]]+/)
            for (i = 1; i <= n; i++) {
                if (a[i] != "") excl[a[i]] = 1
            }
            changed = 1
            while (changed) {
                changed = 0
                for (i = 1; i <= rows; i++) {
                    p = pid[i]
                    if (p != "" && !(p in excl) && (ppid[i] in excl)) {
                        excl[p] = 1
                        changed = 1
                    }
                }
            }
            for (i = 1; i <= rows; i++) {
                if (pid[i] != "" && !(pid[i] in excl)) {
                    print line[i]
                }
            }
        }'
}

win_rows() {
    filtered_ps_rows | /usr/bin/awk '$3 ~ /^C:\\/'
}

name_rows() {
    filtered_ps_rows \
        | /usr/bin/grep -E "$NAME_ERE" \
        | /usr/bin/grep -v grep
}

wineserver_rows() {
    filtered_ps_rows \
        | /usr/bin/grep -E 'bin/wineserver(-arm64|-x86)?([[:space:]]|$)' \
        | /usr/bin/grep -v grep
}

wineserver_pids() {
    wineserver_rows | /usr/bin/awk '{print $1}'
}

resolve_step4_wineserver_bin() {
    local cxbin="$1" prefix="${2:-}" devino="" want_srv="" ws_pids="" wp="" chosen="" cwd=""
    if [ -n "$prefix" ] && [ -d "$prefix" ] && [ -x /usr/sbin/lsof ]; then
        devino="$(/usr/bin/stat -f '%Xd-%Xi' "$prefix" 2>/dev/null || true)"
        if [ -n "$devino" ]; then
            want_srv=".wine-$(id -u)/server-$devino"
            ws_pids="$(wineserver_pids | /usr/bin/tr '\n' ' ')"
            for wp in $ws_pids; do
                cwd="$(/usr/sbin/lsof -a -p "$wp" -d cwd -Fn 2>/dev/null | /usr/bin/awk '/^n/ { print substr($0, 2); exit }')"
                case "${cwd%/}" in
                    *"$want_srv")
                        chosen="$(wineserver_rows | /usr/bin/awk -v p="$wp" '$1 == p {for (i=3; i<=NF; i++) { if ($i ~ /wineserver/) { print $i; exit } }}')"
                        break
                        ;;
                esac
            done
        fi
    fi
    if [ -z "$chosen" ]; then
        chosen="$(wineserver_rows | /usr/bin/awk 'NR==1 {for (i=3; i<=NF; i++) { if ($i ~ /wineserver/) { print $i; exit } }}')"
    fi
    local wname="${chosen##*/}" cand=""
    for cand in ${wname:+"$cxbin/$wname"} "$cxbin/wineserver-arm64" "$cxbin/wineserver-x86" "$cxbin/wineserver"; do
        [ -n "$cand" ] && [ -x "$cand" ] && { echo "$cand"; return 0; }
    done
    return 1
}

steam_pids() {
    win_rows | /usr/bin/awk -v exe_re="$NAME_ERE" '
        { low = tolower($0) }
        index(low, "\\steam\\") == 0 { next }
        index(low, "\\steamapps\\") > 0 { next }
        $0 ~ exe_re { next }
        { print $1 }'
}

other_pids() {
    { win_rows | /usr/bin/awk '{print $1}'; name_rows | /usr/bin/awk '{print $1}'; } \
        | /usr/bin/sort -n | /usr/bin/uniq
}

ours_pids() {
    filtered_ps_rows | /usr/bin/grep -E "$1" | /usr/bin/grep -v grep \
        | /usr/bin/awk '{print $1}' | /usr/bin/tr '\n' ' '
}

n_win()  { win_rows        | /usr/bin/wc -l | /usr/bin/tr -d ' '; }
n_name() { name_rows       | /usr/bin/wc -l | /usr/bin/tr -d ' '; }
n_wsrv() { wineserver_rows | /usr/bin/wc -l | /usr/bin/tr -d ' '; }
clients_left() { [ "$(n_win)" != 0 ] || [ "$(n_name)" != 0 ]; }

rows_for() {
    local p=""
    for p in $1; do
        /bin/ps -o pid,command -p "$p" 2>/dev/null | /usr/bin/tail -1
    done
}

if [ "$MODE" = sweep ] && ! clients_left && [ "$(n_wsrv)" = 0 ]; then
    echo "stop_game --sweep: no Windows-side processes or wineserver running; nothing to do"
    exit 0
fi

T_START=$(date +%s)
KILLED4=""
WSK="no"

echo "=== stopping $LABEL (SIGTERM Steam -> other Windows clients; wineserver exits on its own) ==="
echo "--- counts before: win=$(n_win) named=$(n_name) wineserver=$(n_wsrv) ---"

# Step 1: SIGTERM Steam processes
S1=$(date +%s)
P1=$(steam_pids | /usr/bin/tr '\n' ' ')
echo "[step1] SIGTERM Steam: ${P1:-(none)}"
rows_for "$P1"
for p in $P1; do kill -TERM "$p" 2>/dev/null; done
for _i in $(seq 1 20); do
    sleep 1
    [ -z "$(steam_pids | /usr/bin/tr -d '[:space:]')" ] && break
done
T1=$(( $(date +%s) - S1 ))
LEFT1=$(steam_pids | /usr/bin/tr '\n' ' ')
echo "[step1] took ${T1}s; still alive: ${LEFT1:-(none)}"

# Step 2: SIGTERM remaining Windows-side clients
S2=$(date +%s)
P2=$(other_pids | /usr/bin/tr '\n' ' ')
echo "[step2] SIGTERM remaining Windows clients: ${P2:-(none)}"
rows_for "$P2"
for p in $P2; do kill -TERM "$p" 2>/dev/null; done
for _i in $(seq 1 20); do
    sleep 1
    clients_left || break
done
T2=$(( $(date +%s) - S2 ))
echo "[step2] took ${T2}s; remaining: win=$(n_win) named=$(n_name)"

# Step 3: Wait for wineserver self-exit without signaling it
S3=$(date +%s)
echo "[step3] waiting up to 30s for wineserver self-exit"
for _i in $(seq 1 30); do
    sleep 1
    [ "$(n_wsrv)" = 0 ] && break
done
T3=$(( $(date +%s) - S3 ))
echo "[step3] took ${T3}s; wineserver still up: $(n_wsrv)"

# Step 4: Survivors only
if clients_left; then
    SURV=$(other_pids | /usr/bin/tr '\n' ' ')
    echo "[step4] SIGKILL remaining client survivors: $SURV"
    rows_for "$SURV"
    KILLED4="$SURV"
    for p in $SURV; do kill -9 "$p" 2>/dev/null; done
    for _i in $(seq 1 10); do
        sleep 1
        clients_left || break
    done
    echo "[step4] after KILL: win=$(n_win) named=$(n_name)"
fi

if [ "$(n_wsrv)" != 0 ] && ! clients_left; then
    echo "[step4] wineserver still up with 0 clients; issuing wineserver -k"
    WSRV_BIN="$(resolve_step4_wineserver_bin "$CXBIN" "$PREFIX" || true)"
    if [ -n "$WSRV_BIN" ]; then
        WSKOUT=$(WINEPREFIX="$PREFIX" "$WSRV_BIN" -k 2>&1)
        WSKRC=$?
        echo "[step4] ${WSRV_BIN##*/} -k rc=$WSKRC out: $(printf '%s' "$WSKOUT" | /usr/bin/head -3 | /usr/bin/tr '\n' ' ')"
        WSK="yes"
    else
        echo "[step4] no executable wineserver binary found under $CXBIN"
    fi
    for _i in $(seq 1 10); do
        sleep 1
        [ "$(n_wsrv)" = 0 ] && break
    done
fi

P_CX=$(ours_pids 'bin/cxstart')
if [ -n "$P_CX" ]; then
    echo "[cleanup] TERM bin/cxstart: $P_CX"
    for p in $P_CX; do kill -TERM "$p" 2>/dev/null; done
    sleep 2
fi

TOTAL=$(( $(date +%s) - T_START ))
echo "=== teardown summary ($LABEL) ==="
printf '%-30s %s\n' "TEARDOWN_STEP1_SECS" "$T1"
printf '%-30s %s\n' "TEARDOWN_STEP2_SECS" "$T2"
printf '%-30s %s\n' "TEARDOWN_STEP3_SECS" "$T3"
printf '%-30s %s\n' "TEARDOWN_STEP4_KILLED" "${KILLED4:-none}"
printf '%-30s %s\n' "TEARDOWN_STEP4_WINESERVER_K" "$WSK"
printf '%-30s %s\n' "TEARDOWN_TOTAL_SECS" "$TOTAL"

FINAL_WIN=$(n_win)
FINAL_NAME=$(n_name)
echo "=== end: win=$FINAL_WIN named=$FINAL_NAME wineserver=$(n_wsrv) ==="
if [ "$FINAL_WIN" != 0 ] || [ "$FINAL_NAME" != 0 ]; then
    win_rows
    name_rows
    echo "FAIL: stop_game: $FINAL_WIN C:\\ row(s) and $FINAL_NAME named row(s) are still alive" >&2
    exit 1
fi
exit 0
