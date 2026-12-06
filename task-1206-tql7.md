TASK-1206-TQL7 (from the coordinator session "main"): performance, the follow-up of TASK-1205-TQL6. VM 107 at 40 vCPUs (2 sockets of 20) and 32 GiB, one release build of upstream master `17d376863dfa66061ee6e0fa9c57ab6948eef47e`. About 20 min on the VM before the wait for main's GO, then the measured part (steps 5 and 6), about 1 h 05 from GO, alone on the host and on a quiet VM: before it you send main a note and wait for main's GO; you never check the other VMs yourself. Steps 0 to 3 are functional and may run while other VMs work. The question: does `zio_taskq_write_tpq` 12 (two write issue taskqs at 32 and 36 CPUs) lose against the current 16 (one) when the writes go to ONE object (one file, one zvol) and the compression stage is slow (zstd-9) or the file is shared by many writers (lz4)? It is the pair of cases the reviewer of the pull request "Lower the default of zio_taskq_write_tpq from 16 to 8" asked for and TQL6 never measured. The VM is run at 2 CPU counts (32 and 36 online CPUs, set by taking CPUs offline while the modules are unloaded), with 2 arms each, tpq16 (master's default, the baseline) and tpq12: 4 arm-points. A throughput pass visits all of them. Nothing is published on GitHub, no credential files, fstrim at the end. Report: /var/log/task-1206-tql7/report.md and the same text as your final message.

End this task with your final report as your last message (the full text, nothing after it), then stay idle until main writes. Every note for main is the end of a turn in your own chat.

The transport may show the characters greater-than, less-than and ampersand as HTML entities: read them as the characters.

Shell variables do not survive from one of your commands to the next: start each command with the assignments it needs (`T`, `L`); the blocks below do.

Reboot when needed, without waiting for main (a module that will not unload, a hung task once its diagnostics are saved): save the diagnostics first, say in the report that you rebooted and why. A reboot brings every CPU back online. A measured pass is never resumed after a reboot: go to step 7.

## Background

TASK-1205-TQL6 (VM 107 at 8 to 40 CPUs, master `17d376863dfa`, six passes) found that `zio_taskq_write_tpq=12` holds where 8 does not, on rows of 32 or more writers each on its own file. The reviewer then asked for the cases it did not measure: several threads writing different regions of ONE file, one zvol with many writers, and a slower zstd setting, because the single-file lz4 row is bound by one CPU's memcpy.

**From the code** (upstream master `17d376863dfa66061ee6e0fa9c57ab6948eef47e`, tree `c97825e5ebccba992d0855652aa07bd9e203f3b4`: `module/zfs/spa.c` around lines 1708-1715 and 11733-11775, `module/zfs/dsl_pool.c:203`, `module/zfs/dmu_objset.c` around 1671 and 1831): during txg sync the dirty dnodes are synced by `dp_sync_taskq`, whose threads are each tied to one allocator (`spa_syncthreads[i].sti_allocator = i`); a write zio issued from such a thread takes that allocator, and `spa_taskq_dispatch()` sends a write issue zio to the `wr_iss` taskq `io_allocator % stqs_count`. So all buffered writes of ONE object go through ONE `wr_iss` taskq, and the compression stage runs in that taskq's threads. With 2 taskqs, one file or one zvol gets half the issue threads: that is the regression to look for. The layouts (taskqs x threads each, from `spa_taskqs_init()` in mode `ZTI_MODE_SYNC`, with n online CPUs, pct = `zio_taskq_batch_pct` 80, alloc = min(4, n / 4)): at 32 CPUs tpq16 1x25 and tpq12 2x12, at 36 CPUs tpq16 1x28 and tpq12 2x14. The kit's `plan` command proves it with the formula (and that the two arms of a point differ).

`boot_ncpus` is `num_online_cpus()` (a macro), read at the pool import for the write issue taskqs and when each SPL taskq is created, so a smaller machine is emulated by taking CPUs offline before the modules are loaded. The driver does that at every arm switch: it exports the pool, unloads zfs and spl, sets the CPU set (n/2 CPUs of each package, lowest ids first, cpu0 always online), loads the modules, writes and reads back the parameters (ARC 1 GiB, `zfs_dirty_data_max` 256 MiB, `zio_taskq_write_tpq`) and imports the pool. It then checks `nproc`, `getconf _NPROCESSORS_ONLN`, the kernel's online list and the per-CPU lines of /proc/stat against n, and the number of `z_wr_iss` taskqs and their threads_max against the formula for that n and tpq, and stops on a mismatch.

What stays at the VM's size, whatever the online CPUs: `num_possible_cpus()` and what is sized from it, the memory, the ARC cap and the RAM disk. That includes the zvol's own request threads: with `zvol_threads` and `zvol_num_taskqs` at 0 they are sized from `max_ncpus`, which is `num_possible_cpus()` on Linux (`module/zfs/zvol.c` around 2355 and 2381), so both arms and both points get the same zvol taskqs (only `zvol_use_blk_mq=1`, off by default, would follow the online CPUs). An offline-CPU machine is not a smaller VM in those details; the report says so.

## What you fetch (fork https://github.com/tigerblue77/zfs)

| What | Source | Commit | Tree |
|---|---|---|---|
| master (upstream) | https://github.com/openzfs/zfs, branch `master` | `17d376863dfa66061ee6e0fa9c57ab6948eef47e` | `c97825e5ebccba992d0855652aa07bd9e203f3b4` |
| kit | fork branch `vm-kit-tql7` | `a22a4806231f91396f0abb73076e2f3c183b0109` (no parent) | `75a51227bd2876d745bd702c4f064b5326d6713e` |

The kit holds two files: `tql7-bench.sh` (the driver: `plan`, `setup`, `check`, `smoke`, `quiet SECONDS`, `pass NAME [N ...]`, `timerule NAME`, `teardown`; read its header) and `tql7-report.py` (the summary and the rules below; `--plan` prints the same plan as the driver).

## Rows, arms and passes

One pool `tqlp` on one 8 GiB brd RAM disk (`/dev/ram0`), ashift 12, recordsize 128K; at each module load the ARC is capped at 1 GiB, `zfs_dirty_data_max` set to 256 MiB and the arm's `zio_taskq_write_tpq` written, before the import. A row runs fio 5 s of ramp and 20 s measured (time based, so every row takes the same time), on the online CPUs (`--cpus_allowed` set to the online list), with `spa_asize_inflation=4` during the row (24 again after it). At a point of n online CPUs, J = n. Every row is 128K sequential writes of half-compressible data (`--buffer_compress_percentage=50 --refill_buffers`), on a dataset or zvol of its own, with `primarycache=metadata`; the metric is fio's MiB/s:

| Row | Workload | Where |
|---|---|---|
| z1 | one job, one file | `tqlp/z1`, file `z1.0.0` of 1 GiB (more than `zfs_dirty_data_max`: one writer never comes back to a block within one txg), compression zstd-9 |
| zJ | J jobs writing disjoint regions of ONE file (same `--filename`, `--size` 32M, `--offset_increment` 32M) | `tqlp/zf`, file `f` of 1152M (36 regions), compression zstd-9 |
| vJ | J jobs writing disjoint regions of ONE zvol, through its block device, O_DIRECT (no page cache between fio and the zvol) | `tqlp/zv`, 1152M sparse, volblocksize 128K, compression zstd-9 |
| lJ | J jobs writing disjoint regions of ONE file | `tqlp/lf`, file `f` of 1152M, compression lz4 |

Room: the four objects hold about 4.5 GiB logical, about 2.5 GiB on the pool after compression, with the 256 MiB dirty limit and a few txgs in flight, in 8 GiB: no tunable changes. A job's region (32 MiB) is more than its share of a txg (256 MiB / J, about 8 MiB), so a job comes back to a block after several txgs, not inside one.

Besides fio's figures every row records the bytes written to the pool: at the two ends of the CPU window, the pool's io kstat (`nwritten`) and the write sectors of the RAM disk (`<row>.pio`), which the report turns into MiB/s at the pool.

The arms (layout = write issue taskqs x threads each):

| Online CPUs | Arms (layout) |
|---|---|
| 32 | tpq16 (1x25), tpq12 (2x12) |
| 36 | tpq16 (1x28), tpq12 (2x14) |

Passes. W1 is the warm-up (n=32, tpq16 then tpq12, rows z1 and z32, not reported). P1 to P6 are the throughput passes, each visiting both points: odd passes with n ascending, even passes descending; the arms of a point rotated by the pass number (the arm order of P_k is the point's list, rotated left by (k - 1) modulo 2), so that each arm takes each position three times in six passes. The driver derives all of it from the pass name; the order that ran is in `raw/P<k>/order.txt`. A visit is: the arm switch, then the rows z1, zJ, vJ, lJ.

Projected, from TQL6's figures (an arm switch about 13 s, plus a few seconds to read the files and the zvol again, about 20 s; a row about 31 s): an arm-point about 2 min 25 s, a pass of 4 about 10 min, W1 about 2 min 45 s, the quiet check 1 min, the report 1 min: **about 1 h 05 from GO** (1 + 2.75 + 6 x 10 + 1 = 65 min) to the summary. Before GO: build about 5 min, setup about 3 min (zstd-9 writes of the four files), `check` (4 arm switches) and `smoke` about 3 min.

**Time rule** (night starts 22:00Z and the VM must be reshaped by the owner before then). Before P4, P5 and P6, in this order: `tql7-bench.sh timerule Pk` prints, and appends to $L/time-rule.txt, the number of passes done and their mean duration (from the passes' `t0` and `t1`), now, the projected end = now + that mean + 5 min, and the limit 20:30Z of the UTC day of W1's start; it exits 0 (run the pass) or 3 (the projected end is after the limit: run neither this pass nor the later ones, and go on to the report). With GO before about 19:20Z nothing is dropped; the rule drops P6 for a later GO than about 19:20Z, P5 after about 19:30Z and P4 after about 19:40Z. Say in the report what was dropped and why: below 6 passes the sign-flip p cannot reach 0.05, so only the every-pass condition below can give a verdict, and the arm-position balance is incomplete. P1 to P3 are not subject to the rule; apart from that, never start a pass when `date -u` plus 15 minutes is after 21:30Z (go to the report instead).

## Written before the run: what the results decide

`tql7-report.py` applies these rules; quote its figures, recompute none by eye. An arm is a value of `zio_taskq_write_tpq` at a point n; every comparison is of tpq12 against tpq16 at the same n in the same pass.

- **Throughput verdict** per point n and row: over the passes that hold both arms, ratio = tpq12 / tpq16 of fio's MiB/s in the same pass; the geometric mean and the exact sign-flip permutation p (two-sided) of the ratios; **spread** = (max - min) / (2 x median) of tpq16's metric over the same passes. With at least 3 passes: "higher" if geo >= 1.03 and (p <= 0.05 or every ratio above 1 + max(3 %, spread)); "lower" if geo <= 0.97 and (p <= 0.05 or every ratio below 1 - max(3 %, spread)); otherwise "no difference shown". The pool's MiB/s, p99 and CPU-seconds per GiB are listed as ratios, not part of the decision.
- **Best layout** per point and row: the arm with the highest geometric mean (tpq16 counts as 1.0).
- **The answer** (the summary's closing line): whether tpq12 loses on any row at n32 or n36, meaning a "lower" verdict or a ratio below 0.97, and by how much (every such row, the worst first), with the rows where it is "higher".
- **Noise:** steal above 1 % on a row is listed with its pass; the arm-position tables; the layout table (the formula against what the pool had, every row `yes`).

## Rules for this task

- **Tree:** /var/tmp/task-1206-tql7/repo (one blob-less clone) with the worktree /var/tmp/task-1206-tql7/master (release build only).
- **Logs and results:** /var/log/task-1206-tql7/.
- **Root:** work as root through `sudo -n` as usual.
- **What the driver checks:** it puts the tree first in PATH, checks that `zpool` comes from it, and at each arm switch:
  - checks that the loaded spl and zfs srcversions are the tree's (the build-ids are recorded in `layout.txt`);
  - sets the CPU set, reads each `online` file back, and checks `nproc`, `getconf _NPROCESSORS_ONLN`, the online list and /proc/stat against n;
  - writes the arm's parameters and reads each back before the import;
  - checks the write issue taskqs and their threads after the import against the formula for n and the arm's tpq;
  - waits for the zvol's block device after the import.
- **CPUs:** the driver writes `/sys/devices/system/cpu/cpu<N>/online` for every CPU but cpu0, and puts every CPU back online at `teardown`. Nothing else touches CPU hotplug; `smpboot: CPU n is now offline` and `... is up` lines in the kernel log are expected.
- **Devices:** the pool sits on `/dev/ram0` from the brd module, which the driver loads and unloads; it refuses to start if `/dev/ram0` exists. The only zvol is `tqlp/zv` on that pool. VM 107's disks are never touched: no `zpool create`, `zpool import`, `zpool labelclear`, `wipefs`, `mkfs`, `dd` or partitioning on any disk. Touch no other pool, disk or device; never `zpool import -a`.
- **Alone:** this is a performance measurement. Nothing else runs on this VM from step 5 to the end of step 6, the report included (no build, ztest, ZTS, second fio, bpftrace or perf).
- **Packages:** `fio` may be installed if missing; keep the apt output in $L/apt-install.log and at the end purge exactly the packages it lists as NEW. Nothing else is installed.
- **Fetch failures and mismatches:** if a fetch or the clone fails, wait 1 minute and try once more, then stop and report. If a commit, a tree, a parent, the kit's file list, a mode or a hash differs, stop and report the outputs as they are: do not edit, retype or repair any file, and compare each value with the program, not by eye.
- **Long commands** (a build, `setup`, `check`, a pass, a chain of passes): if your shell tool cannot wait for one in the foreground, start that one command with the tool's own background mode and wait until it exits (no `&`, no `nohup`), reading `tail -3 $L/driver.log` every few minutes. Several passes may run as one background chain that stops at the first non-zero exit status, as long as the checks after W1 and P1 and the time rule before each of P4 to P6 are applied where they stand.
- **Driver errors:** if the driver stops with an error (driver.log then ends with an `error:` line), run `teardown`, then report; do not retry a measured pass on your own (the driver refuses a pass name that already exists).
- **Kernel log:** if it shows `VERIFY`, `PANIC`, `BUG:`, `Oops`, `Call Trace`, `WARNING:` or a hung task, stop, capture `sudo -n dmesg | tail -100` into $L/dmesg-stop.txt and report (reboot first only if the VM is unusable, as said above).
- **Hangs:** a hang in `zpool export`, `zpool import`, a module unload or a CPU offline (an arm switch) is a finding to report with `cat /proc/<pid>/stack` of the hung command, not something to work around.

## Steps

### 0. State (T0 = when you start this step)
```
echo "T0=$(date +%s)"; date -u; uname -r; cat /proc/cmdline; nproc; lscpu | grep -E '^(Socket|Core|Thread|NUMA node)'; grep -m1 'model name' /proc/cpuinfo; free -m; df -h /var/tmp; gcc --version | head -1
lsmod | grep -E '^(zfs|spl|brd) '; ls /dev/ram0 2>&1; ls -d /var/tmp/task-1206-tql7 /var/log/task-1206-tql7 2>&1; lsblk -d -o NAME,SIZE,TYPE
ls -d /lib/modules/$(uname -r)/build; modinfo -F filename brd
command -v fio python3 git make gcc getconf nproc awk dd udevadm; fio --version; python3 --version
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
L=/var/log/task-1206-tql7; sudo -n mkdir -p $L && sudo -n chown "$(id -un)" $L
sudo -n apt-get install -y fio > $L/apt-install.log 2>&1; echo rc=$?; grep -A3 'NEW packages' $L/apt-install.log
```
And in every case (put T0 for `<T0>`):
```
L=/var/log/task-1206-tql7; T=/var/tmp/task-1206-tql7
sudo -n mkdir -p $T $L/bin && sudo -n chown "$(id -un)" $T $L $L/bin
printf 'T0=%s\nSHAPE=40x2\n' "<T0>" > $L/env
```

### 1. Kit, fetched from the fork branch
```
L=/var/log/task-1206-tql7; T=/var/tmp/task-1206-tql7
cd $L/bin && git init -q . && git fetch -q --depth 2 https://github.com/tigerblue77/zfs vm-kit-tql7
git rev-parse FETCH_HEAD 'FETCH_HEAD^{tree}'; git rev-parse -q --verify 'FETCH_HEAD~1' || echo "no parent"
test "$(git rev-parse FETCH_HEAD)" = a22a4806231f91396f0abb73076e2f3c183b0109 && echo kit commit OK
test "$(git rev-parse 'FETCH_HEAD^{tree}')" = 75a51227bd2876d745bd702c4f064b5326d6713e && echo kit tree OK
git checkout -q FETCH_HEAD && git ls-files -s | awk '{print $1, $4}'
printf '%s  %s\n' \
    f9a4dda2014fdf4ef073b603b401cee46f2218f9da1f39e6e2bd5f06aeb1527f tql7-bench.sh \
    cbaa008d030c0bbd834b4d7bf5ec9d4dfb54de7f0732a7fd4ff71d5f10b2e848 tql7-report.py > $T/kit.sha256
sha256sum -c $T/kit.sha256 && rm $T/kit.sha256
bash -n tql7-bench.sh && echo syntax-ok; python3 -I -c "import ast; ast.parse(open('tql7-report.py').read())" && echo "tql7-report.py py-ok"; git status --porcelain | wc -l; ls -l tql7-bench.sh
```
Expected: `no parent`; the two `OK` lines; exactly two entries, `100755 tql7-bench.sh` and `100644 tql7-report.py`; two `OK` from `sha256sum -c`; `syntax-ok`; `py-ok`; 0; `-rwxr-xr-x`.

### 2. Tree and release build (about 6 min)
```
T=/var/tmp/task-1206-tql7; L=/var/log/task-1206-tql7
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
T=/var/tmp/task-1206-tql7; L=/var/log/task-1206-tql7
cd $T/master && t=$(date +%s) && ./autogen.sh > $L/autogen.log 2>&1 && ./configure > $L/configure.log 2>&1 && nice -n 10 make -j24 > $L/build.log 2>&1; echo "master rc=$? $(( $(date +%s) - t )) s"
for m in spl zfs; do echo "$m $(modinfo -F vermagic $T/master/module/$m.ko | cut -d' ' -f1) $(modinfo -F srcversion $T/master/module/$m.ko)"; done
ls -l $T/master/zpool $T/master/zfs $T/master/scripts/zfs.sh
```
Expected: rc 0; modules built for `uname -r`; `zpool`, `zfs` and `scripts/zfs.sh` present. On a failed build, quote `grep -nE 'error:|Error [0-9]' $L/build.log | head -20` and stop. Record both srcversions.

### 3. Plan, setup, arm check and smoke test (about 10 min, functional)
```
L=/var/log/task-1206-tql7; cd $L/bin
./tql7-bench.sh plan | tee $L/plan.txt | tail -3; echo "rc=${PIPESTATUS[0]}"
python3 -I tql7-report.py --plan | diff - $L/plan.txt && echo "report plan = driver plan"
grep -c '^| [0-9]' $L/plan.txt
```
Expected: the last line `PLAN OK: 4 arm-points over 2 points; ...`, rc 0, `report plan = driver plan`, and 4 table rows (1x25 and 2x12 at 32, 1x28 and 2x14 at 36, each equal to its `expected` column). If the plan fails or the two differ, stop and report them: the formula and the arms disagree.
```
L=/var/log/task-1206-tql7; cd $L/bin
echo "task-1206-tql7: start" | sudo -n tee /dev/kmsg > /dev/null
t=$(date +%s); sudo -n env BRD_KB=8388608 JOBS_MAX=40 ./tql7-bench.sh setup; echo "rc=$? $(( $(date +%s) - t )) s"; tail -2 $L/driver.log
cat $L/setup-zpool-list.txt $L/setup-zfs-list.txt $L/setup-taskqs.txt; free -m
```
`setup` loads master's modules with every CPU online and the defaults (tpq16), loads brd, creates the pool, the datasets `z1`, `zf`, `lf` and the sparse zvol `zv` (it reads each compression back, and the zvol's volblocksize, and stops on a difference) and writes the four objects. If it stops, run `teardown` before trying once more.

Expected: `wr_iss taskqs 2 (expected 2) threads_max 16 16 (expected 16 each) at n=40 tpq=16` and `wr_iss_h taskqs 0`. Record the setup duration, the pool's size and allocated space, the objects' compress ratios and used space (`lused` of z1 1 GiB, of zf, lf and zv 1152M), and MemAvailable after setup. Allocated space above 5 GiB is a stop (the rows would not have room).

Then every arm-point once, without rows (4 switches; it ends on 36 CPUs, tpq12):
```
L=/var/log/task-1206-tql7; cd $L/bin
t=$(date +%s); sudo -n ./tql7-bench.sh check; echo "rc=$? $(( $(date +%s) - t )) s"
for f in $(printf '%s\n' $L/check/n*/*/layout.txt | sort -V); do printf '%s | %s | %s | %s\n' "${f#$L/check/}" "$(grep -m1 '^nproc' $f)" "$(grep -m1 '^packages online' $f)" "$(grep -m1 '^wr_iss taskqs' $f)"; done
nproc; cat /sys/devices/system/cpu/online
```
Expected rc 0 and 4 lines; each arm-point as in the arms table (the driver stops otherwise): `nproc` n, `packages online 0:<n/2> 1:<n/2>`, and `wr_iss taskqs C (expected C) threads_max ... (expected M each)`: 1 of 25 and 2 of 12 at n=32, 1 of 28 and 2 of 14 at n=36. If it stops, quote its output and the last lines of driver.log, run `teardown` and report.

Then the smoke test: one visit of n=32 tpq16 with the four rows at 1 s of ramp and 4 s measured, to see that fio takes the rows' options on this VM (shared `--filename` with `--offset_increment`, the zvol's block device, O_DIRECT). Its data is kept in $L/smoke, not in the report:
```
L=/var/log/task-1206-tql7; cd $L/bin
t=$(date +%s); sudo -n ./tql7-bench.sh smoke; echo "rc=$? $(( $(date +%s) - t )) s"
ls -l /dev/zvol/tqlp/zv; ls $L/smoke | head -30; tail -4 $L/driver.log
for f in $L/smoke/*.fio.log; do echo "== $f"; head -5 $f; done
```
Expected: rc 0, four lines (`z1`, `z32`, `v32`, `l32`) each with `bw_bytes` figures of the write section above 0, and pool figures in `pio` (the kstat value, or `-` where the pool has no io kstat, and the RAM disk's sectors, or `-` where brd keeps no statistics; if both are `-` or unchanged for a row, say so, the report then has no pool column for it, which is not a stop), and the `.fio.log` files empty or with warnings only. If fio refuses an option or a row fails (rc not 0, `bw_bytes` 0), run `teardown`, quote the `.fio.log` and the driver.log tail, and report: do not edit the kit. A fio line that says a size or an offset was adjusted is quoted in the report.

### 4. Note to main, then wait for GO

Steps 5 and 6 must run alone on the host, on a quiet VM: the test VMs share one hypervisor, which also carries production load. You do not check the other VMs yourself; main does.

End your turn with the interim results:
- step 0's cmdline, nproc, lscpu, gcc, lsblk, the CPU topology lines and the cpuidle lines;
- the build line (rc, time) and the srcversions;
- the plan's last line;
- setup duration, pool size, allocated space, the compress ratios and MemAvailable;
- the 4 `check` lines and the `check` duration;
- the smoke test's four lines and its duration;
- the current UTC time, and the projected figures: GO to the end of step 6 about 1 h 05, P4 dropped after a GO of about 19:40Z, P5 after about 19:30Z, P6 after about 19:20Z.

As the very last line, write exactly:

`TASK-1206-TQL7 READY-TO-MEASURE (VM 107, 40 vCPUs: about 1 h 05 alone on the host from GO, six passes need a GO by 19:20Z). Waiting for GO.`

Then do nothing until main writes. Go on to step 5 only on a message from main that contains `GO TASK-1206-TQL7`; note the time of GO. On `HOLD`, keep waiting. On `ABORT TASK-1206-TQL7`, go to step 7. Nothing runs while you wait (pool imported and idle, 32 CPUs online after the smoke test: the first `pass` puts its CPU set in place itself).

### 5. Quiet check and warm-up (about 4 min)
```
L=/var/log/task-1206-tql7; cd $L/bin
date -u; sudo -n ./tql7-bench.sh quiet 60; tail -1 $L/driver.log
sudo -n ./tql7-bench.sh pass W1; echo rc=$?
grep -H -E '^(arm|spl srcversion|zfs srcversion|nproc|cpus online|packages online|zfs_arc_max|zfs_dirty_data_max|spa_asize_inflation|zio_taskq_write_tpq|zio_taskq_batch_pct|zio_taskq_write=|brd|JOBS_MAX|wr_iss)' $L/raw/W1/n32/*/layout.txt
grep -H -E '^(spa_asize_inflation|arm)' $L/raw/W1/n32/*/*.snap0
```
If steal is above 1 % or load1 above 2 at the end of the quiet check, wait 2 minutes, run it once more, and go on either way, saying so.

After W1, check:
- every row `rc=0` in driver.log;
- the two arms' `layout.txt` name the tree $T/master and the srcversions of step 2, `nproc 32`, `zfs_arc_max=1073741824`, `zfs_dirty_data_max=268435456`, `spa_asize_inflation=24`, `zio_taskq_write_tpq=16` and `12`, `brd 16777216 sectors`, `JOBS_MAX=40 REGION_MB=32 FILE_MB=1152 Z1_MB=1024 ZV_DIRECT=1`, and 1 taskq of 25 (tpq16) and 2 of 12 (tpq12);
- every `.snap0` says `spa_asize_inflation 4` and its own `arm`;
- each W1 row has a `.pio` with two lines.

If one of these checks fails, run `teardown` and report.

### 6. The passes and the report (about 1 h)
```
L=/var/log/task-1206-tql7; cd $L/bin
sudo -n ./tql7-bench.sh pass P1; echo rc=$?
```
After P1, check before going on:
- every row `rc=0` in driver.log (`grep -c 'row .* rc=0' $L/driver.log` is 22: the smoke test's 4, W1's 2 and P1's 16);
- `cat $L/raw/P1/order.txt` is two lines, n ascending (32 then 36), each point's arms in the table's order; `ls $L/raw/P1/n*/*/*.cpu | wc -l` is 16, and `ls $L/raw/P1/n*/*/*.pio | wc -l` is 16;
- the layout table is all `yes`: `python3 -I $L/bin/tql7-report.py $L | sed -n '/^## Taskq layout/,/^## Per point/p'` (4 rows, no `NO`, each with its CPU set);
- the pool table has figures: `python3 -I $L/bin/tql7-report.py $L | sed -n '/^## Bytes written/,/^## Appendix/p'` (16 rows with a `src` that is not `n/a`; say which counter was used).

Then P2 and P3, and the rest as one chain, each of P4 to P6 after its time rule:
```
L=/var/log/task-1206-tql7; cd $L/bin
for p in P2 P3; do sudo -n ./tql7-bench.sh pass $p || { echo "rc=$? at $p"; break; }; done
```
```
L=/var/log/task-1206-tql7; cd $L/bin
for p in P4 P5 P6; do
    sudo -n ./tql7-bench.sh timerule $p; r=$?
    if [ "$r" -eq 3 ]; then echo "dropped from $p"; break; fi
    if [ "$r" -ne 0 ]; then echo "timerule rc=$r at $p"; break; fi
    sudo -n ./tql7-bench.sh pass $p || { echo "rc=$? at $p"; break; }
done
```
`timerule` writes its figures into $L/time-rule.txt (the report quotes them). Also apply the 21:30Z rule of section "Rows, arms and passes" before P2 and P3 (`date -u`; if `date -u` + 15 minutes is after 21:30Z, do not start the pass). Then, in every case:
```
L=/var/log/task-1206-tql7; cd $L/bin
python3 -I $L/bin/tql7-report.py $L > $L/summary.md; echo rc=$?
grep -c . $L/summary.md; sed -n '/^## Closing line/,$p' $L/summary.md
```
Expected: the report rc 0 and the closing line.

### 7. Teardown, end (the VM is left idle, every CPU online)
```
L=/var/log/task-1206-tql7; cd $L/bin
sudo -n ./tql7-bench.sh teardown; tail -2 $L/driver.log
lsmod | grep -E '^(zfs|spl|brd) '; ls /dev/ram0 2>&1; nproc; cat /sys/devices/system/cpu/online; ls /sys/devices/system/cpu/cpu[0-9]*/online | while read f; do cat $f; done | sort | uniq -c
sudo -n dmesg | sed -n '/task-1206-tql7: start/,$p' > $L/kmsg.txt; grep -E 'BUG|WARNING|hung_task|blocked for more than|VERIFY|PANIC|Call Trace|Oops' $L/kmsg.txt | tail -40
grep -cE '^[0-9:]+ (check|smoke|pass [PW][0-9]+) n=[0-9]+ arm ' $L/driver.log
ps -eo pid=,comm= | grep -wE 'fio|make|cc1|ztest|zfs-tests.sh|zloop.sh|configure|bpftrace|perf'
sudo -n rm -rf /var/tmp/task-1206-tql7 && sudo -n fstrim -av && df -h /var/tmp
```
Expected:
- no module loaded, no `/dev/ram0`, `nproc` 40, the online list `0-39`, all 39 `online` files at 1, no process listed, no kernel line other than CPU hotplug messages (report any, with the step it happened in);
- 31 arm switches with every pass run (4 in `check`, 1 in `smoke`, 2 in W1, 4 in each of the six passes; the `smoke` line of driver.log reads `smoke n=32 arm tpq16` and is counted by the pattern above), each a reload of spl and zfs with a CPU set: say how many ran and that none hung.

Purge the packages $L/apt-install.log lists as NEW, if any. Keep /var/log/task-1206-tql7 (raw data included). When this step is done the VM is idle with all its CPUs online and the modules unloaded; the owner reshapes it from the host.

## Stop conditions (all in one place)

- step 0's list;
- a fetch failing twice;
- any commit, tree, parent, file list, mode or hash that differs;
- a failed build;
- the plan failing or differing between driver and report;
- `setup` stopping, or more than 5 GiB allocated after it;
- `check` or the smoke test stopping or failing as step 3 says;
- a failed check after W1 or P1;
- a driver error (teardown, then report), including a CPU that will not go offline or online;
- any `VERIFY`, `PANIC`, `BUG:`, `Oops`, `Call Trace`, `WARNING:` or hung task in the kernel log (capture, report);
- more than 2 h 30 on the VM without the wait for GO, or 21:30Z with no pass running (finish the current pass, run the report, then step 7, and say what did not run).

A result against expectations, or passes dropped under the time rule, is a finding, not a stop.

## Report

/var/log/task-1206-tql7/report.md, and the same text as your final message:

1. **Answers first**, each with the figures it rests on, per the rules written before the run:
   a. **The answer**: the summary's closing line (does tpq12 lose on any row at n32 or n36, and by how much), then section 3 whole (the layouts, the ratio grid of the four rows at the two points, and the table of every row with its verdict and "loses").
   b. **Throughput**: the "Verdicts" table (section 1) whole; the "Best layout" table (section 2) whole; per row, one sentence on what tpq12 does against tpq16 at n32 and n36 and whether it is shown; the pool table ("Bytes written to the pool") whole, with the counter used, and one sentence on whether the pool's throughput says the same as fio's.
   c. **Taskqs**: the "Taskq layout per point and arm" table whole.
   d. **Noise**: the quiet check, section 4 whole (the noise table and the arm-position tables), and what the offline-CPU emulation does not reproduce (possible CPUs and what is sized from them, the zvol's request threads included, memory), in one sentence.
2. summary.md whole, except its final Appendix (the per-pass metrics), which stays in the file.
3. Setup:
   - kernel, /proc/cmdline, CPUs, packages and lscpu lines, gcc, RAM, cpuidle driver and governor, lsblk, fio version;
   - kit checks, code checks and file hashes, the build time and rc, the srcversions, the plan;
   - setup duration, pool size and allocated space, the objects' compress ratios, MemAvailable, the `check` duration and its 4 lines, the smoke test's 4 lines;
   - per pass its start and end time and arm orders (`raw/P*/order.txt`, driver.log);
   - the time of GO, the time rule's figures ($L/time-rule.txt) and what it dropped;
   - the measured time from GO to the end of step 6, and the time on the VM without the wait.
4. dmesg findings, the number of arm switches and whether any hung, deviations, what could not be run, packages installed and purged, any reboot, end state (modules, `/dev/ram0`, CPUs online, `fstrim -av`, `df -h /var/tmp`).
