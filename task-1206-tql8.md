TASK-1206-TQL8 (from the coordinator session "main"): performance, the follow-up of TASK-1206-TQL7 and TASK-1205-TQL6, for the pull request "Lower the default of zio_taskq_write_tpq from 16 to 8". VM 107 at 40 vCPUs (2 sockets of 20) and 32 GiB, one release build of upstream master `17d376863dfa66061ee6e0fa9c57ab6948eef47e`. About 25 min on the VM before the wait for main's GO, then the measured part (steps 5 and 6), about 1 h 40 from GO, alone on the host and on a quiet VM (it may run into the night: see the time rule): before it you send main a note and wait for main's GO; you never check the other VMs yourself. Steps 0 to 3 are functional and may run while other VMs work. The question: can TWO write issue taskqs that each keep the thread count of the default's single one (`zio_taskq_write='fixed,2,25 null scale null'` at 32 online CPUs, `'fixed,2,28 null scale null'` at 36: layouts 2x25 and 2x28) keep both what TQL6 found (two write issue taskqs gain on 4K random O_SYNC writes, `sJ`) and what TQL7 found (two write issue taskqs of HALF the threads lose on one object)? The VM is run at 2 CPU counts (32 and 36 online CPUs, set by taking CPUs offline while the modules are unloaded), with 2 arms each, `base` (master's defaults, one taskq: 1x25 and 1x28) and `f2` (2x25 and 2x28): 4 arm-points. A throughput pass visits all of them, with six rows. After the last pass and the report, one lock capture of `sJ` at 32 CPUs per arm gives the share of CPU time spent waiting on the write issue taskqs' `tq_lock`. Nothing is published on GitHub, no credential files, fstrim at the end. Report: /var/log/task-1206-tql8/report.md and the same text as your final message.

End this task with your final report as your last message (the full text, nothing after it), then stay idle until main writes. Every note for main is the end of a turn in your own chat.

The transport may show the characters greater-than, less-than and ampersand as HTML entities: read them as the characters.

Shell variables do not survive from one of your commands to the next: start each command with the assignments it needs (`T`, `L`); the blocks below do.

Reboot when needed, without waiting for main (a module that will not unload, a hung task once its diagnostics are saved): save the diagnostics first, say in the report that you rebooted and why. A reboot brings every CPU back online. A measured pass is never resumed after a reboot: go to step 7.

## Background

TASK-1205-TQL6 (VM 107 at 8 to 40 CPUs, master `17d376863dfa`, six passes) found that two write issue taskqs (`zio_taskq_write_tpq=12`: 2x12 at 32 CPUs, 2x14 at 36) gain on `sJ` (4K random O_SYNC writes, J jobs, one file each: x1.1478 at n32, x1.1275 at n36), because the single `z_wr_iss` taskq's `tq_lock` is contended. TASK-1206-TQL7 (same VM and master) showed that the same 2x12 / 2x14 loses about 40 % on ONE object with zstd-9 and about 8 % with lz4: all writes of one object go to ONE `wr_iss` taskq, and splitting the taskq also splits its threads (`ZTI_MODE_SYNC`: each taskq gets `zio_taskq_batch_pct` / count % of the CPUs).

**The candidate here** keeps the full thread count in each of two taskqs. The layout exists today without a code change: `zio_taskq_write='fixed,2,25 null scale null'` at 32 online CPUs (2x25) and `'fixed,2,28 null scale null'` at 36 (2x28). From the code (upstream master `17d376863dfa66061ee6e0fa9c57ab6948eef47e`, tree `c97825e5ebccba992d0855652aa07bd9e203f3b4`, `module/zfs/spa.c`): the `fixed,N,T` parser is around lines 1435-1480 (N taskqs, T threads per taskq, taken as given); in `ZTI_MODE_FIXED` `spa_taskqs_init()` sets no `TASKQ_THREADS_CPU_PCT` (so threads_max is exactly T); and the dispatch still picks the `wr_iss` taskq by `io_allocator % stqs_count` in any mode (around lines 1708-1715), so one object still goes to one taskq, now of the same 25 or 28 threads as the default's. The cost to watch: 50 and 56 issue threads on 32 and 36 CPUs, where master caps the total at 80 % of the CPUs on purpose (25 and 28). `zio_taskq_write` is a string parameter: the driver writes it before the import and reads it back, and checks the taskqs after the import (count and threads_max exactly as given).

The layouts (taskqs x threads each, n online CPUs, pct = `zio_taskq_batch_pct` 80, alloc = min(4, n / 4)): at 32 CPUs `base` 1x25 and `f2` 2x25, at 36 CPUs `base` 1x28 and `f2` 2x28. The kit's `plan` command proves it (the formula for `base`, the fixed row's own numbers for `f2`, that the two arms of a point differ and that `f2` keeps `base`'s threads in each of its taskqs).

`boot_ncpus` is `num_online_cpus()` (a macro), read at the pool import for the write issue taskqs and when each SPL taskq is created, so a smaller machine is emulated by taking CPUs offline before the modules are loaded. The driver does that at every arm switch: it exports the pool, unloads zfs and spl, sets the CPU set (n/2 CPUs of each package, lowest ids first, cpu0 always online), loads the modules, writes and reads back the parameters (ARC 1 GiB, `zfs_dirty_data_max` 256 MiB, `zio_taskq_write_tpq` 16, `zio_taskq_write` of the arm) and imports the pool. It then checks `nproc`, `getconf _NPROCESSORS_ONLN`, the kernel's online list and the per-CPU lines of /proc/stat against n, and the number of `z_wr_iss` taskqs and their threads_max against the arm's layout, and stops on a mismatch.

What stays at the VM's size, whatever the online CPUs: `num_possible_cpus()` and what is sized from it, the memory, the ARC cap and the RAM disk. That includes the zvol's own request threads (`zvol_threads` and `zvol_num_taskqs` at 0 are sized from `max_ncpus`, `num_possible_cpus()` on Linux): both arms and both points get the same zvol taskqs. An offline-CPU machine is not a smaller VM in those details; the report says so.

## What you fetch (fork https://github.com/tigerblue77/zfs)

| What | Source | Commit | Tree |
|---|---|---|---|
| master (upstream) | https://github.com/openzfs/zfs, branch `master` | `17d376863dfa66061ee6e0fa9c57ab6948eef47e` | `c97825e5ebccba992d0855652aa07bd9e203f3b4` |
| kit | fork branch `vm-kit-tql8` | `aabdc3dc9d2ccfc0984dba9cea0e73fc03f4d84a` (no parent) | `885c7b544ce331e82c7d5e98d15bab4c1897026b` |

The kit holds three files: `tql8-bench.sh` (the driver: `plan`, `setup`, `check`, `smoke`, `lockprobe`, `quiet SECONDS`, `pass NAME [N ...]`, `timerule NAME`, `lock`, `teardown`; read its header), `tql8-report.py` (the summary and the rules below; `--plan` prints the same plan as the driver) and `tql4-lock.py` (TASK-1129-TQL4's lock tool, byte for byte, which `lock` calls; the report does not import it).

## Rows, arms and passes

One pool `tqlp` on one 8 GiB brd RAM disk (`/dev/ram0`), ashift 12, recordsize 128K; at each module load the ARC is capped at 1 GiB, `zfs_dirty_data_max` set to 256 MiB, `zio_taskq_write_tpq` set to 16 (both arms) and the arm's `zio_taskq_write` written, before the import. A row runs fio 5 s of ramp and 20 s measured (time based, so every row takes the same time), on the online CPUs (`--cpus_allowed` set to the online list). `spa_asize_inflation` is 4 during every row except `sJ`, which keeps the default 24 as TQL6's `sJ` did (24 again after each row). At a point of n online CPUs, J = n. Every object has `primarycache=metadata`; the metric is fio's MiB/s, except `sJ` (IOPS):

| Row | Workload | Where |
|---|---|---|
| z1 | 128K sequential writes of half-compressible data (`--buffer_compress_percentage=50 --refill_buffers`), one job, one file | `tqlp/z1`, file `z1.0.0` of 1 GiB (more than `zfs_dirty_data_max`: one writer never comes back to a block within one txg), recordsize 128K, zstd-9 |
| zJ | the same writes, J jobs on disjoint regions of ONE file (same `--filename`, `--size` 32M, `--offset_increment` 32M) | `tqlp/zf`, file `f` of 1152M (36 regions), recordsize 128K, zstd-9 |
| vJ | the same writes, J jobs on disjoint regions of ONE zvol, through its block device, O_DIRECT | `tqlp/zv`, 1152M sparse, volblocksize 128K, zstd-9 |
| lJ | the same writes, J jobs on disjoint regions of ONE file | `tqlp/lf`, file `f` of 1152M, recordsize 128K, lz4 |
| sJ | 4K random writes with `--sync=1 --norandommap --randrepeat=0`, one 32M file per job (as TQL6's sJ), IOPS | `tqlp/sw`, files `s.<i>.0` (36 laid, the first J used), recordsize 4K, no compression |
| wiJ | 128K sequential buffered writes of half-compressible data, one 32M file per job (as TQL6's wiJ) | `tqlp/wi`, files `w.<i>.0` (36 laid, the first J used), recordsize 128K, lz4 |

Room: the six objects hold about 5.7 GiB logical (z1 1 GiB; zf, lf, zv, sw and wi 1152M each), about 4 GiB allocated (sw is incompressible, the rest about half), with the 256 MiB dirty limit and a few txgs in flight, in 8 GiB: no tunable changes. A one-object job's region (32 MiB) is more than its share of a txg (256 MiB / J, about 8 MiB), so a job comes back to a block after several txgs, not inside one; likewise a one-file-per-job row's 32 MiB file.

Besides fio's figures every throughput row records the bytes written to the pool: at the two ends of the CPU window, the pool's io kstat (`nwritten`) and the write sectors of the RAM disk (`<row>.pio`), which the report turns into MiB/s at the pool.

The arms (layout = write issue taskqs x threads each):

| Online CPUs | `base` (`zio_taskq_write='sync null scale null'`) | `f2` |
|---|---|---|
| 32 | 1x25 | `fixed,2,25 null scale null`: 2x25 |
| 36 | 1x28 | `fixed,2,28 null scale null`: 2x28 |

Passes. W1 is the warm-up (n=32, `base` then `f2`, rows z1, z32 and s32, not reported). P1 to P6 are the throughput passes, each visiting both points: odd passes with n ascending, even passes descending; the arms of a point rotated by the pass number (the arm order of P_k is the point's list, rotated left by (k - 1) modulo 2), so that each arm takes each position three times in six passes. The driver derives all of it from the pass name; the order that ran is in `raw/P<k>/order.txt`. A visit is: the arm switch, then the rows z1, zJ, vJ, lJ, sJ, wiJ.

**Lock capture** (step 6b, after the report, outside the measured data): `tql8-bench.sh lock` first runs `lockprobe` (1 s of `perf` on the idle VM: the `lock:contention_begin` events exist and their call chains have resolved kernel frames); if it fails it prints why and exits 4 without doing anything, and the task reports the reason (never install anything for it without saying so in the report: `perf` and its package are not on the allowed list of "Packages" below, so a missing `perf` is a skip, not an install). Otherwise it switches to n=32 `base`, runs `sJ` for 5 s of ramp plus 18 s and records 10 s of `lock:contention_begin` and `lock:contention_end` on every CPU from 2 s after the ramp (16-frame kernel call chains), then the same for `f2`; `tql4-lock.py agg` turns each capture into `$L/lock/n32/<arm>/sJ.agg.md` and `.agg.tsv`, and the capture is deleted. The report's section 5 gives, per arm, the share of CPU time spent waiting on the `z_wr_iss` taskqs' `tq_lock` and on all taskq `tq_lock`s. The fio figures of these two rows are not used.

Projected, from TQL6's and TQL7's figures (an arm switch about 13 s, plus a few seconds to read the files and the zvol again, about 20 s; a row about 31 s): an arm-point about 3 min 25 s (20 + 6 x 31 s), a pass of 4 about 14 min, W1 about 3 min 45 s, the quiet check 1 min, the report 1 min, the lock captures about 5 min (2 x about 35 s, 2 arm switches, the processing): **about 1 h 35 from GO** (1 + 3.75 + 6 x 14 + 1 + 5 = 95 min) to the end of step 6b. Before GO: build about 5 min, setup about 4 min (zstd-9 writes of the objects), `check` (4 arm switches) and `smoke` about 5 min, `lockprobe` 1 min.

**Time rule** (the VM is the only one running, so it may run into the night; it must be left idle before 23:30Z of the UTC day of W1's start). Before P4, P5 and P6, in this order: `tql8-bench.sh timerule Pk` prints, and appends to $L/time-rule.txt, the number of passes done and their mean duration (from the passes' `t0` and `t1`), now, the projected end = now + that mean + 5 min, and the limit 23:00Z of the UTC day of W1's start; it exits 0 (run the pass) or 3 (the projected end is after the limit: run neither this pass nor the later ones, and go on to the report). With GO before about 21:25Z nothing is dropped; the rule drops P6 for a later GO than about 21:25Z, P5 after about 21:40Z and P4 after about 21:55Z. Say in the report what was dropped and why: below 6 passes the sign-flip p cannot reach 0.05, so only the every-pass condition below can give a verdict, and the arm-position balance is incomplete. P1 to P3 are not subject to this rule. **Hard stop, for every pass and for the lock captures** (the driver enforces it and refuses with an error): never start a pass when `date -u` plus 20 minutes is after 23:30Z of that day (the lock captures: plus 15 minutes); go on to the report (and, if the lock captures cannot start either, to step 7) instead.

## Written before the run: what the results decide

`tql8-report.py` applies these rules; quote its figures, recompute none by eye. An arm is a value of `zio_taskq_write` at a point n (`base` the baseline); every comparison is of `f2` against `base` at the same n in the same pass.

- **Throughput verdict** per point n and row: over the passes that hold both arms, ratio = f2 / base of the row's metric (fio's MiB/s, IOPS for sJ) in the same pass; the geometric mean and the exact sign-flip permutation p (two-sided) of the ratios; **spread** = (max - min) / (2 x median) of base's metric over the same passes. With at least 3 passes: "higher" if geo >= 1.03 and (p <= 0.05 or every ratio above 1 + max(3 %, spread)); "lower" if geo <= 0.97 and (p <= 0.05 or every ratio below 1 - max(3 %, spread)); otherwise "no difference shown". The pool's MiB/s, p99 and CPU-seconds per GiB are listed as ratios, not part of the decision.
- **Best layout** per point and row: the arm with the highest geometric mean (`base` counts as 1.0).
- **Does f2 keep both?** (section 3 and the closing line, one sentence each):
  - (a) whether f2 loses on any one-object row z1, zJ, vJ, lJ (a "lower" verdict or a ratio below 0.97), and by how much (every such row, the worst first);
  - (b) f2's ratio and verdict on sJ at n32 and n36, with TQL6's tpq12 ratios on its sJ row (x1.1478 at n32, x1.1275 at n36; another run, a cross-run reference only) quoted beside it;
  - (c) f2's ratio and verdict on wiJ, with its CPU-seconds per GiB and p99 ratios.
- **Lock capture** (section 5, one capture per arm, a figure and not a verdict): the share of CPU time spent waiting on the `z_wr_iss` taskqs' `tq_lock` and on all taskq `tq_lock`s, sJ at n32, `base` and `f2`.
- **Noise:** steal above 1 % on a row is listed with its pass; the arm-position tables; the layout table (the arm's expected layout against what the pool had, every row `yes`).

## Rules for this task

- **Tree:** /var/tmp/task-1206-tql8/repo (one blob-less clone) with the worktree /var/tmp/task-1206-tql8/master (release build only).
- **Logs and results:** /var/log/task-1206-tql8/.
- **Root:** work as root through `sudo -n` as usual.
- **What the driver checks:** it puts the tree first in PATH, checks that `zpool` comes from it, and at each arm switch:
  - checks that the loaded spl and zfs srcversions are the tree's (the build-ids are recorded in `layout.txt`);
  - sets the CPU set, reads each `online` file back, and checks `nproc`, `getconf _NPROCESSORS_ONLN`, the online list and /proc/stat against n;
  - writes the arm's parameters (`zio_taskq_write_tpq` 16 and `zio_taskq_write`, a string, included) and reads each back before the import;
  - checks the write issue taskqs and their threads_max after the import against the arm's layout: the formula for `base`, the count and threads of the fixed row exactly as given for `f2` (and that `zio_taskq_write` reads back as the arm's row, and that the layout is the plan's);
  - waits for the zvol's block device after the import.
- **CPUs:** the driver writes `/sys/devices/system/cpu/cpu<N>/online` for every CPU but cpu0, and puts every CPU back online at `teardown`. Nothing else touches CPU hotplug; `smpboot: CPU n is now offline` and `... is up` lines in the kernel log are expected.
- **Devices:** the pool sits on `/dev/ram0` from the brd module, which the driver loads and unloads; it refuses to start if `/dev/ram0` exists. The only zvol is `tqlp/zv` on that pool. VM 107's disks are never touched: no `zpool create`, `zpool import`, `zpool labelclear`, `wipefs`, `mkfs`, `dd` or partitioning on any disk. Touch no other pool, disk or device; never `zpool import -a`.
- **Alone:** this is a performance measurement. Nothing else runs on this VM from step 5 to the end of step 6, the report included (no build, ztest, ZTS, second fio, bpftrace or perf), except the driver's own `perf` in the lock captures of step 6b, which run after the report.
- **Packages:** `fio` may be installed if missing; keep the apt output in $L/apt-install.log and at the end purge exactly the packages it lists as NEW. Nothing else is installed: `perf` (the `linux-perf` package) is not installed for the lock captures, and a missing `perf` is a skip that the report states (main decides about an install).
- **Fetch failures and mismatches:** if a fetch or the clone fails, wait 1 minute and try once more, then stop and report. If a commit, a tree, a parent, the kit's file list, a mode or a hash differs, stop and report the outputs as they are: do not edit, retype or repair any file, and compare each value with the program, not by eye.
- **Long commands** (a build, `setup`, `check`, a pass, a chain of passes): if your shell tool cannot wait for one in the foreground, start that one command with the tool's own background mode and wait until it exits (no `&`, no `nohup`), reading `tail -3 $L/driver.log` every few minutes. Several passes may run as one background chain that stops at the first non-zero exit status, as long as the checks after W1 and P1 and the time rule before each of P4 to P6 are applied where they stand.
- **Driver errors:** if the driver stops with an error (driver.log then ends with an `error:` line), run `teardown`, then report; do not retry a measured pass on your own (the driver refuses a pass name that already exists).
- **Kernel log:** if it shows `VERIFY`, `PANIC`, `BUG:`, `Oops`, `Call Trace`, `WARNING:` or a hung task, stop, capture `sudo -n dmesg | tail -100` into $L/dmesg-stop.txt and report (reboot first only if the VM is unusable, as said above).
- **Hangs:** a hang in `zpool export`, `zpool import`, a module unload or a CPU offline (an arm switch) is a finding to report with `cat /proc/<pid>/stack` of the hung command, not something to work around.

## Steps

### 0. State (T0 = when you start this step)
```
echo "T0=$(date +%s)"; date -u; uname -r; cat /proc/cmdline; nproc; lscpu | grep -E '^(Socket|Core|Thread|NUMA node)'; grep -m1 'model name' /proc/cpuinfo; free -m; df -h /var/tmp; gcc --version | head -1
lsmod | grep -E '^(zfs|spl|brd) '; ls /dev/ram0 2>&1; ls -d /var/tmp/task-1206-tql8 /var/log/task-1206-tql8 2>&1; lsblk -d -o NAME,SIZE,TYPE
ls -d /lib/modules/$(uname -r)/build; modinfo -F filename brd
command -v fio python3 git make gcc getconf nproc awk dd udevadm perf; fio --version; python3 --version; perf --version 2>&1 | head -1
cat /sys/devices/system/cpu/online; ls /sys/devices/system/cpu/cpu*/online | wc -l; ls /sys/devices/system/cpu/cpu0/online 2>&1
for p in /sys/devices/system/cpu/cpu[0-9]*/topology/physical_package_id; do cat $p; done | sort -n | uniq -c
cat /sys/devices/system/cpu/cpuidle/current_driver /sys/devices/system/cpu/cpuidle/current_governor 2>&1
ps -eo pid=,comm= | grep -wE 'fio|make|cc1|ztest|zfs-tests.sh|zloop.sh|configure|bpftrace|perf'
```
Stop and report, changing nothing, if any of these holds:
- `nproc` is not 40, `/sys/devices/system/cpu/online` is not `0-39`, the package count is not 20 CPUs in package 0 and 20 in package 1, fewer than 39 `online` files exist, or less than 24000 MB are available;
- `uname -r` does not start with `6.12.`;
- a zfs, spl or brd module is loaded, or `/dev/ram0` exists;
- one of the two task directories exists;
- the kernel build directory, the brd module, `getconf`, `dd` or `udevadm` is missing;
- /var/tmp has less than 20 GiB free;
- /proc/cmdline holds `slub_debug`, `kasan`, `kmemleak`, `page_poison`, `init_on_free` or `init_on_alloc=1`, or `nosmt`, `maxcpus`, `nr_cpus`, `isolcpus`, `nohz_full`;
- a build, test, fio, bpftrace or perf runs.

Record threads per core and NUMA nodes as lscpu says them (not a stop). Then, only if `fio` is missing:
```
L=/var/log/task-1206-tql8; sudo -n mkdir -p $L && sudo -n chown "$(id -un)" $L
sudo -n apt-get install -y fio > $L/apt-install.log 2>&1; echo rc=$?; grep -A3 'NEW packages' $L/apt-install.log
```
And in every case (put T0 for `<T0>`):
```
L=/var/log/task-1206-tql8; T=/var/tmp/task-1206-tql8
sudo -n mkdir -p $T $L/bin && sudo -n chown "$(id -un)" $T $L $L/bin
printf 'T0=%s\nSHAPE=40x2\n' "<T0>" > $L/env
```

### 1. Kit, fetched from the fork branch
```
L=/var/log/task-1206-tql8; T=/var/tmp/task-1206-tql8
cd $L/bin && git init -q . && git fetch -q --depth 2 https://github.com/tigerblue77/zfs vm-kit-tql8
git rev-parse FETCH_HEAD 'FETCH_HEAD^{tree}'; git rev-parse -q --verify 'FETCH_HEAD~1' || echo "no parent"
test "$(git rev-parse FETCH_HEAD)" = aabdc3dc9d2ccfc0984dba9cea0e73fc03f4d84a && echo kit commit OK
test "$(git rev-parse 'FETCH_HEAD^{tree}')" = 885c7b544ce331e82c7d5e98d15bab4c1897026b && echo kit tree OK
git checkout -q FETCH_HEAD && git ls-files -s | awk '{print $1, $4}'
printf '%s  %s\n' \
    d7c90d48cc998f62ca061d9407a3f4d834c1f70e8a22ab6a8c6ea536a575b6cb tql8-bench.sh \
    669d06386560e9e5604b4aefba2586bc54288b79233e04618fdc1b55e1760166 tql8-report.py \
    55d0add5fafc97f25c8461470e5561f0ea9e6ccea699edfa3f819051ed96f18b tql4-lock.py > $T/kit.sha256
sha256sum -c $T/kit.sha256 && rm $T/kit.sha256
bash -n tql8-bench.sh && echo syntax-ok; for f in tql8-report.py tql4-lock.py; do python3 -I -c "import ast; ast.parse(open('$f').read())" && echo "$f py-ok"; done; git status --porcelain | wc -l; ls -l tql8-bench.sh
```
Expected: `no parent`; the two `OK` lines; exactly three entries, `100755 tql8-bench.sh`, `100644 tql4-lock.py` and `100644 tql8-report.py`; three `OK` from `sha256sum -c`; `syntax-ok`; two `py-ok`; 0; `-rwxr-xr-x`.

### 2. Tree and release build (about 6 min)
```
T=/var/tmp/task-1206-tql8; L=/var/log/task-1206-tql8
git clone -q --filter=blob:none --no-checkout --single-branch --branch master https://github.com/openzfs/zfs.git $T/repo
cd $T/repo && git log --oneline -1 17d376863dfa66061ee6e0fa9c57ab6948eef47e
test "$(git rev-parse 17d376863dfa66061ee6e0fa9c57ab6948eef47e)" = 17d376863dfa66061ee6e0fa9c57ab6948eef47e && echo master commit OK
test "$(git rev-parse '17d376863dfa66061ee6e0fa9c57ab6948eef47e^{tree}')" = c97825e5ebccba992d0855652aa07bd9e203f3b4 && echo master tree OK
git merge-base --is-ancestor 17d376863dfa66061ee6e0fa9c57ab6948eef47e origin/master && echo "commit is on master"
git worktree add -q --detach $T/master 17d376863dfa66061ee6e0fa9c57ab6948eef47e
printf '%s  %s\n' \
    aa5fbaee72b2509a717cf4dbdb010a9045f02e9f856e88ad49e263dc78761d61 $T/master/module/zfs/spa.c \
    85d49ddbb567e460411a446504213d2275fbf46ce099cf1f8fc48c5b399bbf35 $T/master/module/zfs/spa_misc.c \
    b8b0089493527d63dc1769efae43b92a69561a533cd50e081dd23b794f79d32d $T/master/module/os/linux/spl/spl-taskq.c \
    be31510828342e582cdc11c93ed51d175c177e3d10b7ffe7d285ad1d5876e32d $T/master/module/zfs/zio.c > $T/code.sha256
sha256sum -c $T/code.sha256 && rm $T/code.sha256
grep -n 'define.boot_ncpus' $T/master/include/os/linux/spl/sys/sysmacros.h
```
Expected: `master commit OK`, `master tree OK`, `commit is on master`, four `OK` from `sha256sum -c`, and `boot_ncpus` defined as `num_online_cpus()`. Then build, release (no `--enable-debug`), `make -j24`:
```
T=/var/tmp/task-1206-tql8; L=/var/log/task-1206-tql8
cd $T/master && t=$(date +%s) && ./autogen.sh > $L/autogen.log 2>&1 && ./configure > $L/configure.log 2>&1 && nice -n 10 make -j24 > $L/build.log 2>&1; echo "master rc=$? $(( $(date +%s) - t )) s"
for m in spl zfs; do echo "$m $(modinfo -F vermagic $T/master/module/$m.ko | cut -d' ' -f1) $(modinfo -F srcversion $T/master/module/$m.ko)"; done
ls -l $T/master/zpool $T/master/zfs $T/master/scripts/zfs.sh
```
Expected: rc 0; modules built for `uname -r`; `zpool`, `zfs` and `scripts/zfs.sh` present. On a failed build, quote `grep -nE 'error:|Error [0-9]' $L/build.log | head -20` and stop. Record both srcversions.

### 3. Plan, setup, arm check, smoke test and lock probe (about 15 min, functional)
```
L=/var/log/task-1206-tql8; cd $L/bin
./tql8-bench.sh plan | tee $L/plan.txt | tail -3; echo "rc=${PIPESTATUS[0]}"
python3 -I tql8-report.py --plan | diff - $L/plan.txt && echo "report plan = driver plan"
grep -c '^| [0-9]' $L/plan.txt
```
Expected: the last line `PLAN OK: 4 arm-points over 2 points; ...`, rc 0, `report plan = driver plan`, and 4 table rows (`base` 1x25 and `f2` 2x25 at 32, `base` 1x28 and `f2` 2x28 at 36, each equal to its `expected` column). If the plan fails or the two differ, stop and report them: the formula, the fixed rows and the arms disagree.
```
L=/var/log/task-1206-tql8; cd $L/bin
echo "task-1206-tql8: start" | sudo -n tee /dev/kmsg > /dev/null
t=$(date +%s); sudo -n env BRD_KB=8388608 JOBS_MAX=40 ./tql8-bench.sh setup; echo "rc=$? $(( $(date +%s) - t )) s"; tail -2 $L/driver.log
cat $L/setup-zpool-list.txt $L/setup-zfs-list.txt $L/setup-taskqs.txt; free -m
```
`setup` loads master's modules with every CPU online and the defaults (`base`), loads brd, creates the pool, the datasets `z1`, `zf`, `lf`, `sw` (recordsize 4K, no compression), `wi` (lz4) and the sparse zvol `zv` (it reads each compression, each recordsize that matters and the zvol's volblocksize back, and stops on a difference) and writes the six objects (`sw` and `wi` as 36 files of 32M each). If it stops, run `teardown` before trying once more.

Expected: `wr_iss taskqs 2 (expected 2) threads_max 16 16 (expected 16 each) at n=40 arm=base` and `wr_iss_h taskqs 0`. Record the setup duration, the pool's size and allocated space, the objects' compress ratios and used space (`lused` of z1 1 GiB, of zf, lf, zv, sw and wi 1152M), and MemAvailable after setup. Allocated space above 5 GiB is a stop (the rows would not have room).

Then every arm-point once, without rows (4 switches; it ends on 36 CPUs, f2):
```
L=/var/log/task-1206-tql8; cd $L/bin
t=$(date +%s); sudo -n ./tql8-bench.sh check; echo "rc=$? $(( $(date +%s) - t )) s"
for f in $(printf '%s\n' $L/check/n*/*/layout.txt | sort -V); do printf '%s | %s | %s | %s | %s\n' "${f#$L/check/}" "$(grep -m1 '^nproc' $f)" "$(grep -m1 '^packages online' $f)" "$(grep -m1 '^zio_taskq_write=' $f)" "$(grep -m1 '^wr_iss taskqs' $f)"; done
nproc; cat /sys/devices/system/cpu/online
```
Expected rc 0 and 4 lines; each arm-point as in the arms table (the driver stops otherwise): `nproc` n, `packages online 0:<n/2> 1:<n/2>`, the `zio_taskq_write` row of the arm (`sync null scale null`, `fixed,2,25 null scale null` at n=32, `fixed,2,28 null scale null` at n=36) and `wr_iss taskqs C (expected C) threads_max ... (expected M each)`: 1 of 25 and 2 of 25 at n=32, 1 of 28 and 2 of 28 at n=36. If it stops, quote its output and the last lines of driver.log, run `teardown` and report.

Then the smoke test: one visit of n=32 `base` with the six rows at 1 s of ramp and 4 s measured, to see that fio takes the rows' options on this VM (shared `--filename` with `--offset_increment`, the zvol's block device, O_DIRECT, `--sync=1` random 4K writes, the per-job files of `sw` and `wi`). Its data is kept in $L/smoke, not in the report:
```
L=/var/log/task-1206-tql8; cd $L/bin
t=$(date +%s); sudo -n ./tql8-bench.sh smoke; echo "rc=$? $(( $(date +%s) - t )) s"
ls -l /dev/zvol/tqlp/zv; ls $L/smoke | head -30; tail -4 $L/driver.log
for f in $L/smoke/*.fio.log; do echo "== $f"; head -5 $f; done
```
Expected: rc 0, six lines (`z1`, `z32`, `v32`, `l32`, `s32`, `wi32`) each with `bw_bytes` (and `iops`) figures of the write section above 0, and pool figures in `pio` (the kstat value, or `-` where the pool has no io kstat, and the RAM disk's sectors, or `-` where brd keeps no statistics; if both are `-` or unchanged for a row, say so, the report then has no pool column for it, which is not a stop), and the `.fio.log` files empty or with warnings only. If fio refuses an option or a row fails (rc not 0, `bw_bytes` 0), run `teardown`, quote the `.fio.log` and the driver.log tail, and report: do not edit the kit. A fio line that says a size or an offset was adjusted is quoted in the report.

Last, whether the lock capture can work here (1 s of `perf` on the idle VM; no pool is needed, nothing is installed):
```
L=/var/log/task-1206-tql8; cd $L/bin
sudo -n ./tql8-bench.sh lockprobe; echo "rc=$?"
cat /proc/sys/kernel/perf_event_paranoid /proc/sys/kernel/kptr_restrict; ls /sys/kernel/tracing/events/lock/contention_begin 2>&1 | head -2
```
Expected: rc 0 and `lock capture possible: ...`. On rc 4 it prints the reason (no `perf`, the events cannot be recorded, no kernel frames, no symbols): that is not a stop. `lock` in step 6b will then skip, and the report says so with the reason quoted. Never install `perf` or anything else for it without main's say-so.

### 4. Note to main, then wait for GO

Steps 5 and 6 must run alone on the host, on a quiet VM: the test VMs share one hypervisor, which also carries production load. You do not check the other VMs yourself; main does.

End your turn with the interim results:
- step 0's cmdline, nproc, lscpu, gcc, lsblk, the CPU topology lines and the cpuidle lines;
- the build line (rc, time) and the srcversions;
- the plan's last line;
- setup duration, pool size, allocated space, the compress ratios and MemAvailable;
- the 4 `check` lines and the `check` duration;
- the smoke test's six lines and its duration;
- the `lockprobe` result (its line and the three figures above);
- the current UTC time, and the projected figures: GO to the end of step 6b about 1 h 35, P4 dropped after a GO of about 21:55Z, P5 after about 21:40Z, P6 after about 21:25Z; the hard stop for starting a pass is 23:10Z.

As the very last line, write exactly:

`TASK-1206-TQL8 READY-TO-MEASURE (VM 107, 40 vCPUs: about 1 h 35 alone on the host from GO, six passes need a GO by 21:25Z). Waiting for GO.`

Then do nothing until main writes. Go on to step 5 only on a message from main that contains `GO TASK-1206-TQL8`; note the time of GO. On `HOLD`, keep waiting. On `ABORT TASK-1206-TQL8`, go to step 7. Nothing runs while you wait (pool imported and idle, 32 CPUs online after the smoke test: the first `pass` puts its CPU set in place itself).

### 5. Quiet check and warm-up (about 5 min)
```
L=/var/log/task-1206-tql8; cd $L/bin
date -u; sudo -n ./tql8-bench.sh quiet 60; tail -1 $L/driver.log
sudo -n ./tql8-bench.sh pass W1; echo rc=$?
grep -H -E '^(arm|spl srcversion|zfs srcversion|nproc|cpus online|packages online|zfs_arc_max|zfs_dirty_data_max|spa_asize_inflation|zio_taskq_write_tpq|zio_taskq_batch_pct|zio_taskq_write|brd|JOBS_MAX|wr_iss)' $L/raw/W1/n32/*/layout.txt
grep -H -E '^(spa_asize_inflation|arm)' $L/raw/W1/n32/*/*.snap0
```
If steal is above 1 % or load1 above 2 at the end of the quiet check, wait 2 minutes, run it once more, and go on either way, saying so.

After W1, check:
- every row `rc=0` in driver.log;
- the two arms' `layout.txt` name the tree $T/master and the srcversions of step 2, `nproc 32`, `zfs_arc_max=1073741824`, `zfs_dirty_data_max=268435456`, `spa_asize_inflation=24`, `zio_taskq_write_tpq=16` in both, `zio_taskq_write=sync null scale null` (base) and `zio_taskq_write=fixed,2,25 null scale null` (f2), `brd 16777216 sectors`, `JOBS_MAX=40 REGION_MB=32 FILE_MB=1152 Z1_MB=1024 ZV_DIRECT=1`, and 1 taskq of 25 threads (base) and 2 of 25 (f2);
- every `.snap0` says `spa_asize_inflation 4` (24 for the `s32` row) and its own `arm`;
- each W1 row has a `.pio` with two lines.

If one of these checks fails, run `teardown` and report.

### 6. The passes, the report and the lock captures (about 1 h 30)
```
L=/var/log/task-1206-tql8; cd $L/bin
sudo -n ./tql8-bench.sh pass P1; echo rc=$?
```
After P1, check before going on:
- every row `rc=0` in driver.log (`grep -c 'row .* rc=0' $L/driver.log` is 36: the smoke test's 6, W1's 6 and P1's 24);
- `cat $L/raw/P1/order.txt` is two lines, n ascending (32 then 36), each point's arms in the table's order; `ls $L/raw/P1/n*/*/*.cpu | wc -l` is 24, and `ls $L/raw/P1/n*/*/*.pio | wc -l` is 24;
- the layout table is all `yes`: `python3 -I $L/bin/tql8-report.py $L | sed -n '/^## Taskq layout/,/^## Per point/p'` (4 rows, no `NO`, each with its CPU set);
- the pool table has figures: `python3 -I $L/bin/tql8-report.py $L | sed -n '/^## Bytes written/,/^## Appendix/p'` (24 rows with a `src` that is not `n/a`; say which counter was used).

Then P2 and P3, and the rest as one chain, each of P4 to P6 after its time rule:
```
L=/var/log/task-1206-tql8; cd $L/bin
for p in P2 P3; do sudo -n ./tql8-bench.sh pass $p || { echo "rc=$? at $p"; break; }; done
```
```
L=/var/log/task-1206-tql8; cd $L/bin
for p in P4 P5 P6; do
    sudo -n ./tql8-bench.sh timerule $p; r=$?
    if [ "$r" -eq 3 ]; then echo "dropped from $p"; break; fi
    if [ "$r" -ne 0 ]; then echo "timerule rc=$r at $p"; break; fi
    sudo -n ./tql8-bench.sh pass $p || { echo "rc=$? at $p"; break; }
done
```
`timerule` writes its figures into $L/time-rule.txt (the report quotes them). The driver itself refuses to start any pass (P1 to P6) when now + 20 minutes is after 23:30Z of W1's UTC day (an `error:` line, rc 1: that is the hard stop, not a failure: go on to the report). Then, in every case:
```
L=/var/log/task-1206-tql8; cd $L/bin
python3 -I $L/bin/tql8-report.py $L > $L/summary.md; echo rc=$?
grep -c . $L/summary.md; sed -n '/^## Closing line/,$p' $L/summary.md
```
Expected: the report rc 0 and the closing line (three sentences, (a), (b), (c)).

### 6b. The lock captures (about 5 min, after the report; skipped as `lockprobe` says)
```
L=/var/log/task-1206-tql8; cd $L/bin
t=$(date +%s); sudo -n ./tql8-bench.sh lock; echo "rc=$? $(( $(date +%s) - t )) s"; tail -6 $L/driver.log
ls -l $L/lock/n32/*/
python3 -I $L/bin/tql8-report.py $L > $L/summary.md; echo rc=$?
sed -n '/^## 5\./,/^## Appendix/p' $L/summary.md; head -3 $L/lock/n32/*/sJ.agg.md | cut -c1-300
```
`lock` re-runs `lockprobe` itself. rc 4 means it skipped (nothing was changed on the VM; quote its reason, the report then has no section 5 data, which is not a stop). Another non-zero rc is a driver error (as in "Driver errors": `teardown`, then report). The tables of the report's section 5 go into the report whole, with `$L/lock/n32/*/sJ.agg.md`'s "By taskq" table (the first 10 rows) of each arm. If a capture is empty or its `.rec.log` names an error or lost events (`grep -il -E 'error|invalid|not supported|lost' $L/lock/n32/*/*.rec.log`), quote it. Do not build a conclusion on the lock figures beyond the numbers: one capture per arm.

### 7. Teardown, end (the VM is left idle, every CPU online)
```
L=/var/log/task-1206-tql8; cd $L/bin
sudo -n ./tql8-bench.sh teardown; tail -2 $L/driver.log
lsmod | grep -E '^(zfs|spl|brd) '; ls /dev/ram0 2>&1; nproc; cat /sys/devices/system/cpu/online; ls /sys/devices/system/cpu/cpu[0-9]*/online | while read f; do cat $f; done | sort | uniq -c
sudo -n dmesg | sed -n '/task-1206-tql8: start/,$p' > $L/kmsg.txt; grep -E 'BUG|WARNING|hung_task|blocked for more than|VERIFY|PANIC|Call Trace|Oops' $L/kmsg.txt | tail -40
grep -cE '^[0-9:]+ (check|smoke|lock|pass [PW][0-9]+) n=[0-9]+ arm ' $L/driver.log
ps -eo pid=,comm= | grep -wE 'fio|make|cc1|ztest|zfs-tests.sh|zloop.sh|configure|bpftrace|perf'
sudo -n rm -rf /var/tmp/task-1206-tql8 && sudo -n fstrim -av && df -h /var/tmp
```
Expected:
- no module loaded, no `/dev/ram0`, `nproc` 40, the online list `0-39`, all 39 `online` files at 1, no process listed, no kernel line other than CPU hotplug messages (report any, with the step it happened in);
- 33 arm switches with every pass and the lock captures run (4 in `check`, 1 in `smoke`, 2 in W1, 4 in each of the six passes, 2 in `lock`; the `smoke` line of driver.log reads `smoke n=32 arm base` and is counted by the pattern above), each a reload of spl and zfs with a CPU set: say how many ran and that none hung.

Purge the packages $L/apt-install.log lists as NEW, if any. Keep /var/log/task-1206-tql8 (raw data included). When this step is done the VM is idle with all its CPUs online and the modules unloaded; the owner reshapes it from the host.

## Stop conditions (all in one place)

- step 0's list;
- a fetch failing twice;
- any commit, tree, parent, file list, mode or hash that differs;
- a failed build;
- the plan failing or differing between driver and report;
- `setup` stopping, or more than 5 GiB allocated after it;
- `check` or the smoke test stopping or failing as step 3 says (a failed `lockprobe` is not a stop);
- a failed check after W1 or P1;
- a driver error (teardown, then report), including a CPU that will not go offline or online;
- any `VERIFY`, `PANIC`, `BUG:`, `Oops`, `Call Trace`, `WARNING:` or hung task in the kernel log (capture, report);
- more than 3 h 30 on the VM without the wait for GO, or 23:10Z with no pass running (finish the current pass, run the report, then step 6b if its 15 minute margin before 23:30Z holds, then step 7, and say what did not run).

A result against expectations, or passes dropped under the time rule, is a finding, not a stop.

## Report

/var/log/task-1206-tql8/report.md, and the same text as your final message:

1. **Answers first**, each with the figures it rests on, per the rules written before the run:
   a. **Does f2 keep both?** The summary's closing line (three sentences: (a) does f2 lose on any one-object row z1, zJ, vJ, lJ, and by how much; (b) f2's ratio and verdict on sJ at n32 and n36, with TQL6's tpq12 ratios (x1.1478, x1.1275, another run) beside them; (c) f2 on wiJ, with its CPU-s/GiB and p99 ratios), then section 3 whole (the layouts, the ratio grid of the six rows at the two points, and the tables (a), (b) and (c)).
   b. **Throughput**: the "Verdicts" table (section 1) whole; the "Best layout" table (section 2) whole; per row, one sentence on what f2 does against base at n32 and n36 and whether it is shown; the pool table ("Bytes written to the pool") whole, with the counter used, and one sentence on whether the pool's throughput says the same as fio's.
   c. **Taskqs**: the "Taskq layout per point and arm" table whole, and the cost of f2's extra issue threads (50 and 56 on 32 and 36 CPUs) as the CPU-s/GiB ratios show it.
   d. **Lock capture**: section 5 whole (or why it was skipped, with `lockprobe`'s reason), the "By taskq" table (first 10 rows) of each arm's `sJ.agg.md`, and one sentence on how the z_wr_iss and all-taskq shares compare between the arms (and with the pull request body's 27.4 % against 3.3 %).
   e. **Noise**: the quiet check, section 4 whole (the noise table and the arm-position tables), and what the offline-CPU emulation does not reproduce (possible CPUs and what is sized from them, the zvol's request threads included, memory), in one sentence.
2. summary.md whole, except its final Appendix (the per-pass metrics), which stays in the file.
3. Setup:
   - kernel, /proc/cmdline, CPUs, packages and lscpu lines, gcc, RAM, cpuidle driver and governor, lsblk, fio version;
   - kit checks, code checks and file hashes, the build time and rc, the srcversions, the plan;
   - setup duration, pool size and allocated space, the objects' compress ratios, MemAvailable, the `check` duration and its 4 lines, the smoke test's 6 lines, the `lockprobe` result;
   - per pass its start and end time and arm orders (`raw/P*/order.txt`, driver.log);
   - the time of GO, the time rule's figures ($L/time-rule.txt) and what it dropped;
   - the measured time from GO to the end of step 6b, and the time on the VM without the wait.
4. dmesg findings, the number of arm switches and whether any hung, deviations, what could not be run (the lock captures, if skipped, and why), packages installed and purged, any reboot, end state (modules, `/dev/ram0`, CPUs online, `fstrim -av`, `df -h /var/tmp`).
