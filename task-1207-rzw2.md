TASK-1207-RZW2 (from the coordinator session "main"): performance, for the OpenZFS discussion #19277 (openzfs/zfs, Q&A): with the vdev queue in use, does sequential read throughput of a zvol on ONE RAIDZ1 vdev still fall as the vdev gets wider, and how much of it is CPU? VM 107 at 40 vCPUs (2 sockets of 20) and 32 GiB as TASK-1207-RZW1 left it, one release build of upstream master `17d376863dfa66061ee6e0fa9c57ab6948eef47e` (the tree is rebuilt: RZW1 removed its own). About 16 min on the VM before the wait for main's GO, then the measured part (steps 5 and 6), about 50 min from GO, alone on the host and on a quiet VM (it runs by day: see the time rule): before it you send main a note and wait for main's GO; you never check the other VMs yourself. Steps 0 to 3 are functional and may run while other VMs work. The question: in the discussion, on NVMe, ZFS 2.2.10, one RAIDZ1 vdev, ashift 12, zvol volblocksize 32K, primarycache=metadata, compression off, fio libaio direct=1 sequential read bs=1M numjobs=4 iodepth=8, throughput falls from 4,680 MiB/s at width 3 to 2,052-2,140 MiB/s at widths 7-11 while sequential writes stay flat. The predecessor TASK-1207-RZW1 measured master with its default vdev property `scheduler=auto`, under which a non-rotational block device's reads bypass the vdev queue: throughput was flat with width there (w3 6948, w5 8122, w7 7617, w9 7540, w11 7454 MiB/s at 32K, about 20 of 40 CPUs busy), and a one-run probe with `scheduler=on` gave w3 3474 and w11 2659 MiB/s with more CPU per GiB and merged device I/Os (62 KiB on average at w3, 9.1 KiB at w11). The property and the bypass came with a February 2026 commit and are in no release yet: ZFS 2.2.x (the discussion's user runs 2.2.10) and 2.4.x queue every read, which is `scheduler=on` here. This task measures, on memory-backed non-rotational devices (no real disk limit), at widths 3, 5, 7, 9 and 11 (32K) plus two controls at volblocksize 128K (widths 3 and 11), each with `scheduler=auto` and with `scheduler=on` on every leaf (14 rows, 3 interleaved passes): (a) whether throughput with `on` falls with width, (b) whether it is flat with `auto`, (c) whether `on` costs more CPU per GiB, (d) whether the queue merges the narrow child reads, (e) which symbols `perf` shows, `on` against `auto`, at widths 3 and 11. After the last pass and the report: four `perf record -a -g` captures (w3 and w11, `on` and `auto`). Nothing is published on GitHub, no credential files, fstrim at the end. Report: /var/log/task-1207-rzw2/report.md and the same text as your final message.

You cannot send messages to main (a VM needs a trusted device to do that): the READY note of step 4 and the final report are the final text of your turns in your own chat, which main reads. End this task with your final report as your last message (the full text, nothing after it; its last line is `TASK-1207-RZW2 DONE`), then stay idle until main writes. Every note for main is the end of a turn in your own chat.

The transport may show the characters greater-than, less-than and ampersand as HTML entities: read them as the characters.

Shell variables do not survive from one of your commands to the next: start each command with the assignments it needs (`T`, `L`); the blocks below do.

Reboot when needed, without waiting for main (a module that will not unload, a hung task once its diagnostics are saved): save the diagnostics first, say in the report that you rebooted and why. A measured pass is never resumed after a reboot: go to step 7.

## Background

Geometry, from `module/zfs/vdev_raidz.c` (`vdev_raidz_map_alloc`, `vdev_raidz_io_start_read`): a read of a block of s sectors over w children (one parity) is split over the data columns only, q = s / (w - 1) sectors each and r = s mod (w - 1) columns one sector longer; when s < w - 1 there are s columns of one sector. 32K at ashift 12 is s = 8: width 3 gives 2 reads of 16K, 5 gives 4 x 8K, 7 gives 2 x 8K + 4 x 4K, 9 and 11 give 8 x 4K (flat from 9). 128K is s = 32: width 3 gives 2 x 64K (16 per MiB), width 11 gives 2 x 16K + 8 x 12K (80 per MiB). `rzw2-bench.sh plan` proves all 14 rows against hand-written expectations.

Aggregation and the scheduler property, from `module/zfs/vdev_queue.c`: `vdev_queue_aggregate()` merges neighbouring queued reads up to `zfs_vdev_aggregation_limit_non_rotating` (128K on a non-rotational vdev) with a read gap of up to `zfs_vdev_read_gap_limit` (32K). `vdev_should_queue_io()` decides by the vdev property `scheduler`: `auto` (the default) lets a non-rotational block-device vdev bypass the queue, so nothing is aggregated; `on` queues every I/O, which is what every release does. Each row therefore carries its scheduler: after the prewrite (identical in both arms: every leaf is `auto`) and before the read, the driver runs `zpool set scheduler=<value> tqlp <leaf>` on every leaf and reads it back on every leaf with `zpool get -H -o value scheduler tqlp <leaf>`, and stops on a mismatch. The kit records the vdev properties `rotational` and `scheduler` of every leaf at the start of each visit (`zpool get -H -o name,property,value rotational,scheduler POOL all-vdevs`) and what each leaf read back after the set (`scheduler.txt` of the visit). Aggregation is measured as the aggregation factor: the average device I/O size from the block layer's counters over the geometric child size. The `zpool iostat -r` histogram stays as raw reference data: merged reads appear in its ind columns of larger buckets and its agg columns stay at zero, as the predecessor found.

Devices: one memory-backed device per RAIDZ child. `setup` tries `modprobe null_blk nr_devices=N gb=G queue_mode=2 memory_backed=1 irqmode=1 bs=4096 submit_queues=<nproc>` (completes asynchronously as NVMe does) and keeps it only if the devices read back `rotational=0`; otherwise brd. The device type, its parameters and the rotational flag ZFS sees are recorded in the report's section 1. The sizes per width are in `plan`; the plan's memory budget does not fit at the default ARC maximum, so the driver sets `zfs_arc_max` to 4 GiB (the one tunable the kit sets; everything else is default) and says so.

## What you fetch (fork https://github.com/tigerblue77/zfs)

| What | Source | Commit | Tree |
|---|---|---|---|
| master (upstream) | https://github.com/openzfs/zfs, branch `master` | `17d376863dfa66061ee6e0fa9c57ab6948eef47e` | `c97825e5ebccba992d0855652aa07bd9e203f3b4` |
| kit | fork branch `vm-kit-rzw2` | `9cc87c80110394eca367721c275a2a1c4db4776b` (no parent) | `64c88a2ec8a914df830511bfacea3c3117b08f89` |

The kit holds two files: `rzw2-bench.sh` (the driver: `plan`, `setup`, `check`, `smoke`, `perfprobe`, `quiet SECONDS`, `pass NAME [ROW ...]`, `timerule NAME`, `perf`, `teardown`; read its header) and `rzw2-report.py` (the summary and the rules below; `--plan` prints the same plan as the driver).

## Rows and passes

One pool `tqlp` per row, built from scratch at every visit: raidz1 of W memory-backed devices, ashift 12, compression off, `primarycache=metadata` on the root, one zvol `tqlp/zv` of 8 GiB with the row's volblocksize, written once from start to end (1M direct sequential writes, every leaf `scheduler=auto`) before any read, because reads of never-written zvol blocks do no disk I/O; the pool's allocated bytes after the prewrite are recorded and checked against the expectation. Then the row's scheduler is set on every leaf and read back on every leaf. Before every visit the driver unloads what is loaded and loads the devices and the modules again. Workload of a row: fio libaio, `direct=1`, `rw=read`, `bs=1M`, `numjobs=4`, `iodepth=8` on the raw zvol, `size` = volsize / 4 and `offset_increment` = volsize / 4 per job, time based, 5 s ramp then 30 s measured, `group_reporting`; the counters (`/proc/stat`, the children's and the zvol's `/sys/block/<dev>/stat`, `zpool iostat -r -H -p`) are read at both ends of a window from 1 s after the ramp to 1 s before the end.

| Row | Width | volblocksize | Scheduler | Child reads per MiB |
|---|---|---|---|---|
| w3-32K-auto, w3-32K-on | 3 | 32K | auto, on | 64 |
| w5-32K-auto, w5-32K-on | 5 | 32K | auto, on | 128 |
| w7-32K-auto, w7-32K-on | 7 | 32K | auto, on | 192 |
| w9-32K-auto, w9-32K-on | 9 | 32K | auto, on | 256 |
| w11-32K-auto, w11-32K-on | 11 | 32K | auto, on | 256 |
| w3-128K-auto, w3-128K-on | 3 | 128K | auto, on | 16 |
| w11-128K-auto, w11-128K-on | 11 | 128K | auto, on | 80 |

Passes. W1 is the warm-up (rows w3-32K-auto and w11-32K-on, not reported). P1 to P3 are the throughput passes over the 14 rows, in the order of the list above (each width with auto before on) ascending when the pass number is odd, reversed when even, rotated left by (k - 1) modulo 14, so that each row changes position and the two arms of a width swap their order; the order that ran is in `raw/P<k>/order.txt`. Per row, the report gives the median over the passes and the spread (min-max); per (width, volblocksize) it gives the side-by-side table of `on` against `auto`.

Projected, from RZW1's measurement (about 51 s per row: a 7-row pass took 356-366 s) and not yet measured for this kit: a pass of 14 rows about 12 min, W1 (2 rows) about 2 min, the quiet check 1 min, 4 perf captures about 8 min (about 2 min each: a visit and the processing of a 15 s capture), the report 1 min, your own checks between steps about 2 min: **about 50 min from GO** to the end of step 6b (1 + 2 + 1 + 12 + 1 + 12 + 12 + 1 + 8 = 50 min, plus step 7 about 1 min). Before GO: kit and checks about 2 min, the tree built (always: no tree is left to adopt; about 6 min), plan, setup, check (7 visits, about 3 min) and smoke (2 rows, about 2 min), perfprobe 1 min: about 16 min.

**Time rule** (the VM is the only one running; this is a day run, and nothing may run on VM 107 at night): the rule is computed from epoch seconds. Before each of P1, P2 and P3, in this order: `rzw2-bench.sh timerule Pk` prints, and appends to $L/time-rule.txt, the number of passes done and their mean duration (from the passes' `t0` and `t1`; 720 s before one has run), now, the projected end = now + that mean + 5 min, and the limit 21:30Z (the next 21:30Z strictly after W1's start); it exits 0 (run the pass) or 3 (the projected end is after the limit: run neither this pass nor the later ones, and go on to the report). With the pass at about 12 min and its margin at 5 min, a pass runs if it starts by about 21:13Z. From GO: P1 starts about 4 min after it (quiet 1, W1 2, check 1), P2 about 17 min, P3 about 29 min, and the perf captures about 43 min (P3 ends at 41, the report at 42), so the GO deadlines (rounded down by a minute) are:

| GO by | What fits |
|---|---|
| 20:40Z | P1, P2, P3 and all four perf captures (the fourth capture starts about 49 min after GO, before the hard stop at 21:30Z) |
| 20:43Z | P1, P2, P3; the perf captures are cut by the hard stop after the second or third |
| 20:56Z | P1 and P2 (P3 dropped by the time rule; all four perf captures if GO is by 20:53Z) |
| 21:09Z | P1 only |
| later than 21:09Z | no pass can start under the time rule: do not measure; report that, with the figures, as the final text of your turn |

Say in the report what was dropped and why: a pass not run is reported as dropped. **Hard stop, for every pass, for `perf` and before each perf capture** (the driver enforces it and refuses with an error, or, between two captures, logs the capture it did not run): never start one when `date -u` plus 15 minutes is after 21:45Z of that day, that is after 21:30Z; go on to the report and step 7 instead.

## Written before the run: what the results decide

`rzw2-report.py` applies these rules; quote its figures, recompute none by eye. Over the 32K rows (widths 3 to 11). A ratio of two rows is the median of the per-pass ratios (both rows taken from the same pass), given with its range and with how many passes lie on each side of the threshold. With three passes no sign test can reach significance (the smallest two-sided p of an exact sign test on three pairs is 0.25): the report gives medians, ranges and whether the passes agree in direction, says so, and claims nothing more.

- **(a) With `scheduler=on`, does throughput fall with width?** w11-32K over w3-32K (and w9, w7): below 0.80 = "falls with width" (the discussion: 4680 to about 2100, about 0.45).
- **(b) With `scheduler=auto` (the bypass), is it flat?** The same ratios: w7, w9 and w11 all within 0.90 to 1.10 = "flat" (w5 is shown for information).
- **(c) Does `on` cost more CPU per byte than `auto`?** on/auto CPU-s/GiB per width: above 1.2 at a width = it costs more there; YES if at all five widths of 32K, PARTLY at some, NO at none. Busy CPUs, CPUs at least 90 % busy and the busiest CPU are shown beside it.
- **(d) With `on`, does the vdev queue merge the narrow child reads?** Aggregation factor (average device I/O size over the geometric child size) per width above 1.5 = merges; YES at all five widths of 32K, PARTLY at some, NO at none; device I/Os per MiB against the geometric child reads per MiB are quoted beside it.
- **(e) Which symbols does `perf` show?** The top symbols by self time of the four captures (w3-32K and w11-32K, `on` and `auto`), paired on against auto by symbol name (all whitespace removed, because `perf report` pads symbols differently per file), with the share of each and the estimated CPUs it takes. One capture each: no spread.
- **Noise:** steal above 1 % on a row is listed with its pass; the position of each row in each pass; the median spread of every row.

## Rules for this task

- **Tree:** /var/tmp/task-1207-rzw2/master (a release build of the commit above, built in step 2; the driver runs `zpool` from it). There is no tree to adopt: TASK-1207-RZW1 removed its own.
- **Logs and results:** /var/log/task-1207-rzw2/. VM 107 also holds `/var/log/task-1206-tql9`, `/var/log/task-1207-tql10`, `/var/log/task-1207-tql11`, `/var/log/task-1207-tql12` and `/var/log/task-1207-rzw1` from earlier tasks: they are expected, keep them, touch nothing in them.
- **Root:** work as root through `sudo -n` as usual.
- **What the driver checks:** it puts the tree first in PATH, checks that `zpool` comes from it, and at every visit: that the loaded spl and zfs srcversions are the tree's (the build-ids are recorded in `layout.txt`); that the device type read back as the plan says and every child is `rotational=0`; that, where this tree has the vdev properties, ZFS sees every leaf as `rotational=off` and `scheduler=auto` at the start of the visit (a leaf that reads `rotational=on` stops the driver; properties the tree lacks are recorded as `n/a`); that the pool has the width, ashift 12 and the zvol the row's volblocksize, compression off and `primarycache=metadata`; that the zfs parameters read back as default (and `zfs_arc_max` as the cap); that the prewrite allocated what the geometry says it must; that the row's scheduler was set on every leaf after the prewrite and that every leaf reads it back (`scheduler.txt`); and it stops on a mismatch.
- **Devices:** the children are null_blk or brd devices that the driver loads and unloads; it refuses to start if `/dev/nullb0`, `/dev/ram0` or a null_blk, brd, zfs or spl module is present. VM 107's disks are never touched: no `zpool create`, `zpool import`, `zpool labelclear`, `wipefs`, `mkfs`, `dd` or partitioning on any disk. Touch no other pool, disk or device; never `zpool import -a`.
- **CPUs and tunables:** no CPU is taken offline; every tunable is default except `zfs_arc_max` (capped at 4 GiB because the plan's memory budget needs it); the vdev property `scheduler` is set on the leaves of each row by the driver (`auto` or `on`), and is destroyed with the pool.
- **Alone:** this is a performance measurement. Nothing else runs on this VM from step 5 to the end of step 6, the report included (no build, ztest, ZTS, second fio, bpftrace or perf), except the driver's own `perf` in step 6b, which runs after the report.
- **Packages:** `fio` may be installed if missing; keep the apt output in $L/apt-install.log and at the end purge exactly the packages it lists as NEW. Nothing else is installed: `perf` is not installed for step 6b, and a missing `perf`, or one without kernel symbols, is a skip that the report states (main decides about an install).
- **Fetch failures and mismatches:** if a fetch or the clone fails, wait 1 minute and try once more, then stop and report. If a commit, a tree, a parent, the kit's file list, a mode or a hash differs, stop and report the outputs as they are: do not edit, retype or repair any file, and compare each value with the program, not by eye.
- **Long commands** (a build, `setup`, `check`, a pass, a chain of passes): if your shell tool cannot wait for one in the foreground, start that one command with the tool's own background mode and wait until it exits (no `&`, no `nohup`), reading `tail -3 $L/driver.log` every few minutes. The passes may run as one background chain that stops at the first non-zero exit status, as long as the checks after W1 and P1 and the time rule before each of P1 to P3 are applied where they stand.
- **Driver errors:** if the driver stops with an error (driver.log then ends with an `error:` line), run `teardown`, then report; do not retry a measured pass on your own (the driver refuses a pass name that already exists).
- **Kernel log:** if it shows `VERIFY`, `PANIC`, `BUG:`, `Oops`, `Call Trace`, `WARNING:` or a hung task, stop, capture `sudo -n dmesg | tail -100` into $L/dmesg-stop.txt and report (reboot first only if the VM is unusable, as said above).
- **Hangs:** a hang in `zpool export`, `zpool destroy`, a module unload is a finding to report with `cat /proc/<pid>/stack` of the hung command, not something to work around.

## Steps

### 0. State (T0 = when you start this step)
```
echo "T0=$(date +%s)"; date -u; uname -r; cat /proc/cmdline; nproc; lscpu | grep -E '^(Socket|Core|Thread|NUMA node)'; grep -m1 'model name' /proc/cpuinfo; free -m; df -h /var/tmp; gcc --version | head -1
lsmod | grep -E '^(zfs|spl|brd|null_blk) '; ls /dev/ram0 /dev/nullb0 2>&1; ls -d /var/tmp/task-1207-rzw2 /var/log/task-1207-rzw2 /var/tmp/task-1207-rzw1 2>&1; ls -d /var/log/task-1206-tql9 /var/log/task-1207-tql10 /var/log/task-1207-tql11 /var/log/task-1207-tql12 /var/log/task-1207-rzw1 2>&1; lsblk -d -o NAME,SIZE,TYPE
ls -d /lib/modules/$(uname -r)/build; modinfo -F filename null_blk brd
command -v fio python3 git make gcc getconf nproc awk udevadm perf modprobe; fio --version; python3 --version; perf --version 2>&1 | head -1
cat /sys/devices/system/cpu/online
cat /sys/devices/system/cpu/cpuidle/current_driver /sys/devices/system/cpu/cpuidle/current_governor 2>&1
ps -eo pid=,comm= | grep -wE 'fio|make|cc1|ztest|zfs-tests.sh|zloop.sh|configure|bpftrace|perf'
```
Stop and report, changing nothing, if any of these holds:
- `nproc` is not 40, `/sys/devices/system/cpu/online` is not `0-39`, or less than 26000 MB are available;
- `uname -r` does not start with `6.12.`;
- a zfs, spl, brd or null_blk module is loaded, or `/dev/ram0` or `/dev/nullb0` exists;
- /var/tmp/task-1207-rzw2 or /var/log/task-1207-rzw2 exists;
- the kernel build directory, `modprobe`, `getconf`, `awk` or `udevadm` is missing, or neither the null_blk nor the brd module is found;
- /var/tmp has less than 12 GiB free;
- /proc/cmdline holds `slub_debug`, `kasan`, `kmemleak`, `page_poison`, `init_on_free` or `init_on_alloc=1`, or `nosmt`, `maxcpus`, `nr_cpus`, `isolcpus`, `nohz_full`;
- a build, test, fio, bpftrace or perf runs.

Not a stop: the five log directories of the earlier tasks (`/var/log/task-1206-tql9`, `/var/log/task-1207-tql10`, `/var/log/task-1207-tql11`, `/var/log/task-1207-tql12`, `/var/log/task-1207-rzw1`) exist on VM 107 and stay; /var/tmp/task-1207-rzw1 should be gone (RZW1 removed it), and if it is there, say so and leave it alone. Record threads per core and NUMA nodes as lscpu says them. Then, only if `fio` is missing:
```
L=/var/log/task-1207-rzw2; sudo -n mkdir -p $L && sudo -n chown "$(id -un)" $L
sudo -n apt-get install -y fio > $L/apt-install.log 2>&1; echo rc=$?; grep -A3 'NEW packages' $L/apt-install.log
```
And in every case (put T0 for `<T0>`):
```
L=/var/log/task-1207-rzw2; T=/var/tmp/task-1207-rzw2
sudo -n mkdir -p $T $L/bin && sudo -n chown "$(id -un)" $T $L $L/bin
printf 'T0=%s\nSHAPE=40x2\n' "<T0>" > $L/env
```

### 1. Kit, fetched from the fork branch
```
L=/var/log/task-1207-rzw2; T=/var/tmp/task-1207-rzw2
cd $L/bin && git init -q . && git fetch -q --depth 2 https://github.com/tigerblue77/zfs vm-kit-rzw2
git rev-parse FETCH_HEAD 'FETCH_HEAD^{tree}'; git rev-parse -q --verify 'FETCH_HEAD~1' || echo "no parent"
test "$(git rev-parse FETCH_HEAD)" = 9cc87c80110394eca367721c275a2a1c4db4776b && echo kit commit OK
test "$(git rev-parse 'FETCH_HEAD^{tree}')" = 64c88a2ec8a914df830511bfacea3c3117b08f89 && echo kit tree OK
git checkout -q FETCH_HEAD && git ls-files -s | awk '{print $1, $4}'
printf '%s  %s\n' \
    d6bac917c96f1442d5374ca8d9f1b380729b763caabd12903c7f3ac3b3f0869a rzw2-bench.sh \
    32175d6c26b9388758aabd77f1c075eccbce1b57f61051ddebdd8be580fe89ba rzw2-report.py > $T/kit.sha256
sha256sum -c $T/kit.sha256 && rm $T/kit.sha256
bash -n rzw2-bench.sh && echo syntax-ok; python3 -I -c "import ast; ast.parse(open('rzw2-report.py').read())" && echo "rzw2-report.py py-ok"; git status --porcelain | wc -l; ls -l rzw2-bench.sh
```
Expected: `no parent`; the two `OK` lines; exactly two entries, `100755 rzw2-bench.sh` and `100644 rzw2-report.py`; two `OK` from `sha256sum -c`; `syntax-ok`; `py-ok`; 0; `-rwxr-xr-x`.

### 2. Tree: build it (about 6 min)

TASK-1207-RZW1 removed its tree and no other is left, so the tree is built, release (no `--enable-debug`), `make -j24`:
```
T=/var/tmp/task-1207-rzw2; L=/var/log/task-1207-rzw2
git clone -q --filter=blob:none --no-checkout --single-branch --branch master https://github.com/openzfs/zfs.git $T/repo
cd $T/repo && git log --oneline -1 17d376863dfa66061ee6e0fa9c57ab6948eef47e
test "$(git rev-parse 17d376863dfa66061ee6e0fa9c57ab6948eef47e)" = 17d376863dfa66061ee6e0fa9c57ab6948eef47e && echo master commit OK
test "$(git rev-parse '17d376863dfa66061ee6e0fa9c57ab6948eef47e^{tree}')" = c97825e5ebccba992d0855652aa07bd9e203f3b4 && echo master tree OK
git merge-base --is-ancestor 17d376863dfa66061ee6e0fa9c57ab6948eef47e origin/master && echo "commit is on master"
git worktree add -q --detach $T/master 17d376863dfa66061ee6e0fa9c57ab6948eef47e
cd $T/master && t=$(date +%s) && ./autogen.sh > $L/autogen.log 2>&1 && ./configure > $L/configure.log 2>&1 && nice -n 10 make -j24 > $L/build.log 2>&1; echo "master rc=$? $(( $(date +%s) - t )) s"
```
Expected: `master commit OK`, `master tree OK`, `commit is on master`, rc 0. On a failed build, quote `grep -nE 'error:|Error [0-9]' $L/build.log | head -20` and stop. Then:
```
T=/var/tmp/task-1207-rzw2
for m in spl zfs; do echo "$m $(modinfo -F vermagic $T/master/module/$m.ko | cut -d' ' -f1) $(modinfo -F srcversion $T/master/module/$m.ko)"; done
ls -l $T/master/zpool $T/master/zfs $T/master/scripts/zfs.sh; git -C $T/master rev-parse HEAD
grep -n 'vdev_should_queue_io' $T/master/module/zfs/vdev_queue.c | head -3; grep -n 'VDEV_PROP_SCHEDULER\|VDEV_PROP_ROTATIONAL' $T/master/include/sys/fs/zfs.h | head -4
```
Expected: modules built for `uname -r`; `zpool`, `zfs` and `scripts/zfs.sh` present; the commit as above. The two greps tell whether this tree has `vdev_should_queue_io()` and the two vdev properties the driver reads and sets: quote them. Unlike the predecessor, this task needs `scheduler`: an empty answer for `VDEV_PROP_SCHEDULER` means `zpool set scheduler=on` will be refused at `check` (which stops the driver): then stop and report. Record both srcversions and the build time.

### 3. Plan, setup, check, smoke test and perf probe (about 8 min, functional)
```
L=/var/log/task-1207-rzw2; cd $L/bin
./rzw2-bench.sh plan | tee $L/plan.txt | tail -3; echo "rc=${PIPESTATUS[0]}"
python3 -I rzw2-report.py --plan | diff - $L/plan.txt && echo "report plan = driver plan"
grep -c '^| w' $L/plan.txt
```
Expected: the last line `PLAN OK: 14 rows (widths 3 5 7 9 11 at 32K, 3 and 11 at 128K, each with scheduler auto and on); child reads per MiB 64 128 192 256 256 at 32K and 16 80 at 128K, ...`, rc 0, `report plan = driver plan`, and 14 table rows (child reads per MiB 64, 64, 128, 128, 192, 192, 256, 256, 256, 256, 16, 16, 80, 80, each equal to its expected column) and the memory line saying `zfs_arc_max capped at 4096`. If the plan fails or the two differ, stop and report them.
```
L=/var/log/task-1207-rzw2; cd $L/bin
echo "task-1207-rzw2: start" | sudo -n tee /dev/kmsg > /dev/null
t=$(date +%s); sudo -n ./rzw2-bench.sh setup; echo "rc=$? $(( $(date +%s) - t )) s"; tail -2 $L/driver.log
cat $L/setup.txt $L/setup-devices.txt $L/setup-memory.txt; free -m
```
`setup` picks the device type (null_blk with the parameters above if it loads and reads back `rotational=0`, else brd, and says which and why) and writes $T/setup.env; it creates no pool. Expected: rc 0, `device type null_blk` (or `brd` with the reason null_blk failed: record it, not a stop), `rotational=0` on every child. If both fail the driver stops: run `teardown` and report.

Then every geometry once, up to the zvol, without prewrite or read (7 visits), each also setting `scheduler=on` and then `auto` on every leaf and reading it back, so that a tree that refuses the property fails here and not in a measured pass:
```
L=/var/log/task-1207-rzw2; cd $L/bin
t=$(date +%s); sudo -n ./rzw2-bench.sh check; echo "rc=$? $(( $(date +%s) - t )) s"; tail -1 $L/driver.log
for f in $(printf '%s\n' $L/check/w*/layout.txt | sort -V); do echo "== ${f#$L/check/}"; grep -E '^(device|rotational|scheduler|vdev|ashift|volblocksize|zfs_arc_max|width)' $f | head -8; grep -E '^all ' ${f%layout.txt}scheduler.txt; done
```
Expected rc 0 and 7 blocks, each followed by two `all N leaves read back` lines (`on`, then `auto`); the driver stops on any mismatch listed in the rules. Record the `check` duration, the vdev properties of each geometry (`rotational=off`, and the value of `scheduler` at the start) and quote them.

Then the smoke test: the rows w11-32K-on and w3-32K-auto complete at 1 s of ramp and 4 s measured, to see that fio takes the options on this VM, that the scheduler is set and read back after the prewrite, and that the counters move. Its data is kept in $L/smoke, not in the report:
```
L=/var/log/task-1207-rzw2; cd $L/bin
t=$(date +%s); sudo -n ./rzw2-bench.sh smoke; echo "rc=$? $(( $(date +%s) - t )) s"
ls -l /dev/zvol/tqlp/zv 2>&1; ls $L/smoke/*; tail -4 $L/driver.log
for f in $L/smoke/*/read.fio.log; do echo "== $f"; head -5 $f; done; tail -n 2 $L/smoke/*/scheduler.txt
```
Expected: rc 0, two lines each with `bw_bytes` above 0 and `device read I/Os in the window` above 0, and the pool's allocation line; the `scheduler.txt` of each ends with `all N leaves read back on` (w11-32K-on) and `... auto` (w3-32K-auto). If fio refuses an option or a row fails, run `teardown`, quote the `read.fio.log` and the driver.log tail, and report: do not edit the kit.

Last, whether the perf capture can work here (1 s of `perf record -a -g` on the idle VM; no pool is needed, nothing is installed):
```
L=/var/log/task-1207-rzw2; cd $L/bin
sudo -n ./rzw2-bench.sh perfprobe; echo "rc=$?"
cat /proc/sys/kernel/perf_event_paranoid /proc/sys/kernel/kptr_restrict
```
Expected: rc 0 and a line that says the capture is possible. rc 4 prints the reason (no `perf`, it cannot record, no kernel symbols): that is not a stop. `perf` in step 6b will then skip and the report says so with the reason quoted. Never install `perf` or anything else for it without main's say-so.

### 4. Note to main, then wait for GO

Steps 5 and 6 must run alone on the host, on a quiet VM: the test VMs share one hypervisor, which also carries production load. You do not check the other VMs yourself; main does. You cannot send main a message: the note below is the final text of your turn, which main reads.

End your turn with the interim results:
- step 0's cmdline, nproc, lscpu, gcc, lsblk and cpuidle lines, and the log directories of the earlier tasks that `ls` found;
- the build line (rc and seconds), the srcversions, and the two greps of step 2;
- the plan's last line and its memory line;
- setup duration, the device type with its parameters and the reason if brd, MemAvailable after setup;
- the 7 `check` blocks' vdev property lines and the two read-back lines each, and the `check` duration;
- the smoke test's two lines, the last line of each `scheduler.txt`, and its duration;
- the `perfprobe` result (its line and the two figures above);
- the current UTC time and the projected figures: GO to the end of step 6b about 50 min, a GO by 20:40Z for three passes and the four perf captures (by 20:43Z for three passes, by 20:56Z for two, by 21:09Z for one), the hard stop for starting a pass 21:30Z.

As the very last line, write exactly:

`TASK-1207-RZW2 READY-TO-MEASURE (VM 107, 40 vCPUs: about 50 min alone on the host from GO, three passes and the four perf captures need a GO by 20:40Z). Waiting for GO.`

Then do nothing until main writes. Go on to step 5 only on a message from main that contains `GO TASK-1207-RZW2`; note the time of GO. On `HOLD`, keep waiting. On `ABORT TASK-1207-RZW2`, go to step 7. Nothing runs while you wait (no pool, no module loaded after the smoke test: the driver loads what each row needs).

### 5. Quiet check and warm-up (about 4 min)
```
L=/var/log/task-1207-rzw2; cd $L/bin
date -u; sudo -n ./rzw2-bench.sh quiet 60; tail -1 $L/driver.log
sudo -n ./rzw2-bench.sh pass W1; echo rc=$?
grep -H -E '^(row|device|rotational|scheduler|spl srcversion|zfs srcversion|zfs_arc_max|ashift|volblocksize)' $L/raw/W1/*/layout.txt | head -40
tail -n 2 $L/raw/W1/*/scheduler.txt
```
If steal is above 1 % or load1 above 2 at the end of the quiet check, wait 2 minutes, run it once more, and go on either way, saying so.

After W1, check:
- every row `rc=0` in driver.log;
- both rows' `layout.txt` name the tree $T/master and the srcversions of step 2, the device type of setup and `rotational=0`, `zfs_arc_max=4294967296`, and every other tunable default;
- each row has a `prewrite.json`, `read.json`, `read.cpu`, `read.dev`, `read.zd`, a `scheduler.txt` whose last line is `all N leaves read back auto` (w3-32K-auto) and `... on` (w11-32K-on), and two `read.iostat.*`, and the pool's allocation after the prewrite is the expected one.

If one of these checks fails, run `teardown` and report.

### 6. The passes, the report and perf (about 46 min)
```
L=/var/log/task-1207-rzw2; cd $L/bin
sudo -n ./rzw2-bench.sh timerule P1; r=$?; echo "timerule rc=$r"
[ "$r" -eq 0 ] && { sudo -n ./rzw2-bench.sh pass P1; echo rc=$?; }
```
After P1, check before going on:
- every row `rc=0` in driver.log (`grep -c 'row .* rc=0' $L/driver.log`: smoke 2, W1 2 and P1 14: 18);
- `cat $L/raw/P1/order.txt` is `w3-32K-auto w3-32K-on w5-32K-auto w5-32K-on w7-32K-auto w7-32K-on w9-32K-auto w9-32K-on w11-32K-auto w11-32K-on w3-128K-auto w3-128K-on w11-128K-auto w11-128K-on` (one per line); `ls $L/raw/P1/*/read.json | wc -l` is 14;
- `for d in $L/raw/P1/w*; do echo "${d##*/} $(tail -n 1 $d/scheduler.txt)"; done`: each row's last line says `read back` with its own suffix (`auto` or `on`);
- the report reads the pass: `python3 -I $L/bin/rzw2-report.py $L | sed -n '/^## 1\./,/^## 3\./p'` (14 rows in the table of section 2, device I/Os per MiB near the geometric ones in the auto rows, an aggregation factor above 1 in the on rows, no `n/a` in the counters).

Then P2 and P3, each after its time rule:
```
L=/var/log/task-1207-rzw2; cd $L/bin
for p in P2 P3; do
    sudo -n ./rzw2-bench.sh timerule $p; r=$?
    if [ "$r" -eq 3 ]; then echo "dropped from $p"; break; fi
    if [ "$r" -ne 0 ]; then echo "timerule rc=$r at $p"; break; fi
    sudo -n ./rzw2-bench.sh pass $p || { echo "rc=$? at $p"; break; }
done
```
`timerule` writes its figures into $L/time-rule.txt (the report quotes them). The driver itself refuses to start any pass when now + 15 minutes is after 21:45Z of that day (an `error:` line, rc 1: that is the hard stop, not a failure: go on to the report). Then, in every case:
```
L=/var/log/task-1207-rzw2; cd $L/bin
python3 -I $L/bin/rzw2-report.py $L > $L/summary.md; echo rc=$?
grep -c . $L/summary.md; sed -n '/^## Closing line/,$p' $L/summary.md
```
Expected: the report rc 0 and the closing line with the answers (a) to (d) and (e) "not answerable" until the perf captures exist.

### 6b. perf (about 8 min, after the report; skipped as `perfprobe` says)
```
L=/var/log/task-1207-rzw2; cd $L/bin
t=$(date +%s); sudo -n ./rzw2-bench.sh perf; echo "rc=$? $(( $(date +%s) - t )) s"; tail -8 $L/driver.log
ls -l $L/perf/*/
python3 -I $L/bin/rzw2-report.py $L > $L/summary.md; echo rc=$?
sed -n '/^## 5\./,/^## 6\./p' $L/summary.md; sed -n '/^## Closing line/,$p' $L/summary.md
```
`perf` re-runs `perfprobe` itself and captures, in this order, w3-32K-on, w3-32K-auto, w11-32K-on and w11-32K-auto (pairs by width, so a hard stop in the middle leaves whole pairs); it checks the hard stop before each capture and logs the capture it did not run. rc 4 means it skipped (nothing was changed on the VM; quote its reason: the report then has no section 5 data and answer (e) says not answerable, which is not a stop). Another non-zero rc is a driver error (as in "Driver errors": `teardown`, then report). Section 5 goes into the report whole. Do not build a conclusion on the symbols beyond what the table shows: one capture per row.

### 7. Teardown, end (the VM is left idle)
```
L=/var/log/task-1207-rzw2; cd $L/bin
sudo -n ./rzw2-bench.sh teardown; tail -2 $L/driver.log
lsmod | grep -E '^(zfs|spl|brd|null_blk) '; ls /dev/ram0 /dev/nullb0 2>&1; nproc; cat /sys/devices/system/cpu/online
sudo -n dmesg | sed -n '/task-1207-rzw2: start/,$p' > $L/kmsg.txt; grep -E 'BUG|WARNING|hung_task|blocked for more than|VERIFY|PANIC|Call Trace|Oops' $L/kmsg.txt | tail -40
grep -cE ' (check|smoke|pass [PW][0-9]+|perf) ' $L/driver.log
ps -eo pid=,comm= | grep -wE 'fio|make|cc1|ztest|zfs-tests.sh|zloop.sh|configure|bpftrace|perf'
sudo -n rm -rf /var/tmp/task-1207-rzw2 && sudo -n fstrim -av && df -h /var/tmp
```
Expected: no module loaded, no `/dev/ram0` or `/dev/nullb0`, `nproc` 40, the online list `0-39`, no process listed, no kernel line (report any, with the step it happened in). `rm -rf /var/tmp/task-1207-rzw2` removes the tree built in step 2 and the kit's scratch; keep /var/log/task-1207-rzw2 (raw data included) and every other task's log directory. Purge the packages $L/apt-install.log lists as NEW, if any. When this step is done the VM is idle with all its CPUs online and the modules unloaded.

## Stop conditions (all in one place)

- step 0's list;
- a fetch failing twice;
- any commit, tree, parent, file list, mode or hash that differs;
- a failed build;
- the plan failing or differing between driver and report;
- `setup` failing on both device types, or `check` or the smoke test stopping or failing as step 3 says (including a scheduler that is refused or does not read back; a failed `perfprobe` is not a stop);
- a failed check after W1 or P1;
- a driver error (teardown, then report);
- any `VERIFY`, `PANIC`, `BUG:`, `Oops`, `Call Trace`, `WARNING:` or hung task in the kernel log (capture, report);
- more than 2 h on the VM without the wait for GO, or 21:30Z with no pass running (finish the current one, run the report, then perf only if the driver allows it, then step 7, and say what did not run).

A result against expectations (no fall with width under `on`, a CPU cost that does not differ, no merging, a pass dropped under the time rule), is a finding, not a stop.

## Report

/var/log/task-1207-rzw2/report.md, and the same text as your final message (its last line is `TASK-1207-RZW2 DONE`):

1. **Answers first**, each with the figures it rests on, per the rules written before the run: the summary's closing line, one sentence per question (a) to (e), then sections 2, 3 and 4 whole (the main table, the supplementary table, the side-by-side table and the width ratios within each scheduler), and per question what it rests on:
   a. throughput with `on` at each width, the ratios over w3 (median, range, how many passes below 0.80), against the discussion's 4680 to about 2100;
   b. the same with `auto`;
   c. CPU-s/GiB on and auto per width and their ratio (median, range), busy CPUs, CPUs at least 90 % busy and the busiest CPU;
   d. average device I/O size against the geometric child size (the aggregation factor), device I/Os per MiB, the vdev properties `rotational` and `scheduler` as the driver read them and read back, and what `vdev_should_queue_io()` does with them; the `zpool iostat -r` histogram (section 7) only as the raw data it is;
   e. the paired perf tables of section 5 (w3 and w11), with the one-capture caveat;
   and the 128K controls against w3-32K and w11-32K in both arms. State that with three passes no sign test can reach significance and that the answers are medians, ranges and the agreement of the passes.
2. summary.md whole, except its final Appendix (the per-pass MiB/s), which stays in the file; sections 5 (perf) and 7 (histogram) with their reasons if skipped.
3. Setup:
   - kernel, /proc/cmdline, CPUs, lscpu lines, gcc, RAM, cpuidle driver and governor, lsblk, fio version;
   - the tree (built: its commit, tree, build time and rc), kit checks and file hashes, the srcversions, the plan with its memory line;
   - setup duration, the device type and its parameters, the rotational flag the block layer and ZFS see, the tunables touched (`zfs_arc_max` only) and the scheduler property set per row, MemAvailable, the `check` duration, the smoke test's two lines, the `perfprobe` result;
   - per pass its start and end time and row order (`raw/P*/order.txt`, driver.log);
   - the time of GO, the time rule's figures ($L/time-rule.txt) and what it dropped;
   - the measured time from GO to the end of step 6b, and the time on the VM without the wait.
4. dmesg findings, the number of visits (check 7, smoke 2, W1 2, P1 to P3 14 each, perf 4) and whether any hung, deviations, what could not be run (perf, and why), packages installed and purged, any reboot, end state (modules, devices, CPUs online, `fstrim -av`, `df -h /var/tmp`).
5. What this measurement cannot say: memory-backed devices are not NVMe (no device queue latency, no interrupt coalescing), `null_blk`'s softirq completion is not the NVMe driver's, one VM of 40 vCPUs is not the discussion's host, and the discussion's ZFS is 2.2.10 whereas this is master with `scheduler=on` standing in for the queue every release uses (the queue code of 2.2.x and 2.4.x differs from master's); say it in one sentence.
6. The last line of the report, alone: `TASK-1207-RZW2 DONE`.
