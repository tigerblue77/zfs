#!/bin/bash
# TASK-1205-TQL6 driver: the default of zio_taskq_write_tpq on upstream
# master, measured at nine CPU counts (8 to 40 online CPUs of one 40 vCPU
# VM), one arm per distinct write issue taskq layout at each count.
# One release tree, $T/master.  An arm is a CPU count n and a value of
# zio_taskq_write_tpq (arm "tpqV"), switched by exporting the pool,
# unloading the zfs and spl modules, putting the CPU set in place (n CPUs,
# n/2 per package, lowest ids first, cpu0 always), loading the modules,
# writing the parameters and importing the pool again, so that the pool's
# taskqs are created with them (zfs.4: "Set value only applies to pools
# imported/created after that").  spa_taskqs_init() reads boot_ncpus,
# which is num_online_cpus(), at the import; the SPL's own CPU-share
# taskqs read it at their creation: so the CPUs are set while the modules
# are unloaded.
# At each import the driver checks the CPU set (nproc, getconf, the kernel's
# online list, the per-CPU lines of /proc/stat) and the write issue taskqs
# and their threads_max against spa_taskqs_init()'s formula for that n and
# tpq, and stops if they differ.  The pool is one brd RAM disk, so no row
# writes to the VM disk.  There are no lock passes and no perf.
#
#   tql6-bench.sh plan              the arms of each point and the proof
#                                   that they are exhaustive and none is
#                                   useless; needs no ZFS, no root
#   tql6-bench.sh setup             load master's modules (all CPUs, tpq16),
#                                   create the brd disk, the pool and its
#                                   files (for up to JOBS_MAX = 40 jobs)
#   tql6-bench.sh check [N:ARM ...] switch to each arm-point in turn and
#                                   check it, no row (layout.txt under
#                                   $L/check/n<N>/<arm>); default: the 25
#                                   arm-points of the plan, ascending n
#   tql6-bench.sh quiet SECONDS     CPU idle, iowait, steal and load1 over
#                                   SECONDS, pool imported, nothing running
#   tql6-bench.sh pass NAME [N ...] one throughput pass.  W1: the warm-up
#                                   (n=40, tpq16 then tpq8, rows s40 wi1).
#                                   P1..P6: every point of the plan (or of
#                                   the n listed), ascending n when the
#                                   pass number is odd, descending when it
#                                   is even; the arms of a point rotated
#                                   left by (number - 1) modulo their
#                                   count; rows sJ wiJ wi1, J = n
#   tql6-bench.sh timerule NAME     the time rule before pass NAME (P4 to
#                                   P6): prints its figures, appends them to
#                                   $L/time-rule.txt, exits 0 to run the
#                                   pass and 3 to drop it and the later ones
#   tql6-bench.sh teardown          destroy the pool, unload the modules and
#                                   brd, put every CPU back online
#
# Rows, J = the number of fio jobs (RAMP s of fio ramp first, then RT s):
#   sJ   4K random O_SYNC writes, one 32M file per job (tqlp/sw)
#   wJ   128K sequential buffered writes, lz4, half-compressible data
#        (tqlp/w).  J >= 2: one WMB file per job (WMB = 1024 / JOBS_MAX
#        MiB, at least 32).  J = 1: one WB_MB file, b.0.0, so that one
#        writer, like JOBS_MAX writers, comes back to a block only after
#        1 GiB, more than zfs_dirty_data_max: never twice in one txg
#   wiJ  wJ with spa_asize_inflation=4 for the row (24 again after it)
# fio runs with --cpus_allowed set to the online list: the jobs share the
# CPUs the arm has.
#
# Testing without ZFS: TQL6_T, TQL6_L (the tree and log directories),
# TQL6_ROOT (a prefix of /sys, /proc/spl, /proc/<pid>, /dev and of the pool's
# mount point) and TQL6_NOW (the clock of timerule) point the driver at a
# fake environment.  Leave all four unset on the VM.
# The paths below are the driver's own and the kernel's: none holds a blank.
# shellcheck disable=SC2086,SC2231
set -u

T=${TQL6_T:-/var/tmp/task-1205-tql6}
L=${TQL6_L:-/var/log/task-1205-tql6}
ROOT=${TQL6_ROOT:-}
SYS=$ROOT/sys
PROCFS=$ROOT/proc
SPLP=$SYS/module/spl/parameters
P=$SYS/module/zfs/parameters
CPUD=$SYS/devices/system/cpu
POOL=tqlp
DEV=$ROOT/dev/ram0
MNT=${ROOT:+$ROOT/fs}/$POOL
RAMP=${RAMP:-5}
RT=${RT:-20}
SETTLE=${SETTLE:-5}               # s after an import, before the first row
BRD_KB=${BRD_KB:-8388608}       # 8 GiB
JOBS_MAX=${JOBS_MAX:-40}
WMB=$((1024 / JOBS_MAX))
[ "$WMB" -ge 32 ] || WMB=32
WB_MB=${WB_MB:-1024}
ARC_MAX=$((1 << 30))
DIRTY_MAX=$((256 << 20))
INFL_LOW=4
WRITE_ROW="sync null scale null"
PCT=80
PATH_BASE=$PATH

# The plan: the points, the arms of each (the baseline first), and the
# candidate values of zio_taskq_write_tpq the plan has to cover.
PLAN_POINTS="8 12 16 20 24 28 32 36 40"
CANDIDATES="32 24 16 12 8 6 4 3 2 1"
LIMIT_UTC=20:30                 # the time rule's limit, same UTC day
PASS_PAD=300                    # the time rule's margin, seconds

point_arms() {
    case $1 in
    8 | 12) echo "tpq16 tpq3" ;;
    16) echo "tpq16 tpq6 tpq3" ;;
    20 | 24 | 28) echo "tpq16 tpq8 tpq4" ;;
    32 | 36) echo "tpq16 tpq8 tpq6" ;;
    40) echo "tpq16 tpq32 tpq8" ;;
    *) return 1 ;;
    esac
}

die() {
    echo "tql6-bench: $*" >&2
    echo "$(date -u +%H:%M:%S) error: $*" >> "$L/driver.log" 2> /dev/null
    exit 1
}
log() { echo "$(date -u +%H:%M:%S) $*" | tee -a "$L/driver.log"; }
now() { echo "${TQL6_NOW:-$(date +%s)}"; }

# formula N TPQ [PCT NA CPA]: "COUNT THREADS", the write issue taskqs that
# spa_taskqs_init() (ZTI_MODE_SYNC) creates for N online CPUs, and the
# threads_max of each.  spa_alloc_count is spa_add()'s:
# max(min(spa_num_allocators, N / spa_cpus_per_allocator), 1); the threads
# of a taskq are a share of the CPUs (TASKQ_THREADS_CPU_PCT).
formula() {
    local n=$1 tpq=$2 pct=${3:-$PCT} na=${4:-4} cpa=${5:-4}
    local thr cnt alloc val
    thr=$((n * pct / 100))
    [ "$thr" -ge 1 ] || thr=1
    [ "$tpq" -ge 1 ] || tpq=1
    cnt=$((thr / tpq))
    [ "$cnt" -ge 1 ] || cnt=1
    [ "$cnt" -ge $(((pct + 99) / 100)) ] || cnt=$(((pct + 99) / 100))
    [ "$cpa" -ge 1 ] || cpa=1
    alloc=$((n / cpa))
    [ "$alloc" -le "$na" ] || alloc=$na
    [ "$alloc" -ge 1 ] || alloc=1
    [ "$cnt" -le "$alloc" ] || cnt=$alloc
    while [ $((alloc % cnt)) -ne 0 ] && [ "$alloc" -lt $((cnt * 2)) ]; do
        cnt=$((cnt - 1))
    done
    val=$(((pct + cnt / 2) / cnt))
    [ "$val" -le 100 ] || val=100
    thr=$((n * val / 100))
    [ "$thr" -ge 1 ] || thr=1
    echo "$cnt $thr"
}

# layout N TPQ: "COUNTxTHREADS".
layout() {
    local c t
    read -r c t <<< "$(formula "$1" "$2")"
    echo "${c}x${t}"
}

# plan: the arms of each point with the layout each gives, then the proof
# that, for every candidate tpq, the layout it gives at a point is the
# layout of exactly one arm of that point, and that no two arms of a point
# share a layout (so no arm is a repeat of another, and none gives a layout
# that no candidate gives).
plan() {
    local n a c lay bad=0 total=0 cands arms k hit
    echo "| n | arm | layout | candidates giving it |"
    echo "|---|---|---|---|"
    for n in $PLAN_POINTS; do
        arms=$(point_arms "$n") || { echo "no arms for $n"; return 1; }
        for a in $arms; do
            total=$((total + 1))
            lay=$(layout "$n" "${a#tpq}")
            cands=""
            for c in $CANDIDATES; do
                [ "$(layout "$n" "$c")" = "$lay" ] && cands="$cands $c"
            done
            echo "| $n | $a | $lay | ${cands# } |"
        done
    done
    echo
    for n in $PLAN_POINTS; do
        arms=$(point_arms "$n")
        for c in $CANDIDATES; do
            hit=0
            for a in $arms; do
                [ "$(layout "$n" "${a#tpq}")" = "$(layout "$n" "$c")" ] &&
                    hit=$((hit + 1))
            done
            if [ "$hit" -ne 1 ]; then
                echo "FAIL n=$n: candidate tpq$c (layout $(layout "$n" "$c"))" \
                    "is covered by $hit arms"
                bad=$((bad + 1))
            fi
        done
        for a in $arms; do
            for k in $arms; do
                [ "$a" \< "$k" ] || continue
                if [ "$(layout "$n" "${a#tpq}")" = \
                    "$(layout "$n" "${k#tpq}")" ]; then
                    echo "FAIL n=$n: $a and $k share a layout"
                    bad=$((bad + 1))
                fi
            done
            hit=0
            for c in $CANDIDATES; do
                [ "$(layout "$n" "$c")" = "$(layout "$n" "${a#tpq}")" ] &&
                    hit=1
            done
            if [ "$hit" -eq 0 ]; then
                echo "FAIL n=$n: $a gives a layout no candidate gives"
                bad=$((bad + 1))
            fi
        done
        case " $arms " in
        *" tpq16 "*) ;;
        *) echo "FAIL n=$n: no tpq16 baseline"; bad=$((bad + 1)) ;;
        esac
    done
    if [ "$bad" -ne 0 ]; then
        echo "PLAN FAILS: $bad problems"
        return 1
    fi
    echo "PLAN OK: $total arm-points over $(echo "$PLAN_POINTS" | wc -w)" \
        "points; candidates {$CANDIDATES}: every distinct layout of every" \
        "point is covered by exactly one arm, no two arms of a point share" \
        "a layout, no arm is useless"
}

# ranges IDS...: "0-9,20-29" from numbers.
ranges() {
    printf '%s\n' "$@" | sort -n | awk '
        { if (NR > 1 && $1 == e + 1) { e = $1; next }
          if (NR > 1) out = out (s == e ? s : s "-" e) ","
          s = e = $1 }
        END { if (NR) out = out (s == e ? s : s "-" e); print out }'
}

# expand LIST: the numbers of "0-9,20-29", one per line, ascending.
expand() {
    tr ',' '\n' <<< "$1" | awk -F- 'NF == 1 && $1 != "" {print $1}
        NF == 2 {for (i = $1; i <= $2; i++) print i}' | sort -n
}

# pkg_map: "package cpu" for every CPU, into $T/cpu-packages.  Read at
# setup, with every CPU online: an offline CPU has no topology directory.
pkg_map() {
    local d id pk
    : > "$T/cpu-packages.new" || die "cannot write $T/cpu-packages.new"
    for d in "$CPUD"/cpu[0-9]*; do
        id=${d##*/cpu}
        [[ $id =~ ^[0-9]+$ ]] || continue
        if [ -e "$d/online" ] && [ "$(cat "$d/online")" != 1 ]; then
            die "cpu$id is offline: no package map"
        fi
        pk=$(cat "$d/topology/physical_package_id") ||
            die "cpu$id has no physical_package_id"
        echo "$pk $id" >> "$T/cpu-packages.new"
    done
    mv "$T/cpu-packages.new" "$T/cpu-packages" || die "cpu-packages"
}

# select_cpus N: the CPU ids that are online at N CPUs, one per line: N / p
# of each of the p packages of $T/cpu-packages (the first N % p packages
# one more), lowest ids first.  cpu0 is the lowest id of its package, so
# it is always in.  Fails if the map is missing or N cannot be served.
select_cpus() {
    local out
    [ -s "$T/cpu-packages" ] || return 1
    out=$(sort -n -k1,1 -k2,2 "$T/cpu-packages" | awk -v n="$1" '
        { if (!($1 in seen)) { seen[$1] = 1; order[++np] = $1 }
          ids[$1, ++cnt[$1]] = $2; tot++ }
        END {
            if (np == 0 || tot < n) exit 1
            for (i = 1; i <= np; i++) {
                q = int(n / np) + ((i <= n % np) ? 1 : 0)
                if (q > cnt[order[i]]) exit 1
                for (j = 1; j <= q; j++) print ids[order[i], j]
            }
        }') || return 1
    [ -n "$out" ] || return 1
    sort -n <<< "$out"
}

# set_cpus N: the online CPUs become select_cpus N: wanted ones first, then
# the others offlined; each file read back.  Called with the modules unloaded.
set_cpus() {
    local n=$1 want id d f cur
    want=$(select_cpus "$n") || die "cannot select $n CPUs from $CPUD"
    grep -qx 0 <<< "$want" || die "cpu0 is not in the $n CPU set"
    for d in "$CPUD"/cpu[0-9]*; do
        id=${d##*/cpu}
        [[ $id =~ ^[0-9]+$ ]] || continue
        grep -qx "$id" <<< "$want" || continue
        f=$d/online
        [ -e "$f" ] || continue
        [ "$(cat "$f")" = 1 ] && continue
        echo 1 > "$f" || die "cpu$id online"
    done
    for d in "$CPUD"/cpu[0-9]*; do
        id=${d##*/cpu}
        [[ $id =~ ^[0-9]+$ ]] || continue
        grep -qx "$id" <<< "$want" && continue
        f=$d/online
        [ -e "$f" ] || die "cpu$id cannot be offlined (no $f)"
        [ "$(cat "$f")" = 0 ] && continue
        echo 0 > "$f" || die "cpu$id offline"
    done
    for d in "$CPUD"/cpu[0-9]*; do
        id=${d##*/cpu}
        [[ $id =~ ^[0-9]+$ ]] || continue
        [ -e "$d/online" ] || continue
        cur=$(cat "$d/online")
        if grep -qx "$id" <<< "$want"; then
            [ "$cur" = 1 ] || die "cpu$id reads $cur, wanted 1"
        else
            [ "$cur" = 0 ] || die "cpu$id reads $cur, wanted 0"
        fi
    done
    CPULIST=$(ranges $want)
}

# verify_cpus N: what the system says about the online CPUs, against the
# set set_cpus put in place.  The per-CPU lines of /proc/stat only exist on
# the real kernel.
verify_cpus() {
    local n=$1 want got
    want=$(select_cpus "$n") || die "cannot select $n CPUs"
    [ "$(nproc)" = "$n" ] || die "nproc is $(nproc), expected $n"
    [ "$(getconf _NPROCESSORS_ONLN)" = "$n" ] ||
        die "getconf _NPROCESSORS_ONLN is $(getconf _NPROCESSORS_ONLN)," \
            "expected $n"
    got=$(expand "$(cat "$CPUD/online")" | tr '\n' ' ')
    [ "$got" = "$(echo "$want" | tr '\n' ' ')" ] ||
        die "online list '$(cat "$CPUD/online")' is not $CPULIST"
    if [ -z "$ROOT" ]; then
        got=$(grep -c '^cpu[0-9]' /proc/stat)
        [ "$got" = "$n" ] || die "/proc/stat has $got CPU lines, expected $n"
    fi
}

# online_all: every CPU that has an online file back online.
online_all() {
    local d id
    for d in "$CPUD"/cpu[0-9]*; do
        id=${d##*/cpu}
        [[ $id =~ ^[0-9]+$ ]] || continue
        [ -e "$d/online" ] || continue
        [ "$(cat "$d/online")" = 1 ] || echo 1 > "$d/online" ||
            log "cpu$id could not be put back online"
    done
}

# use_tree: master's tree first in PATH, zpool and zfs from it.
use_tree() {
    Z=$T/master
    [ -x "$Z/zpool" ] || die "no tree $Z"
    export PATH="$Z:$PATH_BASE"
    command -v zpool | grep -qx "$Z/zpool" || die "zpool is not $Z/zpool"
}

# setparam NAME VALUE: write a zfs parameter and read it back.  No
# trailing newline: spa_taskq_param_set() would take it as part of the
# last field of zio_taskq_write and refuse the row.
setparam() {
    printf '%s' "$2" > "$P/$1" || die "$1"
    [ "$(cat "$P/$1")" = "$2" ] || die "$1 reads '$(cat "$P/$1")', not '$2'"
}

# load_arm N ARM: unload whatever ZFS modules are loaded, put N CPUs
# online, load master's modules, check that spl and zfs are the ones it
# built, set the ARC and dirty data limits and ARM's tpq, before any pool
# is imported.
load_arm() {
    local n=$1 a=$2 m want got tpq
    [[ $a =~ ^tpq[0-9]+$ ]] || die "arm $a is not tpq<value>"
    tpq=${a#tpq}
    use_tree
    if lsmod | grep -qE '^(zfs|spl) '; then
        "$Z/scripts/zfs.sh" -u || die "unload"
    fi
    set_cpus "$n"
    "$Z/scripts/zfs.sh" || die "load"
    [ "$(cat $SPLP/spl_taskq_thread_dynamic)" = 1 ] ||
        die "spl_taskq_thread_dynamic is not 1"
    for m in spl zfs; do
        want=$(modinfo -F srcversion "$Z/module/$m.ko")
        got=$(cat $SYS/module/$m/srcversion)
        if [ -z "$want" ] || [ "$want" != "$got" ]; then
            die "$m srcversion $got loaded, $Z built $want"
        fi
    done
    verify_cpus "$n"
    setparam zfs_arc_max $ARC_MAX
    setparam zfs_dirty_data_max $DIRTY_MAX
    setparam zio_taskq_write_tpq "$tpq"
    setparam zio_taskq_batch_pct "$PCT"
    setparam zio_taskq_write "$WRITE_ROW"
    CUR_N=$n
    CUR_ARM=$a
    echo "$n $a" > "$T/cur-arm"
}

# wr_iss_check FILE: the imported pool's write issue taskqs, from the
# per-taskq kstats, against the formula for CUR_N CPUs and CUR_ARM's tpq;
# appended to FILE.  There is no high-priority write issue taskq.
wr_iss_check() {
    local ecnt ethr cnt ths k n tpq pct na cpa
    n=$CUR_N
    tpq=$(cat $P/zio_taskq_write_tpq)
    [ "$tpq" = "${CUR_ARM#tpq}" ] || die "tpq reads $tpq, arm $CUR_ARM"
    pct=$(cat $P/zio_taskq_batch_pct)
    na=$(cat $P/spa_num_allocators)
    cpa=$(cat $P/spa_cpus_per_allocator)
    read -r ecnt ethr <<< "$(formula "$n" "$tpq" "$pct" "$na" "$cpa")"
    cnt=0
    ths=""
    for k in $PROCFS/spl/kstat/taskq/z_wr_iss*; do
        [ -e "$k" ] || continue
        [[ ${k##*/} =~ ^z_wr_iss(_[0-9]+)?\.[0-9]+$ ]] || continue
        cnt=$((cnt + 1))
        ths="$ths $(awk '$1 == "threads_max" {print $3}' "$k")"
    done
    echo "wr_iss taskqs $cnt (expected $ecnt) threads_max$ths" \
        "(expected $ethr each) at n=$n tpq=$tpq" >> "$1"
    [ "$cnt" -eq "$ecnt" ] ||
        die "$cnt write issue taskqs, expected $ecnt at n=$n tpq=$tpq" \
            "(see $1)"
    for k in $ths; do
        [ "$k" -eq "$ethr" ] ||
            die "write issue threads_max $k, expected $ethr at n=$n" \
                "tpq=$tpq (see $1)"
    done
    cnt=0
    for k in $PROCFS/spl/kstat/taskq/z_wr_iss_h*; do
        [ -e "$k" ] && cnt=$((cnt + 1))
    done
    echo "wr_iss_h taskqs $cnt" >> "$1"
    [ "$cnt" -eq 0 ] || die "high-priority write issue taskq (see $1)"
}

# layfile DIR NAME SIZE NJOBS [fio options]: write NJOBS files
# DIR/NAME.<job>.0 of SIZE, the names fio gives the rows' jobs.
layfile() {
    local d=$1 n=$2 s=$3 j=$4
    shift 4
    fio --name="$n" --directory="$d" --rw=write --bs=1M --size="$s" \
        --numjobs="$j" --ioengine=psync --end_fsync=1 "$@" \
        >> "$L/prefill.log" 2>&1 || die "prefill $d/$n"
}

setup() {
    local n
    mkdir -p "$T/perf" "$L" || die "mkdir"
    [ -e "$DEV" ] && die "$DEV exists already"
    lsmod | grep -q '^brd ' && die "brd is loaded already"
    n=$(find "$CPUD" -maxdepth 1 -name 'cpu[0-9]*' | wc -l)
    [ "$n" -eq "$JOBS_MAX" ] ||
        die "$n CPUs, JOBS_MAX $JOBS_MAX: setup wants every CPU, and" \
            "files for as many jobs"
    pkg_map
    load_arm "$n" tpq16
    modprobe brd rd_nr=1 rd_size="$BRD_KB" max_part=0 || die "brd"
    udevadm settle
    [ -b "$DEV" ] || die "no $DEV"
    zpool create -f -o ashift=12 -O atime=off -O compression=off \
        -O recordsize=4K "$POOL" "$DEV" || die "zpool create"
    zfs create -o primarycache=all $POOL/cr || die "cr"
    zfs create -o primarycache=metadata $POOL/ur || die "ur"
    zfs create -o primarycache=metadata $POOL/sw || die "sw"
    zfs create -o primarycache=metadata -o recordsize=128K \
        -o compression=lz4 $POOL/w || die "w"
    layfile "$MNT/cr" c 256M 1 --refill_buffers
    layfile "$MNT/ur" u 512M 1 --refill_buffers
    layfile "$MNT/sw" s 32M "$JOBS_MAX" --refill_buffers
    layfile "$MNT/w" w "${WMB}M" "$JOBS_MAX" \
        --buffer_compress_percentage=50 --refill_buffers
    layfile "$MNT/w" b "${WB_MB}M" 1 \
        --buffer_compress_percentage=50 --refill_buffers
    zpool list -v $POOL > "$L/setup-zpool-list.txt"
    zfs list -o name,used,lused,compressratio,recordsize,primarycache \
        -r $POOL > "$L/setup-zfs-list.txt"
    wr_iss_check "$L/setup-taskqs.txt"
    echo "JOBS_MAX=$JOBS_MAX WMB=$WMB WB_MB=$WB_MB BRD_KB=$BRD_KB" \
        > "$T/setup.env"
    log "setup done (JOBS_MAX $JOBS_MAX, w files ${WMB}M, b.0.0" \
        "${WB_MB}M, brd $BRD_KB KiB)"
}

# quiet SECONDS: CPU shares and load1 over SECONDS, from /proc/stat.
quiet() {
    local a b l0 l1
    a=$(head -1 /proc/stat)
    l0=$(cut -d' ' -f1 /proc/loadavg)
    sleep "$1"
    b=$(head -1 /proc/stat)
    l1=$(cut -d' ' -f1 /proc/loadavg)
    log "quiet $1 s: $(echo "$a" "$b" | awk '{
        n = (NF - 2) / 2
        for (i = 1; i <= 8; i++) { d[i] = $(i + n + 2) - $(i + 1); t += d[i] }
        if (t == 0) t = 1
        printf "idle %.2f %% iowait %.2f %% steal %.2f %%", \
            100 * d[4] / t, 100 * d[5] / t, 100 * d[8] / t }')" \
        "load1 $l0 -> $l1"
}

# prime: after an import, read the rows' files once, so that their
# indirect blocks are cached again.  Reads only.
prime() {
    cat "$MNT"/sw/s.* "$MNT"/w/w.* "$MNT/w/b.0.0" > /dev/null ||
        die "prime"
}

# arm N ARM: export the pool, unload the modules, put N CPUs online, load
# the modules with ARM's tpq, import the pool again, check the CPU set and
# the write issue taskqs.
arm() {
    local n=$1 a=$2 k
    zpool export $POOL || die "export"
    load_arm "$n" "$a"
    zpool import -d "$DEV" $POOL || die "import"
    prime
    {
        echo "arm $a n $n"
        echo "tree $Z"
        echo "spl srcversion $(cat $SYS/module/spl/srcversion)"
        echo "zfs srcversion $(cat $SYS/module/zfs/srcversion)"
        echo "nproc $(nproc)"
        echo "cpus online $CPULIST ($(cat "$CPUD/online"))"
        echo "packages online $(for k in $(select_cpus "$n"); do
            awk -v k="$k" '$2 == k { print $1 }' "$T/cpu-packages"
        done | sort -n | uniq -c | awk '{printf "%s%s:%s", s, $2, $1;
            s = " "}')"
        for k in zfs_arc_max zfs_dirty_data_max spa_asize_inflation \
            zio_taskq_write_tpq zio_taskq_batch_pct zio_taskq_batch_tpq \
            spa_num_allocators spa_cpus_per_allocator zio_taskq_read \
            zio_taskq_write; do
            [ -r "$P/$k" ] && echo "$k=$(cat $P/$k)"
        done
        for k in spl_taskq_thread_dynamic spl_taskq_thread_bind \
            spl_taskq_thread_sequential spl_taskq_thread_timeout_ms; do
            echo "$k=$(cat $SPLP/$k)"
        done
        for k in spl zfs; do
            echo "$k build-id $(tail -c 20 \
                $SYS/module/$k/notes/.note.gnu.build-id | od -An -tx1 |
                tr -d ' \n')"
        done
        echo "brd $(cat $SYS/block/ram0/size) sectors"
        cat "$T/setup.env"
        for k in $PROCFS/spl/kstat/taskq/z_*; do
            [ -e "$k" ] || continue
            printf 'taskq %s threads_max %s\n' "${k##*/}" \
                "$(awk '$1 == "threads_max" {print $3}' "$k")"
        done
        # shellcheck disable=SC2009
        ps -eo comm= | grep -E '^z_wr_(iss|int)' | sort | uniq -c |
            awk '{print "threads named", $2, $1}'
    } > "$ADIR/layout.txt"
    wr_iss_check "$ADIR/layout.txt"
    cp $PROCFS/spl/kstat/taskq/summary "$ADIR/taskq-summary.txt" 2> /dev/null
    sleep "$SETTLE"
}

# snap FILE: counters before and after a row: dmu_tx, the pool's
# dmu_tx_assign time histogram, ARC demand data, taskq counters.
snap() {
    local f
    {
        echo "time $(date +%s.%N)"
        head -1 /proc/stat
        echo "loadavg $(cut -d' ' -f1-3 /proc/loadavg)"
        echo "spa_asize_inflation $(cat $P/spa_asize_inflation)"
        echo "zio_taskq_write_tpq $(cat $P/zio_taskq_write_tpq)"
        echo "arm $CUR_ARM n $CUR_N"
        awk 'NR > 2 {print "dmu_tx", $1, $3}' $PROCFS/spl/kstat/zfs/dmu_tx
        awk 'NR > 2 && NF == 4 {print "txa", $1 $2, $4}' \
            $PROCFS/spl/kstat/zfs/$POOL/dmu_tx_assign 2> /dev/null
        awk 'NR > 2 && $1 ~ /^(demand_data_(hits|misses)|size|c)$/ {
            print "arc", $1, $3}' $PROCFS/spl/kstat/zfs/arcstats
        for f in $PROCFS/spl/kstat/taskq/z_*; do
            [ -e "$f" ] || continue
            awk -v n="${f##*/}" '$1 ~ /^(tasks_executed|thread_wakeups|thread_wakeups_nowork|thread_sleeps)$/ {
                print "tq", n, $1, $3}' "$f"
        done
    } > "$1"
}

# fio_args ROW: the job options of a row.
fio_args() {
    local j=${1##*[a-z]}
    if ! [ "$j" -ge 1 ] 2> /dev/null || [ "$j" -gt "$JOBS_MAX" ]; then
        die "row $1: jobs must be 1 to $JOBS_MAX"
    fi
    case $1 in
    s*) echo "--name=s --directory=$MNT/sw --rw=randwrite --bs=4k" \
        "--size=32M --numjobs=$j --sync=1 --norandommap --randrepeat=0" ;;
    w*) if [ "$j" -eq 1 ]; then
            echo "--name=b --directory=$MNT/w --rw=write --bs=128k" \
                "--size=${WB_MB}M --numjobs=1" \
                "--buffer_compress_percentage=50 --refill_buffers"
        else
            echo "--name=w --directory=$MNT/w --rw=write --bs=128k" \
                "--size=${WMB}M --numjobs=$j" \
                "--buffer_compress_percentage=50 --refill_buffers"
        fi ;;
    *) die "unknown row $1" ;;
    esac
}

# row NAME DIR: one row: RT s measured after RAMP s of ramp, with the CPU
# window from 1 s after the ramp to 1 s before the end.
row() {
    local name=$1 dir=$2 fpid rc infl=24
    # Let the previous row's txgs end first.
    zpool sync $POOL
    sleep 2
    case $name in wi*) infl=$INFL_LOW ;; esac
    echo "$infl" > $P/spa_asize_inflation || die "spa_asize_inflation"
    snap "$dir/$name.snap0"
    # shellcheck disable=SC2046
    fio --time_based --runtime="$RT" --ramp_time="$RAMP" --ioengine=psync \
        --cpus_allowed="$CPULIST" \
        --group_reporting --lat_percentiles=1 --percentile_list=50:99:99.9 \
        $(fio_args "$name") \
        --output-format=json --output="$dir/$name.json" \
        > "$dir/$name.fio.log" 2>&1 &
    fpid=$!
    sleep $((RAMP + 1))
    head -1 /proc/stat > "$dir/$name.cpu"
    sleep $((RT - 2))
    head -1 /proc/stat >> "$dir/$name.cpu"
    echo "window $((RT - 2))" >> "$dir/$name.cpu"
    wait "$fpid"
    rc=$?
    snap "$dir/$name.snap1"
    echo 24 > $P/spa_asize_inflation || die "spa_asize_inflation reset"
    log "row $name rc=$rc"
    [ "$rc" -eq 0 ] || die "fio $name rc=$rc, see $dir/$name.fio.log"
}

# pass_plan NAME [N ...]: the pass's visits, one line each: "N ARM...".
pass_plan() {
    local name=$1 idx pts n arms k r i out a
    shift
    case $name in
    W1) echo "40 tpq16 tpq8"; return 0 ;;
    P[1-9]) idx=${name#P} ;;
    *) die "unknown pass $name (W1, P1 to P9)" ;;
    esac
    pts=${*:-$PLAN_POINTS}
    for n in $pts; do
        case " $PLAN_POINTS " in *" $n "*) ;; *) die "unknown point $n" ;; esac
    done
    if [ $((idx % 2)) -eq 0 ]; then
        pts=$(tr ' ' '\n' <<< "$pts" | sort -rn | tr '\n' ' ')
    else
        pts=$(tr ' ' '\n' <<< "$pts" | sort -n | tr '\n' ' ')
    fi
    for n in $pts; do
        read -r -a arms <<< "$(point_arms "$n")"
        k=${#arms[@]}
        r=$(((idx - 1) % k))
        out=""
        for ((i = 0; i < k; i++)); do
            a=${arms[$(((i + r) % k))]}
            out="$out $a"
        done
        echo "$n$out"
    done
}

# pass_rows NAME N: the rows of a visit.
pass_rows() {
    if [ "$1" = W1 ]; then echo "s$2 wi1"; else echo "s$2 wi$2 wi1"; fi
}

onepass() {    # onepass NAME [N ...]
    local pn=$1 line n a k plan
    shift
    [ -e "$L/raw/$pn" ] && die "pass $pn exists already"
    plan=$(pass_plan "$pn" "$@") || exit 1
    mkdir -p "$L/raw/$pn" || die "mkdir"
    echo "$plan" > "$L/raw/$pn/order.txt"
    now > "$L/raw/$pn/t0"
    log "pass $pn start"
    while read -r line; do
        n=${line%% *}
        for a in ${line#* }; do
            ADIR=$L/raw/$pn/n$n/$a
            mkdir -p "$ADIR"
            log "pass $pn n=$n arm $a"
            arm "$n" "$a"
            for k in $(pass_rows "$pn" "$n"); do
                row "$k" "$ADIR"
            done
        done
    done <<< "$plan"
    now > "$L/raw/$pn/t1"
    log "pass $pn done"
}

# timerule NAME: the time rule before pass NAME: projected end = now + the
# mean duration of the P passes done + PASS_PAD s; if it is after
# LIMIT_UTC on the UTC day of the warm-up, run neither this pass nor the
# later ones.
timerule() {
    local pn=$1 t0 t1 d sum=0 cnt=0 mean nw proj lim day f first
    [[ $pn =~ ^P[4-9]$ ]] || die "timerule is for P4 to P9"
    for f in "$L"/raw/P[0-9]; do
        [ -e "$f/t1" ] || continue
        t0=$(cat "$f/t0")
        t1=$(cat "$f/t1")
        d=$((t1 - t0))
        sum=$((sum + d))
        cnt=$((cnt + 1))
    done
    [ "$cnt" -ge 1 ] || die "no pass done"
    mean=$((sum / cnt))
    nw=$(now)
    proj=$((nw + mean + PASS_PAD))
    first=$L/raw/W1/t0
    [ -e "$first" ] || first=$L/raw/P1/t0
    day=$(date -u -d "@$(cat "$first")" +%F)
    lim=$(date -u -d "$day $LIMIT_UTC:00" +%s)
    {
        echo "$pn: $cnt passes done, mean $mean s; now $(date -u -d "@$nw" '+%F %T')Z;" \
            "projected end $(date -u -d "@$proj" '+%F %T')Z (now + mean +" \
            "$PASS_PAD s); limit $day $LIMIT_UTC:00Z: $(
                if [ "$proj" -gt "$lim" ]; then
                    echo "after the limit, DROP $pn and the later passes"
                else echo "within the limit, RUN $pn"; fi)"
    } | tee -a "$L/time-rule.txt"
    [ "$proj" -le "$lim" ] || return 3
}

# checkarms [N:ARM ...]: each arm-point in turn, no row.
checkarms() {
    local x n a
    if [ $# -eq 0 ]; then
        set --
        for n in $PLAN_POINTS; do
            for a in $(point_arms "$n"); do set -- "$@" "$n:$a"; done
        done
    fi
    for x in "$@"; do
        [[ $x =~ ^[0-9]+:tpq[0-9]+$ ]] || die "bad arm-point $x (N:tpqV)"
        n=${x%%:*}
        a=${x#*:}
        case " $(point_arms "$n" 2> /dev/null) " in
        *" $a "*) ;; *) die "$a is not an arm of point $n" ;; esac
    done
    for x in "$@"; do
        n=${x%%:*}
        a=${x#*:}
        ADIR=$L/check/n$n/$a
        mkdir -p "$ADIR" || die "mkdir"
        log "check n=$n arm $a"
        arm "$n" "$a"
    done
    log "check done"
}

teardown() {
    use_tree
    if zpool list -H -o name 2> /dev/null | grep -qx "$POOL"; then
        zpool destroy $POOL || die "destroy"
    fi
    if lsmod | grep -qE '^(zfs|spl) '; then
        "$Z/scripts/zfs.sh" -u || die "unload"
    fi
    modprobe -r brd
    online_all
    rm -f "$T/cur-arm"
    log "teardown done: nproc $(nproc)"
}

case ${1:-} in
plan) plan; exit ;;
esac

# fio uses a job name that names an existing path as its file name, so
# run from an empty directory.
mkdir -p "$T/cwd" || die "mkdir $T/cwd"
cd "$T/cwd" || die "cd $T/cwd"

case ${1:-} in
setup) setup ;;
quiet) [ $# -eq 2 ] || die "usage: quiet SECONDS"
    mkdir -p "$L" || die "mkdir"
    quiet "$2" ;;
check) [ -f "$T/cur-arm" ] || die "no setup"
    use_tree
    # setup's JOBS_MAX, WMB, WB_MB and BRD_KB
    # shellcheck disable=SC1091
    . "$T/setup.env"
    shift
    checkarms "$@" ;;
pass) [ $# -ge 2 ] || die "usage: pass NAME [N ...]"
    [ -f "$T/cur-arm" ] || die "no setup"
    use_tree
    # shellcheck disable=SC1091
    . "$T/setup.env"
    shift
    onepass "$@" ;;
timerule) [ $# -eq 2 ] || die "usage: timerule NAME"
    timerule "$2" ;;
teardown) teardown ;;
*) die "usage: plan | setup | check [N:ARM ...] | quiet SECONDS |" \
    "pass NAME [N ...] | timerule NAME | teardown" ;;
esac
