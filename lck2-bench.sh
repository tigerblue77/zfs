#!/bin/bash
# TASK-1208-LCK2: TASK-1207-RZW2's driver with its own paths (T, L) and two
# changes to the perf capture, each marked TASK-1208-LCK2: the module symbols
# are saved during the capture, and perf.data is kept in $L/perf/<row>/.
# TASK-1207-RZW2 driver: with the vdev queue in use (vdev property
# scheduler=on, the path every release takes), does sequential zvol read
# throughput fall with the width of one RAIDZ1 vdev, and how much of it is
# CPU, against scheduler=auto (the bypass of a non-rotational block device)?
# openzfs/zfs discussion #19277: on NVMe, ZFS 2.2.10, one raidz1 vdev, ashift
# 12, zvol volblocksize 32K, primarycache=metadata, compression off, fio
# libaio direct=1 rw=read bs=1M numjobs=4 iodepth=8, the throughput falls from
# 4680 MiB/s at width 3 to 2052-2140 MiB/s at widths 7-11 while sequential
# writes stay flat.  A block of 32K is 8 sectors; vdev_raidz_map_alloc()
# splits it over the data columns and a read issues only the data columns:
# width 3 = 2 child reads of 16K, 5 = 4 x 8K, 7 = 2 x 8K + 4 x 4K, 9 = 8 x 4K,
# 11 = 8 x 4K, so 64, 128, 192, 256 and 256 child reads per MiB.
# vdev_should_queue_io() (module/zfs/vdev_queue.c): with the vdev property
# scheduler=auto (the default of this tree) a non-rotational block-device vdev
# is not queued at all, so nothing is aggregated; with scheduler=on every I/O
# goes through the queue, where vdev_queue_aggregate() merges neighbouring
# reads up to zfs_vdev_aggregation_limit_non_rotating = 128K, read gap up to
# zfs_vdev_read_gap_limit = 32K.  The property is in no release yet: ZFS
# 2.2.x and 2.4.x queue every read, which is `on`.  A row here is (width,
# volblocksize, scheduler): widths 3 5 7 9 11 at 32K and widths 3 and 11 at
# 128K, each with auto and on (14 rows).  Every visit of a row, from scratch:
# unload what is loaded, load the devices (one memory-backed device per
# RAIDZ child: null_blk if `modprobe null_blk` with the parameters below
# works and the devices read back rotational=0, else brd), load the zfs
# modules of the release tree, create a raidz1 pool (ashift 12,
# compression=off, primarycache=metadata) and an 8 GiB zvol, write the whole
# zvol once (1M direct sequential writes: a read of a never-written block
# does no disk I/O; the prewrite is the same in both arms, with auto), THEN
# set the row's scheduler on every leaf (zpool set scheduler=<value>) and
# read it back on every leaf, then run the read row, then destroy
# everything.  The VM stays as TQL9 left it (all CPUs online): no CPU is
# taken offline here.  Default tunables; the one this kit may set is
# zfs_arc_max, only if the plan's memory budget needs it (the plan says).
#
#   rzw2-bench.sh plan              the geometry of each row (child reads
#                                   per block, their sizes, per MiB) against
#                                   the hand-written expectation, the scheduler
#                                   of each row, the device sizing and the
#                                   memory budget; needs no ZFS, no root
#   rzw2-bench.sh setup             checks, picks the device type (null_blk,
#                                   else brd), writes $T/setup.env; creates
#                                   no pool
#   rzw2-bench.sh check [W:VB ...]  visit each geometry up to the zvol and its
#                                   checks, no prewrite, no read, and set and
#                                   read back scheduler=on, then auto, on every
#                                   leaf (layout.txt, scheduler.txt under
#                                   $L/check/w<W>-<VB>); default: all 7
#   rzw2-bench.sh smoke             rows w11-32K-on and w3-32K-auto complete,
#                                   at RAMP 1 s, RT 4 s, into $L/smoke; not data
#   rzw2-bench.sh perfprobe         whether the perf capture can work here
#                                   (perf record -a -g 1 s, kernel symbols
#                                   resolved); exit 0 yes, 4 no (reason)
#   rzw2-bench.sh quiet SECONDS     CPU idle, iowait, steal and load1 over
#                                   SECONDS, nothing loaded
#   rzw2-bench.sh pass NAME [ROW ...]  one throughput pass.  W1: the warm-up
#                                   (rows w3-32K-auto, w11-32K-on).  P1..P9:
#                                   the 14 rows (or those listed), the list
#                                   ascending when the pass number is odd,
#                                   reversed when even, rotated left by
#                                   (number - 1) modulo the count
#   rzw2-bench.sh timerule NAME     the time rule before pass NAME (P1 to
#                                   P9): prints its figures, appends them to
#                                   $L/time-rule.txt, exits 0 to run the pass
#                                   and 3 to drop it and the later ones
#   rzw2-bench.sh perf              AFTER the last pass: perf record -a -g
#                                   for 15 s during a run of each of w3-32K-on,
#                                   w3-32K-auto, w11-32K-on, w11-32K-auto, the
#                                   top 30 symbols by self time into
#                                   $L/perf/<row>/; exit 4 and nothing done if
#                                   perfprobe fails; the hard stop is checked
#                                   before each capture
#   rzw2-bench.sh teardown          destroy the pool, unload the zfs modules
#                                   and the devices
#
# The read row: fio libaio direct=1 rw=read bs=1M numjobs=4 iodepth=8 on the
# raw zvol, size = volsize/4 per job with offset_increment = volsize/4,
# time_based, RT s after RAMP s of ramp, group_reporting.  Measured over a
# window from 1 s after the ramp to 1 s before the end (RT - 2 s): the
# /proc/stat lines (every CPU), the block device counters of every child
# (/sys/block/<dev>/stat) and of the zvol, and the pool's request-size
# histograms (`zpool iostat -r -H -p`, cumulative, taken at both ends).
#
# Testing without ZFS: RZW2_T, RZW2_L (the tree and log directories),
# RZW2_ROOT (a prefix of /sys, /dev and /proc/meminfo's directory) and
# RZW2_NOW (the clock of timerule and of the hard stop) point the driver at
# a fake environment.  Leave all four unset on the VM.
# The paths below are the driver's own and the kernel's: none holds a blank.
# shellcheck disable=SC2046,SC2086,SC2231
set -u

T=${RZW2_T:-/var/tmp/task-1208-lck2}
L=${RZW2_L:-/var/log/task-1208-lck2}
ROOT=${RZW2_ROOT:-}
SYS=$ROOT/sys
PROCFS=$ROOT/proc
P=$SYS/module/zfs/parameters
POOL=tqlp
ZVDEV=$ROOT/dev/zvol/$POOL/zv
RAMP=${RAMP:-5}
RT=${RT:-30}
SETTLE=${SETTLE:-5}             # s after the prewrite, before the read
PERF_S=${PERF_S:-15}            # seconds of one perf capture
VOL_G=${VOL_G:-8}               # the zvol, GiB
VOL_BYTES=$((VOL_G << 30))
VM_MEM_MIB=32768                # the VM's memory, for the plan
ARC_CAP_MIB=4096                # zfs_arc_max if the budget needs it
SLACK_MIB=3072                  # kernel, fio, page tables, udev
UTIL_MAX=70                     # % of the raw pool allocated, at most
PATH_BASE=$PATH

# The geometries (width:volblocksize) and the scheduler values a row may
# carry, written by hand; ROWS = every geometry with every scheduler, in the
# order of P1 (auto before on), and plan proves it.
GEOMS="3:32K 5:32K 7:32K 9:32K 11:32K 3:128K 11:128K"
SCHEDS="auto on"
ROWS="3:32K:auto 3:32K:on 5:32K:auto 5:32K:on 7:32K:auto 7:32K:on
9:32K:auto 9:32K:on 11:32K:auto 11:32K:on 3:128K:auto 3:128K:on
11:128K:auto 11:128K:on"
LIMIT_UTC=21:30                 # the time rule's limit
STOP_UTC=21:45                  # no pass starts if now + STOP_PAD is after it
STOP_PAD=900                    # seconds
PASS_PAD=300                    # the time rule's margin, seconds
PASS_EST=720                    # a pass's duration before one has run

die() {
    echo "rzw2-bench: $*" >&2
    echo "$(date -u +%H:%M:%S) error: $*" >> "$L/driver.log" 2> /dev/null
    exit 1
}
log() { echo "$(date -u +%H:%M:%S) $*" | tee -a "$L/driver.log"; }
now() { echo "${RZW2_NOW:-$(date +%s)}"; }

# vbytes VB: "32K" -> 32768.
vbytes() { echo $((${1%K} * 1024)); }

# rowid W VB [SCHED]: "w3-32K-auto", or "w3-32K" without the scheduler.
rowid() { echo "w$1-$2${3:+-$3}"; }

# geom W VB: "READS SIZES": the child reads of one block of VB on a raidz1
# vdev of W children, from vdev_raidz_map_alloc() with ashift 12 and one
# parity column.  s sectors over d = W - 1 data columns: q = s / d full
# sectors per column and r = s - q d columns with one more; a read issues
# the data columns only, so d reads when q > 0 (r of them q + 1 sectors, the
# others q) and s reads of one sector when q = 0.
geom() {
    local s d q r
    s=$(($(vbytes "$2") / 4096))
    d=$(($1 - 1))
    q=$((s / d))
    r=$((s - q * d))
    if [ "$q" -eq 0 ]; then
        echo "$s ${s}x4K"
    elif [ "$r" -eq 0 ]; then
        echo "$d ${d}x$((q * 4))K"
    else
        echo "$d ${r}x$(((q + 1) * 4))K+$((d - r))x$((q * 4))K"
    fi
}

# reads_per_mib W VB: child reads per MiB of zvol data.
reads_per_mib() {
    local g
    read -r g _ <<< "$(geom "$1" "$2")"
    echo $((g * 1048576 / $(vbytes "$2")))
}

# expected_reads W VB and expected_sizes W VB: written by hand from the
# discussion's geometry (kvoli's reply for 32K) and the same arithmetic done
# by hand for 128K: s = 32 sectors, width 3: 2 columns of 16 sectors = 2 x
# 64K per block, 8 blocks per MiB; width 11: 10 data columns, q = 3, r = 2: 2
# x 16K + 8 x 12K per block.
expected_reads() {
    case $1:$2 in
    3:32K) echo 64 ;;
    5:32K) echo 128 ;;
    7:32K) echo 192 ;;
    9:32K) echo 256 ;;
    11:32K) echo 256 ;;
    3:128K) echo 16 ;;
    11:128K) echo 80 ;;
    *) return 1 ;;
    esac
}
expected_sizes() {
    case $1:$2 in
    3:32K) echo 2x16K ;;
    5:32K) echo 4x8K ;;
    7:32K) echo 2x8K+4x4K ;;
    9:32K) echo 8x4K ;;
    11:32K) echo 8x4K ;;
    3:128K) echo 2x64K ;;
    11:128K) echo 2x16K+8x12K ;;
    *) return 1 ;;
    esac
}

# alloc_mib W VB: MiB the zvol allocates once written: vdev_raidz_asize()
# per block (data sectors + parity sectors, rounded up to a multiple of
# parity + 1 = 2), the metadata not counted.
alloc_mib() {
    local s d tot
    s=$(($(vbytes "$2") / 4096))
    d=$(($1 - 1))
    tot=$((s + (s + d - 1) / d))
    tot=$(((tot + 1) / 2 * 2))
    echo $((VOL_G * 1024 * tot / s))
}

# devgb W: GiB of each child at width W: the largest allocation of the
# width's rows times 1.5 over W, rounded up (null_blk's gb is whole GiB).
devgb() {
    local w=$1 x v a mx=0
    for x in $GEOMS; do
        [ "${x%%:*}" = "$w" ] || continue
        v=${x#*:}
        a=$(alloc_mib "$w" "$v")
        [ "$a" -le "$mx" ] || mx=$a
    done
    echo $(((mx * 3 + w * 2 * 1024 - 1) / (w * 2 * 1024)))
}

# memory_line MEM_MIB: the budget at a VM of MEM_MIB: the largest device
# memory, the default ARC maximum (half of the memory), the dirty data
# maximum (10 % of the memory, 4 GiB at most) and the slack; and whether
# zfs_arc_max has to be capped.  Prints "NEED CAP|NO CAP ..." and fails if
# even the capped budget does not fit.
memory_line() {
    local mem=$1 x w v a dev=0 arc dirty sum capsum
    for x in $GEOMS; do
        w=${x%%:*}
        v=${x#*:}
        a=$(alloc_mib "$w" "$v")
        [ "$a" -le "$dev" ] || dev=$a
    done
    arc=$((mem / 2))
    dirty=$((mem / 10))
    [ "$dirty" -le 4096 ] || dirty=4096
    sum=$((dev + arc + dirty + SLACK_MIB))
    capsum=$((dev + ARC_CAP_MIB + dirty + SLACK_MIB))
    if [ "$sum" -le "$mem" ]; then
        echo "NO-CAP device memory $dev, default ARC max $arc, dirty $dirty," \
            "slack $SLACK_MIB: $sum of $mem MiB"
    else
        echo "CAP device memory $dev, default ARC max $arc, dirty $dirty," \
            "slack $SLACK_MIB: $sum of $mem MiB, over: zfs_arc_max capped" \
            "at $ARC_CAP_MIB: $capsum MiB"
    fi
    [ "$capsum" -le "$mem" ] || [ "$sum" -le "$mem" ]
}

# plan: each row's geometry against the hand-written expectation, its
# scheduler value, the coverage of every geometry by every scheduler, the
# device sizing and fill, the memory budget.
plan() {
    local x w v s g sz rp ex exs a gb raw pct bad=0 total=0 mem prev=0 c n z
    echo "| row | width | volblocksize | scheduler | child reads per block |" \
        "child read sizes | child reads per MiB | expected per MiB | zvol" \
        "allocation MiB | device GiB | pool raw GiB | full % |"
    echo "|---|---|---|---|---|---|---|---|---|---|---|---|"
    for x in $ROWS; do
        IFS=: read -r w v s <<< "$x"
        total=$((total + 1))
        read -r g sz <<< "$(geom "$w" "$v")"
        rp=$(reads_per_mib "$w" "$v")
        ex=$(expected_reads "$w" "$v") || ex=none
        exs=$(expected_sizes "$w" "$v") || exs=none
        a=$(alloc_mib "$w" "$v")
        gb=$(devgb "$w")
        raw=$((w * gb))
        pct=$((a * 100 / (raw * 1024)))
        echo "| $(rowid "$w" "$v" "$s") | $w | $v | $s | $g | $sz | $rp |" \
            "$ex | $a | $gb | $raw | $pct |"
        case " $SCHEDS " in
        *" $s "*) ;;
        *) echo "FAIL $(rowid "$w" "$v" "$s"): scheduler '$s' is not one" \
            "of: $SCHEDS"
            bad=$((bad + 1)) ;;
        esac
        case " $GEOMS " in
        *" $w:$v "*) ;;
        *) echo "FAIL $(rowid "$w" "$v" "$s"): $w:$v is not a geometry"
            bad=$((bad + 1)) ;;
        esac
        if [ "$rp" != "$ex" ]; then
            echo "FAIL $(rowid "$w" "$v" "$s"): $rp child reads per MiB," \
                "expected $ex"
            bad=$((bad + 1))
        fi
        if [ "$sz" != "$exs" ]; then
            echo "FAIL $(rowid "$w" "$v" "$s"): child reads $sz, expected" \
                "$exs"
            bad=$((bad + 1))
        fi
        if [ "$pct" -gt "$UTIL_MAX" ]; then
            echo "FAIL $(rowid "$w" "$v" "$s"): $pct % of the raw pool" \
                "allocated, at most $UTIL_MAX"
            bad=$((bad + 1))
        fi
    done
    echo
    # every geometry with every scheduler, once
    for x in $GEOMS; do
        for z in $SCHEDS; do
            n=$(printf '%s\n' $ROWS | grep -cx "$x:$z")
            [ "$n" -eq 1 ] || {
                echo "FAIL $x with scheduler $z: $n rows, expected 1"
                bad=$((bad + 1)); }
        done
    done
    # widths at 32K: reads per MiB never fall as the width grows, and the
    # last two are equal (flat after 9).
    for x in $ROWS; do
        IFS=: read -r w v s <<< "$x"
        { [ "$v" = 32K ] && [ "$s" = auto ]; } || continue
        c=$(reads_per_mib "$w" 32K)
        if [ "$c" -lt "$prev" ]; then
            echo "FAIL 32K: child reads per MiB fall at width $w"
            bad=$((bad + 1))
        fi
        prev=$c
    done
    [ "$(reads_per_mib 9 32K)" = "$(reads_per_mib 11 32K)" ] || {
        echo "FAIL 32K: widths 9 and 11 do not give the same child reads"
        bad=$((bad + 1)); }
    [ "$total" -eq 14 ] || {
        echo "FAIL $total rows, expected 14"
        bad=$((bad + 1)); }
    mem=$(memory_line "$VM_MEM_MIB") || {
        bad=$((bad + 1)); echo "FAIL the memory does not fit"; }
    echo "memory (MiB), VM $VM_MEM_MIB: $mem"
    if [ "$bad" -ne 0 ]; then
        echo "PLAN FAILS: $bad problems"
        return 1
    fi
    echo "PLAN OK: $total rows (widths 3 5 7 9 11 at 32K, 3 and 11 at" \
        "128K, each with scheduler auto and on); child reads per MiB 64 128" \
        "192 256 256 at 32K and 16 80 at 128K, each equal to its" \
        "hand-written expectation, sizes as well; every pool at most" \
        "$UTIL_MAX % allocated after the prewrite; the memory budget fits"
}

# ---------------------------------------------------------------- tree

# use_tree: the release tree first in PATH, zpool and zfs from it.
use_tree() {
    Z=$T/master
    [ -x "$Z/zpool" ] || die "no tree $Z"
    export PATH="$Z:$PATH_BASE"
    command -v zpool | grep -qx "$Z/zpool" || die "zpool is not $Z/zpool"
}

# setparam NAME VALUE: write a zfs parameter and read it back.
setparam() {
    printf '%s' "$2" > "$P/$1" || die "$1"
    [ "$(cat "$P/$1")" = "$2" ] || die "$1 reads '$(cat "$P/$1")', not '$2'"
}

# ------------------------------------------------------------- devices

# set_devs TYPE W: DEVS, the names of the W children.
set_devs() {
    local i
    DEVS=()
    for ((i = 0; i < $2; i++)); do
        case $1 in
        null_blk) DEVS+=("nullb$i") ;;
        brd) DEVS+=("ram$i") ;;
        *) die "unknown device type $1" ;;
        esac
    done
}

# dev_params TYPE W: the parameters the modules are loaded with.
dev_params() {
    local g
    g=$(devgb "$2")
    case $1 in
    null_blk) echo "nr_devices=$2 gb=$g queue_mode=2 memory_backed=1" \
        "irqmode=1 bs=4096 submit_queues=${SUBQ:-1}" ;;
    brd) echo "rd_nr=$2 rd_size=$((g * 1048576)) max_part=0" ;;
    esac
}

# unload_devs: both modules out.
unload_devs() {
    modprobe -r null_blk 2> /dev/null
    modprobe -r brd 2> /dev/null
    if lsmod | grep -qE '^(null_blk|brd) '; then
        die "null_blk or brd did not unload"
    fi
}

# load_devs TYPE W: load the module, wait for the nodes; returns 1 with the
# reason in DEVWHY if the module is refused or a device is not as wanted:
# present, the size, and rotational=0.
load_devs() {
    local t=$1 w=$2 d g n
    DEVWHY=""
    g=$(devgb "$w")
    set_devs "$t" "$w"
    modprobe "$t" $(dev_params "$t" "$w") > "$L/modprobe.out" 2>&1 || {
        DEVWHY="modprobe $t $(dev_params "$t" "$w") refused: $(tr '\n' ' ' \
            < "$L/modprobe.out" | cut -c1-200)"
        return 1; }
    udevadm settle
    for d in "${DEVS[@]}"; do
        [ -b "$ROOT/dev/$d" ] || { DEVWHY="no block device $ROOT/dev/$d"
            return 1; }
        n=$(cat "$SYS/block/$d/size" 2> /dev/null)
        [ "$n" = $((g * 2097152)) ] || { DEVWHY="$d has $n sectors," \
            "expected $((g * 2097152))"; return 1; }
        n=$(cat "$SYS/block/$d/queue/rotational" 2> /dev/null)
        [ "$n" = 0 ] || { DEVWHY="$d reads rotational=$n"; return 1; }
    done
}

# ---------------------------------------------------------------- setup

setup() {
    local why="" x w v a
    mkdir -p "$L" || die "mkdir"
    plan > "$L/plan.txt" || die "the plan fails (see $L/plan.txt)"
    lsmod | grep -qE '^(zfs|spl|null_blk|brd) ' &&
        die "zfs, spl, null_blk or brd is loaded already"
    [ -e "$ROOT/dev/ram0" ] && die "$ROOT/dev/ram0 exists"
    [ -e "$ROOT/dev/nullb0" ] && die "$ROOT/dev/nullb0 exists"
    command -v fio > /dev/null || die "no fio"
    fio --enghelp 2> /dev/null | grep -qw libaio || die "fio has no libaio"
    use_tree
    for x in spl zfs; do
        [ -f "$Z/module/$x.ko" ] || die "no $Z/module/$x.ko"
    done
    SUBQ=$(nproc)
    DEVTYPE=null_blk
    if ! load_devs null_blk 3; then
        why=$DEVWHY
        unload_devs
        DEVTYPE=brd
        load_devs brd 3 || die "null_blk: $why; brd: $DEVWHY"
    fi
    unload_devs
    memory_line "$(($(awk '$1 == "MemTotal:" {print $2}' \
        "$PROCFS/meminfo") / 1024))" > "$L/setup-memory.txt" ||
        die "the memory does not fit: $(cat "$L/setup-memory.txt")"
    ARC_CAP=0
    case $(cut -d' ' -f1 "$L/setup-memory.txt") in
    CAP) ARC_CAP=$((ARC_CAP_MIB << 20)) ;;
    esac
    {
        echo "DEVTYPE=$DEVTYPE SUBQ=$SUBQ ARC_CAP=$ARC_CAP VOL_G=$VOL_G"
    } > "$T/setup.env"
    {
        echo "device type $DEVTYPE"
        echo "parameters at width 3: $(dev_params "$DEVTYPE" 3)"
        [ -z "$why" ] || echo "null_blk was not used: $why"
        echo "memory budget (this VM): $(cat "$L/setup-memory.txt")"
        echo "zfs_arc_max cap: $ARC_CAP (0 = not set)"
    } > "$L/setup-devices.txt"
    for x in $GEOMS; do
        w=${x%%:*}
        v=${x#*:}
        a=$(alloc_mib "$w" "$v")
        echo "$(rowid "$w" "$v") devices $(devgb "$w") GiB x $w," \
            "zvol allocation $a MiB" >> "$L/setup-devices.txt"
    done
    cp "$L/setup-devices.txt" "$L/setup.txt"
    log "setup done: devices $DEVTYPE, zfs_arc_max cap $ARC_CAP"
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

# checkprop DATASET PROPERTY VALUE: the property reads back as set.
checkprop() {
    local got
    got=$(zfs get -H -o value "$2" "$1") || die "zfs get $2 $1"
    [ "$got" = "$3" ] || die "$1 $2 is '$got', expected '$3'"
}

# zv_wait: the zvol's block device node, after a create (udev makes it a
# moment later).
zv_wait() {
    local i
    udevadm settle
    for i in $(seq 1 30); do
        [ -b "$ZVDEV" ] && return 0
        sleep 1
    done
    die "no block device $ZVDEV"
}

# blkfile FILE: a sysfs attribute on one line, or n/a.
blkfile() { if [ -r "$1" ]; then tr -d '\n' < "$1"; else echo n/a; fi; }

# meminfo_kb KEY: a /proc/meminfo figure, kB.
meminfo_kb() { awk -v k="$1:" '$1 == k {print $2}' "$PROCFS/meminfo"; }

# visit_end: pool destroyed, zfs modules and devices unloaded; safe to call
# with nothing loaded.
visit_end() {
    local i
    udevadm settle
    if lsmod | grep -qE '^zfs ' &&
        zpool list -H -o name 2> /dev/null | grep -qx "$POOL"; then
        for i in 1 2 3; do
            zpool destroy $POOL 2> /dev/null && break
            sleep 2
        done
        zpool list -H -o name 2> /dev/null | grep -qx "$POOL" &&
            die "zpool destroy $POOL failed"
    fi
    if lsmod | grep -qE '^(zfs|spl) '; then
        "$Z/scripts/zfs.sh" -u || die "unload"
    fi
    unload_devs
}

# visit_begin W VB DIR: from nothing to a created pool and zvol, checked,
# and DIR/layout.txt.  S is the row's scheduler (set later, after the
# prewrite, by set_scheduler; every leaf is auto here).  Sets ROWID, QSZ, ZD.
visit_begin() {
    local w=$1 vb=$2 dir=$3 s=${4:-} d m want got g k out rc
    local bad=0 offs=0 nl
    ROWID=$(rowid "$w" "$vb" "$s")
    mkdir -p "$dir" || die "mkdir"
    use_tree
    visit_end
    g=$(devgb "$w")
    out=$(( $(alloc_mib "$w" "$vb") + 6144 ))
    got=$(($(meminfo_kb MemAvailable) / 1024))
    [ "$got" -ge "$out" ] ||
        die "$ROWID: MemAvailable $got MiB, the visit needs $out MiB"
    load_devs "$DEVTYPE" "$w" ||
        die "$ROWID: devices: $DEVWHY"
    "$Z/scripts/zfs.sh" || die "load"
    for m in spl zfs; do
        want=$(modinfo -F srcversion "$Z/module/$m.ko")
        got=$(cat $SYS/module/$m/srcversion)
        if [ -z "$want" ] || [ "$want" != "$got" ]; then
            die "$m srcversion $got loaded, $Z built $want"
        fi
    done
    [ "$ARC_CAP" -eq 0 ] || setparam zfs_arc_max "$ARC_CAP"
    zpool create -f -o ashift=12 -o cachefile=none -O compression=off \
        -O primarycache=metadata $POOL raidz1 \
        $(for d in "${DEVS[@]}"; do echo "$ROOT/dev/$d"; done) ||
        die "$ROWID: zpool create"
    zfs create -s -V "${VOL_G}G" -o volblocksize="$vb" $POOL/zv ||
        die "$ROWID: zfs create"
    checkprop $POOL/zv volblocksize "$vb"
    checkprop $POOL/zv compression off
    checkprop $POOL/zv primarycache metadata
    [ "$(zfs get -Hp -o value volsize $POOL/zv)" = "$VOL_BYTES" ] ||
        die "$ROWID: volsize is not $VOL_BYTES"
    [ "$(zpool get -H -o value ashift $POOL)" = 12 ] ||
        die "$ROWID: ashift is not 12"
    zv_wait
    ZD=$(basename "$(readlink -f "$ZVDEV")")
    [[ $ZD =~ ^zd[0-9]+$ ]] || ZD=""
    QSZ=$((VOL_BYTES / 4))
    # the pool: one raidz1 vdev of w leaves
    nl=$(zpool list -v -H -P $POOL | awk '{ sub(/^[ \t]+/, "") }
        $1 ~ /^\/dev\// { n++ } END { print n + 0 }')
    zpool list -v -H -P $POOL | awk '{ sub(/^[ \t]+/, "") }
        $1 ~ /^raidz1-0/ { f = 1 } END { exit !f }' ||
        die "$ROWID: no raidz1-0 vdev in zpool list -v"
    [ "$nl" -eq "$w" ] ||
        die "$ROWID: $nl leaf vdevs in zpool list -v, expected $w"
    {
        echo "row $ROWID width $w volblocksize $vb row_scheduler ${s:-none}"
        echo "tree $Z"
        echo "spl srcversion $(cat $SYS/module/spl/srcversion)"
        echo "zfs srcversion $(cat $SYS/module/zfs/srcversion)"
        for k in spl zfs; do
            echo "$k build-id $(tail -c 20 \
                $SYS/module/$k/notes/.note.gnu.build-id | od -An -tx1 |
                tr -d ' \n')"
        done
        echo "devices $DEVTYPE x $w of $g GiB: $(dev_params "$DEVTYPE" "$w")"
        for d in "${DEVS[@]}"; do
            echo "blk $d rotational $(cat $SYS/block/$d/queue/rotational)" \
                "sectors $(cat $SYS/block/$d/size)" \
                "logical_block_size $(blkfile $SYS/block/$d/queue/logical_block_size)" \
                "scheduler $(blkfile $SYS/block/$d/queue/scheduler)"
        done
        echo "zpool list -v:"
        zpool list -v -H -P $POOL
        echo "ashift $(zpool get -H -o value ashift $POOL)"
        echo "zvol $(zfs get -H -o property,value volblocksize,compression,primarycache,volsize $POOL/zv |
            tr '\t\n' '= ')"
        echo "geometry reads_per_block $(geom "$w" "$vb" | cut -d' ' -f1)" \
            "sizes $(geom "$w" "$vb" | cut -d' ' -f2)" \
            "reads_per_mib $(reads_per_mib "$w" "$vb")"
        echo "MemAvailable_kB_start $(meminfo_kb MemAvailable)"
    } > "$dir/layout.txt"
    # what ZFS sees: the vdev properties rotational (read-only) and
    # scheduler, where this tree has them
    if out=$(zpool get -H -o name,property,value rotational,scheduler \
        $POOL all-vdevs 2>&1); then
        rc=0
    else
        rc=1
    fi
    if [ "$rc" -eq 0 ]; then
        echo "vdev properties (name property value):" >> "$dir/layout.txt"
        echo "$out" >> "$dir/layout.txt"
        for d in "${DEVS[@]}"; do
            grep -qE "^[[:space:]]*(/dev/)?${d}[[:space:]]+rotational[[:space:]]+off" \
                <<< "$out" || bad=$((bad + 1))
            grep -qE "^[[:space:]]*(/dev/)?${d}[[:space:]]+rotational[[:space:]]+on" \
                <<< "$out" && offs=$((offs + 1))
        done
        [ "$offs" -eq 0 ] ||
            die "$ROWID: ZFS sees $offs rotating leaf vdevs (see $dir/layout.txt)"
        if [ "$bad" -ne 0 ]; then
            echo "note: rotational=off matched for $((w - bad)) of $w" \
                "leaves by name" >> "$dir/layout.txt"
        fi
    else
        echo "vdev properties n/a: $(echo "$out" | tr '\n' ' ' | cut -c1-200)" \
            >> "$dir/layout.txt"
    fi
    if [ "$rc" -eq 0 ]; then
        grep -E "[[:space:]]scheduler[[:space:]]" <<< "$out" |
            grep -vqE "[[:space:]]auto$" &&
            die "$ROWID: a scheduler property is not auto (see $dir/layout.txt)"
    fi
    {
        echo "tunables (as loaded; zfs_arc_max set only if capped: $ARC_CAP):"
        for k in zfs_vdev_aggregation_limit zfs_vdev_aggregation_limit_non_rotating \
            zfs_vdev_read_gap_limit zfs_vdev_write_gap_limit \
            zfs_vdev_max_active zfs_vdev_async_read_max_active \
            zfs_vdev_async_read_min_active zfs_vdev_sync_read_max_active \
            zfs_vdev_sync_read_min_active zfs_prefetch_disable \
            zfs_arc_max zfs_arc_min zfs_dirty_data_max zvol_threads \
            zvol_num_taskqs zvol_request_sync zvol_prefetch_bytes \
            zvol_volmode zvol_blk_mq_threads zvol_use_blk_mq \
            zio_taskq_batch_pct zio_taskq_batch_tpq zio_taskq_read \
            zio_taskq_write zfetch_max_distance zfetch_min_sec_reap \
            zfs_vdev_scheduler; do
            [ -r "$P/$k" ] && echo "$k=$(cat "$P/$k")"
        done
    } >> "$dir/layout.txt"
}

# set_scheduler SCHED DIR: the vdev property scheduler=SCHED on every leaf,
# then read back on every leaf; stops on a failed set or a mismatch.  DIR/
# scheduler.txt keeps what was set and what each leaf read back, and the
# pool-wide listing, for the report.
set_scheduler() {
    local s=$1 dir=$2 d got bad=0
    echo "set scheduler=$s on the ${#DEVS[@]} leaves of $POOL" \
        >> "$dir/scheduler.txt"
    for d in "${DEVS[@]}"; do
        zpool set scheduler="$s" $POOL "$d" ||
            die "$ROWID: zpool set scheduler=$s $d"
    done
    for d in "${DEVS[@]}"; do
        got=$(zpool get -H -o value scheduler $POOL "$d") ||
            die "$ROWID: zpool get scheduler $d"
        echo "leaf $d scheduler $got" >> "$dir/scheduler.txt"
        [ "$got" = "$s" ] || bad=$((bad + 1))
    done
    {
        echo "listing:"
        zpool get -H -o name,property,value scheduler $POOL all-vdevs 2>&1
    } >> "$dir/scheduler.txt"
    [ "$bad" -eq 0 ] ||
        die "$ROWID: $bad leaves do not read back scheduler=$s (see $dir/scheduler.txt)"
    echo "all ${#DEVS[@]} leaves read back $s" >> "$dir/scheduler.txt"
}

# prewrite DIR: the whole zvol, once, 1M direct sequential writes; the
# pool's allocation recorded and checked.
prewrite() {
    local dir=$1 t0 t1 alloc used lused exp
    t0=$(date +%s)
    fio --name=pre --filename="$ZVDEV" --rw=write --bs=1M \
        --size="${VOL_G}G" --ioengine=libaio --iodepth=8 --direct=1 \
        --numjobs=1 --end_fsync=1 --output-format=json \
        --output="$dir/prewrite.json" > "$dir/prewrite.log" 2>&1 ||
        die "$ROWID: prewrite, see $dir/prewrite.log"
    t1=$(date +%s)
    zpool sync $POOL
    sleep 1
    alloc=$(zpool list -Hp -o allocated $POOL)
    used=$(zfs get -Hp -o value used $POOL/zv)
    lused=$(zfs get -Hp -o value logicalused $POOL/zv)
    exp=$(($(alloc_mib "$W" "$VB") * 1048576))
    {
        echo "prewrite_s $((t1 - t0))"
        echo "allocated $alloc used $used logicalused $lused" \
            "expected_asize $exp"
        echo "MemAvailable_kB_after_prewrite $(meminfo_kb MemAvailable)"
    } > "$dir/pool.txt"
    [ "$alloc" -ge $((exp * 95 / 100)) ] ||
        die "$ROWID: the pool allocated $alloc B after the prewrite," \
            "expected about $exp: the zvol is not fully written"
    [ "$alloc" -le $((exp * 125 / 100)) ] ||
        die "$ROWID: the pool allocated $alloc B after the prewrite," \
            "expected about $exp"
}

# stats_snap DIR N: the counters at one end of the window.
stats_snap() {
    local dir=$1 n=$2 d s
    {
        echo "== $n $(date +%s.%N)"
        grep '^cpu' /proc/stat
    } >> "$dir/read.cpu"
    {
        echo "== $n $(date +%s.%N)"
        for d in "${DEVS[@]}"; do
            s=$(cat "$SYS/block/$d/stat")
            echo "dev $d $s"
        done
    } >> "$dir/read.dev"
    if [ -n "$ZD" ]; then
        {
            echo "== $n $(date +%s.%N)"
            echo "dev $ZD $(cat "$SYS/block/$ZD/stat")"
        } >> "$dir/read.zd"
    fi
    zpool iostat -r -H -p $POOL > "$dir/read.iostat.$n" 2>&1
}

# readrow DIR: RT s measured after RAMP s of ramp, the counters over a
# window from 1 s after the ramp to 1 s before the end.  With PERFDATA set
# (the perf capture) one perf record of PERF_S s starts 3 s after the ramp
# and the counters are not taken.
readrow() {
    local dir=$1 fpid rc
    zpool sync $POOL
    sleep "$SETTLE"
    fio --name=rd --filename="$ZVDEV" --rw=read --bs=1M --ioengine=libaio \
        --direct=1 --numjobs=4 --iodepth=8 --size=$QSZ \
        --offset_increment=$QSZ --time_based --runtime="$RT" \
        --ramp_time="$RAMP" --group_reporting --clat_percentiles=1 \
        --percentile_list=50:99:99.9 --output-format=json \
        --output="$dir/read.json" > "$dir/read.fio.log" 2>&1 &
    fpid=$!
    if [ -n "${PERFDATA:-}" ]; then
        sleep $((RAMP + 3))
        perf record -a -g -F 499 -q -o "$PERFDATA" -- sleep "$PERF_S" \
            > "$dir/perf.rec.log" 2>&1 ||
            log "row $ROWID: perf record failed, see $dir/perf.rec.log"
        # TASK-1208-LCK2: the symbols of the modules while they are loaded,
        # for perf report --kallsyms once the visit has unloaded them.
        cat "$PROCFS/kallsyms" > "$dir/kallsyms.txt"
        cat "$PROCFS/modules" > "$dir/modules.txt"
    else
        sleep $((RAMP + 1))
        stats_snap "$dir" 0
        sleep $((RT - 2))
        stats_snap "$dir" 1
        echo "window $((RT - 2))" > "$dir/read.window"
    fi
    wait "$fpid"
    rc=$?
    log "row $ROWID rc=$rc"
    [ "$rc" -eq 0 ] || die "fio $ROWID rc=$rc, see $dir/read.fio.log"
}

# dorow W VB DIR SCHED: one visit, complete: the prewrite with every leaf
# auto, then the row's scheduler on every leaf, then the read.  PERFDATA as
# above.
dorow() {
    W=$1
    VB=$2
    visit_begin "$W" "$VB" "$3" "$4"
    prewrite "$3"
    set_scheduler "$4" "$3"
    readrow "$3"
    visit_end
}

# ------------------------------------------------------- passes, rules

# pass_plan NAME [ROW ...]: the visits of a pass, one row per line.
pass_plan() {
    local name=$1 idx rows k r i out a x w v s
    shift
    case $name in
    W1) echo "w3-32K-auto"; echo "w11-32K-on"; return 0 ;;
    P[1-9]) idx=${name#P} ;;
    *) die "unknown pass $name (W1, P1 to P9)" ;;
    esac
    out=()
    for x in $ROWS; do
        IFS=: read -r w v s <<< "$x"
        out+=("$(rowid "$w" "$v" "$s")")
    done
    if [ $# -gt 0 ]; then
        for x in "$@"; do
            case " ${out[*]} " in *" $x "*) ;; *) die "unknown row $x" ;; esac
        done
        out=("$@")
    fi
    if [ $((idx % 2)) -eq 0 ]; then
        rows=()
        for ((i = ${#out[@]} - 1; i >= 0; i--)); do rows+=("${out[$i]}"); done
    else
        rows=("${out[@]}")
    fi
    k=${#rows[@]}
    r=$(((idx - 1) % k))
    for ((i = 0; i < k; i++)); do
        a=${rows[$(((i + r) % k))]}
        echo "$a"
    done
}

# rowparts ROWID: "W VB SCHED".
rowparts() {
    [[ $1 =~ ^w([0-9]+)-([0-9]+K)-([a-z]+)$ ]] || die "bad row $1"
    case " $SCHEDS " in
    *" ${BASH_REMATCH[3]} "*) ;;
    *) die "bad row $1: scheduler ${BASH_REMATCH[3]} is not one of: $SCHEDS" ;;
    esac
    echo "${BASH_REMATCH[1]} ${BASH_REMATCH[2]} ${BASH_REMATCH[3]}"
}

onepass() {    # onepass NAME [ROW ...]
    local pn=$1 r w v s plan
    shift
    [ -e "$L/raw/$pn" ] && die "pass $pn exists already"
    hardstop "$STOP_PAD" || die "pass $pn: now + $STOP_PAD s is after" \
        "$STOP_UTC Z"
    plan=$(pass_plan "$pn" "$@") || exit 1
    mkdir -p "$L/raw/$pn" || die "mkdir"
    echo "$plan" > "$L/raw/$pn/order.txt"
    now > "$L/raw/$pn/t0"
    log "pass $pn start"
    for r in $plan; do
        read -r w v s <<< "$(rowparts "$r")"
        log "pass $pn row $r"
        dorow "$w" "$v" "$L/raw/$pn/$r" "$s"
    done
    now > "$L/raw/$pn/t1"
    log "pass $pn done"
}

# anchor: the epoch the time rule's day hangs on: the warm-up's start, else
# P1's, else now.
anchor() {
    if [ -e "$L/raw/W1/t0" ]; then cat "$L/raw/W1/t0"
    elif [ -e "$L/raw/P1/t0" ]; then cat "$L/raw/P1/t0"
    else now; fi
}

# next_utc HH:MM EPOCH: the first HH:MM UTC strictly after EPOCH.
next_utc() {
    local day d
    day=$(date -u -d "@$2" +%F)
    d=$(date -u -d "$day $1:00" +%s)
    [ "$d" -gt "$2" ] || d=$(date -u -d "$day + 1 day $1:00" +%s)
    echo "$d"
}

# hardstop PAD: succeeds if now + PAD s is not after STOP_UTC, the first
# STOP_UTC at or after the limit.
hardstop() {
    local a lim stop day
    a=$(anchor)
    lim=$(next_utc "$LIMIT_UTC" "$a")
    day=$(date -u -d "@$lim" +%F)
    stop=$(date -u -d "$day $STOP_UTC:00" +%s)
    [ "$stop" -ge "$lim" ] || stop=$(date -u -d "$day + 1 day $STOP_UTC:00" +%s)
    [ $(($(now) + $1)) -le "$stop" ]
}

# timerule NAME: the time rule before pass NAME: projected end = now + the
# mean duration of the passes done (PASS_EST before one has run) + PASS_PAD
# s; if it is after LIMIT_UTC, run neither this pass nor the later ones.
timerule() {
    local pn=$1 t0 t1 d sum=0 cnt=0 mean nw proj lim f a src
    [[ $pn =~ ^P[1-9]$ ]] || die "timerule is for P1 to P9"
    for f in "$L"/raw/P[0-9]; do
        [ -e "$f/t1" ] || continue
        t0=$(cat "$f/t0")
        t1=$(cat "$f/t1")
        d=$((t1 - t0))
        sum=$((sum + d))
        cnt=$((cnt + 1))
    done
    if [ "$cnt" -ge 1 ]; then
        mean=$((sum / cnt))
        src="mean"
    else
        mean=$PASS_EST
        src="estimate"
    fi
    nw=$(now)
    proj=$((nw + mean + PASS_PAD))
    a=$(anchor)
    lim=$(next_utc "$LIMIT_UTC" "$a")
    mkdir -p "$L" || die "mkdir"
    {
        echo "$pn: $cnt passes done, $src $mean s; now $(date -u -d "@$nw" '+%F %T')Z;" \
            "projected end $(date -u -d "@$proj" '+%F %T')Z (now + $src +" \
            "$PASS_PAD s); limit $(date -u -d "@$lim" '+%F %T')Z: $(
                if [ "$proj" -gt "$lim" ]; then
                    echo "after the limit, DROP $pn and the later passes"
                else echo "within the limit, RUN $pn"; fi)"
    } | tee -a "$L/time-rule.txt"
    [ "$proj" -le "$lim" ] || return 3
}

# ------------------------------------------------------ perf, probes

# perfprobe: can the perf capture work here?  1 s of perf record -a -g on the
# idle VM and a look at the report: at least one symbol resolved with a
# [k] mark.  Prints the reason and returns 4 if not.  Installs nothing.
perfprobe() {
    local d out n
    command -v perf > /dev/null || { echo "no perf command"; return 4; }
    d=$(mktemp -d "${T}/probe.XXXXXX") || { echo "no scratch dir"; return 4; }
    if ! perf record -a -g -F 499 -q -o "$d/p.data" -- sleep 1 \
        > "$d/rec.log" 2>&1; then
        echo "perf record failed: $(tr '\n' ' ' < "$d/rec.log" | cut -c1-300)"
        rm -rf "$d"
        return 4
    fi
    out=$(perf report -i "$d/p.data" --no-children --sort symbol --stdio \
        -g none 2> "$d/rep.err" | grep -v '^#' | grep -v '^$' | head -30)
    rm -rf "$d"
    n=$(grep -cE '^[[:space:]]*[0-9.]+%[[:space:]]+\[k\][[:space:]]+[A-Za-z_]' \
        <<< "$out")
    if [ "$n" -lt 1 ]; then
        echo "perf report has no resolved kernel symbol (kptr_restrict," \
            "no kallsyms?)"
        return 4
    fi
    echo "perf capture possible: $n resolved kernel symbols in the top 30" \
        "of 1 s"
}

# perf_run: AFTER the last pass: the four perf captures, in pairs by width
# (so that a hard stop in the middle leaves whole pairs).
perf_run() {
    local reason r w v s dat dir
    reason=$(perfprobe) || { echo "perf skipped: $reason"
        log "perf skipped: $reason"; return 4; }
    hardstop "$STOP_PAD" || die "perf: now + $STOP_PAD s is after $STOP_UTC Z"
    for r in w3-32K-on w3-32K-auto w11-32K-on w11-32K-auto; do
        hardstop "$STOP_PAD" || {
            log "perf: now + $STOP_PAD s is after $STOP_UTC Z, $r and the" \
                "later captures are not run"
            break; }
        read -r w v s <<< "$(rowparts "$r")"
        dir=$L/perf/$r
        rm -rf "$dir"
        mkdir -p "$dir" || die "mkdir"
        dat=$T/perf-$r.data
        log "perf $r"
        PERFDATA=$dat dorow "$w" "$v" "$dir" "$s"
        if [ ! -s "$dat" ]; then
            log "perf $r: no capture (see $dir/perf.rec.log)"
            continue
        fi
        perf report -i "$dat" --no-children --sort symbol --stdio -g none \
            2> "$dir/perf.report.err" | grep -v '^#' | grep -v '^$' |
            head -30 > "$dir/perf-top30.txt"
        log "perf $r: processed $(du -h "$dat" | cut -f1)"
        # TASK-1208-LCK2 keeps the capture for the call-chain analysis.
        mv "$dat" "$dir/perf.data" || die "mv $dat"
    done
    log "perf done"
}

# smoke: two rows, one per scheduler, at RAMP 1, RT 4, complete.
smoke() {
    local RAMP=1 RT=4 r w v s dir n
    for r in w11-32K-on w3-32K-auto; do
        read -r w v s <<< "$(rowparts "$r")"
        dir=$L/smoke/$r
        rm -rf "$dir"
        mkdir -p "$dir" || die "mkdir"
        log "smoke $r"
        dorow "$w" "$v" "$dir" "$s"
        n=$(awk '/^== 0/ {s = 1} /^== 1/ {s = 2} /^dev / {
            if (s == 1) a += $3; else if (s == 2) b += $3 }
            END { print b - a }' "$dir/read.dev")
        echo "$r: $(grep -o '"bw_bytes"[^,]*' "$dir/read.json" | head -1)" \
            "device read I/Os in the window $n, pool $(sed -n 2p \
            "$dir/pool.txt")"
    done
    log "smoke done"
}

# checkrows [W:VB ...]: each geometry up to the zvol, no prewrite, no read,
# and scheduler=on then auto set and read back on every leaf.
checkrows() {
    local x w v dir
    if [ $# -eq 0 ]; then set -- $GEOMS; fi
    for x in "$@"; do
        [[ $x =~ ^[0-9]+:[0-9]+K$ ]] || die "bad row $x (W:VB)"
        case " $GEOMS " in *" $x "*) ;; *) die "$x is not a row" ;; esac
    done
    for x in "$@"; do
        w=${x%%:*}
        v=${x#*:}
        dir=$L/check/$(rowid "$w" "$v")
        rm -rf "$dir"
        log "check $(rowid "$w" "$v")"
        visit_begin "$w" "$v" "$dir"
        set_scheduler on "$dir"
        set_scheduler auto "$dir"
        visit_end
    done
    log "check done"
}

teardown() {
    use_tree
    visit_end
    rm -f "$T/cur-arm"
    log "teardown done"
}

case ${1:-} in
plan) plan; exit ;;
esac

# fio uses a job name that names an existing path as its file name, so
# run from an empty directory.
mkdir -p "$T/cwd" || die "mkdir $T/cwd"
cd "$T/cwd" || die "cd $T/cwd"
mkdir -p "$L" || die "mkdir $L"

need_setup() {
    [ -f "$T/setup.env" ] || die "no setup"
    # shellcheck disable=SC1091
    . "$T/setup.env"
    use_tree
}

case ${1:-} in
setup) setup ;;
quiet) [ $# -eq 2 ] || die "usage: quiet SECONDS"
    quiet "$2" ;;
check) need_setup
    shift
    checkrows "$@" ;;
smoke) need_setup
    smoke ;;
perfprobe) perfprobe; exit ;;
perf) need_setup
    perf_run; exit ;;
pass) [ $# -ge 2 ] || die "usage: pass NAME [ROW ...]"
    need_setup
    shift
    onepass "$@" ;;
timerule) [ $# -eq 2 ] || die "usage: timerule NAME"
    timerule "$2" ;;
teardown) teardown ;;
*) die "usage: plan | setup | check [W:VB ...] | quiet SECONDS | smoke |" \
    "perfprobe | pass NAME [ROW ...] | timerule NAME | perf | teardown" ;;
esac
