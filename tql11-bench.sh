#!/bin/bash
# TASK-1207-TQL11 driver: with two write issue taskqs, does picking the taskq
# per zio (zio_taskq_write_spread=1) keep the gain of TQL6's tpq12 on 4K
# random O_SYNC writes (sJ) and lose nothing on the one-object rows against
# base, and does it change how contiguously one file is allocated?
# TQL6 to TQL9 found that splitting the single z_wr_iss taskq in two
# (zio_taskq_write_tpq=12: 2x12 at 32 CPUs, 2x14 at 36) gains on sJ but loses
# on the rows that write ONE object (TQL7: zstd-9, about 0.6): one object is
# synced by one sync thread, whose allocator picks one write issue taskq
# (io_allocator % count in spa_taskq_dispatch()), so one object's compression
# gets half the issue threads.  The tree here is the fork branch
# wr-iss-spread-bench (upstream master 6847a04cb9 plus one commit that adds
# the tunable zio_taskq_write_spread, int, default 0, in module/zfs/spa.c):
# with 0, spa_taskq_dispatch() is master's (a write zio with an allocator goes
# to the ISSUE taskq io_allocator % count); with 1 it goes to gethrtime() %
# count like every other taskq; the allocator, and so the order of the
# allocations, is unchanged.
# Two points, n = 32 and n = 36 online CPUs of one 40 vCPU VM, three arms
# each; in every arm zio_taskq_write is master's default row 'sync null scale
# null' (so no wr_iss_h) and spl_taskq_thread_dynamic reads back as 1:
#   base  zio_taskq_write_tpq=16, zio_taskq_write_spread=0: 1 wr_iss taskq
#         (1x25 at 32 CPUs, 1x28 at 36)
#   t12   tpq 12, spread 0: 2 taskqs (2x12, 2x14), a write zio goes to
#         io_allocator % 2: TQL6's tpq12
#   r12   tpq 12, spread 1: the same 2 taskqs, a write zio goes to
#         gethrtime() % 2
# One release tree, $T/tree (the fork branch).  An arm is a CPU count n and a
# pair of values of zio_taskq_write_tpq and zio_taskq_write_spread, switched
# by exporting the pool, unloading the zfs and spl modules, putting the CPU
# set in place (n CPUs, n/2 per package, lowest ids first, cpu0 always),
# loading the modules (insmod, as the in-tree zfs.sh does), writing the
# parameters (and reading each back, spl_taskq_thread_dynamic read back as 1)
# and importing the pool again, so that the pool's taskqs are created with
# them (zfs.4: "Set value only applies to pools imported/created after
# that").  spa_taskqs_init() reads boot_ncpus, which is num_online_cpus(), at
# the import; the SPL's own CPU-share taskqs read it at their creation: so
# the CPUs are set while the modules are unloaded.
# At each import the driver checks the CPU set (nproc, getconf, the kernel's
# online list, the per-CPU lines of /proc/stat), reads zio_taskq_write_tpq
# and zio_taskq_write_spread back and checks the write issue taskqs and their
# threads_max against the arm's expected layout (spa_taskqs_init()'s formula
# for the ISSUE field 'sync'; either must also be the hand-written
# expectation), and stops if they differ.  A pool whose count of taskqs is
# above one names them z_wr_iss_0 .. z_wr_iss_<C-1>, one kstat each
# (z_wr_iss_0.0, ...): the check counts them by name, and checks that there is
# no z_wr_iss_h taskq.  The pool is one brd RAM disk, so no row writes to the
# VM disk.
# Before and after the measured part of each row the driver reads
# tasks_dispatched of every wr_iss taskq (row.disp), and the report gives the
# share of the busiest one: 1.000 for one taskq, near 0.5 for two taskqs that
# share the zios evenly.
# The throughput passes have no lock capture and no perf; `lock` runs the
# three captures after the last pass, and `frag` (n = 32 only, outside the
# throughput data) writes fresh files in each arm and reads their block
# layout with zdb.
#
#   tql11-bench.sh plan              the arms of each point, each arm's
#                                   expected layout and parameters and the
#                                   proof that base, t12 and r12 differ as
#                                   they should; needs no ZFS, no root
#   tql11-bench.sh setup             load the tree's modules (all CPUs, base),
#                                   create the brd disk, the pool, the
#                                   datasets and the zvol, and their files
#   tql11-bench.sh check [N:ARM ...] switch to each arm-point in turn and
#                                   check it, no row (layout.txt under
#                                   $L/check/n<N>/<arm>); default: the 6
#                                   arm-points of the plan, ascending n
#   tql11-bench.sh smoke             one visit of n=32 base with the six rows
#                                   at RAMP 1 s, RT 4 s, into $L/smoke, to
#                                   see that fio takes the rows' options;
#                                   not data, not read by the report
#   tql11-bench.sh lockprobe         whether the lock capture can work here
#                                   (perf, the lock:contention events, kernel
#                                   call chains and symbols): 1 s of perf on
#                                   the idle VM; exit 0 yes, 4 no (the reason
#                                   on stdout); needs no pool
#   tql11-bench.sh fragprobe         one round of `frag` with small files
#                                   (FRAG_MB 64) into $L/fragprobe: to see
#                                   that fio, zdb and the parser work here;
#                                   not data, not read by the report
#   tql11-bench.sh quiet SECONDS     CPU idle, iowait, steal and load1 over
#                                   SECONDS, pool imported, nothing running
#   tql11-bench.sh pass NAME [N ...] one throughput pass.  W1: the warm-up
#                                   (n=32, base t12 r12, rows z1 z32 s32).
#                                   P1..P6: every point of the plan (or of
#                                   the n listed), ascending n when the
#                                   pass number is odd, descending when it
#                                   is even; the arms of a point rotated
#                                   left by (number - 1) modulo their
#                                   count; rows z1 zJ vJ lJ sJ wiJ, J = n
#   tql11-bench.sh timerule NAME     the time rule before pass NAME (P4 to
#                                   P6; limit 21:30Z of the warm-up's UTC
#                                   day): prints its figures, appends them to
#                                   $L/time-rule.txt, exits 0 to run the
#                                   pass and 3 to drop it and the later ones
#   tql11-bench.sh lock              AFTER the last pass: one perf capture of
#                                   sJ at n=32 per arm (base, t12, r12), into
#                                   $L/lock/n32/<arm>/ (sJ.agg.md, .agg.tsv:
#                                   tql4-lock.py, next to this script); exit
#                                   4 and nothing done if lockprobe fails
#   tql11-bench.sh frag              AFTER the lock captures: 3 rounds of the
#                                   three arms at n=32 (arm order rotated
#                                   left by round - 1: base t12 r12, then
#                                   t12 r12 base, then r12 base t12); in
#                                   each, a fresh dataset tqlp/fr (128K,
#                                   zstd-9, primarycache=metadata), one 1 GiB
#                                   file written as z1 writes (one job) and
#                                   one as zJ writes (32 jobs on regions of
#                                   one file), zpool sync, then zdb -ddddd of
#                                   each file into $L/frag/R<r>/<arm>/
#                                   (<file>.zdb.gz, <file>.obj, <file>.frag),
#                                   the dataset destroyed
#   tql11-bench.sh teardown          destroy the pool, unload the modules and
#                                   brd, put every CPU back online
#
# Rows, J = the number of fio jobs = n (RAMP s of fio ramp first, then RT s),
# each on a dataset or zvol of its own, with spa_asize_inflation=4 for the
# row (24 again after it), except sJ, which keeps 24 as in TQL6:
#   z1   128K sequential buffered writes of half-compressible data
#        (--buffer_compress_percentage=50 --refill_buffers), one job, one
#        file (tqlp/z1, 1 GiB, compression zstd-9): more than
#        zfs_dirty_data_max, so that the one writer never comes back to a
#        block within one txg
#   zJ   the same writes, J jobs on disjoint regions of ONE file (tqlp/zf,
#        zstd-9): the same --filename, --size REGION_MB, --offset_increment
#   vJ   the same, J jobs on disjoint regions of ONE zvol (tqlp/zv,
#        volblocksize 128K, zstd-9) through its block device, O_DIRECT (no
#        page cache between fio and the zvol; ZV_DIRECT=0 gives buffered)
#   lJ   the same, J jobs on disjoint regions of ONE file (tqlp/lf, lz4)
#   sJ   4K random O_SYNC writes (--sync=1), one 32M file per job
#        (tqlp/sw, recordsize 4K, no compression), as TQL6's sJ; metric IOPS
#   wiJ  128K sequential buffered writes of half-compressible data, one 32M
#        file per job (tqlp/wi, recordsize 128K, lz4), as TQL6's wiJ
# Besides fio's figures a row records the bytes written to the pool: at the
# two ends of the CPU window, the pool's io kstat (nwritten) and the write
# sectors of the RAM disk (row.pio), and, at the same two instants, the
# tasks_dispatched counter of each wr_iss taskq (row.disp).
# fio runs with --cpus_allowed set to the online list: the jobs share the
# CPUs the arm has.
#
# Testing without ZFS: TQL11_T, TQL11_L (the tree and log directories),
# TQL11_ROOT (a prefix of /sys, /proc/spl, /proc/<pid>, /dev and of the pool's
# mount point), TQL11_NOW (the clock of timerule), TQL11_INSMOD and
# TQL11_MODPROBE (what loads the modules) point the driver at a fake
# environment.  Leave all six unset on the VM.
# The paths below are the driver's own and the kernel's: none holds a blank.
# shellcheck disable=SC2086,SC2231
set -u

T=${TQL11_T:-/var/tmp/task-1207-tql11}
L=${TQL11_L:-/var/log/task-1207-tql11}
ROOT=${TQL11_ROOT:-}
SYS=$ROOT/sys
PROCFS=$ROOT/proc
SPLP=$SYS/module/spl/parameters
P=$SYS/module/zfs/parameters
CPUD=$SYS/devices/system/cpu
POOL=tqlp
DEV=$ROOT/dev/ram0
ZVDEV=$ROOT/dev/zvol/$POOL/zv
MNT=${ROOT:+$ROOT/fs}/$POOL
RAMP=${RAMP:-5}
RT=${RT:-20}
SETTLE=${SETTLE:-5}               # s after an import, before the first row
BRD_KB=${BRD_KB:-8388608}       # 8 GiB
JOBS_MAX=${JOBS_MAX:-40}        # the VM's CPUs
REGION_MB=${REGION_MB:-32}      # one job's region of the shared file or zvol
Z1_MB=${Z1_MB:-1024}            # z1's file
ZV_DIRECT=${ZV_DIRECT:-1}       # 1: O_DIRECT on the zvol's block device
ARC_MAX=$((1 << 30))
DIRTY_MAX=$((256 << 20))
INFL_LOW=4
INFL_DEFAULT=24
BASE_ROW="sync null scale null" # zio_taskq_write in every arm
PCT=80
PATH_BASE=$PATH
LOCK_S=${LOCK_S:-10}            # seconds of one lock capture
FRAG_MB=${FRAG_MB:-1024}        # each file of the fragmentation step
FRAG_ROUNDS=${FRAG_ROUNDS:-3}
FRAG_JOBS=32                    # zJ's jobs in it (n = 32)
KIT=$(cd "$(dirname "$0")" && pwd)

# The plan: the points, the arms of each (the baseline first), the layout
# each arm is expected to give (written from the code, not computed: the
# formula below has to agree with it).
PLAN_POINTS="32 36"
ROWS_JMAX=36                    # the largest point: regions of the shared files
FILE_MB=$((REGION_MB * ROWS_JMAX))
LIMIT_UTC=21:30                 # the time rule's limit, of W1's UTC day
STOP_UTC=21:45                  # no pass starts if now + STOP_PAD is after it
STOP_PAD=1500                   # seconds
LOCK_PAD=600                    # the lock captures take about 6 min
FRAG_PAD=900                    # the fragmentation step takes about 10 min
PASS_PAD=300                    # the time rule's margin, seconds

point_arms() {
    case $1 in
    32 | 36) echo "base t12 r12" ;;
    *) return 1 ;;
    esac
}

# expected_layout N ARM: what the arm has to give, by hand from
# spa_taskqs_init() (ZTI_MODE_SYNC) and the SPL.  boot_ncpus is
# num_online_cpus(), pct is zio_taskq_batch_pct 80, and
# spa_alloc_count = max(min(spa_num_allocators 4, boot_ncpus /
# spa_cpus_per_allocator 4), 1) = 4 at both points (spa_misc.c).
#   threads = boot_ncpus * 80 / 100 = 25 (n = 32), 28 (n = 36)
#   count = max(1, threads / tpq), at least (80 + 99) / 100 = 1, at most
#   spa_alloc_count = 4, then reduced while 4 % count != 0 and 4 < 2 * count
#   value = (80 + count / 2) / count (%), at most 100; each taskq gets
#   boot_ncpus * value / 100 threads (TASKQ_THREADS_CPU_PCT, rounded down)
#   tpq 16: n32 count = 25 / 16 = 1, value 80, 32 * 80 / 100 = 25 -> 1x25
#           n36 count = 28 / 16 = 1, value 80, 36 * 80 / 100 = 28 -> 1x28
#   tpq 12: n32 count = 25 / 12 = 2, 4 % 2 = 0, value = (80 + 1) / 2 = 40,
#           32 * 40 / 100 = 12 -> 2x12
#           n36 count = 28 / 12 = 2, value 40, 36 * 40 / 100 = 14 -> 2x14
# The two taskqs of a count of 2 are named z_wr_iss_0 and z_wr_iss_1.
# t12 and r12 differ only in zio_taskq_write_spread, so they have the same
# layout; no arm has a wr_iss_h (ISSUE_HIGH is 'null').
expected_layout() {
    case $1:$2 in
    32:base) echo 1x25 ;;
    32:t12 | 32:r12) echo 2x12 ;;
    36:base) echo 1x28 ;;
    36:t12 | 36:r12) echo 2x14 ;;
    *) return 1 ;;
    esac
}

# arm_tpq ARM, arm_spread ARM: the values of zio_taskq_write_tpq and
# zio_taskq_write_spread the arm sets, by hand.
arm_tpq() {
    case $1 in
    base) echo 16 ;;
    t12 | r12) echo 12 ;;
    *) return 1 ;;
    esac
}
arm_spread() {
    case $1 in
    base | t12) echo 0 ;;
    r12) echo 1 ;;
    *) return 1 ;;
    esac
}

# arm_write_row N ARM: the value of zio_taskq_write the arm sets, written
# by hand (the string the parameter reads back as): master's default in
# every arm.
arm_write_row() {
    case $1:$2 in
    *:base | *:t12 | *:r12) echo "$BASE_ROW" ;;
    *) return 1 ;;
    esac
}

# arm_dynamic ARM: the value spl_taskq_thread_dynamic reads back as, by
# hand: 1, its default, in every arm (spl is loaded without parameters).
arm_dynamic() {
    case $1 in
    base | t12 | r12) echo 1 ;;
    *) return 1 ;;
    esac
}

die() {
    echo "tql11-bench: $*" >&2
    echo "$(date -u +%H:%M:%S) error: $*" >> "$L/driver.log" 2> /dev/null
    exit 1
}
log() { echo "$(date -u +%H:%M:%S) $*" | tee -a "$L/driver.log"; }
now() { echo "${TQL11_NOW:-$(date +%s)}"; }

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

# arm_layout N ARM: "COUNTxTHREADS" of wr_iss that the arm gives: the formula
# at the arm's zio_taskq_write_tpq for the ISSUE field 'sync' (the row has no
# wr_iss_h in any arm: its ISSUE_HIGH field is null).
arm_layout() {
    local c t row iss high tpq
    row=$(arm_write_row "$1" "$2") || return 1
    read -r iss high _ <<< "$row"
    [ "$iss" = sync ] && [ "$high" = null ] || return 1
    tpq=$(arm_tpq "$2") || return 1
    read -r c t <<< "$(formula "$1" "$tpq")"
    echo "${c}x${t}"
}

# plan: the arms of each point with the layout each gives (computed from the
# arm's row and tpq) and the layout it is expected to give (by hand), its tpq,
# spread and spl parameter, then the proof that every arm gives its expected
# layout, that no two arms of a point share a layout, a tpq and a spread,
# that every point has the base arm, that base is master's default (the
# default row, tpq 16, spread 0), that t12 and r12 have the same layout and
# the same tpq and differ in spread (t12 0, r12 1), that base's layout differs
# from t12's, and that the row and spl_taskq_thread_dynamic are the same in
# every arm.
plan() {
    local n a lay exp bad=0 total=0 arms k mx=0 dyn tpq spr thr
    echo "| n | arm | zio_taskq_write | zio_taskq_write_tpq |" \
        "zio_taskq_write_spread | spl_taskq_thread_dynamic | layout |" \
        "expected | issue threads |"
    echo "|---|---|---|---|---|---|---|---|---|"
    for n in $PLAN_POINTS; do
        [ "$n" -le "$mx" ] || mx=$n
        arms=$(point_arms "$n") || { echo "no arms for $n"; return 1; }
        for a in $arms; do
            total=$((total + 1))
            lay=$(arm_layout "$n" "$a") || lay="none"
            exp=$(expected_layout "$n" "$a") || exp="none"
            dyn=$(arm_dynamic "$a") || dyn="none"
            tpq=$(arm_tpq "$a") || tpq="none"
            spr=$(arm_spread "$a") || spr="none"
            thr="-"
            if [[ $lay =~ ^([0-9]+)x([0-9]+)$ ]]; then
                thr=$((BASH_REMATCH[1] * BASH_REMATCH[2]))
            fi
            echo "| $n | $a | $(arm_write_row "$n" "$a") | $tpq | $spr |" \
                "$dyn | $lay | $exp | $thr |"
            if [ "$lay" != "$exp" ]; then
                echo "FAIL n=$n: $a gives $lay, expected $exp"
                bad=$((bad + 1))
            fi
        done
    done
    echo
    if [ "$mx" -ne "$ROWS_JMAX" ]; then
        echo "FAIL ROWS_JMAX $ROWS_JMAX is not the largest point $mx"
        bad=$((bad + 1))
    fi
    for n in $PLAN_POINTS; do
        arms=$(point_arms "$n")
        for a in $arms; do
            for k in $arms; do
                [ "$a" \< "$k" ] || continue
                if [ "$(arm_layout "$n" "$a") $(arm_tpq "$a") $(arm_spread "$a")" = \
                    "$(arm_layout "$n" "$k") $(arm_tpq "$k") $(arm_spread "$k")" ]; then
                    echo "FAIL n=$n: $a and $k share a layout, a tpq and a" \
                        "spread"
                    bad=$((bad + 1))
                fi
            done
        done
        case " $arms " in
        *" base "*) ;;
        *) echo "FAIL n=$n: no base arm"; bad=$((bad + 1)) ;;
        esac
        for a in $arms; do
            [ "$(arm_write_row "$n" "$a")" = "$BASE_ROW" ] || {
                echo "FAIL n=$n: $a's row is not master's default row"
                bad=$((bad + 1)); }
            [ "$(arm_dynamic "$a")" = 1 ] || {
                echo "FAIL n=$n: $a's spl_taskq_thread_dynamic is not 1"
                bad=$((bad + 1)); }
        done
        [ "$(arm_tpq base) $(arm_spread base)" = "16 0" ] || {
            echo "FAIL n=$n: base is not master's default (tpq 16," \
                "spread 0)"
            bad=$((bad + 1)); }
        [ "$(arm_tpq t12) $(arm_spread t12)" = "12 0" ] || {
            echo "FAIL n=$n: t12 is not tpq 12, spread 0"
            bad=$((bad + 1)); }
        [ "$(arm_tpq r12) $(arm_spread r12)" = "12 1" ] || {
            echo "FAIL n=$n: r12 is not tpq 12, spread 1"
            bad=$((bad + 1)); }
        if [ "$(arm_layout "$n" t12)" != "$(arm_layout "$n" r12)" ]; then
            echo "FAIL n=$n: t12 ($(arm_layout "$n" t12)) and r12" \
                "($(arm_layout "$n" r12)) have different layouts"
            bad=$((bad + 1))
        fi
        if [ "$(arm_layout "$n" base)" = "$(arm_layout "$n" t12)" ]; then
            echo "FAIL n=$n: base and t12 have the same layout" \
                "($(arm_layout "$n" base))"
            bad=$((bad + 1))
        fi
    done
    if [ "$bad" -ne 0 ]; then
        echo "PLAN FAILS: $bad problems"
        return 1
    fi
    echo "PLAN OK: $total arm-points over $(echo "$PLAN_POINTS" | wc -w)" \
        "points; every arm gives its expected layout (base 1x25, t12 and r12" \
        "2x12 at 32; 1x28, 2x14 and 2x14 at 36), t12 and r12 differ only in" \
        "zio_taskq_write_spread (0 and 1), base is master's default (tpq 16," \
        "spread 0), no arm has a wr_iss_h"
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

# use_tree: the tree first in PATH, zpool, zfs and zdb from it.
use_tree() {
    Z=$T/tree
    [ -x "$Z/zpool" ] || die "no tree $Z"
    export PATH="$Z:$PATH_BASE"
    command -v zpool | grep -qx "$Z/zpool" || die "zpool is not $Z/zpool"
    [ -x "$Z/zdb" ] || die "no $Z/zdb"
    command -v zdb | grep -qx "$Z/zdb" || die "zdb is not $Z/zdb"
}

# setparam NAME VALUE: write a zfs parameter and read it back.  No
# trailing newline: spa_taskq_param_set() would take it as part of the
# last field of zio_taskq_write and refuse the row.
setparam() {
    printf '%s' "$2" > "$P/$1" || die "$1"
    [ "$(cat "$P/$1")" = "$2" ] || die "$1 reads '$(cat "$P/$1")', not '$2'"
}

# load_mods: load zlib, then the tree's spl and zfs, as the in-tree zfs.sh
# does.  Not through zfs.sh: its in-tree common.sh
# sets LDMOD=/sbin/insmod, so it never runs a LDMOD given to it.
load_mods() {
    [ -n "$ROOT" ] || mkdir -p /etc/zfs || die "mkdir /etc/zfs"
    "${TQL11_MODPROBE:-/sbin/modprobe}" zlib_deflate || die "zlib_deflate"
    "${TQL11_MODPROBE:-/sbin/modprobe}" zlib_inflate || die "zlib_inflate"
    "${TQL11_INSMOD:-/sbin/insmod}" "$Z/module/spl.ko" || die "insmod spl.ko"
    "${TQL11_INSMOD:-/sbin/insmod}" "$Z/module/zfs.ko" || die "insmod zfs.ko"
}

# load_arm N ARM: unload whatever ZFS modules are loaded, put N CPUs
# online, load the tree's modules (spl without parameters), check that
# spl_taskq_thread_dynamic reads back as the arm's value (1) and that spl
# and zfs are the ones the tree built, set the ARC and dirty data limits, the
# arm's zio_taskq_write_tpq and zio_taskq_write_spread and zio_taskq_write
# (each written and read back), before any pool is imported.
load_arm() {
    local n=$1 a=$2 m want got row dyn tpq spr
    row=$(arm_write_row "$n" "$a") || die "$a is not an arm of point $n"
    dyn=$(arm_dynamic "$a") || die "$a has no spl_taskq_thread_dynamic"
    tpq=$(arm_tpq "$a") || die "$a has no zio_taskq_write_tpq"
    spr=$(arm_spread "$a") || die "$a has no zio_taskq_write_spread"
    use_tree
    if lsmod | grep -qE '^(zfs|spl) '; then
        "$Z/scripts/zfs.sh" -u || die "unload"
    fi
    set_cpus "$n"
    load_mods
    got=$(cat $SPLP/spl_taskq_thread_dynamic)
    [ "$got" = "$dyn" ] ||
        die "spl_taskq_thread_dynamic reads '$got', arm $a expects $dyn"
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
    setparam zio_taskq_write_spread "$spr"
    setparam zio_taskq_batch_pct "$PCT"
    setparam zio_taskq_write "$row"
    CUR_N=$n
    CUR_ARM=$a
    echo "$n $a" > "$T/cur-arm"
}

# kstat_val FILE NAME: a named value of a taskq kstat.
kstat_val() { awk -v k="$2" '$1 == k {print $3}' "$1"; }

# wr_iss_check FILE: the imported pool's write issue taskqs, from the
# per-taskq kstats, against the layout of CUR_ARM at CUR_N CPUs: the formula
# at the arm's tpq for the ISSUE field 'sync'; no wr_iss_h in any arm (the
# row's ISSUE_HIGH is null).  A count above one means taskqs z_wr_iss_0..
# (one kstat each), counted by name and named exactly _0 .. _<count-1>.  The
# row is read back from zio_taskq_write and has to be the arm's own, as
# zio_taskq_write_tpq and zio_taskq_write_spread (read back from
# /sys/module/zfs/parameters after the import) and
# spl_taskq_thread_dynamic (1).  At a point of the plan the layout must also
# be the hand-written expected one.  Appended to FILE.
wr_iss_check() {
    local ecnt ethr cnt ths k n pct na cpa row exp iss high dyn tot tpq spr nms
    n=$CUR_N
    tpq=$(arm_tpq "$CUR_ARM") || die "$CUR_ARM has no zio_taskq_write_tpq"
    spr=$(arm_spread "$CUR_ARM") ||
        die "$CUR_ARM has no zio_taskq_write_spread"
    [ "$(cat $P/zio_taskq_write_tpq)" = "$tpq" ] ||
        die "zio_taskq_write_tpq reads $(cat $P/zio_taskq_write_tpq)," \
            "arm $CUR_ARM expects $tpq"
    [ "$(cat $P/zio_taskq_write_spread)" = "$spr" ] ||
        die "zio_taskq_write_spread reads $(cat $P/zio_taskq_write_spread)," \
            "arm $CUR_ARM expects $spr"
    echo "zio_taskq_write_tpq $tpq" >> "$1"
    echo "zio_taskq_write_spread $spr" >> "$1"
    dyn=$(cat $SPLP/spl_taskq_thread_dynamic)
    if exp=$(arm_dynamic "$CUR_ARM" 2> /dev/null); then
        [ "$dyn" = "$exp" ] ||
            die "spl_taskq_thread_dynamic reads '$dyn', arm $CUR_ARM" \
                "expects $exp"
    fi
    echo "spl_taskq_thread_dynamic $dyn" >> "$1"
    row=$(cat $P/zio_taskq_write)
    if exp=$(arm_write_row "$n" "$CUR_ARM" 2> /dev/null); then
        [ "$row" = "$exp" ] ||
            die "zio_taskq_write reads '$row', arm $CUR_ARM expects '$exp'"
    fi
    pct=$(cat $P/zio_taskq_batch_pct)
    na=$(cat $P/spa_num_allocators)
    cpa=$(cat $P/spa_cpus_per_allocator)
    read -r iss high _ <<< "$row"
    [ "$iss" = sync ] ||
        die "zio_taskq_write '$row': ISSUE is not sync"
    [ "$high" = null ] ||
        die "zio_taskq_write '$row': ISSUE_HIGH is not null"
    read -r ecnt ethr <<< "$(formula "$n" "$tpq" "$pct" "$na" "$cpa")"
    cnt=0
    ths=""
    tot=""
    nms=""
    for k in $PROCFS/spl/kstat/taskq/z_wr_iss*; do
        [ -e "$k" ] || continue
        [[ ${k##*/} =~ ^z_wr_iss(_[0-9]+)?\.[0-9]+$ ]] || continue
        cnt=$((cnt + 1))
        ths="$ths $(kstat_val "$k" threads_max)"
        tot="$tot $(kstat_val "$k" threads_total)"
        nms="$nms ${k##*/}"
    done
    {
        echo "wr_iss taskqs $cnt (expected $ecnt) threads_max$ths" \
            "(expected $ethr each) at n=$n arm=$CUR_ARM"
        echo "wr_iss threads_total$tot"
        echo "wr_iss kstats $(printf '%s\n' $nms | sort -V | tr '\n' ' ')"
    } >> "$1"
    [ "$cnt" -eq "$ecnt" ] ||
        die "$cnt write issue taskqs, expected $ecnt at n=$n arm=$CUR_ARM" \
            "(see $1)"
    for k in $ths; do
        [ "$k" -eq "$ethr" ] ||
            die "write issue threads_max $k, expected $ethr at n=$n" \
                "arm=$CUR_ARM (see $1)"
    done
    # a count above one is named z_wr_iss_0 .. z_wr_iss_<count-1>
    if [ "$ecnt" -gt 1 ]; then
        exp=""
        for ((k = 0; k < ecnt; k++)); do exp="$exp z_wr_iss_$k"; done
        [ "$(printf '%s\n' $nms | sed 's/\.[0-9]*$//' | sort -V |
            tr '\n' ' ')" = "${exp# } " ] ||
            die "wr_iss kstats$nms, expected$exp at n=$n arm=$CUR_ARM" \
                "(see $1)"
    fi
    # no high-priority write issue taskq in any arm
    cnt=0
    for k in $PROCFS/spl/kstat/taskq/z_wr_iss_h*; do
        [ -e "$k" ] || continue
        cnt=$((cnt + 1))
    done
    echo "wr_iss_h taskqs $cnt (expected 0)" >> "$1"
    [ "$cnt" -eq 0 ] ||
        die "$cnt high-priority write issue taskqs, expected 0 at n=$n" \
            "arm=$CUR_ARM (see $1)"
    exp="${ecnt}x${ethr}"
    if k=$(expected_layout "$n" "$CUR_ARM" 2> /dev/null); then
        [ "$exp" = "$k" ] ||
            die "layout $exp at n=$n arm=$CUR_ARM, plan says $k"
    fi
}

# layfile FILE SIZE: write FILE of SIZE, once, with half-compressible data
# (one job, 1M blocks), the file or block device the rows' jobs write into.
layfile() {
    fio --name=lay --filename="$1" --rw=write --bs=1M --size="$2" \
        --numjobs=1 --ioengine=psync --end_fsync=1 \
        --buffer_compress_percentage=50 --refill_buffers "${@:3}" \
        >> "$L/prefill.log" 2>&1 || die "prefill $1"
}

# laydir DIR NAME SIZE NJOBS [fio options]: write NJOBS files
# DIR/NAME.<job>.0 of SIZE, the names fio gives the rows' jobs.
laydir() {
    local d=$1 n=$2 s=$3 j=$4
    shift 4
    fio --name="$n" --directory="$d" --rw=write --bs=1M --size="$s" \
        --numjobs="$j" --ioengine=psync --end_fsync=1 "$@" \
        >> "$L/prefill.log" 2>&1 || die "prefill $d/$n"
}

# zv_wait: the zvol's block device node, after a create or an import (udev
# makes it a moment later).
zv_wait() {
    local i
    udevadm settle
    for i in $(seq 1 30); do
        [ -b "$ZVDEV" ] && return 0
        sleep 1
    done
    die "no block device $ZVDEV"
}

# checkprop DATASET PROPERTY VALUE: the property reads back as set.
checkprop() {
    local got
    got=$(zfs get -H -o value "$2" "$1") || die "zfs get $2 $1"
    [ "$got" = "$3" ] || die "$1 $2 is '$got', expected '$3'"
}

setup() {
    local n
    mkdir -p "$L" || die "mkdir"
    [ -e "$DEV" ] && die "$DEV exists already"
    lsmod | grep -q '^brd ' && die "brd is loaded already"
    n=$(find "$CPUD" -maxdepth 1 -name 'cpu[0-9]*' | wc -l)
    [ "$n" -eq "$JOBS_MAX" ] ||
        die "$n CPUs, JOBS_MAX $JOBS_MAX: setup wants every CPU online"
    pkg_map
    load_arm "$n" base
    modprobe brd rd_nr=1 rd_size="$BRD_KB" max_part=0 || die "brd"
    udevadm settle
    [ -b "$DEV" ] || die "no $DEV"
    zpool create -f -o ashift=12 -O atime=off -O compression=off \
        -O recordsize=128K "$POOL" "$DEV" || die "zpool create"
    zfs create -o primarycache=metadata -o recordsize=128K \
        -o compression=zstd-9 $POOL/z1 || die "z1"
    zfs create -o primarycache=metadata -o recordsize=128K \
        -o compression=zstd-9 $POOL/zf || die "zf"
    zfs create -o primarycache=metadata -o recordsize=128K \
        -o compression=lz4 $POOL/lf || die "lf"
    zfs create -s -V "${FILE_MB}M" -o volblocksize=128K \
        -o compression=zstd-9 -o primarycache=metadata $POOL/zv || die "zv"
    zfs create -o primarycache=metadata -o recordsize=4K \
        -o compression=off $POOL/sw || die "sw"
    zfs create -o primarycache=metadata -o recordsize=128K \
        -o compression=lz4 $POOL/wi || die "wi"
    checkprop $POOL/z1 compression zstd-9
    checkprop $POOL/zf compression zstd-9
    checkprop $POOL/lf compression lz4
    checkprop $POOL/zv compression zstd-9
    checkprop $POOL/zv volblocksize 128K
    checkprop $POOL/sw compression off
    checkprop $POOL/sw recordsize 4K
    checkprop $POOL/wi compression lz4
    checkprop $POOL/wi recordsize 128K
    zv_wait
    layfile "$MNT/z1/z1.0.0" "${Z1_MB}M"
    layfile "$MNT/zf/f" "${FILE_MB}M"
    layfile "$MNT/lf/f" "${FILE_MB}M"
    layfile "$ZVDEV" "${FILE_MB}M" --direct=$ZV_DIRECT
    laydir "$MNT/sw" s "${REGION_MB}M" "$ROWS_JMAX" --refill_buffers
    laydir "$MNT/wi" w "${REGION_MB}M" "$ROWS_JMAX" \
        --buffer_compress_percentage=50 --refill_buffers
    zpool list -v $POOL > "$L/setup-zpool-list.txt"
    zfs list -o name,used,lused,compressratio,recordsize,volblocksize,compression,primarycache \
        -r $POOL > "$L/setup-zfs-list.txt"
    wr_iss_check "$L/setup-taskqs.txt"
    echo "JOBS_MAX=$JOBS_MAX REGION_MB=$REGION_MB FILE_MB=$FILE_MB" \
        "Z1_MB=$Z1_MB ZV_DIRECT=$ZV_DIRECT BRD_KB=$BRD_KB" > "$T/setup.env"
    log "setup done (files ${FILE_MB}M = $ROWS_JMAX regions of ${REGION_MB}M," \
        "z1 ${Z1_MB}M, brd $BRD_KB KiB)"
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

# prime: after an import, read the rows' files and the zvol once, so that
# their indirect blocks are cached again.  Reads only; the four in parallel.
prime() {
    local pids="" p bad=0
    cat "$MNT/z1/z1.0.0" > /dev/null &
    pids="$pids $!"
    cat "$MNT/zf/f" > /dev/null &
    pids="$pids $!"
    cat "$MNT/lf/f" > /dev/null &
    pids="$pids $!"
    dd if="$ZVDEV" of=/dev/null bs=1M 2> /dev/null &
    pids="$pids $!"
    cat "$MNT"/sw/s.* > /dev/null &
    pids="$pids $!"
    cat "$MNT"/wi/w.* > /dev/null &
    pids="$pids $!"
    for p in $pids; do wait "$p" || bad=1; done
    [ "$bad" -eq 0 ] || die "prime"
}

# arm N ARM: export the pool, unload the modules, put N CPUs online, load
# the modules with ARM's parameters, import the pool again, check the CPU set
# and the write issue taskqs.
arm() {
    local n=$1 a=$2 k
    zpool export $POOL || die "export"
    load_arm "$n" "$a"
    zpool import -d "$DEV" $POOL || die "import"
    zv_wait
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
            zio_taskq_write_tpq zio_taskq_write_spread zio_taskq_batch_pct \
            zio_taskq_batch_tpq \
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
        echo "zio_taskq_write_spread $(cat $P/zio_taskq_write_spread)"
        echo "zio_taskq_write $(cat $P/zio_taskq_write)"
        echo "arm $CUR_ARM n $CUR_N"
        awk 'NR > 2 {print "dmu_tx", $1, $3}' $PROCFS/spl/kstat/zfs/dmu_tx
        awk 'NR > 2 && NF == 4 {print "txa", $1 $2, $4}' \
            $PROCFS/spl/kstat/zfs/$POOL/dmu_tx_assign 2> /dev/null
        awk 'NR > 2 && $1 ~ /^(demand_data_(hits|misses)|size|c)$/ {
            print "arc", $1, $3}' $PROCFS/spl/kstat/zfs/arcstats
        for f in $PROCFS/spl/kstat/taskq/z_*; do
            [ -e "$f" ] || continue
            awk -v n="${f##*/}" '$1 ~ /^(tasks_dispatched|tasks_executed|thread_wakeups|thread_wakeups_nowork|thread_sleeps)$/ {
                print "tq", n, $1, $3}' "$f"
        done
    } > "$1"
}

# fio_args ROW: the job options of a row.  z1 is one job on its own file;
# zJ, vJ and lJ are J jobs on regions of ONE file or zvol: job i starts at
# i x REGION_MB and wraps inside its region of REGION_MB; sJ and wiJ are J
# jobs on one file each (s.<i>.0, w.<i>.0), the first J of the ROWS_JMAX.
fio_args() {
    local j=${1##*[a-z]} common
    if ! [ "$j" -ge 1 ] 2> /dev/null || [ "$j" -gt "$ROWS_JMAX" ]; then
        die "row $1: jobs must be 1 to $ROWS_JMAX"
    fi
    common="--rw=write --bs=128k --buffer_compress_percentage=50 \
--refill_buffers"
    case $1 in
    z1) echo "--name=z1 --directory=$MNT/z1 --size=${Z1_MB}M --numjobs=1" \
        "$common" ;;
    s*) echo "--name=s --directory=$MNT/sw --rw=randwrite --bs=4k" \
        "--size=${REGION_MB}M --numjobs=$j --sync=1 --norandommap" \
        "--randrepeat=0" ;;
    wi*) echo "--name=w --directory=$MNT/wi --size=${REGION_MB}M" \
        "--numjobs=$j $common" ;;
    z*) echo "--name=zf --filename=$MNT/zf/f --size=${REGION_MB}M" \
        "--offset_increment=${REGION_MB}M --numjobs=$j $common" ;;
    l*) echo "--name=lf --filename=$MNT/lf/f --size=${REGION_MB}M" \
        "--offset_increment=${REGION_MB}M --numjobs=$j $common" ;;
    v*) echo "--name=zv --filename=$ZVDEV --size=${REGION_MB}M" \
        "--offset_increment=${REGION_MB}M --numjobs=$j --direct=$ZV_DIRECT" \
        "$common" ;;
    *) die "unknown row $1" ;;
    esac
}

# pio FILE: the bytes written to the pool so far, one line appended to FILE:
# the time, the pool's io kstat nwritten, the RAM disk's write sectors
# ("-" where a counter does not exist).
pio() {
    local nw ws
    nw=$(awk 'NR == 3 {print $2}' $PROCFS/spl/kstat/zfs/$POOL/io 2> /dev/null)
    ws=$(awk '{print $7}' $SYS/block/ram0/stat 2> /dev/null)
    echo "$(date +%s.%N) ${nw:--} ${ws:--}" >> "$1"
}

# disp FILE: the tasks_dispatched counter of every wr_iss taskq now, one line
# "time kstat-name value" each appended to FILE (the two ends of the CPU
# window give the row's dispatches; the report's share of the busiest taskq).
disp() {
    local k t
    t=$(date +%s.%N)
    for k in $PROCFS/spl/kstat/taskq/z_wr_iss*; do
        [ -e "$k" ] || continue
        [[ ${k##*/} =~ ^z_wr_iss(_[0-9]+)?\.[0-9]+$ ]] || continue
        echo "$t ${k##*/} $(kstat_val "$k" tasks_dispatched)" >> "$1"
    done
}

# row NAME DIR: one row: RT s measured after RAMP s of ramp, with the CPU
# window from 1 s after the ramp to 1 s before the end.  Every row runs
# with spa_asize_inflation INFL_LOW.
row() {
    local name=$1 dir=$2 fpid rc infl=$INFL_LOW rt=$RT
    # With LOCKDATA set (the lock captures) the row runs LOCK_S + 8 s, one
    # perf capture of LOCK_S s starts 2 s after the ramp, and the CPU
    # window and the pool bytes are not recorded.
    [ -z "${LOCKDATA:-}" ] || rt=$((LOCK_S + 8))
    # Let the previous row's txgs end first.
    zpool sync $POOL
    sleep 2
    # sJ keeps the default, as TQL6's sJ did; every other row 4.
    case $name in s[0-9]*) infl=$INFL_DEFAULT ;; esac
    echo "$infl" > $P/spa_asize_inflation || die "spa_asize_inflation"
    snap "$dir/$name.snap0"
    # shellcheck disable=SC2046
    fio --time_based --runtime="$rt" --ramp_time="$RAMP" --ioengine=psync \
        --cpus_allowed="$CPULIST" \
        --group_reporting --lat_percentiles=1 --percentile_list=50:99:99.9 \
        $(fio_args "$name") \
        --output-format=json --output="$dir/$name.json" \
        > "$dir/$name.fio.log" 2>&1 &
    fpid=$!
    if [ -n "${LOCKDATA:-}" ]; then
        sleep $((RAMP + 2))
        capture "$LOCKDATA" "$dir/$name.rec.log" ||
            log "row $name: perf record failed, see $dir/$name.rec.log"
    else
        sleep $((RAMP + 1))
        head -1 /proc/stat > "$dir/$name.cpu"
        pio "$dir/$name.pio"
        disp "$dir/$name.disp"
        sleep $((RT - 2))
        head -1 /proc/stat >> "$dir/$name.cpu"
        pio "$dir/$name.pio"
        disp "$dir/$name.disp"
        echo "window $((RT - 2))" >> "$dir/$name.cpu"
    fi
    wait "$fpid"
    rc=$?
    snap "$dir/$name.snap1"
    echo "$INFL_DEFAULT" > $P/spa_asize_inflation ||
        die "spa_asize_inflation reset"
    log "row $name rc=$rc"
    [ "$rc" -eq 0 ] || die "fio $name rc=$rc, see $dir/$name.fio.log"
}

# pass_plan NAME [N ...]: the pass's visits, one line each: "N ARM...".
pass_plan() {
    local name=$1 idx pts n arms k r i out a
    shift
    case $name in
    W1) echo "32 base t12 r12"; return 0 ;;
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

# pass_rows NAME N: the rows of a visit (W1: n is 32).
pass_rows() {
    if [ "$1" = W1 ]; then echo "z1 z$2 s$2"; else echo "z1 z$2 v$2 l$2 s$2 wi$2"; fi
}

onepass() {    # onepass NAME [N ...]
    local pn=$1 line n a k plan
    shift
    [ -e "$L/raw/$pn" ] && die "pass $pn exists already"
    hardstop "$STOP_PAD" || die "pass $pn: now + $STOP_PAD s is after" \
        "$STOP_UTC Z of the warm-up's UTC day"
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

# hardstop PAD: succeeds if now + PAD s is not after STOP_UTC of the UTC day
# of the warm-up's start (else of today); epoch seconds.
hardstop() {
    local first day stop
    first=$L/raw/W1/t0
    if [ -e "$first" ]; then
        day=$(date -u -d "@$(cat "$first")" +%F)
    else
        day=$(date -u -d "@$(now)" +%F)
    fi
    stop=$(date -u -d "$day $STOP_UTC:00" +%s)
    [ $(($(now) + $1)) -le "$stop" ]
}

# timerule NAME: the time rule before pass NAME: projected end = now + the
# mean duration of the P passes done + PASS_PAD s; if it is after
# LIMIT_UTC of the warm-up's UTC day, run neither this pass nor the later
# ones.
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
            "$PASS_PAD s); limit $(date -u -d "@$lim" '+%F %T')Z: $(
                if [ "$proj" -gt "$lim" ]; then
                    echo "after the limit, DROP $pn and the later passes"
                else echo "within the limit, RUN $pn"; fi)"
    } | tee -a "$L/time-rule.txt"
    [ "$proj" -le "$lim" ] || return 3
}

# capture DATA LOG: LOCK_S s of lock contention events on every CPU with
# kernel call chains (TQL4's capture).
capture() {
    local rc
    perf record -a -q -e lock:contention_begin -e lock:contention_end \
        -c 1 -m 2048 --call-graph fp,16 --kernel-callchains -o "$1" \
        -- sleep "$LOCK_S" > "$2" 2>&1
    rc=$?
    if [ "$rc" -ne 0 ]; then
        echo "retry without --kernel-callchains (rc $rc)" >> "$2"
        perf record -a -q -e lock:contention_begin \
            -e lock:contention_end -c 1 -m 2048 --call-graph fp,16 \
            -o "$1" -- sleep "$LOCK_S" >> "$2" 2>&1
        rc=$?
    fi
    return "$rc"
}

# lockprobe: can the lock capture work here?  1 s of perf on the idle VM
# (no pool needed) and a look at what perf script makes of it: the events
# exist, the call chains have kernel frames, the symbols resolve.  Prints
# the reason and returns 4 if not.  Installs nothing.
lockprobe() {
    local d out n fr
    command -v perf > /dev/null || { echo "no perf command"; return 4; }
    command -v python3 > /dev/null || { echo "no python3"; return 4; }
    [ -r "$KIT/tql4-lock.py" ] || { echo "no $KIT/tql4-lock.py"; return 4; }
    d=$(mktemp -d "${T}/probe.XXXXXX") || { echo "no scratch dir"; return 4; }
    LOCK_S=1
    if ! capture "$d/p.data" "$d/rec.log"; then
        echo "perf record failed: $(tr '\n' ' ' < "$d/rec.log" | cut -c1-300)"
        rm -rf "$d"
        return 4
    fi
    out=$(perf script -i "$d/p.data" \
        -F comm,tid,cpu,time,event,trace,ip,sym,symoff 2> "$d/script.err" |
        head -400)
    n=$(grep -c 'lock:contention_begin' <<< "$out")
    fr=$(grep -cE '^[[:space:]]+[0-9a-f]+ [A-Za-z_]' <<< "$out")
    rm -rf "$d"
    if [ "$n" -lt 1 ]; then
        echo "no lock:contention_begin event in 1 s (idle VM or no tracepoint)"
        return 4
    fi
    if [ "$fr" -lt 1 ]; then
        echo "events but no resolved call-chain frames (kernel symbols?)"
        return 4
    fi
    echo "lock capture possible: $n begin events and $fr frames in the" \
        "first 400 lines of 1 s"
}

# lock: AFTER the last pass, one capture of sJ at n=32 per arm, into
# $L/lock/n32/<arm>/ (sJ.agg.md and sJ.agg.tsv from tql4-lock.py).  Outside
# the measured data: the report reads it in a section of its own.  The
# capture is not a throughput row.
lock() {
    local a rc dat reason
    reason=$(lockprobe) || { echo "lock skipped: $reason"
        log "lock skipped: $reason"; return 4; }
    hardstop "$LOCK_PAD" || die "lock: now + $LOCK_PAD s is after $STOP_UTC Z" \
        "of the warm-up's UTC day"
    for a in $(point_arms 32); do
        ADIR=$L/lock/n32/$a
        rm -rf "$ADIR"
        mkdir -p "$ADIR" || die "mkdir"
        dat=$T/lock-$a.data
        log "lock n=32 arm $a"
        arm 32 "$a"
        LOCKDATA=$dat row s32 "$ADIR"
        if [ ! -s "$dat" ]; then
            log "lock $a: no capture (see $ADIR/s32.rec.log)"
            continue
        fi
        perf script -i "$dat" -F comm,tid,cpu,time,event,trace,ip,sym,symoff \
            2> "$ADIR/sJ.script.err" |
            python3 -I "$KIT/tql4-lock.py" agg "$(nproc)" \
            "$ADIR/sJ.agg.md" "$ADIR/sJ.agg.tsv"
        rc=("${PIPESTATUS[@]}")
        [ "${rc[1]}" -eq 0 ] ||
            die "agg $a rc ${rc[1]} (perf script rc ${rc[0]})"
        log "lock $a: processed $(du -h "$dat" | cut -f1)"
        rm -f "$dat"
    done
    log "lock done"
}

# frag_args KIND: the fio options of one file of the fragmentation step, the
# rows' own writes (fio_args) into the fresh dataset tqlp/fr, written once (not
# time based): z1 is one job writing FRAG_MB of z1.0.0, z32 is FRAG_JOBS jobs
# on disjoint regions (offset_increment) of ONE file f of the same size.
frag_args() {
    local common="--rw=write --bs=128k --buffer_compress_percentage=50 \
--refill_buffers" reg=$((FRAG_MB / FRAG_JOBS))
    case $1 in
    z1) echo "--name=z1 --directory=$MNT/fr --size=${FRAG_MB}M" \
        "--numjobs=1 $common" ;;
    z32) echo "--name=zf --filename=$MNT/fr/f --size=${reg}M" \
        "--offset_increment=${reg}M --numjobs=$FRAG_JOBS $common" ;;
    *) die "unknown frag file $1" ;;
    esac
}

# frag_file KIND: the path of the file.
frag_file() {
    case $1 in
    z1) echo "$MNT/fr/z1.0.0" ;;
    z32) echo "$MNT/fr/f" ;;
    esac
}

# frag_visit DIR: in the arm that is loaded (n = 32): a fresh dataset tqlp/fr,
# the two files, zpool sync, zdb -ddddd of each (the object is the file's
# inode number), the raw output compressed into DIR/<kind>.zdb.gz and the
# parser's figures into DIR/<kind>.frag (the parser is the report's
# --frag-parse), the dataset destroyed.  The file is made sparse at its full
# size first, so that fio extends nothing (fio would lay a new file out by
# writing zeros over it, and a zero block is a hole only until the real
# write): every block of the file is allocated by the one write of the row's
# kind.
frag_visit() {
    local dir=$1 k f obj
    zfs create -o primarycache=metadata -o recordsize=128K \
        -o compression=zstd-9 $POOL/fr || die "zfs create $POOL/fr"
    checkprop $POOL/fr compression zstd-9
    checkprop $POOL/fr recordsize 128K
    checkprop $POOL/fr primarycache metadata
    for k in z1 z32; do
        f=$(frag_file "$k")
        truncate -s "${FRAG_MB}M" "$f" || die "truncate $f"
        echo "$INFL_LOW" > $P/spa_asize_inflation || die "spa_asize_inflation"
        # shellcheck disable=SC2046
        fio --ioengine=psync --cpus_allowed="$CPULIST" --group_reporting \
            --fallocate=none --allow_file_create=0 $(frag_args "$k") \
            --output-format=json --output="$dir/$k.fio.json" \
            > "$dir/$k.fio.log" 2>&1 || die "fio frag $k, see $dir/$k.fio.log"
        echo "$INFL_DEFAULT" > $P/spa_asize_inflation ||
            die "spa_asize_inflation reset"
        zpool sync $POOL
        obj=$(stat -c %i "$f") || die "stat $f"
        echo "$obj" > "$dir/$k.obj"
        zdb -ddddd $POOL/fr "$obj" > "$dir/$k.zdb" 2> "$dir/$k.zdb.err" ||
            die "zdb $POOL/fr $obj, see $dir/$k.zdb.err"
        gzip -f "$dir/$k.zdb" || die "gzip $dir/$k.zdb"
        python3 -I "$KIT/tql11-report.py" --frag-parse "$dir/$k.zdb.gz" \
            > "$dir/$k.frag" || die "parser failed on $dir/$k.zdb.gz"
        grep -q '^blocks [1-9]' "$dir/$k.frag" ||
            die "no L0 block in $dir/$k.zdb.gz ($(cat "$dir/$k.frag"))"
        log "frag $k obj $obj: $(tr '\n' ' ' < "$dir/$k.frag")"
    done
    zfs destroy $POOL/fr || die "zfs destroy $POOL/fr"
    zpool wait -t free $POOL || die "zpool wait -t free"
}

# frag ROOT: FRAG_ROUNDS rounds of the three arms at n = 32 into ROOT/R<r>/
# <arm>/, the arm order of round r the arms rotated left by r - 1.
frag() {
    local root=$1 r i k order arms a
    read -r -a arms <<< "$(point_arms 32)"
    k=${#arms[@]}
    for ((r = 1; r <= FRAG_ROUNDS; r++)); do
        order=""
        for ((i = 0; i < k; i++)); do
            order="$order ${arms[$(((i + r - 1) % k))]}"
        done
        mkdir -p "$root/R$r" || die "mkdir"
        echo "32$order" > "$root/R$r/order.txt"
        for a in $order; do
            ADIR=$root/R$r/$a
            mkdir -p "$ADIR" || die "mkdir"
            log "$FRAG_TAG n=32 arm $a round $r"
            arm 32 "$a"
            frag_visit "$ADIR"
        done
    done
}

# smoke: one visit of n=32 base, the rows of a pass at RAMP 1, RT 4.
smoke() {
    local RAMP=1 RT=4 k
    ADIR=$L/smoke
    rm -rf "$ADIR"
    mkdir -p "$ADIR" || die "mkdir"
    log "smoke n=32 arm base"
    arm 32 base
    for k in $(pass_rows P1 32); do
        row "$k" "$ADIR"
        echo "$k: $(grep -o '"\(bw_bytes\|iops\)"[^,]*' "$ADIR/$k.json" |
            tr '\n' ' ')" \
            "pio: $(tr '\n' ' ' < "$ADIR/$k.pio")"
    done
    log "smoke done"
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
        [[ $x =~ ^[0-9]+:[a-z0-9]+$ ]] || die "bad arm-point $x (N:ARM)"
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
    # setup's JOBS_MAX, REGION_MB, FILE_MB, Z1_MB, ZV_DIRECT and BRD_KB
    # shellcheck disable=SC1091
    . "$T/setup.env"
    shift
    checkarms "$@" ;;
smoke) [ -f "$T/cur-arm" ] || die "no setup"
    use_tree
    # shellcheck disable=SC1091
    . "$T/setup.env"
    smoke ;;
lockprobe) mkdir -p "$L" || die "mkdir"
    lockprobe; exit ;;
fragprobe) [ -f "$T/cur-arm" ] || die "no setup"
    use_tree
    # shellcheck disable=SC1091
    . "$T/setup.env"
    FRAG_MB=64 FRAG_ROUNDS=1 FRAG_TAG=fragprobe
    rm -rf "$L/fragprobe"
    frag "$L/fragprobe"
    log "fragprobe done"; exit ;;
frag) [ -f "$T/cur-arm" ] || die "no setup"
    use_tree
    # shellcheck disable=SC1091
    . "$T/setup.env"
    [ -e "$L/frag" ] && die "frag exists already"
    hardstop "$FRAG_PAD" || die "frag: now + $FRAG_PAD s is after $STOP_UTC Z" \
        "of the warm-up's UTC day"
    FRAG_TAG=frag
    frag "$L/frag"
    log "frag done"; exit ;;
lock) [ -f "$T/cur-arm" ] || die "no setup"
    use_tree
    # shellcheck disable=SC1091
    . "$T/setup.env"
    lock; exit ;;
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
    "smoke | lockprobe | fragprobe | pass NAME [N ...] | timerule NAME |" \
    "lock | frag | teardown" ;;
esac
