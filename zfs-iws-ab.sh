#!/bin/bash
#
# zfs-iws-ab.sh: A/B/B/A measurement of the zfs_immediate_write_sz module
# parameter on a Proxmox VE host, built on the read-only collector
# zfs-iowait.sh, which must sit next to this script.
#
# Four phases, A1 B1 B2 A2.  A is the value the parameter holds when the
# run starts, B is 2 MiB, larger than any write a zvol logs in one record,
# so that sync writes are copied into the ZIL instead of being logged as
# indirect blocks.  Each phase sets the value, waits SETTLE seconds, then
# runs zfs-iowait.sh for PHASE seconds.  The parameter is global: it
# applies to every pool, and pools with a log device ignore it.
#
# The start value is written back when the run ends, fails, is stopped
# with "stop" or receives a signal; a reboot restores the module default
# anyway, since nothing here is persistent.  The script changes nothing
# else, installs nothing, and writes only in the directory holding it
# (run-<stamp>/ and lock).
#
# Usage, as root:
#   bash zfs-iws-ab.sh start     checks, then runs detached (about 1 h)
#   bash zfs-iws-ab.sh status    progress, or the comparison once done
#   bash zfs-iws-ab.sh stop      stops the run and restores the value
#   bash zfs-iws-ab.sh restore   restores the start value of a run that
#                                died without doing it (killed with -9)
#
# Environment (optional): PHASE (seconds measured per phase, default 840),
# SETTLE (seconds between setting the value and measuring, default 60),
# GUEST (VM id shown in the table, default 100).
#
# The awk programs are single-quoted on purpose: their $ are awk's.
# shellcheck disable=SC2016

set -u
export LC_ALL=C
umask 077

PARAM=/sys/module/zfs/parameters/zfs_immediate_write_sz
B_VALUE=2097152
COLLECTOR_SHA256=a41c85a00820a422c5e12658b16e2811d3ee4519a545899a309560d5975dfb88
LABELS=(A1 B1 B2 A2)

SELF=$(readlink -f "$0")
BASE=${SELF%/*}
COLLECTOR=$BASE/zfs-iowait.sh
LOCK=$BASE/lock

num_or() {
    case $1 in '' | *[!0-9]*) printf '%s\n' "$2" ;; *) printf '%s\n' "$((10#$1))" ;; esac
}
PHASE=$(num_or "${PHASE:-}" 840)
SETTLE=$(num_or "${SETTLE:-}" 60)
GUEST=$(num_or "${GUEST:-}" 100)
[ "$PHASE" -ge 60 ] || PHASE=60

die() {
    echo "zfs-iws-ab: $*" >&2
    exit 1
}
readparam() {
    local v
    v=$(cat "$PARAM" 2>/dev/null) || return 1
    case $v in '' | *[!0-9]*) return 1 ;; esac
    printf '%s\n' "$v"
}
alive() { [ -n "${1:-}" ] && kill -0 "$1" 2>/dev/null; }
current_run() {
    local r
    r=$(cat "$LOCK/run" 2>/dev/null) || return 1
    [ -d "$r" ] || return 1
    printf '%s\n' "$r"
}
last_run() {
    local r
    r=$(current_run) && { printf '%s\n' "$r"; return 0; }
    r=$(find "$BASE" -maxdepth 1 -type d -name 'run-*' 2>/dev/null | sort | tail -n 1)
    [ -n "$r" ] || return 1
    printf '%s\n' "$r"
}

# ---------------------------------------------------------------------------
# start: checks, then the detached run
# ---------------------------------------------------------------------------

do_start() {
    local orig busy free run stamp t end
    [ "$(id -u)" = 0 ] || die "run it as root"
    for t in awk sha256sum setsid nohup zpool df find sort paste; do
        command -v "$t" >/dev/null 2>&1 || die "$t not found"
    done
    # The lock first: a run killed during a B phase leaves the value at B,
    # and the way out is restore, not the "already B" refusal below.
    if [ -d "$LOCK" ]; then
        run=$(current_run) || run=-
        if alive "$(cat "$LOCK/pid" 2>/dev/null)"; then
            die "a run is already going ($run); see: bash $SELF status"
        fi
        die "an earlier run ($run) died without cleaning up; run first: bash $SELF restore"
    fi
    [ -r "$PARAM" ] && [ -w "$PARAM" ] || die "$PARAM missing or not writable (zfs module not loaded?)"
    orig=$(readparam) || die "cannot read $PARAM"
    [ "$orig" != "$B_VALUE" ] || die "zfs_immediate_write_sz is already $B_VALUE: A and B would be the same"
    [ -r "$COLLECTOR" ] || die "$COLLECTOR missing"
    printf '%s  %s\n' "$COLLECTOR_SHA256" "$COLLECTOR" | sha256sum -c --quiet - >/dev/null 2>&1 ||
        die "$COLLECTOR does not match its pinned sha256"
    busy=$(zpool status 2>/dev/null | awk '
        /^ *pool:/ { p = $2 }
        /scrub in progress|resilver in progress|rebuild in progress/ { print p }' | sort -u | paste -sd ' ' -)
    [ -z "$busy" ] || die "a scrub, resilver or rebuild is running on $busy; it would swamp the measurement, start again once it ends"
    free=$(df -Pk "$BASE" | awk 'NR == 2 { print $4 }')
    [ "${free:-0}" -ge 307200 ] || die "less than 300 MB free in $BASE"

    mkdir "$LOCK" 2>/dev/null || die "cannot create $LOCK"
    stamp=$(date -u +%Y%m%dT%H%M%SZ)
    run=$BASE/run-$stamp
    mkdir "$run" || { rmdir "$LOCK"; die "cannot create $run"; }
    printf '%s\n' "$orig" >"$run/original"
    printf '%s\n' "$run" >"$LOCK/run"
    # The run writes its own pid, which setsid may not keep.
    setsid nohup bash "$SELF" run "$run" </dev/null >>"$run/run.log" 2>&1 &
    for t in 1 2 3 4 5 6 7 8 9 10; do
        sleep 0.5
        alive "$(cat "$LOCK/pid" 2>/dev/null)" && break
    done
    sleep 2
    alive "$(cat "$LOCK/pid" 2>/dev/null)" || die "the run stopped at once; see $run/state and $run/run.log"
    t=$((4 * (SETTLE + PHASE + 15) + 30))
    end=$(date -d "+$t seconds" '+%H:%M %Z' 2>/dev/null) || end="in about $((t / 60)) min"
    echo "Started: A=$orig B=$B_VALUE, 4 phases of ${SETTLE}s + ${PHASE}s, ends about $end."
    echo "You can close this terminal.  Progress, then the comparison:"
    echo "  bash $SELF status"
}

# ---------------------------------------------------------------------------
# run: the four phases (detached; started by start)
# ---------------------------------------------------------------------------

RUN=
ORIG=
log() { printf '%s %s\n' "$(date -u +%H:%M:%SZ)" "$*" >>"$RUN/state"; }

restore_param() {
    local v
    [ -n "$ORIG" ] || return 0
    v=$(readparam) || v='?'
    if [ "$v" != "$ORIG" ]; then
        printf '%s\n' "$ORIG" >"$PARAM" 2>/dev/null
        v=$(readparam) || v='?'
    fi
    if [ "$v" = "$ORIG" ]; then
        log "restored zfs_immediate_write_sz to $ORIG"
    else
        log "RESTORE FAILED: zfs_immediate_write_sz reads $v, start value $ORIG"
    fi
}

on_exit() {
    local rc=$?
    trap - EXIT INT TERM HUP
    [ -n "${CPID:-}" ] && kill "$CPID" 2>/dev/null
    restore_param
    if [ ! -e "$RUN/summary.txt" ] && [ "$rc" -ne 0 ]; then
        log "stopped before the end (exit $rc)"
    fi
    drop_unpacked
    rm -rf "$LOCK"
}

# Each finished phase leaves a directory and its .tar.gz; keep the tarball.
# A phase cut short has no tarball, so its directory is the data and stays.
drop_unpacked() {
    local d
    for d in "$RUN"/*/zfs-iowait-*; do
        [ -d "$d" ] && [ -s "$d.tar.gz" ] && rm -rf "$d"
    done
}

CPID=
waitfor() {
    sleep "$1" &
    CPID=$!
    wait "$CPID"
    CPID=
}

do_run() {
    local i lab v got end dir
    RUN=$1
    [ -d "$RUN" ] || exit 1
    ORIG=$(cat "$RUN/original")
    # The run leads its own session and process group: stop signals them all.
    printf '%s\n' "$$" >"$LOCK/pid"
    trap on_exit EXIT
    trap 'exit 130' INT TERM HUP
    log "run started: A=$ORIG B=$B_VALUE phase=${PHASE}s settle=${SETTLE}s"
    for i in 0 1 2 3; do
        lab=${LABELS[$i]}
        case $lab in A*) v=$ORIG ;; *) v=$B_VALUE ;; esac
        printf '%s\n' "$v" >"$PARAM" 2>/dev/null
        got=$(readparam) || got='?'
        if [ "$got" != "$v" ]; then
            log "phase $lab: could not set $v (reads $got)"
            exit 1
        fi
        log "phase $((i + 1))/4 $lab: set $v, settling ${SETTLE}s"
        waitfor "$SETTLE"
        mkdir -p "$RUN/$lab"
        log "phase $((i + 1))/4 $lab: measuring ${PHASE}s"
        DURATION=$PHASE INTERVAL=10 OUTBASE=$RUN/$lab bash "$COLLECTOR" \
            >"$RUN/$lab.out" 2>&1 &
        CPID=$!
        wait "$CPID"
        CPID=
        end=$(readparam) || end='?'
        printf '%s\t%s\n' "$v" "$end" >"$RUN/$lab.param"
        dir=$(find "$RUN/$lab" -mindepth 1 -maxdepth 1 -type d -name 'zfs-iowait-*' | head -n 1)
        if [ -z "$dir" ] || [ ! -s "$dir/summary.txt" ]; then
            log "phase $lab: the collector left no summary; see $RUN/$lab.out"
            exit 1
        fi
        log "phase $((i + 1))/4 $lab: done (value at the end: $end)"
    done
    restore_param
    ORIG=
    if summarize >"$RUN/summary.txt.tmp" 2>>"$RUN/run.log"; then
        mv "$RUN/summary.txt.tmp" "$RUN/summary.txt"
    else
        log "the comparison failed; see $RUN/run.log"
    fi
    drop_unpacked
    log "done"
}

# ---------------------------------------------------------------------------
# The comparison table, from each phase's summary.txt and summary-detail.txt
# ---------------------------------------------------------------------------

EXTRACT_AWK='
function after(k,  i) { for (i = 1; i < NF; i++) if ($i == k) return $(i + 1); return "" }
function clean(x) { sub(/%$/, "", x); sub(/MB\/s$/, "", x); sub(/\/s$/, "", x); return x }
FILENAME ~ /summary\.txt$/ && /^PSI io / {
    print "psi_some\t" clean(after("some")); print "psi_full\t" clean(after("full"))
}
FILENAME ~ /summary\.txt$/ && /^PSI cpu / { print "iowait\t" clean(after("iowait")) }
FILENAME ~ /summary\.txt$/ && /^ZIL: / {
    print "zil_commit\t" clean(after("commit")); print "zil_itx\t" clean(after("itx"))
    print "zil_ind\t" after("indirect"); print "zil_cop\t" after("copied")
    print "zil_ncp\t" after("needcopy"); print "zil_lwb\t" after("normal")
    print "zil_slog\t" after("slog")
}
FILENAME ~ /summary\.txt$/ && /^Pool / {
    p = $2; cur = p; print "pool\t" p
    if ($0 ~ / logs [0-9]+x/) print "log:" p "\t1"
    if ($0 ~ /idle in the run/) { print "idle:" p "\t1"; cur = "" }
    next
}
FILENAME ~ /summary\.txt$/ && cur != "" && $1 == "r" && $4 == "w" {
    print "rops:" cur "\t" clean($2); print "rmb:" cur "\t" clean($3)
    print "wops:" cur "\t" clean($5); print "wmb:" cur "\t" clean($6)
    cur = ""
}
FILENAME ~ /summary-detail\.txt$/ && $2 == "p50/p99_ms" {
    p = $1
    split("total_r total_w disk_r disk_w syncq_w asyncq_w leaf_sync_w async_w", K, " ")
    for (j = 1; j <= 6; j++) print K[j] ":" p "\t" after(K[j])
    for (j = 7; j <= 8; j++) print K[j] ":" p "\t" ((dur > 0) ? sprintf("%.1f", after(K[j]) / dur) : "-")
}
FILENAME ~ /summary-detail\.txt$/ && $2 == "txgs" {
    print "txgs:" $1 "\t" $3; print "txg_mean:" $1 "\t" after("sync_mean_s")
    print "txg_p95:" $1 "\t" after("p95_s")
}
FILENAME ~ /summary-detail\.txt$/ && $1 == g {
    print "g_some\t" $2; print "g_rmb\t" $4; print "g_wmb\t" $5
}'

TABLE_AWK='
function isnum(x) { return x ~ /^-?[0-9]+(\.[0-9]+)?$/ }
function p99(x,  a) { if (split(x, a, "/") == 2) return a[2]; return x }
function ratio(k, pick,  a, b, i, x) {
    a = 0; b = 0
    for (i = 1; i <= 4; i++) {
        x = V[i, k]; if (pick) x = p99(x)
        if (!isnum(x)) return "-"
        if (i == 1 || i == 4) a += x; else b += x
    }
    if (a <= 0) return "-"
    if (b / a > 99.99) return ">100"
    return sprintf("%.2f", b / a)
}
function row(title, k, pick,  i, s, x) {
    s = sprintf("%-30s", title)
    for (i = 1; i <= 4; i++) { x = ((i, k) in V) ? V[i, k] : "-"; s = s sprintf(" %9s", x) }
    print s sprintf(" %7s", (pick == 2) ? "" : ratio(k, pick))
}
BEGIN { FS = "\t" }
FNR == 1 { ph++ }
{ V[ph, $1] = $2; if ($1 == "pool") { if (($2 in SEEN) == 0) PL[++np] = $2; SEEN[$2] = 1 } }
END {
    printf "%-30s %9s %9s %9s %9s %7s\n", "phase", "A1", "B1", "B2", "A2", "B/A"
    row("zfs_immediate_write_sz", "param", 2)
    row("VM" g " guest MB/s written", "g_wmb", 0)
    row("VM" g " guest MB/s read", "g_rmb", 0)
    row("VM" g " io some %", "g_some", 0)
    row("host PSI io some %", "psi_some", 0)
    row("host PSI io full %", "psi_full", 0)
    row("host cpu iowait %", "iowait", 0)
    print "ZIL, all pools together:"
    row("  commits/s", "zil_commit", 0)
    row("  itx/s indirect", "zil_ind", 0)
    row("  itx/s copied", "zil_cop", 0)
    row("  itx/s needcopy", "zil_ncp", 0)
    row("  MB/s on main vdevs", "zil_lwb", 0)
    for (j = 1; j <= np; j++) {
        p = PL[j]; lg = 0; idle = 0
        for (i = 1; i <= 4; i++) { if (V[i, "log:" p] == "1") lg = 1; if (V[i, "idle:" p] == "1") idle++ }
        if (lg) { unaff = unaff " " p; continue }
        if (idle == 4) { quiet = quiet " " p; continue }
        print "pool " p " (no log device):"
        row("  MB/s written", "wmb:" p, 0)
        row("  MB/s read", "rmb:" p, 0)
        row("  sync leaf writes/s", "leaf_sync_w:" p, 0)
        row("  async leaf writes/s", "async_w:" p, 0)
        row("  syncq write ms p50/p99", "syncq_w:" p, 1)
        row("  write total ms p50/p99", "total_w:" p, 1)
        row("  read total ms p50/p99", "total_r:" p, 1)
        row("  disk read ms p50/p99", "disk_r:" p, 1)
        row("  disk write ms p50/p99", "disk_w:" p, 1)
        row("  txg sync s mean", "txg_mean:" p, 0)
        row("  txg sync s p95", "txg_p95:" p, 0)
    }
    if (unaff != "") print "pools with a log device (not affected):" unaff
    if (quiet != "") print "pools idle in every phase:" quiet
}'

summarize() {
    local i lab dir host ver kern
    for i in 0 1 2 3; do
        lab=${LABELS[$i]}
        dir=$(find "$RUN/$lab" -mindepth 1 -maxdepth 1 -type d -name 'zfs-iowait-*' | head -n 1)
        {
            printf 'param\t%s\n' "$(cut -f1 "$RUN/$lab.param")"
            awk -v g="VM$GUEST" -v dur="$((PHASE / 10 * 10))" "$EXTRACT_AWK" "$dir/summary.txt" "$dir/summary-detail.txt"
        } >"$RUN/$lab.tsv"
    done
    host=$(hostname 2>/dev/null)
    ver=$(cat /sys/module/zfs/version 2>/dev/null)
    kern=$(uname -r)
    echo "zfs-iws-ab $host | zfs ${ver:-?} | kernel $kern | phases ${SETTLE}s + ${PHASE}s"
    awk -v g="$GUEST" "$TABLE_AWK" "$RUN"/A1.tsv "$RUN"/B1.tsv "$RUN"/B2.tsv "$RUN"/A2.tsv
    for lab in "${LABELS[@]}"; do
        IFS=$'\t' read -r i dir <"$RUN/$lab.param"
        [ "$i" = "$dir" ] || echo "WARNING: in phase $lab the value moved from $i to $dir (changed by someone else?)"
    done
    grep -h -e 'restored' -e 'RESTORE FAILED' "$RUN/state" | tail -n 1
    echo "Data: $RUN (one .tar.gz per phase)"
}

# ---------------------------------------------------------------------------
# status, stop, restore
# ---------------------------------------------------------------------------

do_status() {
    local run pid
    run=$(last_run) || { echo "No run found in $BASE."; return 0; }
    pid=$(cat "$LOCK/pid" 2>/dev/null)
    if [ -s "$run/summary.txt" ]; then
        cat "$run/summary.txt"
        return 0
    fi
    tail -n 3 "$run/state" 2>/dev/null
    if [ -d "$LOCK" ] && alive "$pid"; then
        echo "Running ($run)."
    elif [ -d "$LOCK" ]; then
        echo "The run died without cleaning up; zfs_immediate_write_sz reads $(readparam || echo '?'), start value $(cat "$run/original" 2>/dev/null)."
        echo "Restore with: bash $SELF restore"
    else
        echo "Stopped before the end, no comparison ($run)."
    fi
}

do_stop() {
    local pid w
    [ "$(id -u)" = 0 ] || die "run it as root"
    pid=$(cat "$LOCK/pid" 2>/dev/null)
    alive "$pid" || die "no run going"
    kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid"
    for ((w = 0; w < 30; w++)); do
        alive "$pid" || break
        sleep 1
    done
    alive "$pid" && die "the run did not stop; see: bash $SELF status"
    do_status
}

do_restore() {
    local run orig v
    [ "$(id -u)" = 0 ] || die "run it as root"
    [ -d "$LOCK" ] || { echo "Nothing to restore: no run holds the lock."; return 0; }
    alive "$(cat "$LOCK/pid" 2>/dev/null)" && die "a run is going; use: bash $SELF stop"
    run=$(current_run) || die "lock without a run directory; remove $LOCK by hand"
    orig=$(cat "$run/original") || die "no start value in $run"
    printf '%s\n' "$orig" >"$PARAM"
    v=$(readparam) || v='?'
    [ "$v" = "$orig" ] || die "zfs_immediate_write_sz reads $v, not $orig"
    RUN=$run
    log "restored zfs_immediate_write_sz to $orig (restore command)"
    drop_unpacked
    rm -rf "$LOCK"
    echo "zfs_immediate_write_sz is back to $orig."
}

case ${1:-} in
start) do_start ;;
run) do_run "${2:-}" ;;
status) do_status ;;
stop) do_stop ;;
restore) do_restore ;;
*)
    echo "usage: bash $SELF start|status|stop|restore" >&2
    exit 2
    ;;
esac
