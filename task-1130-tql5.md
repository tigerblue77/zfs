TASK-1130-TQL5 (from the coordinator session "main"): performance, the follow-up of TASK-1129-TQL4. Shape B only: VM 107 at 32 vCPUs in two NUMA nodes of 16 and 32 GiB, as for TQL4, about 2 h on the VM plus the wait for main's GO, at most 2 h 40 without that wait. Its measured part (steps 5 and 6: about 1 h 50, never more than 2 h 10) runs ALONE on the host and on a quiet VM: before it you send main a note and wait for main's GO; you never check the other VMs yourself. Steps 0 to 3 are functional and may run while other VMs work. The same two release builds as TQL4: upstream master `a45cdc032be` and "tql", master plus the SPL change that does less wake-up work under `tq_lock`. The question: is there a setting of the SPL taskqs that keeps TQL4's s32 gain, and wi1's if it can, with no loss on any of the four rows (s32, s8, wi32, wi1), or the evidence that none of those measured does? Seven arms, each a tree and a set of module parameters written after a reload of the spl and zfs modules and before the pool is imported. Throughput passes give the figures; lock passes record every lock contention event with its call chain, now with valid symbols for tql. Nothing is published on GitHub, no credential files, fstrim at the end. Report: /var/log/task-1130-tql5/report.md and the same text as your final message.

End this task with your final report as your last message (the full text, nothing after it), then stay idle until main writes. Every note for main is the end of a turn in your own chat.

The transport may show the characters greater-than, less-than and ampersand as HTML entities: read them as the characters.

Shell variables do not survive from one of your commands to the next: start each command with the assignments it needs (`T`, `L`); the blocks below do.

Reboot when needed, without waiting for main (a module that will not unload, a hung task once its diagnostics are saved): save the diagnostics first, say in the report that you rebooted and why. A measured pass is never resumed after a reboot: go to step 7.

## Background

TASK-1129-TQL4 (VM 107, shape B, master `a45cdc032be`, 29/11), means over 6 passes against tpq16 (the defaults) in the same pass:

| Arm | Write issue taskqs | s32 (IOPS) | s8 (IOPS) | wi32 (MiB/s) | wi1 (MiB/s) |
|---|---|---|---|---|---|
| tpq16 (baseline) | 1 × 25 | 85,940 | 42,275 | 6,215 | 1,839 |
| tpq8 | 2 × 12 | ×1.136 higher | ×0.918, no verdict (p 0.062) | ×1.027 | ×1.003 |
| tpq4 | 4 × 6 | ×1.138 higher | ×0.957 | ×0.9445 lower | ×1.107 higher |
| pct40 (`zio_taskq_batch_pct=40`) | 1 × 12 | ×1.228 higher, p99 ×0.67 | not measured | not measured | ×1.104 higher |
| tql | 1 × 25 | ×1.013 | not measured | not measured | ×1.014 |

ish5 (a write issue high-priority taskq) and dyn0 (`spl_taskq_thread_dynamic=0`) showed no effect and are not re-measured. The owner's goal: a setting that keeps s32's gain with no loss on any row, or the evidence that none exists. No measured setting qualifies yet: tpq8's s8 geometric mean (0.918) is below 0.97 without a verdict, tpq4 loses on wi32, and pct40 was never run on s8 or wi32.

What TQL4 showed about the mechanism. s32 spends 28.3 % of the CPU time waiting for `tq_lock`, 98.8 % of it on `z_wr_iss`. tpq8 and tpq4 cut that wait to 3.6 % and 0.1 %. pct40 barely moves it (21.6 %) yet gains the most (×1.228, with CPU-seconds per GiB ×0.72). So pct40's gain does not come from less `tq_lock` wait; it may come from fewer I/O threads competing with fio's 32 jobs for 32 vCPUs. `zio_taskq_batch_pct=40` cuts every `scale` taskq too (`z_wr_int` from 5 × 5 to 3 × 4). Both s32's and wi1's write issue tasks were spread over all the write issue taskqs, not held on one as TQL4's task file expected.

tql's lock figures in TQL4 are void. `process` ran after the last pass, with master's modules loaded and no copy of the module symbols. `perf script` names module frames from `/proc/kallsyms`, so it named tql's spl frames (another spl.ko binary) with master's symbols: `param_set_taskq_kick` called from `kthread`, and a `kthread` dispatch caller. **The fix here:**
- At each arm switch of a lock pass, the driver keeps a copy of `/proc/kallsyms` (it must hold `taskq_thread [spl]` and `spa_taskq_dispatch [zfs]` with non-zero addresses), and `process1` runs `perf script --kallsyms=<that copy>`.
- The driver turns each arm's captures into tables right after that arm's rows, before it switches arms, while the arm's own modules are still loaded. So the module symbols come from the right binary twice over.
- `perf script --kallsyms` was checked on perf 6.8: with a copy whose names were changed, the frames carried the changed names. Module symbols could not be checked there (that kernel loads no module).
- `tql5-lock.py` prints a symbol check per capture: of the spinlock wait taken in a function called directly by `kthread` (a thread's main function), the share taken in `taskq_thread`. In TQL4's tql captures that wait went to misnamed functions.

**From the code: which settings act on what.** In `spa_taskqs_init()` (`module/zfs/spa.c`, mode `ZTI_MODE_SYNC`), the write issue threads are CPUs × `zio_taskq_batch_pct` / 100 (25 at 32 CPUs, 12 at pct40), and the count is threads / `zio_taskq_write_tpq`, capped by the 4 allocators.
- **pct40 and tpq8 do not compound.** At pct40, 12 / 8 gives 1 taskq: pct40 with tpq8 builds exactly pct40's taskqs (1 × 12, `z_wr_int` 3 × 4), so it is not an arm. pct40's 12 threads split only at `zio_taskq_write_tpq` 6 or less (2 × 6); that is listed for TQL6.
- **`zio_taskq_write="fixed,N,M ..."`** gives N write issue taskqs of M threads, whatever the two settings above. `fixed,2,12` and `fixed,4,6` build the same taskqs as tpq8 and tpq4 (same count, same threads_max; sync mode only adds the CPU-share flag, which acts on CPU hotplug), so they would re-measure TQL4.
- **`fixed,1,12`** (arm fx1x12) is pct40's write issue taskq with every other taskq at its default (`z_wr_int` 5 × 5). Against pct40 it tells whether pct40's gain comes from the write issue threads or from the other taskqs it cuts. Against tpq8 (2 × 12) it compares one taskq with two at 12 threads each.
- **`fixed,1,16`** (arm fx1x16) is a milder cut at one taskq: if 12 threads cost wi32 or s8, 16 may keep the gain without the cost.
- **`spl_taskq_thread_bind=1`** (arm bind1) is writable at run time; `taskq_thread_create()` binds every thread created afterwards to the next CPU, round-robin over all taskqs. Written after the load and before the import, it binds the pool's taskq threads and those spawned later, not the SPL's own. A bound worker woken by a dispatcher can run only on its CPU. Whether that changes `tq_lock` contention is open.

## What you fetch (fork https://github.com/tigerblue77/zfs)

| What | Branch | Commit | Tree |
|---|---|---|---|
| tql | `spl-taskq-wake-outside-lock-rb1129` | `46cec82bf38377d4fb2b8194b4017f15c755f4da` (parent master) | `790d964a210368f70adda0536ace5b6f5d9a379a` |
| master (tql~1, upstream) | - | `a45cdc032be8e084b31d4a046fa60c179f6870cb` | `a1ed61bd2a98b1e397431d888d4c6c8ecf82157f` |
| kit | `vm-kit-tql5` | `ca101f8395245e51948b51f61b44623dbe6183aa` (no parent) | `ffb07a1c8bd7b0ea69ada8e878e8477089b0fe79` |

The same two trees as TQL4. The kit holds three files: `tql5-bench.sh` (the driver: `setup`, `check ARMS`, `quiet SECONDS`, `pass NAME ROWS ARMS`, `lock NAME ROWS ARMS`, `process`, `teardown`; read its header), `tql5-lock.py` (`agg`: TQL4's tables plus the symbol check) and `tql5-report.py` (the summary and the rules below).

## Rows, arms and passes

Pool, files and rows are TQL4's: one pool `tqlp` on one 8 GiB brd RAM disk (`/dev/ram0`), ashift 12; at each module load the ARC is capped at 1 GiB, `zfs_dirty_data_max` set to 256 MiB and the arm's parameters written, before the import. A throughput row runs fio 5 s of ramp and 20 s measured; a lock row 5 s of ramp and 18 s more, with 10 s of `lock:contention_begin` and `lock:contention_end` on every CPU with 16-frame kernel call chains.

| Row | Workload | Metric |
|---|---|---|
| s32 | 4K random O_SYNC writes, 32 jobs, one 32M file each (tqlp/sw, recordsize 4K) | IOPS |
| s8 | the same, 8 jobs | IOPS |
| wi32 | 128K sequential buffered writes of half-compressible data, 32 jobs, one 32M file each (tqlp/w, recordsize 128K, lz4), `spa_asize_inflation=4` during the row | MiB/s |
| wi1 | the same, one job on the 1 GiB `b.0.0` | MiB/s |

| Arm | Tree | Parameters (others at their defaults) | Write issue taskqs at 32 vCPUs |
|---|---|---|---|
| tpq16 | master | none (the baseline) | 1: `z_wr_iss`, 25 threads |
| tpq8 | master | `zio_taskq_write_tpq=8` | 2: `z_wr_iss_0`, `_1`, 12 each |
| pct40 | master | `zio_taskq_batch_pct=40` | 1 × 12 (and `z_wr_int` 3 × 4) |
| fx1x12 | master | `zio_taskq_write=fixed,1,12 null scale null` | 1 × 12 (`z_wr_int` 5 × 5) |
| fx1x16 | master | `zio_taskq_write=fixed,1,16 null scale null` | 1 × 16 (`z_wr_int` 5 × 5) |
| tql | tql | none | 1 × 25 |
| bind1 | master | `spl_taskq_thread_bind=1` | 1 × 25, every write issue thread bound to one CPU |

The driver checks the write issue taskqs and their threads_max at each import, and on bind1 that every `z_wr_iss` thread's `Cpus_allowed_list` is one CPU (and on the others that none is); it stops if one differs.

Two families of passes, each against tpq16 in the same pass. The A passes run the four candidate settings on all four rows. The B passes run tql and bind1, the `tq_lock` leads, on s32 and wi1.

| Pass | Kind | Rows | Arm order | |
|---|---|---|---|---|
| W1 | throughput | s32 wi1 | tpq16 pct40 | warm-up, not reported |
| LA1 | lock | s32 s8 wi32 wi1 | tpq16 tpq8 pct40 fx1x12 fx1x16 | captures processed per arm |
| LB1 | lock | s32 wi1 | tpq16 bind1 tql | captures processed per arm |
| A1 | throughput | s32 s8 wi32 wi1 | tpq16 tpq8 pct40 fx1x12 fx1x16 | |
| B1 | throughput | s32 wi1 | tpq16 tql bind1 | |
| A2 | throughput | s32 s8 wi32 wi1 | pct40 fx1x12 fx1x16 tpq16 tpq8 | |
| B2 | throughput | s32 wi1 | tql bind1 tpq16 | |
| A3 | throughput | s32 s8 wi32 wi1 | fx1x16 tpq16 tpq8 pct40 fx1x12 | |
| B3 | throughput | s32 wi1 | bind1 tpq16 tql | |
| A4 | throughput | s32 s8 wi32 wi1 | tpq8 pct40 fx1x12 fx1x16 tpq16 | time rule before it |
| B4 | throughput | s32 wi1 | bind1 tql tpq16 | |
| A5 | throughput | s32 s8 wi32 wi1 | fx1x12 fx1x16 tpq16 tpq8 pct40 | time rule before it |
| B5 | throughput | s32 wi1 | tpq16 bind1 tql | |
| A6 | throughput | s32 s8 wi32 wi1 | fx1x16 fx1x12 pct40 tpq8 tpq16 | time rule before it |
| B6 | throughput | s32 wi1 | tql tpq16 bind1 | |

- A1 to A5 is a Latin square; A6 reverses A1.
- B1 to B6 put each arm after each other arm twice.
- LB1 ends on tql, the arm whose spl.ko differs.

Projected, from TQL4's figures (an arm switch about 13 s, a row about 28 s, an arm's captures processed in about 1 min): quiet check 1 min, W1 about 2.5 min, LA1 about 16 min, LB1 about 7 min, each A pass about 10.5 min, each B pass about 3.5 min, report 1 min: **about 1 h 50 from GO** to the summary. Nothing is left to process at the end.

**Time rule** (keeps the measured part under 2 h 10). Before each pair (A4, B4), (A5, B5), (A6, B6), from driver.log: dA and dB = the mean durations of the A and of the B passes run so far (`pass Xn start` to `pass Xn done`); projected end = now + dA + dB + 5 min. If it passes GO + 130 min, run neither that pair nor the next ones and go on with the report. The two families always keep the same number of passes. Say what was dropped and why: below 6 passes the sign-flip p cannot reach 0.05, so only the every-pass condition below can give a verdict.

## Written before the run: what the results decide

`tql5-report.py` applies these rules; quote its figures, recompute none by eye. "% of CPU time" = wait / (capture seconds × CPUs); a spinlock's wait in a guest with paravirtual spinlocks includes time the vCPU was halted in the wait, so it bounds the CPU burnt from above. TQ = the three `tq_lock` classes; WI = the TQ of the write issue families (`z_wr_iss`, `z_wr_iss_h`).

- **Throughput verdict** per row and arm X: over the passes that hold X and tpq16, ratio = X / tpq16 of the row's metric in the same pass; the geometric mean and the exact sign-flip permutation p (two-sided) of the ratios; **spread** = (max − min) / (2 × median) of tpq16's metric over the same passes. With at least 3 passes: "higher" if geo ≥ 1.03 and (p ≤ 0.05 or every ratio above 1 + max(3 %, spread)); "lower" if geo ≤ 0.97 and (p ≤ 0.05 or every ratio below 1 − max(3 %, spread)); otherwise "no difference shown". p99 on the s rows and CPU-seconds per GiB are listed, not part of the decision.
- **N (no loss on any row)**, per arm: on every row the arm ran, geo ≥ 0.97 and no "lower" verdict.
- **The answer** (the summary's closing line): an arm keeps the butter and the money for the butter if it ran on all four rows, s32 is "higher" and N holds; wi1 "higher" as well is named with it. tql and bind1 ran on s32 and wi1 only and cannot qualify; a gain there would make them A-family arms in TQL6. If no arm qualifies, the line says so, and the figures say which row pays.
- **Contrasts** (read from the arms' geometric means against tpq16, not judged):
  - pct40 against fx1x12: same write issue taskq, so the other `scale` taskqs' cut;
  - fx1x12 against tpq8: one taskq against two at 12 threads each;
  - fx1x16 against fx1x12: 16 against 12 threads.
- **S (symbols):** in every s32 capture, `taskq_thread` holds at least 80 % of the spinlock wait taken directly under `kthread`. A capture that fails it is named, its arm's lock figures are void, and its "Spinlock takers called directly by kthread" table is quoted.
- **Q0 to Q3**, as in TQL4:
  - Q0: s32 tpq16 TQ ≥ 10 %;
  - Q1: on s32 tpq16, the share of TQ that the address map names ≥ 90 %;
  - Q2: on s32 tpq16, WI's share of TQ ≥ 50 %;
  - Q3, per arm: s32's WI at the arm ≤ 0.5 × tpq16's; for tql this is the first valid figure.
- **Noise:** steal above 1 % on a row is listed with its pass; the arm-position table; the `.script.err` lines with "lost"; the capture heads.

## Rules for this task

- **Trees:** /var/tmp/task-1130-tql5/repo (one blob-less clone) with the worktrees /var/tmp/task-1130-tql5/master and /var/tmp/task-1130-tql5/tql (release builds only).
- **Files:** captures go to /var/tmp/task-1130-tql5/perf; each arm's are processed and deleted inside its lock pass. Logs and results: /var/log/task-1130-tql5/.
- **Root:** work as root through `sudo -n` as usual.
- **What the driver checks:** it puts the arm's tree first in PATH, checks that `zpool` comes from it, and at each arm switch:
  - checks that the loaded spl and zfs srcversions are that tree's (the build-ids are recorded in `layout.txt`);
  - writes the arm's zfs and spl parameters and reads each back before the import;
  - checks the write issue taskqs and threads after the import.
- **Devices:** the pool sits on `/dev/ram0` from the brd module, which the driver loads and unloads; it refuses to start if `/dev/ram0` exists. VM 107's 4 GiB disks are never touched: no `zpool create`, `zpool import`, `zpool labelclear`, `wipefs`, `mkfs`, `dd` or partitioning on any disk. Touch no other pool, disk or device; never `zpool import -a`.
- **Alone:** this is a performance measurement. Nothing else runs on this VM from step 5 to the end of step 6, the processing inside the lock passes and the report included (no build, ztest, ZTS, second fio, bpftrace or perf other than the driver's).
- **Packages:** `fio` and `linux-perf` may be installed if missing; keep the apt output in $L/apt-install.log and at the end purge exactly the packages it lists as NEW. Nothing else is installed.
- **Fetch failures and mismatches:** if a fetch or the clone fails, wait 1 minute and try once more, then stop and report. If a commit, a tree, a parent, the kit's file list, a mode or a hash differs, stop and report the outputs as they are: do not edit, retype or repair any file, and compare each value with the program, not by eye.
- **Long commands** (a build, `check`, a pass, a chain of passes): if your shell tool cannot wait for one in the foreground, start that one command with the tool's own background mode and wait until it exits (no `&`, no `nohup`), reading `tail -3 $L/driver.log` every few minutes. Several passes may run as one background chain that stops at the first non-zero exit status, as long as the checks after LA1, LB1, A1 and B1 and the time rule before each later pair are applied where they stand.
- **Driver errors:** if the driver stops with an error (driver.log then ends with an `error:` line), run `teardown`, then report; do not retry a measured pass on your own (the driver refuses a pass name that already exists).
- **Kernel log:** if it shows `VERIFY`, `PANIC`, `BUG:`, `Oops`, `Call Trace`, `WARNING:` or a hung task, stop, capture `sudo -n dmesg | tail -100` into $L/dmesg-stop.txt and report (reboot first only if the VM is unusable, as said above).
- **Hangs:** a hang in `zpool export`, `zpool import` or a module unload (an arm switch) is a finding to report with `cat /proc/<pid>/stack` of the hung command, not something to work around.

## Steps

### 0. State (T0 = when you start this step)
```
echo "T0=$(date +%s)"; date -u; uname -r; cat /proc/cmdline; nproc; lscpu | grep -E '^(Socket|Core|Thread|NUMA node)'; grep -m1 'model name' /proc/cpuinfo; free -m; df -h /var/tmp; gcc --version | head -1
lsmod | grep -E '^(zfs|spl|brd) '; ls /dev/ram0 2>&1; ls -d /var/tmp/task-1130-tql5 /var/log/task-1130-tql5 2>&1; lsblk -d -o NAME,SIZE,TYPE
ls -d /lib/modules/$(uname -r)/build; modinfo -F filename brd
command -v fio perf python3 git make gcc nm getconf; fio --version; python3 --version
cat /sys/devices/system/cpu/cpuidle/current_driver /sys/devices/system/cpu/cpuidle/current_governor 2>&1
ps -eo pid=,comm= | grep -wE 'fio|make|cc1|ztest|zfs-tests.sh|zloop.sh|configure|bpftrace|perf'
```
Stop and report, changing nothing, if any of these holds:
- `nproc` is not 32, lscpu does not say 2 NUMA nodes, or less than 24000 MB are available;
- `uname -r` does not start with `6.12.`;
- a zfs, spl or brd module is loaded, or `/dev/ram0` exists;
- one of the two task directories exists;
- the kernel build directory, the brd module, `nm` or `getconf` is missing;
- /var/tmp has less than 40 GiB free;
- /proc/cmdline holds `slub_debug`, `kasan`, `kmemleak`, `page_poison`, `init_on_free` or `init_on_alloc=1`;
- a build, test, fio, bpftrace or perf runs.

Then, only if `fio` or `perf` is missing:
```
L=/var/log/task-1130-tql5; sudo -n mkdir -p $L && sudo -n chown "$(id -un)" $L
sudo -n apt-get install -y fio linux-perf > $L/apt-install.log 2>&1; echo rc=$?; grep -A3 'NEW packages' $L/apt-install.log
```
And in every case (put T0 for `<T0>`):
```
L=/var/log/task-1130-tql5; T=/var/tmp/task-1130-tql5
sudo -n mkdir -p $T $L/bin && sudo -n chown "$(id -un)" $T $L $L/bin
perf --version; perf record -h 2>&1 | grep -c -- '--kernel-callchains'; perf script -h 2>&1 | grep -c -- '--kallsyms'
printf 'T0=%s\nSHAPE=B\n' "<T0>" > $L/env
```
Stop and report if the last `grep -c` prints 0: this perf cannot take a kallsyms file.

### 1. Kit, fetched from the fork branch
```
L=/var/log/task-1130-tql5; T=/var/tmp/task-1130-tql5
cd $L/bin && git init -q . && git fetch -q --depth 2 https://github.com/tigerblue77/zfs vm-kit-tql5
git rev-parse FETCH_HEAD 'FETCH_HEAD^{tree}'; git rev-parse -q --verify 'FETCH_HEAD~1' || echo "no parent"
test "$(git rev-parse FETCH_HEAD)" = ca101f8395245e51948b51f61b44623dbe6183aa && echo kit commit OK
test "$(git rev-parse 'FETCH_HEAD^{tree}')" = ffb07a1c8bd7b0ea69ada8e878e8477089b0fe79 && echo kit tree OK
git checkout -q FETCH_HEAD && git ls-files -s | awk '{print $1, $4}'
printf '%s  %s\n' \
    3c148e09543cce1e3d7e89af25e758a8e0eef0b1b475dc6403039b209ae259b9 tql5-bench.sh \
    86e6c20100c4c54eb3517fb67d8f4f8e3662fa12e91ee7bea0e0e9c364ce8993 tql5-lock.py \
    34e797378cbfe0c0606d480f4b0fe63de66cfd8781b6157503f5fe296b5a0979 tql5-report.py > $T/kit.sha256
sha256sum -c $T/kit.sha256 && rm $T/kit.sha256
bash -n tql5-bench.sh && echo syntax-ok; for f in tql5-lock.py tql5-report.py; do python3 -I -c "import ast; ast.parse(open('$f').read())" && echo "$f py-ok"; done; git status --porcelain | wc -l; ls -l tql5-bench.sh
```
Expected: `no parent`; the two `OK` lines; exactly three entries, `100755 tql5-bench.sh`, `100644 tql5-lock.py` and `100644 tql5-report.py`; three `OK` from `sha256sum -c`; `syntax-ok`; two `py-ok`; 0; `-rwxr-xr-x`.

### 2. Trees, release builds and symbols (about 6 min)
```
T=/var/tmp/task-1130-tql5; L=/var/log/task-1130-tql5
git clone -q --filter=blob:none --no-checkout --single-branch --branch spl-taskq-wake-outside-lock-rb1129 https://github.com/tigerblue77/zfs.git $T/repo
cd $T/repo && git log --oneline -2 HEAD
test "$(git rev-parse HEAD)" = 46cec82bf38377d4fb2b8194b4017f15c755f4da && echo tql commit OK
test "$(git rev-parse 'HEAD^{tree}')" = 790d964a210368f70adda0536ace5b6f5d9a379a && echo tql tree OK
test "$(git rev-parse HEAD~1)" = a45cdc032be8e084b31d4a046fa60c179f6870cb && echo master commit OK
test "$(git rev-parse 'HEAD~1^{tree}')" = a1ed61bd2a98b1e397431d888d4c6c8ecf82157f && echo master tree OK
git diff --stat HEAD~1 HEAD
git worktree add -q --detach $T/master a45cdc032be8e084b31d4a046fa60c179f6870cb
git worktree add -q --detach $T/tql 46cec82bf38377d4fb2b8194b4017f15c755f4da
printf '%s  %s\n' \
    ebc6bb692afded30d7d61a0da7befc1e7c4cab9b6ca4c01f0b34893e7134bf44 $T/master/module/zfs/spa.c \
    be31510828342e582cdc11c93ed51d175c177e3d10b7ffe7d285ad1d5876e32d $T/master/module/zfs/zio.c \
    b8b0089493527d63dc1769efae43b92a69561a533cd50e081dd23b794f79d32d $T/master/module/os/linux/spl/spl-taskq.c \
    25ff60a69ff79b2fbc8b64dcc73ea9c4a49ceeba90c7ba29b12424306f0c8e5d $T/tql/module/os/linux/spl/spl-taskq.c > $T/code.sha256
sha256sum -c $T/code.sha256 && rm $T/code.sha256
```
Expected: four `OK` lines; the diff stat names only `module/os/linux/spl/spl-taskq.c` (35 insertions, 3 deletions); four `OK` from `sha256sum -c`. Then build the two at once, release (no `--enable-debug`), `make -j12` each:
```
T=/var/tmp/task-1130-tql5; L=/var/log/task-1130-tql5; J=12
for a in master tql; do (cd $T/$a && t=$(date +%s) && ./autogen.sh > $L/autogen-$a.log 2>&1 && ./configure > $L/configure-$a.log 2>&1 && nice -n 10 make -j$J > $L/build-$a.log 2>&1; echo "$a rc=$? $(( $(date +%s) - t )) s") & done; wait
for a in master tql; do for m in spl zfs; do echo "$a $m $(modinfo -F vermagic $T/$a/module/$m.ko | cut -d' ' -f1) $(modinfo -F srcversion $T/$a/module/$m.ko)"; done; done
```
Expected: rc 0 twice; modules built for `uname -r`; the two spl srcversions different (equal: stop and report), the two zfs srcversions equal. Say whether they equal TQL4's (master spl `2707CE99FE3DD5AE73FCC36`, tql spl `3BF25812781F7E3911FA586`, zfs `E586CEB20801AC68A717143`). On a failed build, quote `grep -nE 'error:|Error [0-9]' <its log> | head -20` and stop. Then the symbols (reads only):
```
T=/var/tmp/task-1130-tql5; L=/var/log/task-1130-tql5
for k in master/module/spl.ko master/module/zfs.ko tql/module/spl.ko; do echo "== $k"; nm $T/$k | awk '$2 ~ /^[tT]$/ && $3 ~ /^(taskq_thread|taskq_dispatch|taskq_dispatch_ent|taskq_thread_spawn|spa_taskq_dispatch|zio_taskq_dispatch_func|zio_issue_async|zio_interrupt)$/ {print $3}' | sort; done 2>&1 | tee $L/symbols.txt
```
Quote $L/symbols.txt whole. Expected: TQL4's list (`taskq_thread`, `taskq_dispatch`, `taskq_dispatch_ent`, `taskq_thread_spawn` in both spl.ko; `spa_taskq_dispatch`, `zio_taskq_dispatch_func`, `zio_issue_async`, `zio_interrupt` in zfs.ko).

### 3. Setup and arm check (about 3 min, functional)
```
L=/var/log/task-1130-tql5; cd $L/bin
echo "task-1130-tql5: start" | sudo -n tee /dev/kmsg > /dev/null
t=$(date +%s); sudo -n env BRD_KB=8388608 JOBS_MAX=32 ./tql5-bench.sh setup; echo "rc=$? $(( $(date +%s) - t )) s"; tail -2 $L/driver.log
cat $L/setup-zpool-list.txt $L/setup-zfs-list.txt $L/setup-taskqs.txt; free -m
```
`setup` loads master's modules with the defaults (tpq16), loads brd, creates the pool and its four datasets and writes the files. If it stops, run `teardown` before trying once more.

Expected:
- `wr_iss taskqs 1 (expected 1) threads_max 25 (expected 25 each)`;
- `wr_iss_h taskqs 0`;
- `wr_iss threads N, bound to one CPU 0 (spl_taskq_thread_bind 0)`, with N up to 25 (the prefill grows the dynamic taskq).

Record the setup duration, the pool's size and allocated space, the datasets' compress ratios (tqlp/w near 1.9), and MemAvailable after setup.

Then every arm once, without rows (it ends on tpq16):
```
L=/var/log/task-1130-tql5; cd $L/bin
t=$(date +%s); sudo -n ./tql5-bench.sh check "tpq8 pct40 fx1x12 fx1x16 tql bind1 tpq16"; echo "rc=$? $(( $(date +%s) - t )) s"
grep -H -E '^(arm|spl srcversion|spl build-id|zio_taskq_write_tpq|zio_taskq_batch_pct|zio_taskq_write=|spl_taskq_thread_bind|wr_iss|taskq z_wr_int)' $L/check/*/layout.txt
```
Expected rc 0, and each arm as in the arms table (the driver stops otherwise):
- tpq8: 2 × 12;
- pct40: `zio_taskq_batch_pct=40`, 1 × 12 and `z_wr_int_0.0` to `z_wr_int_2.0` with threads_max 4;
- fx1x12 and fx1x16: `zio_taskq_write=fixed,1,12 null scale null` (`fixed,1,16 …`), 1 × 12 (1 × 16), five `z_wr_int` of 5;
- tql: tql's spl srcversion and build-id, 1 × 25;
- bind1: `spl_taskq_thread_bind=1`, 1 × 25 and `wr_iss threads N, bound to one CPU N`;
- tpq16: 1 × 25.

If it stops, quote its output and the last lines of driver.log, run `teardown` and report.

### 4. Note to main, then wait for GO

Steps 5 and 6 must run alone on the host, on a quiet VM: the three test VMs share one hypervisor, which also carries production load. You do not check the other VMs yourself; main does.

End your turn with the interim results:
- step 0's cmdline, nproc, lscpu, gcc, lsblk and cpuidle lines;
- the build table with rc, times and srcversions;
- $L/symbols.txt;
- setup duration, pool size and MemAvailable;
- the `check` lines.

As the very last line, write exactly:

`TASK-1130-TQL5 READY-TO-MEASURE (shape B: about 1 h 50 alone on the host, at most 2 h 10). Waiting for GO.`

Then do nothing until main writes. Go on to step 5 only on a message from main that contains `GO TASK-1130-TQL5`; note the time of GO (the time rule counts from it). On `HOLD`, keep waiting. On `ABORT TASK-1130-TQL5`, go to step 7. Nothing runs while you wait (pool imported and idle).

### 5. Quiet check and warm-up (about 4 min)
```
L=/var/log/task-1130-tql5; cd $L/bin
date -u; sudo -n ./tql5-bench.sh quiet 60; tail -1 $L/driver.log
sudo -n ./tql5-bench.sh pass W1 "s32 wi1" "tpq16 pct40"; echo rc=$?
grep -H -E '^(arm|spl srcversion|zfs srcversion|nproc|numa nodes|zfs_arc_max|zfs_dirty_data_max|spa_asize_inflation|zio_taskq_write_tpq|zio_taskq_batch_pct|zio_taskq_write=|spl_taskq_thread_bind|brd|JOBS_MAX|wr_iss)' $L/raw/W1/*/layout.txt
grep -H -E '^(spa_asize_inflation|arm)' $L/raw/W1/*/*.snap0
```
If steal is above 1 % or load1 above 2 at the end of the quiet check, wait 2 minutes, run it once more, and go on either way, saying so.

After W1, check:
- every row `rc=0` in driver.log;
- each arm's `layout.txt` names the tree $T/master and the srcversions of step 2, nproc 32, 2 NUMA nodes, `zfs_arc_max=1073741824`, `zfs_dirty_data_max=268435456`, `spa_asize_inflation=24`, its arm's parameters as in step 3, `brd 16777216 sectors`, `JOBS_MAX=32 WMB=32 WB_MB=1024`, and its write issue lines;
- wi1's `.snap0` says `spa_asize_inflation 4` and s32's 24, and each `.snap0`'s `arm` is its own.

If one of these checks fails, run `teardown` and report.

### 6. The passes and the report (about 1 h 45)
```
L=/var/log/task-1130-tql5; cd $L/bin
sudo -n ./tql5-bench.sh lock LA1 "s32 s8 wi32 wi1" "tpq16 tpq8 pct40 fx1x12 fx1x16"; echo rc=$?
```
After LA1, check before going on:
- every row `rc=0`, and five `process LA1 <arm>: 4 captures` lines in driver.log, each followed by four `processed` lines;
- each arm's `layout.txt` matches its `check` lines of step 3;
- `ls $L/raw/LA1/*/*.agg.tsv | wc -l` is 20 and `ls /var/tmp/task-1130-tql5/perf | wc -l` is 0;
- no `.rec.log` of LA1 names an error or lost events (`grep -il -E 'error|invalid|not supported|lost' $L/raw/LA1/*/*.rec.log`; quote any it lists);
- `grep -h 'symbol check' $L/raw/LA1/*/s32.agg.md | sed 's/.*symbol check/symbol check/'` shows taskq_thread at 80 % or more for each arm; quote the five lines.

Then:
```
L=/var/log/task-1130-tql5; cd $L/bin
sudo -n ./tql5-bench.sh lock LB1 "s32 wi1" "tpq16 bind1 tql"; echo rc=$?
```
After LB1, check the same:
- three `process LB1 <arm>: 2 captures` lines;
- `ls $L/raw/LB1/*/*.agg.tsv | wc -l` is 6, and nothing left in `$T/perf`;
- no error or lost events;
- the symbol check of each arm's s32, tql's above all (in TQL4, tql's capture had the wait under `param_set_taskq_kick`).

If tql's s32 symbol check is below 80 %, quote its "Spinlock takers called directly by kthread" table and go on: the rule voids its lock figures, not the run.

Then:
```
L=/var/log/task-1130-tql5; cd $L/bin
sudo -n ./tql5-bench.sh pass A1 "s32 s8 wi32 wi1" "tpq16 tpq8 pct40 fx1x12 fx1x16"; echo rc=$?
sudo -n ./tql5-bench.sh pass B1 "s32 wi1" "tpq16 tql bind1"; echo rc=$?
```
After A1 and B1, check: every row `rc=0`; each arm's `layout.txt` as before; `ls $L/raw/A1/*/*.cpu | wc -l` is 20 and `ls $L/raw/B1/*/*.cpu | wc -l` is 6. Then:
```
L=/var/log/task-1130-tql5; cd $L/bin
for p in "A2|s32 s8 wi32 wi1|pct40 fx1x12 fx1x16 tpq16 tpq8" "B2|s32 wi1|tql bind1 tpq16" "A3|s32 s8 wi32 wi1|fx1x16 tpq16 tpq8 pct40 fx1x12" "B3|s32 wi1|bind1 tpq16 tql"; do IFS='|' read -r n r a <<< "$p"; sudo -n ./tql5-bench.sh pass "$n" "$r" "$a" || { echo "rc=$? at $n"; break; }; done
```
Then the second half, one pair at a time, each after the **time rule** (section Rows, arms and passes); write each decision's figures (dA, dB, now, projected end, the limit, run or dropped) into $L/time-rule.txt. The three pairs, in order:
```
L=/var/log/task-1130-tql5; cd $L/bin
sudo -n ./tql5-bench.sh pass A4 "s32 s8 wi32 wi1" "tpq8 pct40 fx1x12 fx1x16 tpq16" && sudo -n ./tql5-bench.sh pass B4 "s32 wi1" "bind1 tql tpq16"; echo rc=$?
```
```
L=/var/log/task-1130-tql5; cd $L/bin
sudo -n ./tql5-bench.sh pass A5 "s32 s8 wi32 wi1" "fx1x12 fx1x16 tpq16 tpq8 pct40" && sudo -n ./tql5-bench.sh pass B5 "s32 wi1" "tpq16 bind1 tql"; echo rc=$?
```
```
L=/var/log/task-1130-tql5; cd $L/bin
sudo -n ./tql5-bench.sh pass A6 "s32 s8 wi32 wi1" "fx1x16 fx1x12 pct40 tpq8 tpq16" && sudo -n ./tql5-bench.sh pass B6 "s32 wi1" "tql tpq16 bind1"; echo rc=$?
```
Then, in every case:
```
L=/var/log/task-1130-tql5; cd $L/bin
sudo -n ./tql5-bench.sh process; echo rc=$?; tail -1 $L/driver.log
python3 -I $L/bin/tql5-report.py $L > $L/summary.md; echo rc=$?
grep -h -i lost $L/raw/L*/*/*.script.err | sort | uniq -c; head -1 $L/raw/L*/*/*.agg.md
```
Expected: `process` rc 0 and its log line `process: no capture` (every capture was processed inside its pass); the report rc 0.

### 7. Teardown, end
```
L=/var/log/task-1130-tql5; cd $L/bin
sudo -n ./tql5-bench.sh teardown; tail -2 $L/driver.log
lsmod | grep -E '^(zfs|spl|brd) '; ls /dev/ram0 2>&1
sudo -n dmesg | sed -n '/task-1130-tql5: start/,$p' > $L/kmsg.txt; grep -E 'BUG|WARNING|hung_task|blocked for more than|VERIFY|PANIC|Call Trace|Oops' $L/kmsg.txt | tail -40
grep -cE ' (check )?arm ' $L/driver.log
sudo -n rm -rf /var/tmp/task-1130-tql5 && sudo -n fstrim -av && df -h /var/tmp
```
Expected:
- no module loaded, no `/dev/ram0`, no kernel line (report any, with the step it happened in);
- 65 arm switches with every pass run (7 in `check`, 2 in W1, 5 in LA1, 3 in LB1, 30 in the A passes, 18 in the B passes), each a reload of spl and zfs: say how many ran and that none hung.

Purge the packages $L/apt-install.log lists as NEW, if any. Keep /var/log/task-1130-tql5 (raw data, `.agg.md` and `.agg.tsv` included).

## Stop conditions (all in one place)

- step 0's list, or a perf without `--kallsyms`;
- a fetch failing twice;
- any commit, tree, parent, file list, mode or hash that differs;
- a failed build, or equal spl srcversions;
- `check` stopping;
- a failed check after W1, LA1, LB1, A1 or B1;
- a driver error (teardown, then report);
- any `VERIFY`, `PANIC`, `BUG:`, `Oops`, `Call Trace`, `WARNING:` or hung task in the kernel log (capture, report);
- more than 2 h 40 on the VM without the wait for GO (finish the current pass, run the report, then step 7, and say what did not run).

A result against expectations, a failed symbol check, or passes dropped under the time rule, is a finding, not a stop.

## Report

/var/log/task-1130-tql5/report.md, and the same text as your final message:

1. **Answers first**, each with the figures it rests on, per the rules written before the run:
   a. **The answer**: the summary's closing line (the arms that keep s32's gain with no loss on any row, or none), then the "Decision rules" table whole (S, Q0 to Q3, N) and the decision line.
   b. **Throughput**: the "Verdicts (arm / tpq16, same pass)" table whole; per arm, one sentence per row on the metric, CPU per GiB and (s rows) p99; then the three contrasts (pct40 against fx1x12, fx1x12 against tpq8, fx1x16 against fx1x12) from the geometric means.
   c. **Where the tq_lock wait is**: the "Lock passes" table whole (with its symbol check column) and the "TQ by taskq" and "Dispatch callers" rows of s32. For s32 tql (LB1) and s32 tpq16 (LB1): the first 10 rows of the "By taskq" table and of the "Taskq lock addresses" table, and the "Spinlock takers called directly by kthread" table of each `.agg.md`.
   d. **Taskqs**: the "Taskq layout per pass and arm" table whole and the s32 and wi32 rows of "Write taskqs per row and arm".
   e. **Noise**: the quiet check, the noise table and the arm-position table, lost events, the "Capture heads" table.
2. summary.md whole.
3. Setup:
   - kernel, /proc/cmdline, CPUs and lscpu lines, gcc, RAM, cpuidle driver and governor, lsblk;
   - kit checks, code checks and file hashes, build times and rc, srcversions and whether they equal TQL4's, $L/symbols.txt;
   - setup duration, pool size, MemAvailable, the `check` duration and lines;
   - per pass its start and end time and arm order (driver.log), and the per-arm processing times inside LA1 and LB1;
   - the time of GO, the time rule's figures ($L/time-rule.txt) and what it dropped;
   - the measured time from GO to the end of step 6, and the time on the VM without the wait.
4. dmesg findings, the number of arm switches and whether any hung, deviations, what could not be run, packages installed and purged, any reboot, end state (modules, `/dev/ram0`, `fstrim -av`, `df -h /var/tmp`).

## Next run (TQL6), not measured here

- pct40 with `zio_taskq_write_tpq` 6 or less: pct40's 12 threads as 2 × 6.
- `zio_taskq_batch_tpq` (threads per `scale` taskq, `z_wr_int` among them), if pct40 and fx1x12 differ.
- `spl_taskq_thread_sequential` and `spl_taskq_thread_timeout_ms`.
- tql or bind1 on all four rows, if either gains on s32 here.
