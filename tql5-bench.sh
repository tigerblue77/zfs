#!/bin/bash
# TASK-1130-TQL5 driver: the SPL taskq settings that might keep the s32
# gain of TASK-1129-TQL4 without a loss elsewhere, and the tq_lock leads.
# Two release trees: $T/master, and $T/tql, master plus the SPL change that
# does less wake-up work under tq_lock.  An arm is a tree and a setting,
# switched by exporting the pool, reloading the spl and zfs modules,
# writing the parameters and importing the pool again, so that the pool's
# taskqs are created with them (zfs.4: "Set value only applies to pools
# imported/created after that"):
#   tpq16 tpq8        master, zio_taskq_write_tpq 16 (default), 8
#   pct40             master, zio_taskq_batch_pct=40
#   fx1x12 fx1x16     master, zio_taskq_write="fixed,1,N null scale null":
#                     one write issue taskq of 12 or 16 threads, every
#                     other taskq at its default
#   tql               the tql tree, defaults
#   bind1             master, spl_taskq_thread_bind=1 (written after the
#                     load, before the import: each new taskq thread is
#                     bound to the next CPU)
# At each import the driver checks the write issue taskqs and their
# threads_max against spa_taskqs_init()'s formula (and, on bind1, that
# every write issue thread is bound to one CPU) and stops if they differ.
# The pool is one brd RAM disk, so no row writes to the VM disk.
# Throughput passes and lock passes are separate: a lock pass records
# every lock:contention_begin and lock:contention_end event with its
# kernel call chain (16 frames), which slows the rows, so its fio results
# are not used.  A lock pass keeps a copy of /proc/kallsyms per arm and
# turns each arm's captures into tables before it switches to the next
# arm, while the arm's own modules are loaded: perf script names module
# frames from kallsyms, and the arms' spl.ko are different binaries.
#
#   tql5-bench.sh setup             load master's modules (tpq16), create
#                                   the brd disk, the pool and its files
#   tql5-bench.sh check ARMS        switch to each arm of ARMS in turn and
#                                   check it, no row (layout.txt under
#                                   $L/check/<arm>)
#   tql5-bench.sh quiet SECONDS     CPU idle, iowait, steal and load1 over
#                                   SECONDS, pool imported, nothing running
#   tql5-bench.sh pass NAME ROWS ARMS
#                                   one throughput pass: for each arm of
#                                   ARMS in that order, the rows of ROWS,
#                                   RT s measured with their CPU window
#   tql5-bench.sh lock NAME ROWS ARMS
#                                   one lock pass: the same rows, each
#                                   with one LOCK_S s capture in $T/perf;
#                                   after an arm's rows, its captures
#                                   become <row>.agg.md/.agg.tsv
#                                   (tql5-lock.py agg) and are deleted
#   tql5-bench.sh process           any capture left in $T/perf, largest
#                                   first, PROC_JOBS at a time, with its
#                                   arm's saved kallsyms
#   tql5-bench.sh teardown          destroy the pool, unload the modules
#                                   and brd
#
# Rows, J = the number of fio jobs (RAMP s of fio ramp first):
#   sJ   4K random O_SYNC writes, one 32M file per job (tqlp/sw)
#   wJ   128K sequential buffered writes, lz4, half-compressible data
#        (tqlp/w).  J >= 2: one WMB file per job (WMB = 1024 / JOBS_MAX
#        MiB, at least 32).  J = 1: one WB_MB file, b.0.0, so that one
#        writer, like JOBS_MAX writers, comes back to a block only after
#        1 GiB, more than zfs_dirty_data_max: never twice in one txg
#   wiJ  wJ with spa_asize_inflation=4 for the row (24 again after it)
set -u

T=/var/tmp/task-1130-tql5
L=/var/log/task-1130-tql5
SPLP=/sys/module/spl/parameters
P=/sys/module/zfs/parameters
POOL=tqlp
DEV=/dev/ram0
RAMP=${RAMP:-5}
RT=${RT:-20}
LOCK_S=${LOCK_S:-10}
BRD_KB=${BRD_KB:-8388608}       # 8 GiB
JOBS_MAX=${JOBS_MAX:-$(nproc)}
WMB=$((1024 / JOBS_MAX))
[ "$WMB" -ge 32 ] || WMB=32
WB_MB=${WB_MB:-1024}
ARC_MAX=$((1 << 30))
DIRTY_MAX=$((256 << 20))
INFL_LOW=4
ARMS_ALL="tpq16 tpq8 pct40 fx1x12 fx1x16 tql bind1"
WRITE_ROW="sync null scale null"
PATH_BASE=$PATH
KIT=$(cd "$(dirname "$0")" && pwd)

die() {
    echo "tql5-bench: $*" >&2
    echo "$(date -u +%H:%M:%S) error: $*" >> "$L/driver.log" 2> /dev/null
    exit 1
}
log() { echo "$(date -u +%H:%M:%S) $*" | tee -a "$L/driver.log"; }

# use_tree ARM: the tree whose modules, zpool and zfs ARM uses.
use_tree() {
    case $1 in tql) Z=$T/tql ;; *) Z=$T/master ;; esac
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

# setspl NAME VALUE: the same for an spl parameter.
setspl() {
    printf '%s' "$2" > "$SPLP/$1" || die "$1"
    [ "$(cat "$SPLP/$1")" = "$2" ] ||
        die "$1 reads '$(cat "$SPLP/$1")', not '$2'"
}

# load_arm ARM: unload whatever ZFS modules are loaded, load ARM's tree's,
# check that spl and zfs are the ones it built, set the ARC and dirty
# data limits and ARM's taskq parameters, before any pool is imported.
load_arm() {
    local m want got tpq=16 pct=80 row=$WRITE_ROW bind=0
    case $1 in
    tpq*) tpq=${1#tpq} ;;
    pct40) pct=40 ;;
    fx1x12) row="fixed,1,12 null scale null" ;;
    fx1x16) row="fixed,1,16 null scale null" ;;
    bind1) bind=1 ;;
    esac
    use_tree "$1"
    if lsmod | grep -qE '^(zfs|spl) '; then
        "$Z/scripts/zfs.sh" -u || die "unload"
    fi
    "$Z/scripts/zfs.sh" || die "load"
    [ "$(cat $SPLP/spl_taskq_thread_dynamic)" = 1 ] ||
        die "spl_taskq_thread_dynamic is not 1"
    for m in spl zfs; do
        want=$(modinfo -F srcversion "$Z/module/$m.ko")
        got=$(cat /sys/module/$m/srcversion)
        if [ -z "$want" ] || [ "$want" != "$got" ]; then
            die "$m srcversion $got loaded, $Z built $want"
        fi
    done
    setparam zfs_arc_max $ARC_MAX
    setparam zfs_dirty_data_max $DIRTY_MAX
    setparam zio_taskq_write_tpq "$tpq"
    setparam zio_taskq_batch_pct "$pct"
    setparam zio_taskq_write "$row"
    setspl spl_taskq_thread_bind "$bind"
    echo "$1" > "$T/cur-arm"
}

# expect_wr_iss: "COUNT THREADS", the write issue taskqs that
# spa_taskqs_init() creates for the loaded module's parameters and the
# online CPUs (boot_ncpus on Linux), and the threads_max of each: "fixed,N,M"
# is N x M; "sync" (ZTI_MODE_SYNC) is computed below, with threads as a
# share of the CPUs (TASKQ_THREADS_CPU_PCT) and spa_alloc_count as in
# spa_add().
expect_wr_iss() {
    local n pct tpq na cpa thr cnt alloc val iss
    iss=$(cut -d' ' -f1 < $P/zio_taskq_write)
    if [[ $iss =~ ^fixed,([0-9]+),([0-9]+)$ ]]; then
        echo "${BASH_REMATCH[1]} ${BASH_REMATCH[2]}"
        return
    fi
    [ "$iss" = sync ] || die "zio_taskq_write issue mode $iss not handled"
    n=$(getconf _NPROCESSORS_ONLN)
    pct=$(cat $P/zio_taskq_batch_pct)
    tpq=$(cat $P/zio_taskq_write_tpq)
    na=$(cat $P/spa_num_allocators)
    cpa=$(cat $P/spa_cpus_per_allocator)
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

# wr_iss_check FILE: the imported pool's write issue taskqs, from the
# per-taskq kstats, against expect_wr_iss, and the high-priority ones
# against zio_taskq_write's second field; appended to FILE.  Then the
# write issue threads that exist and how many are bound to one CPU: all
# of them under spl_taskq_thread_bind=1, none otherwise.
wr_iss_check() {
    local ecnt ethr cnt ths k ish nth nb hn ht pid comm cpus
    read -r ecnt ethr <<< "$(expect_wr_iss)"
    cnt=0
    ths=""
    for k in /proc/spl/kstat/taskq/z_wr_iss*; do
        [ -e "$k" ] || continue
        [[ ${k##*/} =~ ^z_wr_iss(_[0-9]+)?\.[0-9]+$ ]] || continue
        cnt=$((cnt + 1))
        ths="$ths $(awk '$1 == "threads_max" {print $3}' "$k")"
    done
    echo "wr_iss taskqs $cnt (expected $ecnt) threads_max$ths" \
        "(expected $ethr each)" >> "$1"
    [ "$cnt" -eq "$ecnt" ] ||
        die "$cnt write issue taskqs, expected $ecnt (see $1)"
    for k in $ths; do
        [ "$k" -eq "$ethr" ] ||
            die "write issue threads_max $k, expected $ethr (see $1)"
    done
    ish=$(cut -d' ' -f2 < $P/zio_taskq_write)
    cnt=0
    ths=""
    for k in /proc/spl/kstat/taskq/z_wr_iss_h*; do
        [ -e "$k" ] || continue
        cnt=$((cnt + 1))
        ths="$ths $(awk '$1 == "threads_max" {print $3}' "$k")"
    done
    echo "wr_iss_h taskqs $cnt threads_max$ths (zio_taskq_write" \
        "high-priority issue: $ish)" >> "$1"
    if [[ $ish =~ ^fixed,([0-9]+),([0-9]+)$ ]]; then
        hn=${BASH_REMATCH[1]}
        ht=${BASH_REMATCH[2]}
        [ "$cnt" -eq "$hn" ] ||
            die "$cnt high-priority write issue taskqs, expected $hn (see $1)"
        for k in $ths; do
            [ "$k" -eq "$ht" ] ||
                die "high-priority threads_max $k, expected $ht (see $1)"
        done
    else
        [ "$cnt" -eq 0 ] || die "high-priority write issue taskq (see $1)"
    fi
    nth=0
    nb=0
    while read -r pid comm; do
        [[ $comm =~ ^z_wr_iss(_[0-9]+)?$ ]] || continue
        cpus=$(awk '$1 == "Cpus_allowed_list:" {print $2}' \
            "/proc/$pid/status" 2> /dev/null) || continue
        [ -n "$cpus" ] || continue
        nth=$((nth + 1))
        [[ $cpus =~ ^[0-9]+$ ]] && nb=$((nb + 1))
    done < <(ps -eo pid=,comm=)
    k=$(cat $SPLP/spl_taskq_thread_bind)
    echo "wr_iss threads $nth, bound to one CPU $nb" \
        "(spl_taskq_thread_bind $k)" >> "$1"
    [ "$nth" -ge 1 ] || die "no write issue thread (see $1)"
    if [ "$k" = 1 ]; then
        [ "$nb" -eq "$nth" ] || die "unbound write issue threads (see $1)"
    else
        [ "$nb" -eq 0 ] || die "bound write issue threads (see $1)"
    fi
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
    mkdir -p "$T/perf" "$L" || die "mkdir"
    [ -e "$DEV" ] && die "$DEV exists already"
    lsmod | grep -q '^brd ' && die "brd is loaded already"
    load_arm tpq16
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
    # cr and ur are read by no row; with them the pool holds what
    # TASK-1120-TQL2's did, plus b.0.0.
    layfile /$POOL/cr c 256M 1 --refill_buffers
    layfile /$POOL/ur u 512M 1 --refill_buffers
    layfile /$POOL/sw s 32M "$JOBS_MAX" --refill_buffers
    layfile /$POOL/w w "${WMB}M" "$JOBS_MAX" \
        --buffer_compress_percentage=50 --refill_buffers
    layfile /$POOL/w b "${WB_MB}M" 1 \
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
    cat /$POOL/sw/s.* /$POOL/w/w.* /$POOL/w/b.0.0 > /dev/null ||
        die "prime"
}

# arm NAME: export the pool, load the modules with NAME's setting, import
# the pool again, check its write issue taskqs.
arm() {
    local k
    zpool export $POOL || die "export"
    load_arm "$1"
    zpool import -d "$DEV" $POOL || die "import"
    prime
    {
        echo "arm $1 tree $Z"
        echo "spl srcversion $(cat /sys/module/spl/srcversion)"
        echo "zfs srcversion $(cat /sys/module/zfs/srcversion)"
        echo "nproc $(nproc)"
        echo "numa nodes $(lscpu | awk -F: '/^NUMA node\(s\)/ {
            gsub(/ /, "", $2); print $2}')"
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
                /sys/module/$k/notes/.note.gnu.build-id | od -An -tx1 |
                tr -d ' \n')"
        done
        echo "brd $(cat /sys/block/ram0/size) sectors"
        echo "cpuidle driver" \
            "$(cat /sys/devices/system/cpu/cpuidle/current_driver 2>&1)" \
            "governor" \
            "$(cat /sys/devices/system/cpu/cpuidle/current_governor 2>&1)"
        cat "$T/setup.env"
        for k in /proc/spl/kstat/taskq/z_*; do
            [ -e "$k" ] || continue
            printf 'taskq %s threads_max %s\n' "${k##*/}" \
                "$(awk '$1 == "threads_max" {print $3}' "$k")"
        done
        # shellcheck disable=SC2009
        ps -eo comm= | grep -E '^z_wr_(iss|int)' | sort | uniq -c |
            awk '{print "threads named", $2, $1}'
    } > "$ADIR/layout.txt"
    wr_iss_check "$ADIR/layout.txt"
    cp /proc/spl/kstat/taskq/summary "$ADIR/taskq-summary.txt" 2> /dev/null
    sleep 5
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
        echo "arm $(cat "$T/cur-arm")"
        awk 'NR > 2 {print "dmu_tx", $1, $3}' /proc/spl/kstat/zfs/dmu_tx
        awk 'NR > 2 && NF == 4 {print "txa", $1 $2, $4}' \
            /proc/spl/kstat/zfs/$POOL/dmu_tx_assign 2> /dev/null
        awk 'NR > 2 && $1 ~ /^(demand_data_(hits|misses)|size|c)$/ {
            print "arc", $1, $3}' /proc/spl/kstat/zfs/arcstats
        for f in /proc/spl/kstat/taskq/z_*; do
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
    s*) echo "--name=s --directory=/$POOL/sw --rw=randwrite --bs=4k" \
        "--size=32M --numjobs=$j --sync=1 --norandommap --randrepeat=0" ;;
    w*) if [ "$j" -eq 1 ]; then
            echo "--name=b --directory=/$POOL/w --rw=write --bs=128k" \
                "--size=${WB_MB}M --numjobs=1" \
                "--buffer_compress_percentage=50 --refill_buffers"
        else
            echo "--name=w --directory=/$POOL/w --rw=write --bs=128k" \
                "--size=${WMB}M --numjobs=$j" \
                "--buffer_compress_percentage=50 --refill_buffers"
        fi ;;
    *) die "unknown row $1" ;;
    esac
}

# capture DATA LOG: LOCK_S s of contention events with kernel call chains.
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

# row NAME DIR PASS ARM MODE: one row.  MODE pass: RT s measured, with
# the CPU window from 1 s after the ramp to 1 s before the end.  MODE
# lock: one capture 2 s after the ramp, the fio results not used.
row() {
    local name=$1 dir=$2 pn=$3 a=$4 mode=$5 fpid rc rt=$RT infl=24
    # Let the previous row's txgs end first.
    zpool sync $POOL
    sleep 2
    case $name in wi*) infl=$INFL_LOW ;; esac
    echo "$infl" > $P/spa_asize_inflation || die "spa_asize_inflation"
    snap "$dir/$name.snap0"
    [ "$mode" = lock ] && rt=$((LOCK_S + 8))
    # shellcheck disable=SC2046
    fio --time_based --runtime="$rt" --ramp_time="$RAMP" --ioengine=psync \
        --group_reporting --lat_percentiles=1 --percentile_list=50:99:99.9 \
        $(fio_args "$name") \
        --output-format=json --output="$dir/$name.json" \
        > "$dir/$name.fio.log" 2>&1 &
    fpid=$!
    if [ "$mode" = lock ]; then
        sleep $((RAMP + 2))
        capture "$T/perf/$pn-$a-$name.data" "$dir/$name.rec.log" ||
            log "row $name: perf record failed, see $dir/$name.rec.log"
    else
        sleep $((RAMP + 1))
        head -1 /proc/stat > "$dir/$name.cpu"
        sleep $((RT - 2))
        head -1 /proc/stat >> "$dir/$name.cpu"
        echo "window $((RT - 2))" >> "$dir/$name.cpu"
    fi
    wait "$fpid"
    rc=$?
    snap "$dir/$name.snap1"
    echo 24 > $P/spa_asize_inflation || die "spa_asize_inflation reset"
    log "row $name rc=$rc"
    [ "$rc" -eq 0 ] || die "fio $name rc=$rc, see $dir/$name.fio.log"
}

check_args() {     # check_args ROWS ARMS
    local x
    for x in $1; do
        [[ $x =~ ^(s|w|wi)[0-9]+$ ]] || die "unknown row $x"
        fio_args "$x" > /dev/null
    done
    for x in $2; do
        case " $ARMS_ALL " in *" $x "*) ;; *) die "unknown arm $x" ;; esac
    done
}

onepass() {    # onepass NAME "ROWS" "ARMS" MODE
    local pn=$1 a k
    check_args "$2" "$3"
    [ -e "$L/raw/$pn" ] && die "pass $pn exists already"
    mkdir -p "$L/raw/$pn" "$T/perf" || die "mkdir"
    echo "$3" > "$L/raw/$pn/order.txt"
    echo "$4" > "$L/raw/$pn/mode.txt"
    log "pass $pn start ($4)"
    for a in $3; do
        ADIR=$L/raw/$pn/$a
        mkdir -p "$ADIR"
        log "pass $pn arm $a"
        arm "$a"
        [ "$4" = lock ] && save_kallsyms "$pn" "$a"
        for k in $2; do
            row "$k" "$ADIR" "$pn" "$a" "$4"
        done
        [ "$4" = lock ] && process_arm "$pn" "$a"
    done
    log "pass $pn done"
}

# save_kallsyms PASS ARM: /proc/kallsyms with ARM's modules loaded, for
# perf script --kallsyms; it must hold spl's and zfs's symbols with their
# addresses.
save_kallsyms() {
    local k=$T/perf/$1-$2.kallsyms
    cat /proc/kallsyms > "$k" || die "kallsyms"
    awk '$3 == "taskq_thread" && $4 == "[spl]" && $1 !~ /^0+$/ {s = 1}
        $3 == "spa_taskq_dispatch" && $4 == "[zfs]" && $1 !~ /^0+$/ {z = 1}
        END {exit !(s && z)}' "$k" ||
        die "$k lacks spl or zfs symbols with addresses"
}

# process_arm PASS ARM: ARM's captures of PASS, all at once, while ARM's
# modules are still loaded; then its kallsyms copy goes too.
process_arm() {
    local pn=$1 a=$2
    set -- "$T/perf/$pn-$a-"*.data
    [ -e "$1" ] || die "no capture of $pn $a"
    log "process $pn $a: $# captures"
    # The capture names are the driver's own: no blank or quote in them.
    # shellcheck disable=SC2011
    ls -S "$@" | xargs -r -n 1 -P $# "$KIT/tql5-bench.sh" process1 ||
        die "process $pn $a: a capture failed (driver.log)"
    rm -f "$T/perf/$pn-$a.kallsyms"
}

# process1 DATA: one capture's tables, its module frames named from its
# arm's kallsyms copy, then the capture is deleted.
process1() {
    local f=$1 b pn a name dir t rc ks
    [ -f "$f" ] || die "no $f"
    b=$(basename "$f" .data)
    pn=${b%%-*}
    a=${b#*-}
    name=${a#*-}
    a=${a%%-*}
    dir=$L/raw/$pn/$a
    [ -d "$dir" ] || die "no $dir for $f"
    ks=$T/perf/$pn-$a.kallsyms
    [ -s "$ks" ] || die "no $ks for $f"
    t=$(date +%s)
    perf script -i "$f" --kallsyms="$ks" \
        -F comm,tid,cpu,time,event,trace,ip,sym,symoff \
        2> "$dir/$name.script.err" |
        python3 -I "$KIT/tql5-lock.py" agg "$(nproc)" \
        "$dir/$name.agg.md" "$dir/$name.agg.tsv"
    rc=("${PIPESTATUS[@]}")
    [ "${rc[1]}" -eq 0 ] || die "agg $f rc ${rc[1]} (perf script rc ${rc[0]})"
    [ "${rc[0]}" -eq 0 ] ||
        log "process $b: perf script rc ${rc[0]}, see $dir/$name.script.err"
    log "processed $b ($(du -h "$f" | cut -f1), $(($(date +%s) - t)) s)"
    rm -f "$f"
}

# process: the captures a lock pass left (a pass that stopped), largest
# first, PROC_JOBS at a time (default: one per 2 GiB of MemAvailable, at
# most 8 and at most nproc / 4), each deleted once its tables are written;
# then the kallsyms copies no capture needs.
process() {
    local jobs n k
    set -- "$T"/perf/*.data
    if [ ! -e "$1" ]; then
        log "process: no capture"
        return 0
    fi
    n=$#
    jobs=${PROC_JOBS:-}
    if [ -z "$jobs" ]; then
        jobs=$(awk '$1 == "MemAvailable:" {print int($2 / 2097152)}' \
            /proc/meminfo)
        [ "$jobs" -le 8 ] || jobs=8
        [ "$jobs" -le $(($(nproc) / 4)) ] || jobs=$(($(nproc) / 4))
        [ "$jobs" -ge 1 ] || jobs=1
    fi
    log "process: $n captures, $jobs at a time"
    # The capture names are the driver's own: no blank or quote in them.
    # shellcheck disable=SC2011
    ls -S "$@" | xargs -r -n 1 -P "$jobs" "$KIT/tql5-bench.sh" process1 ||
        die "process: a capture failed (driver.log); left in $T/perf"
    for k in "$T"/perf/*.kallsyms; do
        [ -e "$k" ] || continue
        set -- "${k%.kallsyms}"-*.data
        [ -e "$1" ] || rm -f "$k"
    done
    log "process done"
}

# checkarms ARMS: each arm in turn, no row.
checkarms() {
    local a
    check_args "" "$1"
    for a in $1; do
        ADIR=$L/check/$a
        mkdir -p "$ADIR" || die "mkdir"
        log "check arm $a"
        arm "$a"
    done
    log "check done"
}

teardown() {
    if [ -f "$T/cur-arm" ]; then use_tree "$(cat "$T/cur-arm")"
    else use_tree tpq16; fi
    zpool destroy $POOL
    "$Z/scripts/zfs.sh" -u
    modprobe -r brd
    rm -f "$T/cur-arm"
    log "teardown done"
}

# fio uses a job name that names an existing path as its file name, so
# run from an empty directory.
mkdir -p "$T/cwd" || die "mkdir $T/cwd"
cd "$T/cwd" || die "cd $T/cwd"

case ${1:-} in
setup) setup ;;
quiet) [ $# -eq 2 ] || die "usage: quiet SECONDS"
    mkdir -p "$L" || die "mkdir"
    quiet "$2" ;;
check) [ $# -eq 2 ] || die "usage: check ARMS"
    [ -f "$T/cur-arm" ] || die "no setup"
    use_tree "$(cat "$T/cur-arm")"
    # shellcheck disable=SC1091
    . "$T/setup.env"
    checkarms "$2" ;;
pass|lock) [ $# -eq 4 ] || die "usage: $1 NAME ROWS ARMS"
    [ -f "$T/cur-arm" ] || die "no setup"
    if [ "$1" = lock ]; then
        command -v perf > /dev/null || die "no perf"
    fi
    use_tree "$(cat "$T/cur-arm")"
    # setup's JOBS_MAX, WMB, WB_MB and BRD_KB
    # shellcheck disable=SC1091
    . "$T/setup.env"
    onepass "$2" "$3" "$4" "$1" ;;
process) mkdir -p "$L" || die "mkdir"
    process ;;
process1) [ $# -eq 2 ] || die "usage: process1 DATA"
    process1 "$2" ;;
teardown) teardown ;;
*) die "usage: setup | check ARMS | quiet SECONDS | pass NAME ROWS ARMS |" \
    "lock NAME ROWS ARMS | process | teardown" ;;
esac
