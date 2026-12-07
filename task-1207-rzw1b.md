TASK-1207-RZW1 (from the coordinator session "main"): performance, for the OpenZFS discussion #19277 (openzfs/zfs, Q&A): why does sequential read throughput of a zvol on ONE RAIDZ1 vdev fall as the vdev gets wider? VM 107 at 40 vCPUs (2 sockets of 20) and 32 GiB as TASK-1206-TQL9 leaves it, one release build of upstream master `17d376863dfa66061ee6e0fa9c57ab6948eef47e`. About 10 min on the VM before the wait for main's GO (about 16 min if the tree has to be rebuilt), then the measured part (steps 5 and 6), about 45 min from GO, alone on the host and on a quiet VM (it runs at night: see the time rule): before it you send main a note and wait for main's GO; you never check the other VMs yourself. Steps 0 to 3 are functional and may run while other VMs work. The question: in the discussion, on NVMe, ZFS 2.2.10, one RAIDZ1 vdev, ashift 12, zvol volblocksize 32K, primarycache=metadata, compression off, fio libaio direct=1 sequential read bs=1M numjobs=4 iodepth=8, throughput falls from 4,680 MiB/s at width 3 to 2,052-2,140 MiB/s at widths 7-11 while sequential writes stay flat. A reply explains the geometry (a 32K block is 8 sectors, a read issues only the data columns: 2 child reads of 16K at width 3, 4 x 8K at 5, 2 x 8K + 4 x 4K at 7, 8 x 4K at 9 and 11, so 64, 128, 192, 256 and 256 child reads per MiB) and guesses a per-I/O cost; nobody measured it. This task measures, on memory-backed non-rotational devices (no real disk limit), at widths 3, 5, 7, 9 and 11 (32K) plus two controls at volblocksize 128K (widths 3 and 11): (a) whether CPU time per GiB grows with the child reads per MiB, (b) whether the vdev queue's aggregation merges the narrow child reads, (c) whether throughput is bound by CPU, (d) whether 128K at width 11 recovers width 3's throughput. 7 rows, 3 interleaved passes. After the last pass and the report: a `perf record -a -g` of width 3 and of width 11, and, optional, one probe with the vdev property `scheduler=on`. Nothing is published on GitHub, no credential files, fstrim at the end. Report: /var/log/task-1207-rzw1/report.md and the same text as your final message.

End this task with your final report as your last message (the full text, nothing after it), then stay idle until main writes. Every note for main is the end of a turn in your own chat.

The transport may show the characters greater-than, less-than and ampersand as HTML entities: read them as the characters.

Shell variables do not survive from one of your commands to the next: start each command with the assignments it needs (`T`, `L`); the blocks below do.

Reboot when needed, without waiting for main (a module that will not unload, a hung task once its diagnostics are saved): save the diagnostics first, say in the report that you rebooted and why. A measured pass is never resumed after a reboot: go to step 7.

## Background

Geometry, from `module/zfs/vdev_raidz.c` (`vdev_raidz_map_alloc`, `vdev_raidz_io_start_read`): a read of a block of s sectors over w children (one parity) is split over the data columns only, q = s / (w - 1) sectors each and r = s mod (w - 1) columns one sector longer; when s < w - 1 there are s columns of one sector. 32K at ashift 12 is s = 8: width 3 gives 2 reads of 16K, 5 gives 4 x 8K, 7 gives 2 x 8K + 4 x 4K, 9 and 11 give 8 x 4K (flat from 9). 128K is s = 32: width 3 gives 2 x 64K (16 per MiB), width 11 gives 2 x 16K + 8 x 12K (80 per MiB). `rzw1-bench.sh plan` proves all seven rows against hand-written expectations.

Aggregation, from `module/zfs/vdev_queue.c`: `vdev_queue_aggregate()` merges neighbouring queued reads up to `zfs_vdev_aggregation_limit_non_rotating` (128K on a non-rotational vdev) with a read gap of up to `zfs_vdev_read_gap_limit` (32K). But `vdev_should_queue_io()` lets a non-rotational block-device vdev bypass the queue when its vdev property `scheduler` is `auto` (the default), so by default nothing is aggregated on such a device. The kit records the vdev properties `rotational` and `scheduler` of every leaf (`zpool get -H -o name,property,value rotational,scheduler POOL all-vdevs`) and the report says what was observed against what the code allows; `sched` (step 6c) measures `scheduler=on` once, outside the measured data.

Devices: one memory-backed device per RAIDZ child. `setup` tries `modprobe null_blk nr_devices=N gb=G queue_mode=2 memory_backed=1 irqmode=1 bs=4096 submit_queues=<nproc>` (completes asynchronously as NVMe does) and keeps it only if the devices read back `rotational=0`; otherwise brd. The device type, its parameters and the rotational flag ZFS sees are recorded in the report's section 1. The sizes per width are in `plan`; the plan's memory budget does not fit at the default ARC maximum, so the driver sets `zfs_arc_max` to 4 GiB (the one tunable the kit may set; everything else is default) and says so.

## What you fetch (fork https://github.com/tigerblue77/zfs)

| What | Source | Commit | Tree |
|---|---|---|---|
| master (upstream) | https://github.com/openzfs/zfs, branch `master` | `17d376863dfa66061ee6e0fa9c57ab6948eef47e` | `c97825e5ebccba992d0855652aa07bd9e203f3b4` |
| kit | fork branch `vm-kit-rzw1b` | `4f6a37e39bdf9f1cf8f2903ae5bb5f1b457a5749` (no parent) | `360c7980267365ac30a19dd3a2ce5f3b8021a40f` |

The kit holds two files: `rzw1-bench.sh` (the driver: `plan`, `setup`, `check`, `smoke`, `perfprobe`, `quiet SECONDS`, `pass NAME [ROW ...]`, `timerule NAME`, `perf`, `sched`, `teardown`; read its header) and `rzw1-report.py` (the summary and the rules below; `--plan` prints the same plan as the driver).

## Rows and passes

One pool `tqlp` per row, built from scratch at every visit: raidz1 of W memory-backed devices, ashift 12, compression off, `primarycache=metadata` on the root, one zvol `tqlp/zv` of 8 GiB with the row's volblocksize, written once from start to end (1M direct sequential writes) before any read, because reads of never-written zvol blocks do no disk I/O; the pool's allocated bytes after the prewrite are recorded and checked against the expectation. Before every visit the driver unloads what is loaded and loads the devices and the modules again. Workload of a row: fio libaio, `direct=1`, `rw=read`, `bs=1M`, `numjobs=4`, `iodepth=8` on the raw zvol, `size` = volsize / 4 and `offset_increment` = volsize / 4 per job, time based, 5 s ramp then 30 s measured, `group_reporting`; the counters (`/proc/stat`, the children's and the zvol's `/sys/block/<dev>/stat`, `zpool iostat -r -H -p`) are read at both ends of a window from 1 s after the ramp to 1 s before the end.

| Row | Width | volblocksize | Child reads per MiB |
|---|---|---|---|
| w3-32K | 3 | 32K | 64 |
| w5-32K | 5 | 32K | 128 |
| w7-32K | 7 | 32K | 192 |
| w9-32K | 9 | 32K | 256 |
| w11-32K | 11 | 32K | 256 |
| w3-128K | 3 | 128K | 16 |
| w11-128K | 11 | 128K | 80 |

Passes. W1 is the warm-up (rows w3-32K and w11-32K, not reported). P1 to P3 are the throughput passes over the 7 rows: the list above ascending when the pass number is odd, reversed when even, rotated left by (k - 1) modulo 7, so that each row changes position; the order that ran is in `raw/P<k>/order.txt`. Per row, the report gives the median over the passes and the spread (min-max).

Projected, from the fake run's timing model (not measured on a VM): a row is a visit (devices, modules, pool, zvol: about 20 s), the prewrite of 8 GiB (about 15 s), 5 s settle, 35 s of fio and the teardown of the visit (about 10 s): about 85 s; a pass of 7 rows about 10 min, W1 about 3 min, the quiet check 1 min, the report 1 min, perf about 5 min, sched about 3 min: **about 45 min from GO** (1 + 3 + 3 x 10 + 1 + 5 + 3 + 1 = 44 min) to the end of step 6c. Before GO: kit and checks about 2 min, the tree adopted or rebuilt (adopted: 0; rebuilt: about 6 min), plan, setup, check (7 visits, about 3 min) and smoke (about 3 min), perfprobe 1 min: about 10 min, about 16 min with a rebuild.

**Time rule** (the VM is the only one running; this is a day run, and nothing may run on VM 107 at night): the rule is computed from epoch seconds. Before each of P1, P2 and P3, in this order: `rzw1-bench.sh timerule Pk` prints, and appends to $L/time-rule.txt, the number of passes done and their mean duration (from the passes' `t0` and `t1`; 600 s before one has run), now, the projected end = now + that mean + 5 min, and the limit 21:30Z (the next 21:30Z strictly after W1's start); it exits 0 (run the pass) or 3 (the projected end is after the limit: run neither this pass nor the later ones, and go on to the report). With the pass at about 10 min and its margin at 5 min, a pass runs if it starts by about 21:15Z: P3 is dropped for a GO later than about 20:50Z (P3 starts 1 + 3 + 20 = 24 min after GO). Say in the report what was dropped and why: a pass not run is reported as dropped. **Hard stop, for every pass, for `perf` and for `sched`** (the driver enforces it and refuses with an error): never start one when `date -u` plus 15 minutes is after 21:45Z of that day, that is after 21:30Z; go on to the report and step 7 instead.

## Written before the run: what the results decide

`rzw1-report.py` applies these rules; quote its figures, recompute none by eye. Over the 32K rows (widths 3 to 11), medians over the passes:

- **(a) Does CPU-s/GiB grow with width roughly in proportion to the child reads per MiB?** YES if CPU-s/GiB at w11 over w3 is at least 2.0 (the child reads grow x4) and the straight line of CPU-s/GiB on child reads per MiB over the five widths has R^2 of at least 0.90; PARTLY if the ratio is at least 1.25 otherwise; NO below that. The report quotes the fit and the CPU-us per child read.
- **(b) Does aggregation merge the narrow child reads?** YES if the average device I/O size at widths 9 and 11 is at least 1.5 times the geometric child size; NO if it is below 1.1 times at every 32K width; PARTLY in between. The aggregated share of device reads (`zpool iostat -r`), the block layer's merges and the properties `rotational` and `scheduler` are quoted beside it.
- **(c) Is throughput bound by CPU?** YES if the busy CPUs at widths 7 to 11 are at least 80 % of the CPUs; otherwise NO, and the report says whether a CPU is saturated (CPUs at least 90 % busy: a thread-level limit such as one taskq or request thread is possible, to be read with the perf symbols) or none is (something else limits it), and which of throughput, device I/Os per second and busy CPUs is flattest over widths 7 to 11.
- **(d) Does 128K at width 11 recover width 3's throughput?** YES if w11-128K reaches 0.90 of w3-32K; PARTLY if it reaches at least 0.5 of it and at least 1.2 times w11-32K; NO otherwise.
- **Noise:** steal above 1 % on a row is listed with its pass; the position of each row in each pass; the median spread of every row.

## Rules for this task

- **Tree:** /var/tmp/task-1207-rzw1/master (a release build of the commit above; the driver runs `zpool` from it). Step 2 adopts the one TASK-1206-TQL9 left (a symlink to /var/tmp/task-1206-tql9/master) only if every check there passes, else rebuilds it in /var/tmp/task-1207-rzw1 and says so.
- **Logs and results:** /var/log/task-1207-rzw1/.
- **Root:** work as root through `sudo -n` as usual.
- **What the driver checks:** it puts the tree first in PATH, checks that `zpool` comes from it, and at every visit: that the loaded spl and zfs srcversions are the tree's (the build-ids are recorded in `layout.txt`); that the device type read back as the plan says and every child is `rotational=0`; that, where this tree has the vdev properties, ZFS sees every leaf as `rotational=off` and `scheduler=auto` (a leaf that reads `rotational=on` stops the driver; properties the tree lacks are recorded as `n/a`); that the pool has the width, ashift 12 and the zvol the row's volblocksize, compression off and `primarycache=metadata`; that the zfs parameters read back as default (and `zfs_arc_max` as the cap); that the prewrite allocated what the geometry says it must; and it stops on a mismatch.
- **Devices:** the children are null_blk or brd devices that the driver loads and unloads; it refuses to start if `/dev/nullb0`, `/dev/ram0` or a null_blk, brd, zfs or spl module is present. VM 107's disks are never touched: no `zpool create`, `zpool import`, `zpool labelclear`, `wipefs`, `mkfs`, `dd` or partitioning on any disk. Touch no other pool, disk or device; never `zpool import -a`.
- **CPUs and tunables:** no CPU is taken offline; every tunable is default except `zfs_arc_max` (capped at 4 GiB because the plan's memory budget needs it) and, in `sched` only, the vdev property `scheduler=on` on the leaves.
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
lsmod | grep -E '^(zfs|spl|brd|null_blk) '; ls /dev/ram0 /dev/nullb0 2>&1; ls -d /var/tmp/task-1207-rzw1 /var/log/task-1207-rzw1 /var/tmp/task-1206-tql9 2>&1; lsblk -d -o NAME,SIZE,TYPE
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
- /var/tmp/task-1207-rzw1 or /var/log/task-1207-rzw1 exists;
- the kernel build directory, `modprobe`, `getconf`, `awk` or `udevadm` is missing, or neither the null_blk nor the brd module is found;
- /var/tmp has less than 12 GiB free;
- /proc/cmdline holds `slub_debug`, `kasan`, `kmemleak`, `page_poison`, `init_on_free` or `init_on_alloc=1`, or `nosmt`, `maxcpus`, `nr_cpus`, `isolcpus`, `nohz_full`;
- a build, test, fio, bpftrace or perf runs.

If /var/tmp/task-1206-tql9 exists, it is TQL9's tree, which step 2 may adopt; if it does not exist (TQL9 removes it at its end), step 2 rebuilds. Neither is a stop. Record threads per core and NUMA nodes as lscpu says them. Then, only if `fio` is missing:
```
L=/var/log/task-1207-rzw1; sudo -n mkdir -p $L && sudo -n chown "$(id -un)" $L
sudo -n apt-get install -y fio > $L/apt-install.log 2>&1; echo rc=$?; grep -A3 'NEW packages' $L/apt-install.log
```
And in every case (put T0 for `<T0>`):
```
L=/var/log/task-1207-rzw1; T=/var/tmp/task-1207-rzw1
sudo -n mkdir -p $T $L/bin && sudo -n chown "$(id -un)" $T $L $L/bin
printf 'T0=%s\nSHAPE=40x2\n' "<T0>" > $L/env
```

### 1. Kit, fetched from the fork branch
```
L=/var/log/task-1207-rzw1; T=/var/tmp/task-1207-rzw1
cd $L/bin && git init -q . && git fetch -q --depth 2 https://github.com/tigerblue77/zfs vm-kit-rzw1b
git rev-parse FETCH_HEAD 'FETCH_HEAD^{tree}'; git rev-parse -q --verify 'FETCH_HEAD~1' || echo "no parent"
test "$(git rev-parse FETCH_HEAD)" = 4f6a37e39bdf9f1cf8f2903ae5bb5f1b457a5749 && echo kit commit OK
test "$(git rev-parse 'FETCH_HEAD^{tree}')" = 360c7980267365ac30a19dd3a2ce5f3b8021a40f && echo kit tree OK
git checkout -q FETCH_HEAD && git ls-files -s | awk '{print $1, $4}'
printf '%s  %s\n' \
    13c3738f9026db95ef94aea919f78b970d3d53369b97186866c5a2aad2ed2dc0 rzw1-bench.sh \
    785f9c276b99f71f52e02a1f05b905c8402c63372521d193f9904ed5ff933c6b rzw1-report.py > $T/kit.sha256
sha256sum -c $T/kit.sha256 && rm $T/kit.sha256
bash -n rzw1-bench.sh && echo syntax-ok; python3 -I -c "import ast; ast.parse(open('rzw1-report.py').read())" && echo "rzw1-report.py py-ok"; git status --porcelain | wc -l; ls -l rzw1-bench.sh
```
Expected: `no parent`; the two `OK` lines; exactly two entries, `100755 rzw1-bench.sh` and `100644 rzw1-report.py`; two `OK` from `sha256sum -c`; `syntax-ok`; `py-ok`; 0; `-rwxr-xr-x`.

### 2. Tree: adopt TQL9's, or rebuild (0 or about 6 min)

First see whether TQL9's tree is there and is the one:
```
T=/var/tmp/task-1207-rzw1; L=/var/log/task-1207-rzw1; Q=/var/tmp/task-1206-tql9/master
cd $Q 2>&1 && git rev-parse HEAD '^{tree}' && ls -l $Q/zpool $Q/module/spl.ko $Q/module/zfs.ko $Q/scripts/zfs.sh
test "$(git -C $Q rev-parse HEAD)" = 17d376863dfa66061ee6e0fa9c57ab6948eef47e && test "$(git -C $Q rev-parse 'HEAD^{tree}')" = c97825e5ebccba992d0855652aa07bd9e203f3b4 && test -z "$(git -C $Q status --porcelain --untracked-files=no)" && for m in spl zfs; do modinfo -F vermagic $Q/module/$m.ko | cut -d' ' -f1; done | sort -u | grep -qx "$(uname -r)" && echo "tql9 tree OK"
```
If it printed `tql9 tree OK`, adopt it: `ln -s $Q $T/master`, and record "tree adopted from TASK-1206-TQL9". Otherwise (no such directory, a different commit, modified files, or modules built for another kernel: say which) rebuild, release (no `--enable-debug`), `make -j24`:
```
T=/var/tmp/task-1207-rzw1; L=/var/log/task-1207-rzw1
git clone -q --filter=blob:none --no-checkout --single-branch --branch master https://github.com/openzfs/zfs.git $T/repo
cd $T/repo && git log --oneline -1 17d376863dfa66061ee6e0fa9c57ab6948eef47e
test "$(git rev-parse 17d376863dfa66061ee6e0fa9c57ab6948eef47e)" = 17d376863dfa66061ee6e0fa9c57ab6948eef47e && echo master commit OK
test "$(git rev-parse '17d376863dfa66061ee6e0fa9c57ab6948eef47e^{tree}')" = c97825e5ebccba992d0855652aa07bd9e203f3b4 && echo master tree OK
git merge-base --is-ancestor 17d376863dfa66061ee6e0fa9c57ab6948eef47e origin/master && echo "commit is on master"
git worktree add -q --detach $T/master 17d376863dfa66061ee6e0fa9c57ab6948eef47e
cd $T/master && t=$(date +%s) && ./autogen.sh > $L/autogen.log 2>&1 && ./configure > $L/configure.log 2>&1 && nice -n 10 make -j24 > $L/build.log 2>&1; echo "master rc=$? $(( $(date +%s) - t )) s"
```
Expected: `master commit OK`, `master tree OK`, `commit is on master`, rc 0. On a failed build, quote `grep -nE 'error:|Error [0-9]' $L/build.log | head -20` and stop. In both cases:
```
T=/var/tmp/task-1207-rzw1
for m in spl zfs; do echo "$m $(modinfo -F vermagic $T/master/module/$m.ko | cut -d' ' -f1) $(modinfo -F srcversion $T/master/module/$m.ko)"; done
ls -l $T/master/zpool $T/master/zfs $T/master/scripts/zfs.sh; git -C $T/master rev-parse HEAD
grep -n 'vdev_should_queue_io' $T/master/module/zfs/vdev_queue.c | head -3; grep -n 'VDEV_PROP_SCHEDULER\|VDEV_PROP_ROTATIONAL' $T/master/include/sys/fs/zfs.h | head -4
```
Expected: modules built for `uname -r`; `zpool`, `zfs` and `scripts/zfs.sh` present; the commit as above. The two greps tell whether this tree has `vdev_should_queue_io()` and the two vdev properties the driver reads: quote them (an empty answer is a finding, not a stop: the driver then records `vdev properties n/a` with the error in `layout.txt`, and the report says the flags are unknown). Record both srcversions and whether the tree was adopted or rebuilt (and why).

### 3. Plan, setup, check, smoke test and perf probe (about 8 min, functional)
```
L=/var/log/task-1207-rzw1; cd $L/bin
./rzw1-bench.sh plan | tee $L/plan.txt | tail -3; echo "rc=${PIPESTATUS[0]}"
python3 -I rzw1-report.py --plan | diff - $L/plan.txt && echo "report plan = driver plan"
grep -c '^| w' $L/plan.txt
```
Expected: the last line `PLAN OK: 7 rows (widths 3 5 7 9 11 at 32K, 3 and 11 at 128K); child reads per MiB 64 128 192 256 256 at 32K and 16 80 at 128K, ...`, rc 0, `report plan = driver plan`, and 7 table rows (child reads per MiB 64, 128, 192, 256, 256, 16, 80, each equal to its expected column) and the memory line saying `zfs_arc_max capped at 4096`. If the plan fails or the two differ, stop and report them.
```
L=/var/log/task-1207-rzw1; cd $L/bin
echo "task-1207-rzw1: start" | sudo -n tee /dev/kmsg > /dev/null
t=$(date +%s); sudo -n ./rzw1-bench.sh setup; echo "rc=$? $(( $(date +%s) - t )) s"; tail -2 $L/driver.log
cat $L/setup.txt $L/setup-devices.txt $L/setup-memory.txt; free -m
```
`setup` picks the device type (null_blk with the parameters above if it loads and reads back `rotational=0`, else brd, and says which and why) and writes $T/setup.env; it creates no pool. Expected: rc 0, `device type null_blk` (or `brd` with the reason null_blk failed: record it, not a stop), `rotational=0` on every child. If both fail the driver stops: run `teardown` and report.

Then every row once, up to the zvol, without prewrite or read (7 visits):
```
L=/var/log/task-1207-rzw1; cd $L/bin
t=$(date +%s); sudo -n ./rzw1-bench.sh check; echo "rc=$? $(( $(date +%s) - t )) s"; tail -1 $L/driver.log
for f in $(printf '%s\n' $L/check/w*/layout.txt | sort -V); do echo "== ${f#$L/check/}"; grep -E '^(device|rotational|scheduler|vdev|ashift|volblocksize|zfs_arc_max|width)' $f | head -8; done
```
Expected rc 0 and 7 blocks; the driver stops on any mismatch listed in the rules. Record the `check` duration, the vdev properties of each row (`rotational=off`, and the value of `scheduler`) and quote them.

Then the smoke test: the rows w3-32K and w11-32K complete at 1 s of ramp and 4 s measured, to see that fio takes the options on this VM and that the counters move. Its data is kept in $L/smoke, not in the report:
```
L=/var/log/task-1207-rzw1; cd $L/bin
t=$(date +%s); sudo -n ./rzw1-bench.sh smoke; echo "rc=$? $(( $(date +%s) - t )) s"
ls -l /dev/zvol/tqlp/zv 2>&1; ls $L/smoke/*; tail -4 $L/driver.log
for f in $L/smoke/*/read.fio.log; do echo "== $f"; head -5 $f; done
```
Expected: rc 0, two lines each with `bw_bytes` above 0 and `device read I/Os in the window` above 0, and the pool's allocation line. If fio refuses an option or a row fails, run `teardown`, quote the `read.fio.log` and the driver.log tail, and report: do not edit the kit.

Last, whether the perf capture can work here (1 s of `perf record -a -g` on the idle VM; no pool is needed, nothing is installed):
```
L=/var/log/task-1207-rzw1; cd $L/bin
sudo -n ./rzw1-bench.sh perfprobe; echo "rc=$?"
cat /proc/sys/kernel/perf_event_paranoid /proc/sys/kernel/kptr_restrict
```
Expected: rc 0 and a line that says the capture is possible. rc 4 prints the reason (no `perf`, it cannot record, no kernel symbols): that is not a stop. `perf` in step 6b will then skip and the report says so with the reason quoted. Never install `perf` or anything else for it without main's say-so.

### 4. Note to main, then wait for GO

Steps 5 and 6 must run alone on the host, on a quiet VM: the test VMs share one hypervisor, which also carries production load. You do not check the other VMs yourself; main does.

End your turn with the interim results:
- step 0's cmdline, nproc, lscpu, gcc, lsblk and cpuidle lines;
- whether the tree was adopted or rebuilt (and why), the build line if rebuilt, the srcversions, and the two greps of step 2;
- the plan's last line and its memory line;
- setup duration, the device type with its parameters and the reason if brd, MemAvailable after setup;
- the 7 `check` blocks' vdev property lines and the `check` duration;
- the smoke test's two lines and its duration;
- the `perfprobe` result (its line and the two figures above);
- the current UTC time and the projected figures: GO to the end of step 6c about 45 min, P3 dropped after a GO of about 20:50Z, the hard stop for starting a pass 21:30Z.

As the very last line, write exactly:

`TASK-1207-RZW1 READY-TO-MEASURE (VM 107, 40 vCPUs: about 45 min alone on the host from GO, three passes need a GO by 20:50Z). Waiting for GO.`

Then do nothing until main writes. Go on to step 5 only on a message from main that contains `GO TASK-1207-RZW1`; note the time of GO. On `HOLD`, keep waiting. On `ABORT TASK-1207-RZW1`, go to step 7. Nothing runs while you wait (no pool, no module loaded after the smoke test: the driver loads what each row needs).

### 5. Quiet check and warm-up (about 4 min)
```
L=/var/log/task-1207-rzw1; cd $L/bin
date -u; sudo -n ./rzw1-bench.sh quiet 60; tail -1 $L/driver.log
sudo -n ./rzw1-bench.sh pass W1; echo rc=$?
grep -H -E '^(row|device|rotational|scheduler|spl srcversion|zfs srcversion|zfs_arc_max|ashift|volblocksize)' $L/raw/W1/*/layout.txt | head -40
```
If steal is above 1 % or load1 above 2 at the end of the quiet check, wait 2 minutes, run it once more, and go on either way, saying so.

After W1, check:
- every row `rc=0` in driver.log;
- both rows' `layout.txt` name the tree $T/master and the srcversions of step 2, the device type of setup and `rotational=0`, `zfs_arc_max=4294967296`, and every other tunable default;
- each row has a `prewrite.json`, `read.json`, `read.cpu`, `read.dev`, `read.zd` and two `read.iostat.*`, and the pool's allocation after the prewrite is the expected one.

If one of these checks fails, run `teardown` and report.

### 6. The passes, the report, perf and the scheduler probe (about 40 min)
```
L=/var/log/task-1207-rzw1; cd $L/bin
sudo -n ./rzw1-bench.sh timerule P1; r=$?; echo "timerule rc=$r"
[ "$r" -eq 0 ] && { sudo -n ./rzw1-bench.sh pass P1; echo rc=$?; }
```
After P1, check before going on:
- every row `rc=0` in driver.log (`grep -c 'row .* rc=0' $L/driver.log`: smoke 2, W1 2 and P1 7: 11);
- `cat $L/raw/P1/order.txt` is `w3-32K w5-32K w7-32K w9-32K w11-32K w3-128K w11-128K`; `ls $L/raw/P1/*/read.json | wc -l` is 7;
- the report reads the pass: `python3 -I $L/bin/rzw1-report.py $L | sed -n '/^## 1\./,/^## 3\./p'` (7 rows in the table of section 2, device I/Os per MiB near the geometric ones, no `n/a` in the counters).

Then P2 and P3, each after its time rule:
```
L=/var/log/task-1207-rzw1; cd $L/bin
for p in P2 P3; do
    sudo -n ./rzw1-bench.sh timerule $p; r=$?
    if [ "$r" -eq 3 ]; then echo "dropped from $p"; break; fi
    if [ "$r" -ne 0 ]; then echo "timerule rc=$r at $p"; break; fi
    sudo -n ./rzw1-bench.sh pass $p || { echo "rc=$? at $p"; break; }
done
```
`timerule` writes its figures into $L/time-rule.txt (the report quotes them). The driver itself refuses to start any pass when now + 15 minutes is after 21:45Z of that day (an `error:` line, rc 1: that is the hard stop, not a failure: go on to the report). Then, in every case:
```
L=/var/log/task-1207-rzw1; cd $L/bin
python3 -I $L/bin/rzw1-report.py $L > $L/summary.md; echo rc=$?
grep -c . $L/summary.md; sed -n '/^## Closing line/,$p' $L/summary.md
```
Expected: the report rc 0 and the closing line with the four answers (a) to (d).

### 6b. perf (about 5 min, after the report; skipped as `perfprobe` says)
```
L=/var/log/task-1207-rzw1; cd $L/bin
t=$(date +%s); sudo -n ./rzw1-bench.sh perf; echo "rc=$? $(( $(date +%s) - t )) s"; tail -6 $L/driver.log
ls -l $L/perf/*/
python3 -I $L/bin/rzw1-report.py $L > $L/summary.md; echo rc=$?
sed -n '/^## 3\./,/^## 4\./p' $L/summary.md
```
`perf` re-runs `perfprobe` itself. rc 4 means it skipped (nothing was changed on the VM; quote its reason: the report then has no section 3 data, which is not a stop). Another non-zero rc is a driver error (as in "Driver errors": `teardown`, then report). Section 3 goes into the report whole. Do not build a conclusion on the symbols beyond what the table shows: one capture per width.

### 6c. The scheduler probe (about 3 min, optional, after 6b)
Only if the report's section 1 says `scheduler=auto` on the leaves and the hard stop allows it:
```
L=/var/log/task-1207-rzw1; cd $L/bin
t=$(date +%s); sudo -n ./rzw1-bench.sh sched; echo "rc=$? $(( $(date +%s) - t )) s"; tail -4 $L/driver.log
python3 -I $L/bin/rzw1-report.py $L > $L/summary.md; echo rc=$?
sed -n '/^## 6\./,/^## Appendix/p' $L/summary.md
```
`sched` runs w3-32K and w11-32K once each with the vdev property `scheduler=on` on every leaf (the property is a pool property of the run, destroyed with the pool), at the rows' own settings: it is a probe, not data of the rows above, and the report keeps it apart (section 6). If `zpool set` refuses the property in this tree, the driver prints why and exits non-zero without a measurement: quote it, not a stop.

### 7. Teardown, end (the VM is left idle)
```
L=/var/log/task-1207-rzw1; cd $L/bin
sudo -n ./rzw1-bench.sh teardown; tail -2 $L/driver.log
lsmod | grep -E '^(zfs|spl|brd|null_blk) '; ls /dev/ram0 /dev/nullb0 2>&1; nproc; cat /sys/devices/system/cpu/online
sudo -n dmesg | sed -n '/task-1207-rzw1: start/,$p' > $L/kmsg.txt; grep -E 'BUG|WARNING|hung_task|blocked for more than|VERIFY|PANIC|Call Trace|Oops' $L/kmsg.txt | tail -40
grep -cE ' (check|smoke|pass [PW][0-9]+|perf|sched) ' $L/driver.log
ps -eo pid=,comm= | grep -wE 'fio|make|cc1|ztest|zfs-tests.sh|zloop.sh|configure|bpftrace|perf'
sudo -n rm -rf /var/tmp/task-1207-rzw1 && sudo -n fstrim -av && df -h /var/tmp
```
Expected: no module loaded, no `/dev/ram0` or `/dev/nullb0`, `nproc` 40, the online list `0-39`, no process listed, no kernel line (report any, with the step it happened in). If the tree was adopted, `rm -rf /var/tmp/task-1207-rzw1` removes only the symlink and leaves TQL9's tree alone; do not remove /var/tmp/task-1206-tql9. Purge the packages $L/apt-install.log lists as NEW, if any. Keep /var/log/task-1207-rzw1 (raw data included). When this step is done the VM is idle with all its CPUs online and the modules unloaded.

## Stop conditions (all in one place)

- step 0's list;
- a fetch failing twice;
- any commit, tree, parent, file list, mode or hash that differs;
- a failed build;
- the plan failing or differing between driver and report;
- `setup` failing on both device types, or `check` or the smoke test stopping or failing as step 3 says (a failed `perfprobe` is not a stop);
- a failed check after W1 or P1;
- a driver error (teardown, then report);
- any `VERIFY`, `PANIC`, `BUG:`, `Oops`, `Call Trace`, `WARNING:` or hung task in the kernel log (capture, report);
- more than 2 h on the VM without the wait for GO, or 21:30Z with no pass running (finish the current one, run the report, then perf and sched only if the driver allows them, then step 7, and say what did not run).

A result against expectations (a flat CPU cost, no aggregation, a CPU-bound or not CPU-bound run), or a pass dropped under the time rule, is a finding, not a stop.

## Report

/var/log/task-1207-rzw1/report.md, and the same text as your final message:

1. **Answers first**, each with the figures it rests on, per the rules written before the run: the summary's closing line, one sentence per question (a) to (d), then section 2 whole (the main table and the supplementary table), the request-size histogram table, and per question what it rests on:
   a. CPU-s/GiB against child reads per MiB (the fit, the CPU-us per child read);
   b. device I/O size against the geometric child size, the aggregated share, the vdev properties `rotational` and `scheduler` and what `vdev_should_queue_io()` does with them, and (if run) the `sched` probe's result;
   c. busy CPUs, CPUs at least 90 % busy and the busiest CPU, the per-width variation;
   d. the 128K controls against w3-32K and w11-32K.
2. summary.md whole, except its final Appendix (the per-pass MiB/s), which stays in the file; sections 3 (perf) and 6 (sched probe) with their reasons if skipped.
3. Setup:
   - kernel, /proc/cmdline, CPUs, lscpu lines, gcc, RAM, cpuidle driver and governor, lsblk, fio version;
   - the tree (adopted or rebuilt, why), kit checks and file hashes, the build time and rc if rebuilt, the srcversions, the plan with its memory line;
   - setup duration, the device type and its parameters, the rotational flag the block layer and ZFS see, the tunables touched (`zfs_arc_max` only), MemAvailable, the `check` duration, the smoke test's two lines, the `perfprobe` result;
   - per pass its start and end time and row order (`raw/P*/order.txt`, driver.log);
   - the time of GO, the time rule's figures ($L/time-rule.txt) and what it dropped;
   - the measured time from GO to the end of step 6c, and the time on the VM without the wait.
4. dmesg findings, the number of visits (check 7, smoke 2, W1 2, P1 to P3 7 each, perf 2, sched 2) and whether any hung, deviations, what could not be run (perf, sched, and why), packages installed and purged, any reboot, end state (modules, devices, CPUs online, `fstrim -av`, `df -h /var/tmp`).
5. What this measurement cannot say: memory-backed devices are not NVMe (no device queue latency, no interrupt coalescing), `null_blk`'s softirq completion is not the NVMe driver's, one VM of 40 vCPUs is not the discussion's host, the discussion's ZFS is 2.2.10 and this is master; say it in one sentence.
