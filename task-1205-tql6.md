TASK-1205-TQL6 (from the coordinator session "main"): performance, the follow-up of TASK-1130-TQL5. VM 107 at 40 vCPUs (2 sockets of 20) and 32 GiB, one release build of upstream master `17d376863dfa66061ee6e0fa9c57ab6948eef47e`. About 35 min on the VM before the wait for main's GO, then the measured part (steps 5 and 6), about 4 h 10 from GO, alone on the host and on a quiet VM: before it you send main a note and wait for main's GO; you never check the other VMs yourself. Steps 0 to 3 are functional and may run while other VMs work. The question: which default of `zio_taskq_write_tpq` is best across CPU counts, 8 (the pull request "Lower the default of zio_taskq_write_tpq from 16 to 8") against the current 16 and the other candidates, with no loss on any point? The VM is run at 9 CPU counts (8, 12, 16, 20, 24, 28, 32, 36, 40 online CPUs, set by taking CPUs offline while the modules are unloaded), and at each count there is one arm for each distinct write issue taskq layout the candidate values give, tpq16 (master's default) being the baseline of every count: 25 arm-points. A throughput pass visits all of them. Nothing is published on GitHub, no credential files, fstrim at the end. Report: /var/log/task-1205-tql6/report.md and the same text as your final message.

End this task with your final report as your last message (the full text, nothing after it), then stay idle until main writes. Every note for main is the end of a turn in your own chat.

The transport may show the characters greater-than, less-than and ampersand as HTML entities: read them as the characters.

Shell variables do not survive from one of your commands to the next: start each command with the assignments it needs (`T`, `L`); the blocks below do.

Reboot when needed, without waiting for main (a module that will not unload, a hung task once its diagnostics are saved): save the diagnostics first, say in the report that you rebooted and why. A reboot brings every CPU back online. A measured pass is never resumed after a reboot: go to step 7.

## Background

TASK-1130-TQL5 (VM 107 at 32 vCPUs, master `a45cdc032be`, 29/11, six passes, geometric means against tpq16 in the same pass): `zio_taskq_write_tpq=8` (2 write issue taskqs of 12 threads against 1 of 25) was the one setting that kept the gain of 4K O_SYNC writes with no loss on the four rows: s32 ×1.1645 "higher", wi1 ×1.0515 "higher", s8 ×0.9799 and wi32 ×0.9777, both "no difference shown". That is one machine size. The write issue taskq count is `threads / zio_taskq_write_tpq`, with `threads` = online CPUs × `zio_taskq_batch_pct` (80) / 100, so the default acts differently at each CPU count: at 8 and 12 CPUs, tpq8 builds the same taskq as tpq16; at 40 CPUs, tpq16 builds 2 taskqs and tpq8 builds 4. The owner needs to know whether 8 holds at every size, or which value does.

**From the code** (`module/zfs/spa.c`, `spa_taskqs_init()`, mode `ZTI_MODE_SYNC`, and `module/zfs/spa_misc.c:880`; upstream master `17d376863dfa66061ee6e0fa9c57ab6948eef47e`, tree `c97825e5ebccba992d0855652aa07bd9e203f3b4`), for n online CPUs, pct = `zio_taskq_batch_pct` (80), tpq = `zio_taskq_write_tpq`:
- threads = max(1, n × pct / 100); count = max(1, threads / tpq); count = min(count, alloc);
- while alloc % count != 0 and alloc < 2 × count: count = count - 1;
- alloc = `spa_alloc_count` = max(min(`spa_num_allocators` (4), n / `spa_cpus_per_allocator` (4)), 1), so alloc = min(4, n / 4) here;
- each taskq has n × min(100, (pct + count / 2) / count) / 100 threads (`TASKQ_THREADS_CPU_PCT`).

`boot_ncpus` is `num_online_cpus()` (a macro), read at the pool import for the write issue taskqs and when each SPL taskq is created, so a smaller machine is emulated by taking CPUs offline before the modules are loaded. The driver does that at every arm switch: it exports the pool, unloads zfs and spl, sets the CPU set (n/2 CPUs of each package, lowest ids first, cpu0 always online), loads the modules, writes and reads back the parameters (ARC 1 GiB, `zfs_dirty_data_max` 256 MiB, `zio_taskq_write_tpq`) and imports the pool. It then checks `nproc`, `getconf _NPROCESSORS_ONLN`, the kernel's online list and the per-CPU lines of /proc/stat against n, and the number of `z_wr_iss` taskqs and their threads_max against the formula for that n and tpq, and stops on a mismatch. The kit's `plan` command prints the arms and proves, with the same formula, that for every candidate value in {32, 24, 16, 12, 8, 6, 4, 3, 2, 1} the layout it gives at each count is the layout of exactly one arm of that count, and that no two arms of a count share a layout: the set of arms is exhaustive and holds no useless run.

What stays at the VM's size, whatever the online CPUs: `num_possible_cpus()` and per-CPU structures sized from it, the memory, the ARC cap and the RAM disk. An offline-CPU machine is not a smaller VM in those details; the report says so.

## What you fetch (fork https://github.com/tigerblue77/zfs)

| What | Source | Commit | Tree |
|---|---|---|---|
| master (upstream) | https://github.com/openzfs/zfs, branch `master` | `17d376863dfa66061ee6e0fa9c57ab6948eef47e` | `c97825e5ebccba992d0855652aa07bd9e203f3b4` |
| kit | fork branch `vm-kit-tql6` | `a0d735e70d5ac2357225962aa51d1bb8ca0fea0d` (no parent) | `9f609a3fdc759372581a0eec24bc89b49cfe91df` |

The kit holds two files: `tql6-bench.sh` (the driver: `plan`, `setup`, `check`, `quiet SECONDS`, `pass NAME [N ...]`, `timerule NAME`, `teardown`; read its header) and `tql6-report.py` (the summary and the rules below; `--plan` prints the same plan as the driver).

## Rows, arms and passes

Pool, files and rows are TQL5's, at JOBS_MAX 40: one pool `tqlp` on one 8 GiB brd RAM disk (`/dev/ram0`), ashift 12; at each module load the ARC is capped at 1 GiB, `zfs_dirty_data_max` set to 256 MiB and the arm's `zio_taskq_write_tpq` written, before the import. A row runs fio 5 s of ramp and 20 s measured, on the online CPUs (`--cpus_allowed` set to the online list). At a point of n online CPUs, J = n:

| Row | Workload | Metric |
|---|---|---|
| sJ | 4K random O_SYNC writes, J jobs, one 32M file each (tqlp/sw, recordsize 4K) | IOPS |
| wiJ | 128K sequential buffered writes of half-compressible data, J jobs, one 32M file each (tqlp/w, recordsize 128K, lz4), `spa_asize_inflation=4` during the row | MiB/s |
| wi1 | the same, one job on the 1 GiB `b.0.0` | MiB/s |

The arms, named after `zio_taskq_write_tpq` (the layout is write issue taskqs × threads each; `1q`, `2q`, `4q` are the taskq counts, their threads are in `plan`'s table):

| Online CPUs | Arms (layout) |
|---|---|
| 8 | tpq16 (1x6), tpq3 (2x3) |
| 12 | tpq16 (1x9), tpq3 (3x3) |
| 16 | tpq16 (1x12), tpq6 (2x6), tpq3 (4x3) |
| 20, 24, 28 | tpq16 (1q), tpq8 (2q), tpq4 (4q) |
| 32, 36 | tpq16 (1q), tpq8 (2q), tpq6 (4q) |
| 40 | tpq16 (2x16), tpq32 (1x32), tpq8 (4x8) |

n = 4 and 6 have one layout and are not run.

Passes. W1 is the warm-up (n=40, tpq16 then tpq8, rows s40 and wi1, not reported). P1 to P6 are the throughput passes, each visiting all nine points: odd passes with n ascending, even passes descending; the arms of a point rotated by the pass number (the arm order of P_k is the point's list, as in the table above, rotated left by (k - 1) modulo the number of arms), so that each arm takes each position. The driver derives all of it from the pass name; the order that ran is in `raw/P<k>/order.txt`. A visit is: the arm switch, then the rows sJ, wiJ, wi1.

Projected, from TQL5's figures (an arm switch about 13 s, a row about 28 s, plus a few seconds when the CPU count changes): an arm-point about 97 s, a pass of 25 about 41 min, W1 about 2.5 min, the quiet check 1 min, the report 1 min: **about 4 h 10 from GO** (1 + 2.5 + 6 × 41 + 1 = 250 min) to the summary. Before GO: setup about 3 min, `check` (25 arm switches, no row) about 6 min, the build about 5 min.

**Time rule** (night starts 22:00Z and the VM must be reshaped by the owner before then). Before P4, P5 and P6, in this order: `tql6-bench.sh timerule Pk` prints, and appends to $L/time-rule.txt, the number of passes done and their mean duration (from the passes' `t0` and `t1`), now, the projected end = now + that mean + 5 min, and the limit 20:30Z of the UTC day of W1's start; it exits 0 (run the pass) or 3 (the projected end is after the limit: run neither this pass nor the later ones, and go on to the report). With GO about 16:15Z nothing is dropped; the rule drops P6 for a later GO than about 16:15Z, P5 after about 16:55Z and P4 after about 17:35Z. Say in the report what was dropped and why: below 6 passes the sign-flip p cannot reach 0.05, so only the every-pass condition below can give a verdict, and the arm-position balance is incomplete. P1 to P3 are not subject to the rule; apart from that, never start a pass when `date -u` plus 45 minutes is after 21:30Z (go to the report instead).

## Written before the run: what the results decide

`tql6-report.py` applies these rules; quote its figures, recompute none by eye. An arm is a value of `zio_taskq_write_tpq` at a point n; every comparison is of the arm against tpq16 at the same n in the same pass.

- **Throughput verdict** per point n, row and arm X: over the passes that hold X and tpq16 at n, ratio = X / tpq16 of the row's metric in the same pass; the geometric mean and the exact sign-flip permutation p (two-sided) of the ratios; **spread** = (max − min) / (2 × median) of tpq16's metric over the same passes. With at least 3 passes: "higher" if geo ≥ 1.03 and (p ≤ 0.05 or every ratio above 1 + max(3 %, spread)); "lower" if geo ≤ 0.97 and (p ≤ 0.05 or every ratio below 1 − max(3 %, spread)); otherwise "no difference shown". p99 on the s rows and CPU-seconds per GiB are listed as ratios, not part of the decision.
- **Best layout** per point and row: the arm with the highest geometric mean (tpq16 counts as 1.0).
- **The decision table.** For each candidate default value tpq in {32, 24, 16, 12, 8, 6, 4}, the formula gives the layout it has at each n, and so the arm of the point that measures it; its ratio against tpq16 at (n, row) is that arm's geometric mean (1.0 where the arm is tpq16). Per row (sJ, wiJ, wi1) the geometric mean over the nine points, and the worst (n, row) ratio. **N** holds for a candidate when no (n, row) of its arms has a "lower" verdict and every ratio is at least 0.97.
- **The answer** (the summary's closing line): the candidates that hold N, ranked by the geometric mean of their sJ ratios over all points; and plainly whether tpq8 holds N and, if not, at which (n, row).
- **Noise:** steal above 1 % on a row is listed with its pass; the arm-position tables; the layout table (the formula against what the pool had, every row `yes`).

## Rules for this task

- **Tree:** /var/tmp/task-1205-tql6/repo (one blob-less clone) with the worktree /var/tmp/task-1205-tql6/master (release build only).
- **Logs and results:** /var/log/task-1205-tql6/.
- **Root:** work as root through `sudo -n` as usual.
- **What the driver checks:** it puts the tree first in PATH, checks that `zpool` comes from it, and at each arm switch:
  - checks that the loaded spl and zfs srcversions are the tree's (the build-ids are recorded in `layout.txt`);
  - sets the CPU set, reads each `online` file back, and checks `nproc`, `getconf _NPROCESSORS_ONLN`, the online list and /proc/stat against n;
  - writes the arm's parameters and reads each back before the import;
  - checks the write issue taskqs and their threads after the import against the formula for n and the arm's tpq.
- **CPUs:** the driver writes `/sys/devices/system/cpu/cpu<N>/online` for every CPU but cpu0, and puts every CPU back online at `teardown`. Nothing else touches CPU hotplug; `smpboot: CPU n is now offline` and `... is up` lines in the kernel log are expected.
- **Devices:** the pool sits on `/dev/ram0` from the brd module, which the driver loads and unloads; it refuses to start if `/dev/ram0` exists. VM 107's disks are never touched: no `zpool create`, `zpool import`, `zpool labelclear`, `wipefs`, `mkfs`, `dd` or partitioning on any disk. Touch no other pool, disk or device; never `zpool import -a`.
- **Alone:** this is a performance measurement. Nothing else runs on this VM from step 5 to the end of step 6, the report included (no build, ztest, ZTS, second fio, bpftrace or perf).
- **Packages:** `fio` may be installed if missing; keep the apt output in $L/apt-install.log and at the end purge exactly the packages it lists as NEW. Nothing else is installed.
- **Fetch failures and mismatches:** if a fetch or the clone fails, wait 1 minute and try once more, then stop and report. If a commit, a tree, a parent, the kit's file list, a mode or a hash differs, stop and report the outputs as they are: do not edit, retype or repair any file, and compare each value with the program, not by eye.
- **Long commands** (a build, `check`, a pass, a chain of passes): if your shell tool cannot wait for one in the foreground, start that one command with the tool's own background mode and wait until it exits (no `&`, no `nohup`), reading `tail -3 $L/driver.log` every few minutes. Several passes may run as one background chain that stops at the first non-zero exit status, as long as the checks after W1 and P1 and the time rule before each of P4 to P6 are applied where they stand.
- **Driver errors:** if the driver stops with an error (driver.log then ends with an `error:` line), run `teardown`, then report; do not retry a measured pass on your own (the driver refuses a pass name that already exists).
- **Kernel log:** if it shows `VERIFY`, `PANIC`, `BUG:`, `Oops`, `Call Trace`, `WARNING:` or a hung task, stop, capture `sudo -n dmesg | tail -100` into $L/dmesg-stop.txt and report (reboot first only if the VM is unusable, as said above).
- **Hangs:** a hang in `zpool export`, `zpool import`, a module unload or a CPU offline (an arm switch) is a finding to report with `cat /proc/<pid>/stack` of the hung command, not something to work around.

## Steps

### 0. State (T0 = when you start this step)
```
echo "T0=$(date +%s)"; date -u; uname -r; cat /proc/cmdline; nproc; lscpu | grep -E '^(Socket|Core|Thread|NUMA node)'; grep -m1 'model name' /proc/cpuinfo; free -m; df -h /var/tmp; gcc --version | head -1
lsmod | grep -E '^(zfs|spl|brd) '; ls /dev/ram0 2>&1; ls -d /var/tmp/task-1205-tql6 /var/log/task-1205-tql6 2>&1; lsblk -d -o NAME,SIZE,TYPE
ls -d /lib/modules/$(uname -r)/build; modinfo -F filename brd
command -v fio python3 git make gcc getconf nproc awk; fio --version; python3 --version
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
- the kernel build directory, the brd module or `getconf` is missing;
- /var/tmp has less than 20 GiB free;
- /proc/cmdline holds `slub_debug`, `kasan`, `kmemleak`, `page_poison`, `init_on_free` or `init_on_alloc=1`, or `nosmt`, `maxcpus`, `nr_cpus`, `isolcpus`, `nohz_full`;
- a build, test, fio, bpftrace or perf runs.

Record threads per core and NUMA nodes as lscpu says them (not a stop). Then, only if `fio` is missing:
```
L=/var/log/task-1205-tql6; sudo -n mkdir -p $L && sudo -n chown "$(id -un)" $L
sudo -n apt-get install -y fio > $L/apt-install.log 2>&1; echo rc=$?; grep -A3 'NEW packages' $L/apt-install.log
```
And in every case (put T0 for `<T0>`):
```
L=/var/log/task-1205-tql6; T=/var/tmp/task-1205-tql6
sudo -n mkdir -p $T $L/bin && sudo -n chown "$(id -un)" $T $L $L/bin
printf 'T0=%s\nSHAPE=40x2\n' "<T0>" > $L/env
```

### 1. Kit, fetched from the fork branch
```
L=/var/log/task-1205-tql6; T=/var/tmp/task-1205-tql6
cd $L/bin && git init -q . && git fetch -q --depth 2 https://github.com/tigerblue77/zfs vm-kit-tql6
git rev-parse FETCH_HEAD 'FETCH_HEAD^{tree}'; git rev-parse -q --verify 'FETCH_HEAD~1' || echo "no parent"
test "$(git rev-parse FETCH_HEAD)" = a0d735e70d5ac2357225962aa51d1bb8ca0fea0d && echo kit commit OK
test "$(git rev-parse 'FETCH_HEAD^{tree}')" = 9f609a3fdc759372581a0eec24bc89b49cfe91df && echo kit tree OK
git checkout -q FETCH_HEAD && git ls-files -s | awk '{print $1, $4}'
printf '%s  %s\n' \
    3621a86cfb269ec69cc261df08493932696baf3a29880d544db2c2195c43faee tql6-bench.sh \
    cb96c936c1e708be418a84fbaba3224cbe9ea7b8596524ad6b45569985223ced tql6-report.py > $T/kit.sha256
sha256sum -c $T/kit.sha256 && rm $T/kit.sha256
bash -n tql6-bench.sh && echo syntax-ok; python3 -I -c "import ast; ast.parse(open('tql6-report.py').read())" && echo "tql6-report.py py-ok"; git status --porcelain | wc -l; ls -l tql6-bench.sh
```
Expected: `no parent`; the two `OK` lines; exactly two entries, `100755 tql6-bench.sh` and `100644 tql6-report.py`; two `OK` from `sha256sum -c`; `syntax-ok`; `py-ok`; 0; `-rwxr-xr-x`.

### 2. Tree and release build (about 6 min)
```
T=/var/tmp/task-1205-tql6; L=/var/log/task-1205-tql6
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
T=/var/tmp/task-1205-tql6; L=/var/log/task-1205-tql6
cd $T/master && t=$(date +%s) && ./autogen.sh > $L/autogen.log 2>&1 && ./configure > $L/configure.log 2>&1 && nice -n 10 make -j24 > $L/build.log 2>&1; echo "master rc=$? $(( $(date +%s) - t )) s"
for m in spl zfs; do echo "$m $(modinfo -F vermagic $T/master/module/$m.ko | cut -d' ' -f1) $(modinfo -F srcversion $T/master/module/$m.ko)"; done
ls -l $T/master/zpool $T/master/zfs $T/master/scripts/zfs.sh
```
Expected: rc 0; modules built for `uname -r`; `zpool`, `zfs` and `scripts/zfs.sh` present. On a failed build, quote `grep -nE 'error:|Error [0-9]' $L/build.log | head -20` and stop. Record both srcversions.

### 3. Plan, setup and arm check (about 10 min, functional)
```
L=/var/log/task-1205-tql6; cd $L/bin
./tql6-bench.sh plan | tee $L/plan.txt | tail -3; echo "rc=${PIPESTATUS[0]}"
python3 -I tql6-report.py --plan | diff - $L/plan.txt && echo "report plan = driver plan"
grep -c '^| [0-9]' $L/plan.txt
```
Expected: the last line `PLAN OK: 25 arm-points over 9 points; ...`, rc 0, `report plan = driver plan`, and 25 table rows. If the plan fails or the two differ, stop and report them: the formula and the arms disagree.
```
L=/var/log/task-1205-tql6; cd $L/bin
echo "task-1205-tql6: start" | sudo -n tee /dev/kmsg > /dev/null
t=$(date +%s); sudo -n env BRD_KB=8388608 JOBS_MAX=40 ./tql6-bench.sh setup; echo "rc=$? $(( $(date +%s) - t )) s"; tail -2 $L/driver.log
cat $L/setup-zpool-list.txt $L/setup-zfs-list.txt $L/setup-taskqs.txt; free -m
```
`setup` loads master's modules with every CPU online and the defaults (tpq16), loads brd, creates the pool and its four datasets and writes the files (for 40 jobs: 40 files of 32M in `sw` and in `w`, `b.0.0` of 1 GiB). If it stops, run `teardown` before trying once more.

Expected: `wr_iss taskqs 2 (expected 2) threads_max 16 16 (expected 16 each) at n=40 tpq=16` and `wr_iss_h taskqs 0`. Record the setup duration, the pool's size and allocated space, the datasets' compress ratios (tqlp/w near 1.9), and MemAvailable after setup.

Then every arm-point once, without rows (25 switches; it ends on 40 CPUs, tpq8):
```
L=/var/log/task-1205-tql6; cd $L/bin
t=$(date +%s); sudo -n ./tql6-bench.sh check; echo "rc=$? $(( $(date +%s) - t )) s"
for f in $(printf '%s\n' $L/check/n*/*/layout.txt | sort -V); do printf '%s | %s | %s | %s\n' "${f#$L/check/}" "$(grep -m1 '^nproc' $f)" "$(grep -m1 '^packages online' $f)" "$(grep -m1 '^wr_iss taskqs' $f)"; done
nproc; cat /sys/devices/system/cpu/online
```
Expected rc 0 and 25 lines; each arm-point as in the arms table (the driver stops otherwise): `nproc` n, `packages online 0:<n/2> 1:<n/2>`, and `wr_iss taskqs C (expected C) threads_max ... (expected M each)` with the layout of the table (for example n=8 tpq3: 2 taskqs of 3; n=40 tpq8: 4 of 8; n=40 tpq32: 1 of 32). If it stops, quote its output and the last lines of driver.log, run `teardown` and report.

### 4. Note to main, then wait for GO

Steps 5 and 6 must run alone on the host, on a quiet VM: the test VMs share one hypervisor, which also carries production load. You do not check the other VMs yourself; main does.

End your turn with the interim results:
- step 0's cmdline, nproc, lscpu, gcc, lsblk, the CPU topology lines and the cpuidle lines;
- the build line (rc, time) and the srcversions;
- the plan's last line;
- setup duration, pool size and MemAvailable;
- the 25 `check` lines and the `check` duration;
- the current UTC time, and the projected figures: GO to the end of step 6 about 4 h 10, P4 dropped after a GO of about 17:35Z, P5 after about 16:55Z, P6 after about 16:15Z.

As the very last line, write exactly:

`TASK-1205-TQL6 READY-TO-MEASURE (VM 107, 40 vCPUs: about 4 h 10 alone on the host from GO, six passes need a GO by 16:15Z). Waiting for GO.`

Then do nothing until main writes. Go on to step 5 only on a message from main that contains `GO TASK-1205-TQL6`; note the time of GO. On `HOLD`, keep waiting. On `ABORT TASK-1205-TQL6`, go to step 7. Nothing runs while you wait (pool imported and idle, 40 CPUs online).

### 5. Quiet check and warm-up (about 4 min)
```
L=/var/log/task-1205-tql6; cd $L/bin
date -u; sudo -n ./tql6-bench.sh quiet 60; tail -1 $L/driver.log
sudo -n ./tql6-bench.sh pass W1; echo rc=$?
grep -H -E '^(arm|spl srcversion|zfs srcversion|nproc|cpus online|packages online|zfs_arc_max|zfs_dirty_data_max|spa_asize_inflation|zio_taskq_write_tpq|zio_taskq_batch_pct|zio_taskq_write=|brd|JOBS_MAX|wr_iss)' $L/raw/W1/n40/*/layout.txt
grep -H -E '^(spa_asize_inflation|arm)' $L/raw/W1/n40/*/*.snap0
```
If steal is above 1 % or load1 above 2 at the end of the quiet check, wait 2 minutes, run it once more, and go on either way, saying so.

After W1, check:
- every row `rc=0` in driver.log;
- the two arms' `layout.txt` name the tree $T/master and the srcversions of step 2, `nproc 40`, `cpus online 0-39`, `zfs_arc_max=1073741824`, `zfs_dirty_data_max=268435456`, `spa_asize_inflation=24`, `zio_taskq_write_tpq=16` and `8`, `brd 16777216 sectors`, `JOBS_MAX=40 WMB=32 WB_MB=1024`, and 2 taskqs of 16 (tpq16) and 4 of 8 (tpq8);
- wi1's `.snap0` says `spa_asize_inflation 4` and s40's 24, and each `.snap0`'s `arm` is its own.

If one of these checks fails, run `teardown` and report.

### 6. The passes and the report (about 4 h 5)
```
L=/var/log/task-1205-tql6; cd $L/bin
sudo -n ./tql6-bench.sh pass P1; echo rc=$?
```
After P1, check before going on:
- every row `rc=0` in driver.log (`grep -c 'row .* rc=0' $L/driver.log` is 79: W1's 4 rows and P1's 75);
- `cat $L/raw/P1/order.txt` is nine lines, n ascending, each point's arms in the table's order; `ls $L/raw/P1/n*/*/*.cpu | wc -l` is 75;
- the layout table is all `yes`: `python3 -I $L/bin/tql6-report.py $L | sed -n '/^## Taskq layout/,/^## Per point/p'` (25 rows, no `NO`, each with its CPU set);

Then P2 and P3, and the rest as one chain, each of P4 to P6 after its time rule:
```
L=/var/log/task-1205-tql6; cd $L/bin
for p in P2 P3; do sudo -n ./tql6-bench.sh pass $p || { echo "rc=$? at $p"; break; }; done
```
```
L=/var/log/task-1205-tql6; cd $L/bin
for p in P4 P5 P6; do
    sudo -n ./tql6-bench.sh timerule $p; r=$?
    if [ "$r" -eq 3 ]; then echo "dropped from $p"; break; fi
    if [ "$r" -ne 0 ]; then echo "timerule rc=$r at $p"; break; fi
    sudo -n ./tql6-bench.sh pass $p || { echo "rc=$? at $p"; break; }
done
```
`timerule` writes its figures into $L/time-rule.txt (the report quotes them). Also apply the 21:30Z rule of section "Rows, arms and passes" before P2 and P3 (`date -u`; if `date -u` + 45 minutes is after 21:30Z, do not start the pass). Then, in every case:
```
L=/var/log/task-1205-tql6; cd $L/bin
python3 -I $L/bin/tql6-report.py $L > $L/summary.md; echo rc=$?
grep -c . $L/summary.md; sed -n '/^## Closing line/,$p' $L/summary.md
```
Expected: the report rc 0 and the closing line.

### 7. Teardown, end (the VM is left idle, every CPU online)
```
L=/var/log/task-1205-tql6; cd $L/bin
sudo -n ./tql6-bench.sh teardown; tail -2 $L/driver.log
lsmod | grep -E '^(zfs|spl|brd) '; ls /dev/ram0 2>&1; nproc; cat /sys/devices/system/cpu/online; ls /sys/devices/system/cpu/cpu[0-9]*/online | while read f; do cat $f; done | sort | uniq -c
sudo -n dmesg | sed -n '/task-1205-tql6: start/,$p' > $L/kmsg.txt; grep -E 'BUG|WARNING|hung_task|blocked for more than|VERIFY|PANIC|Call Trace|Oops' $L/kmsg.txt | tail -40
grep -cE '^[0-9:]+ (check|pass [PW][0-9]+) n=[0-9]+ arm ' $L/driver.log
ps -eo pid=,comm= | grep -wE 'fio|make|cc1|ztest|zfs-tests.sh|zloop.sh|configure|bpftrace|perf'
sudo -n rm -rf /var/tmp/task-1205-tql6 && sudo -n fstrim -av && df -h /var/tmp
```
Expected:
- no module loaded, no `/dev/ram0`, `nproc` 40, the online list `0-39`, all 39 `online` files at 1, no process listed, no kernel line other than CPU hotplug messages (report any, with the step it happened in);
- 177 arm switches with every pass run (25 in `check`, 2 in W1, 25 in each of the six passes), each a reload of spl and zfs with a CPU set: say how many ran and that none hung.

Purge the packages $L/apt-install.log lists as NEW, if any. Keep /var/log/task-1205-tql6 (raw data included). When this step is done the VM is idle with all its CPUs online and the modules unloaded; the owner reshapes it from the host.

## Stop conditions (all in one place)

- step 0's list;
- a fetch failing twice;
- any commit, tree, parent, file list, mode or hash that differs;
- a failed build;
- the plan failing or differing between driver and report;
- `check` stopping;
- a failed check after W1 or P1;
- a driver error (teardown, then report), including a CPU that will not go offline or online;
- any `VERIFY`, `PANIC`, `BUG:`, `Oops`, `Call Trace`, `WARNING:` or hung task in the kernel log (capture, report);
- more than 5 h 30 on the VM without the wait for GO, or 21:30Z with no pass running (finish the current pass, run the report, then step 7, and say what did not run).

A result against expectations, or passes dropped under the time rule, is a finding, not a stop.

## Report

/var/log/task-1205-tql6/report.md, and the same text as your final message:

1. **Answers first**, each with the figures it rests on, per the rules written before the run:
   a. **The answer**: the summary's closing line (the candidates that hold N, ranked by the geometric mean of their sJ ratios; whether tpq8 holds N and where it fails if not), then the decision table of section 3 whole (layouts per candidate and count, the three ratio grids, the table with the geometric means, the worst ratio and N).
   b. **Throughput**: the "Verdicts" table (section 1) whole; the "Best layout" table (section 2) whole; per point, one sentence on what the best layout is and whether it is shown; the pattern across counts (where the gain begins, where a cost shows).
   c. **Taskqs**: the "Taskq layout per point and arm" table whole.
   d. **Noise**: the quiet check, section 4 whole (the noise table and the arm-position tables), and what the offline-CPU emulation does not reproduce (possible CPUs, per-CPU structures, memory), in one sentence.
2. summary.md whole, except its final Appendix (the per-pass metrics), which stays in the file.
3. Setup:
   - kernel, /proc/cmdline, CPUs, packages and lscpu lines, gcc, RAM, cpuidle driver and governor, lsblk;
   - kit checks, code checks and file hashes, the build time and rc, the srcversions, the plan;
   - setup duration, pool size, MemAvailable, the `check` duration and its 25 lines;
   - per pass its start and end time and arm orders (`raw/P*/order.txt`, driver.log);
   - the time of GO, the time rule's figures ($L/time-rule.txt) and what it dropped;
   - the measured time from GO to the end of step 6, and the time on the VM without the wait.
4. dmesg findings, the number of arm switches and whether any hung, deviations, what could not be run, packages installed and purged, any reboot, end state (modules, `/dev/ram0`, CPUs online, `fstrim -av`, `df -h /var/tmp`).
