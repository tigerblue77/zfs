TASK-1129-TQL4 (from the coordinator session "main"): performance, the `tq_lock` leads of the SPL taskqs on one master, side by side. Shape B only: VM 107 reshaped to 32 vCPUs in two NUMA nodes of 16 and 32 GiB (the shape of TASK-1124-TQL2B), about 2 h 20 on the VM plus the wait for main's GO, at most 2 h 50 without that wait. Its measured part (steps 5 and 6: about 2 h, never more than 2 h 10) runs ALONE on the host and on a quiet VM: before it you send main a note and wait for main's GO; you never check the other VMs yourself. Steps 0 to 3 are functional and may run while other VMs work. Two release builds of one base, upstream master `a45cdc032be`: master itself, and "tql", master plus the SPL change that does less wake-up work under `tq_lock` (TASK-1120-TQL2's tql, rebased). Seven arms, each a tree and a set of module parameters written after a reload of the spl and zfs modules and before the pool is imported: `zio_taskq_write_tpq` 16 (the default), 8 and 4; tql; `zio_taskq_batch_pct` 40; a write issue high-priority taskq; `spl_taskq_thread_dynamic` 0. Throughput passes give the figures; separate lock passes record every lock contention event with its call chain and charge each `tq_lock` wait to its taskq. Nothing is published on GitHub, no credential files, fstrim at the end. Report: /var/log/task-1129-tql4/report.md and the same text as your final message.

End this task with your final report as your last message (the full text, nothing after it), then stay idle until main writes. Every note for main is the end of a turn in your own chat.

The transport may show the characters greater-than, less-than and ampersand as HTML entities: read them as the characters.

Shell variables do not survive from one of your commands to the next: start each command with the assignments it needs (`T`, `L`); the blocks below do.

Reboot when needed, without waiting for main (a module that will not unload, a hung task once its diagnostics are saved): save the diagnostics first, say in the report that you rebooted and why. A measured pass is never resumed after a reboot: go to step 7.

## Background

TASK-1124-TQL2B (VM 107, shape B, master `cde5d598eb4`) found that the s32 row (4K O_SYNC writes, 32 jobs) spends 29 % of the CPU time waiting for `tq_lock` (worker 61 s and dispatch 31 s of wait per 10 s capture on 32 CPUs), the w and wi rows 3.7 %, the r rows 0.8 %; tql moved wait from the workers to the dispatchers (total `tq_lock` −4.5 to −13 %, s32 −3 %). Its lock classes say which function took a `tq_lock`, not whose taskq it was. Processing its 40 captures took 2 h 21, one at a time; this kit processes several at once. Every `tq_lock` lead stays open: this task measures them side by side on one master, so that none is dropped because another one looks better.

**The write issue taskqs** are made by `spa_taskqs_init()` (`module/zfs/spa.c`, mode `ZTI_MODE_SYNC` of the WRITE row): threads = CPUs × `zio_taskq_batch_pct` (80) / 100, 25 at 32 CPUs; count = threads / `zio_taskq_write_tpq` (at least 1), capped by `spa_alloc_count` = min(`spa_num_allocators` 4, CPUs / `spa_cpus_per_allocator` 4) = 4 and lowered until it divides it; each taskq gets (pct + count / 2) / count % of the CPUs as threads. `zio_taskq_write_tpq` = 16 comes from `645b8330791` (#16130: "too many write issue taskqs may reduce write speed on single-file workloads, since single file is handled by only one taskq"); `zfs.4` says lower values "reduce taskq locks contention on high IOPS" and that a value applies only to pools imported or created after it is set.

Expected from the code (report what you see, not this): `spa_taskq_dispatch()` sends a write issue zio to taskq `io_allocator % count`. Txg sync writes take the allocator of the `spa_sync_tq` thread that synced their dnode (4 threads, one allocator each, dnodes dealt round-robin): wi32's 32 files spread over the taskqs, and wi1's one file stays on one taskq with all its threads (25, 12 or 6) for its lz4 compression and checksums, the single-file cost #16130 guards against. The ZIL's log block writes (the s rows) are issued from the committing thread with allocator `cityhash4(objset, ZB_ZIL_OBJECT, ZB_ZIL_LEVEL, seq >> 20) % 4`, the same for every log block of one dataset until 2^20 blocks, at `ZIO_PRIORITY_SYNC_WRITE`: with no write issue high-priority taskq (`iss_h`, null on Linux by default) they go to the front of the issue queue (`TQ_FRONT`), so all of tqlp/sw's log writes land on one write issue taskq at every `zio_taskq_write_tpq`. A lower count may then move little of s32's `tq_lock` wait and leave one hot taskq with fewer threads. Completions go to the five `z_wr_int_N` taskqs (5 threads each, picked by `gethrtime()`).

**The knobs for these taskqs** (`man/man4/zfs.4` and `spl.4` at the pinned master), and which this task arms:

| Knob (default) | What it changes here | When it applies | Here |
|---|---|---|---|
| `zio_taskq_write_tpq` (16) | the number of write issue taskqs, and so their threads | pools imported or created after it is set | arms tpq8, tpq4 |
| `zio_taskq_batch_pct` (80) | the threads of the write issue taskqs and of every `scale` taskq (`z_wr_int`, `z_rd_int`, ...): at 40, `z_wr_iss` 1 × 12, `z_wr_int` 3 × 4 | same | arm pct40 |
| `zio_taskq_write` (`sync null scale null`) | the whole WRITE row, four fields (issue, issue high-priority, interrupt, interrupt high-priority): `fixed,N,M` gives N taskqs of M threads (an issue field above `spa_alloc_count` taskqs leaves the extra ones unused, since the choice is `io_allocator % N` and there are 4 allocators); a high-priority field takes the `ZIO_PRIORITY_SYNC_WRITE` I/O, the ZIL's log writes among them, off the issue taskqs | same; written without a trailing newline, which the parser would refuse | arm ish5: `sync fixed,1,5 scale null` (a `z_wr_iss_h` of 5 threads, illumos's `ZTI_N(5)` for that field) |
| `spl_taskq_thread_dynamic` (1) | 0: every taskq creates all its threads at once and never spawns (`taskq_thread_spawn()`, a dispatch to `spl_dynamic_taskq` under `tq_lock`) or retires them | read-only once spl is loaded (0444): spl.ko must be loaded with it | arm dyn0 |
| `spl_taskq_thread_bind` (0) | 1: each new thread is bound to the next CPU, round-robin; changes where a worker runs, not what it does under `tq_lock` | threads created after it is set | next run |
| `zio_taskq_batch_tpq` (0) | threads per `scale` taskq (`z_wr_int` and the like), not the write issue taskqs | pools imported or created after it is set | next run |
| `spl_taskq_thread_sequential` (4), `spl_taskq_thread_timeout_ms` (5000) | how fast dynamic taskqs add and retire threads | at once | next run |
| `spl_taskq_thread_priority` (1) | the threads' nice level only | threads created after it is set | not armed: no `tq_lock` path |

Next run, not measured here (the measured part would pass 2 h 10): `spl_taskq_thread_bind=1`; `zio_taskq_write="fixed,4,25 null scale null"` (4 write issue taskqs that keep 25 threads each: whether tpq4's effects come from the count or from the thread cut); `zio_taskq_batch_tpq` (if the `z_wr_int` family holds a large share of s32's `tq_lock` wait); `spl_taskq_thread_sequential` and `spl_taskq_thread_timeout_ms` (if dyn0 moves `tq_lock`).

**tql** (one commit, `module/os/linux/spl/spl-taskq.c`, byte for byte TQL2's tql file): dispatchers wake only when `wq_has_sleeper()` finds a worker on the work queue; a worker wakes `taskq_wait()` waiters only if there are any, after dropping `tq_lock`. The dispatchers' wake-up of a sleeping worker stays under `tq_lock`.

**Per-taskq attribution, without a code change.** `/proc/spl/taskq` and `/proc/spl/taskq-all` no longer exist on master (removed by `816d2b2bfc`, "spl-proc: remove old taskq stats", 2024; they printed no taskq address anyway), and the kstats that replaced them (`/proc/spl/kstat/taskq/<name>.<instance>` and `summary`) print none either. `tql4-lock.py` names the addresses from the waiters instead: a taskq's workers are kernel threads named after it (`spl_kthread_create(taskq_thread, tqt, "%s", tq->tq_name)`; the zio taskq names fit in the 15 characters), and `taskq_thread()` takes only its own taskq's `tq_lock` and wait-queue locks. So in each capture the address of a wait whose taker is `taskq_thread`, or a wait-queue function that `taskq_thread` called, is named by the waiting thread, and every wait on that address in the taskq classes, the dispatchers' included, is charged to that taskq. An address none of whose workers waited in the capture stays "unmapped"; so does `tqent_lock`, the entry's own spinlock that `taskq_dispatch_ent()` also takes, which TQL2's classes count as "tq_lock: dispatch". Dispatch-side waits also record their dispatch caller, the first frame above `taskq_dispatch*`, `spa_taskq_dispatch` and `zio_taskq_dispatch*` (`zio_issue_async` for issue, `zio_interrupt` for completions).

## What you fetch (fork https://github.com/tigerblue77/zfs)

| What | Branch | Commit | Tree |
|---|---|---|---|
| tql | `spl-taskq-wake-outside-lock-rb1129` | `46cec82bf38377d4fb2b8194b4017f15c755f4da` (parent master) | `790d964a210368f70adda0536ace5b6f5d9a379a` |
| master (tql~1, upstream) | - | `a45cdc032be8e084b31d4a046fa60c179f6870cb` | `a1ed61bd2a98b1e397431d888d4c6c8ecf82157f` |
| kit | `vm-kit-tql4v2` | `4188e1961b2b6a76c8a6f4312450e9e0e430661f` (no parent) | `796cbdb6fa58e029238d3c69a2ed6a7cd9d6e6de` |

The kit holds three files: `tql4-bench.sh` (the driver: `setup`, `check ARMS`, `quiet SECONDS`, `pass NAME ROWS ARMS`, `lock NAME ROWS ARMS`, `process`, `teardown`; read its header), `tql4-lock.py` (`agg`, called by `process`: per capture TQL2's lock classes unchanged, the waits by taskq and by dispatch caller, the lock address map, the top takers with their call chains) and `tql4-report.py` (the summary and the rules below). Master's `spl-taskq.c` is byte for byte TQL2's; `spa.c`, `zio.c` and `zil.c` are unchanged since TQL2B's `cde5d598eb4` (the 12 commits between touch the ARC, metaslab, vdev, trim, rename and SPL kmem code). tql is TQL2's commit `b378a6d6078` picked onto master unchanged (`git range-diff` says `=`); it built clean on master in debug (`-Werror`) and release against Linux 6.8 headers, and passes cstyle.

## Rows, arms and passes

One pool `tqlp` on one 8 GiB brd RAM disk (`/dev/ram0`), ashift 12; at each module load the ARC is capped at 1 GiB, `zfs_dirty_data_max` set to 256 MiB and the arm's taskq parameters written, before the import. The datasets and files are TQL2 shape B's (cr 256M, ur 512M, sw 32 × 32M, w 32 × 32M) plus one 1 GiB file `b.0.0` in tqlp/w for wi1. Each row starts with a `zpool sync` and 2 s of sleep. A throughput row runs fio 5 s of ramp and 20 s measured (`psync`, latency percentiles 50/99/99.9), with a CPU window from /proc/stat from 1 s after the ramp to 1 s before the end (18 s). A lock row runs fio 5 s of ramp and 18 s more and, 2 s after the ramp, records 10 s of `lock:contention_begin` and `lock:contention_end` on every CPU with 16-frame kernel call chains into `$T/perf`; its fio results are not used.

| Arm | Tree | Parameters (others at their defaults) | Write issue taskqs at 32 vCPUs |
|---|---|---|---|
| tpq16 | master | none (the baseline) | 1: `z_wr_iss`, 25 threads |
| tpq8 | master | `zio_taskq_write_tpq=8` | 2: `z_wr_iss_0`, `_1`, 12 each |
| tpq4 | master | `zio_taskq_write_tpq=4` | 4: `z_wr_iss_0` to `_3`, 6 each (the floor here: 2 or 1 give the same) |
| tql | tql | none | 1 × 25 |
| pct40 | master | `zio_taskq_batch_pct=40` | 1 × 12 (and `z_wr_int` 3 × 4) |
| ish5 | master | `zio_taskq_write=sync fixed,1,5 scale null` | 1 × 25, plus `z_wr_iss_h` 1 × 5 |
| dyn0 | master | spl.ko loaded with `spl_taskq_thread_dynamic=0` | 1 × 25, all 25 threads from the import on |

The driver computes the write issue figures from the loaded module's parameters at each import and stops if the per-taskq kstats differ, checks `z_wr_iss_h` against `zio_taskq_write`, and on dyn0 counts the `z_wr_iss` threads.

| Row | Dataset | Workload | Metric |
|---|---|---|---|
| s32 | tqlp/sw (recordsize 4K, primarycache=metadata) | 4K random O_SYNC writes, 32 jobs, one 32M file each (TQL2B's s32) | IOPS |
| s8 | tqlp/sw | the same, 8 jobs | IOPS |
| wi32 | tqlp/w (recordsize 128K, lz4, primarycache=metadata) | 128K sequential buffered writes of half-compressible data, 32 jobs, one 32M file each, `spa_asize_inflation=4` during the row (TQL2B's wi32) | MiB/s |
| wi1 | tqlp/w | the same, one job on `b.0.0` (1 GiB), `spa_asize_inflation=4` | MiB/s |

The write rows are wi rows because at `spa_asize_inflation` 24 the small pool's space check refuses writes long before `zfs_dirty_data_max` (TQL2's `dmu_tx_quota`): a w row would measure that throttle, a wi row the write path. `b.0.0` is 1 GiB because one writer on a 32M file rewrites each block many times within one txg, which then writes it once: on 1 GiB, one writer, like 32 writers on their 32 files, comes back to a block only after 1 GiB, more than `zfs_dirty_data_max`.

Per row and arm the driver keeps under `raw/<pass>/<arm>/` the fio JSON, `.snap0`/`.snap1` (dmu_tx counters, the pool's `dmu_tx_assign` histogram, ARC demand data, per-taskq `tasks_executed`, `thread_wakeups`, `thread_wakeups_nowork`, `thread_sleeps`, `spa_asize_inflation`, `zio_taskq_write_tpq`, the arm), and `.cpu` (throughput rows) or `.rec.log` (lock rows); `process` adds per lock row `.agg.md`, `.agg.tsv` and `.script.err`; per arm `layout.txt` (srcversions, zfs and spl taskq parameters, every `z_*` taskq with its threads_max, the write issue check lines, the `z_wr_*` thread names) and `taskq-summary.txt`.

Two families of passes: the P passes compare the three `zio_taskq_write_tpq` settings on all four rows; the K passes compare tql and the knob arms with tpq16 on s32 and wi1. Every comparison is with tpq16 in the same pass.

| Pass | Kind | Rows | Arm order | |
|---|---|---|---|---|
| W1 | throughput | s32 wi1 | tpq16 tpq8 tpq4 | warm-up, not reported |
| L1 | lock | s32 s8 wi32 wi1 | tpq16 tpq8 tpq4 | |
| KL1 | lock | s32 wi1 | tpq16 tql pct40 ish5 dyn0 | |
| P1 | throughput | s32 s8 wi32 wi1 | tpq16 tpq8 tpq4 | |
| K1 | throughput | s32 wi1 | tpq16 tql pct40 ish5 dyn0 | |
| P2 | throughput | s32 s8 wi32 wi1 | tpq8 tpq4 tpq16 | |
| K2 | throughput | s32 wi1 | pct40 ish5 dyn0 tpq16 tql | |
| P3 | throughput | s32 s8 wi32 wi1 | tpq4 tpq16 tpq8 | |
| K3 | throughput | s32 wi1 | dyn0 tpq16 tql pct40 ish5 | |
| P4 | throughput | s32 s8 wi32 wi1 | tpq4 tpq8 tpq16 | time rule before it |
| K4 | throughput | s32 wi1 | tql pct40 ish5 dyn0 tpq16 | |
| P5 | throughput | s32 s8 wi32 wi1 | tpq16 tpq4 tpq8 | time rule before it |
| K5 | throughput | s32 wi1 | ish5 dyn0 tpq16 tql pct40 | |
| P6 | throughput | s32 s8 wi32 wi1 | tpq8 tpq16 tpq4 | time rule before it |
| K6 | throughput | s32 wi1 | dyn0 ish5 pct40 tql tpq16 | |

P1 to P3 and P4 to P6 are each a Latin square (each arm once in each position); K1 to K5 is one, K6 reverses K1.

Projected (an arm switch, which reloads the modules, about 25 s; a throughput row about 29 s, a lock row about 30 s): quiet check 1 min, W1 about 4.5 min, L1 about 7.5 min, KL1 about 7 min, each P pass about 7 min, each K pass about 7 min, `process` about 15 min (22 captures, up to 8 at a time), report 1 min: **about 2 h from GO** to the summary.

**Time rule** (keeps the measured part under 2 h 10). Before each pair (P4, K4), (P5, K5), (P6, K6), from driver.log: dP and dK = the mean durations of the P and of the K passes run so far (`pass Xn start` to `pass Xn done`); projected end = now + dP + dK + 16 min. If it passes GO + 130 min, run neither that pair nor the next ones and go on with `process`. The two families always keep the same number of passes. Say what was dropped and why: below 6 passes the sign-flip p cannot reach 0.05, so only the every-pass condition below can give a verdict.

## Written before the run: what the results decide

`tql4-report.py` applies these rules; quote its figures, recompute none by eye. "% of CPU time" = wait / (capture seconds × CPUs); a spinlock's wait is time spent waiting for it with the lock's own interrupts state (`tq_lock`: interrupts off), and in a guest with paravirtual spinlocks it includes time the vCPU was halted in the wait, so it bounds the CPU burnt from above. TQ = the three `tq_lock` classes; a taskq family is the taskqs one `zio_taskqs` entry makes (`z_wr_iss_0` to `_3` are `z_wr_iss`); WI = the TQ of the write issue families, `z_wr_iss` and `z_wr_iss_h`. Lock figures are means over the lock passes that hold the row and arm (tpq16's s32 and wi1: L1 and KL1).

- **Throughput verdict** per row and arm X: over the passes that hold X and tpq16, ratio = X / tpq16 of the row's metric in the same pass; the geometric mean and the exact sign-flip permutation p (two-sided) of the ratios; **spread** = (max − min) / (2 × median) of tpq16's metric over the same passes. With at least 3 passes: "higher" if geo ≥ 1.03 and (p ≤ 0.05 or every ratio above 1 + max(3 %, spread)); "lower" if geo ≤ 0.97 and (p ≤ 0.05 or every ratio below 1 − max(3 %, spread)); otherwise "no difference shown". p99 on the s rows and CPU-seconds per GiB are listed, not part of the decision.
- **Q0 (the premise):** s32 tpq16 TQ ≥ 10 % (TQL2B: 29 %). If it fails, quote s32 tpq16's class table: no arm can be expected to move much.
- **Q1 (attribution):** on s32 tpq16, the share of TQ that the address map names ≥ 90 %; otherwise the per-taskq figures are "partial" (quote the unmapped wait).
- **Q2 (where it is):** on s32 tpq16, WI's share of TQ ≥ 50 %: "the hot tq_lock is a write issue taskq's"; otherwise name the top families.
- **Q3 (the lever acts)**, per arm X: s32's WI at X ≤ 0.5 × tpq16's. The other rows' figures are listed, not judged. With it, "top wr_iss": the share of `z_wr_iss`'s TQ held by its busiest taskq (expected high on the s rows if the log writes carry it).
- **Decision** per arm X, over its rows: G = the rows "higher", C = the rows "lower": "gain on G, no cost shown" if C is empty and G is not; "trade-off" if neither is; "cost only" if G is empty and C is not; "no effect shown" if both are.
- **What it decides** (for main; nothing is changed here). tpq8, tpq4: "gain on s32, no cost shown" with Q3 holding means the count is a lever for sync-write IOPS at 32 vCPUs that wi1 does not pay for at this rate, and a different default for large CPU counts can be argued from figures; a trade-off with wi1 lower is the trade-off #16130 chose, now measured on both sides; "no effect shown" with Q3 holding means `tq_lock` spinning is not what limits s32 on this shape; "no effect shown" with Q3 failing and a high top wr_iss share means the wait stays on the taskq that carries the log writes, which no count spreads. ish5: a gain on s32 with WI moving from `z_wr_iss` to `z_wr_iss_h` names the log writes as the hot path, and a high-priority write issue taskq on Linux as the lever. pct40: compare with tpq8 (12 threads per taskq in both, one taskq against two). tql: "no effect shown" confirms TQL2B on this master; a gain on s32 reopens the lead. dyn0: a gain means the spawning and retiring of threads under `tq_lock` costs; then `spl_taskq_thread_sequential` and `spl_taskq_thread_timeout_ms` are the next run.
- **Noise:** steal above 1 % on a row is listed with its pass; the arm-position table; the `.script.err` lines with "lost"; the "end without begin", "begin without end" and "not parsed" counts of the capture heads; steal from the quiet check.

## Rules for this task

- Trees: /var/tmp/task-1129-tql4/repo (one blob-less clone) with the worktrees /var/tmp/task-1129-tql4/master and /var/tmp/task-1129-tql4/tql (release builds only). Captures: /var/tmp/task-1129-tql4/perf, deleted by `process` one by one. Logs and results: /var/log/task-1129-tql4/. Work as root through `sudo -n` as usual. The driver puts the arm's tree first in PATH, checks that `zpool` comes from it, and at each arm switch checks that the loaded spl and zfs srcversions are that tree's, writes the arm's parameters and reads each back before the import, and checks the write issue taskqs after it.
- The pool sits on `/dev/ram0` from the brd module, which the driver loads and unloads; it refuses to start if `/dev/ram0` exists. VM 107's 4 GiB disks are never touched: no `zpool create`, `zpool import`, `zpool labelclear`, `wipefs`, `mkfs`, `dd` or partitioning on any disk. Touch no other pool, disk or device; never `zpool import -a`.
- This is a performance measurement: nothing else on this VM from step 5 to the end of step 6, `process` and the report included (no build, ztest, ZTS, second fio, bpftrace or perf other than the driver's).
- Packages: `fio` and `linux-perf` may be installed if missing; keep the apt output in $L/apt-install.log and at the end purge exactly the packages it lists as NEW. Nothing else is installed.
- If a fetch or the clone fails, wait 1 minute and try once more, then stop and report. If a commit, a tree, a parent, the kit's file list, a mode or a hash differs, stop and report the outputs as they are: do not edit, retype or repair any file, and compare each value with the program, not by eye.
- A long command (a build, `check`, a pass, a chain of passes, `process`): if your shell tool cannot wait for it in the foreground, start that one command with the tool's own background mode and wait until it exits (no `&`, no `nohup`), reading `tail -3 $L/driver.log` every few minutes. Several passes may run as one background chain that stops at the first non-zero exit status, as long as the checks after L1, KL1, P1 and K1 and the time rule before each later pair are applied where they stand.
- If the driver stops with an error (driver.log then ends with an `error:` line): run `teardown`, then report; do not retry a measured pass on your own (the driver refuses a pass name that already exists). If the kernel log shows `VERIFY`, `PANIC`, `BUG:`, `Oops`, `Call Trace`, `WARNING:` or a hung task: stop, capture `sudo -n dmesg | tail -100` into $L/dmesg-stop.txt, report (reboot first only if the VM is unusable, as said above). A hang in `zpool export`, `zpool import` or a module unload (an arm switch) is a finding to report with `cat /proc/<pid>/stack` of the hung command, not something to work around.

## Steps

### 0. State (T0 = when you start this step)
```
echo "T0=$(date +%s)"; date -u; uname -r; cat /proc/cmdline; nproc; lscpu | grep -E '^(Socket|Core|Thread|NUMA node)'; grep -m1 'model name' /proc/cpuinfo; free -m; df -h /var/tmp; gcc --version | head -1
lsmod | grep -E '^(zfs|spl|brd) '; ls /dev/ram0 2>&1; ls -d /var/tmp/task-1129-tql4 /var/log/task-1129-tql4 2>&1; lsblk -d -o NAME,SIZE,TYPE
ls -d /lib/modules/$(uname -r)/build; modinfo -F filename brd
command -v fio perf python3 git make gcc nm getconf insmod; fio --version; python3 --version
cat /sys/devices/system/cpu/cpuidle/current_driver /sys/devices/system/cpu/cpuidle/current_governor 2>&1
ps -eo pid=,comm= | grep -wE 'fio|make|cc1|ztest|zfs-tests.sh|zloop.sh|configure|bpftrace|perf'
```
Stop and report, changing nothing, if: `nproc` is not 32, lscpu does not say 2 NUMA nodes, or less than 24000 MB are available; `uname -r` does not start with `6.12.`; a zfs, spl or brd module is loaded or `/dev/ram0` exists; one of the two task directories exists; the kernel build directory, the brd module, `nm`, `getconf` or `insmod` is missing; /var/tmp has less than 40 GiB free; /proc/cmdline holds `slub_debug`, `kasan`, `kmemleak`, `page_poison`, `init_on_free` or `init_on_alloc=1`; a build, test, fio, bpftrace or perf runs. Then, only if `fio` or `perf` is missing:
```
L=/var/log/task-1129-tql4; sudo -n mkdir -p $L && sudo -n chown "$(id -un)" $L
sudo -n apt-get install -y fio linux-perf > $L/apt-install.log 2>&1; echo rc=$?; grep -A3 'NEW packages' $L/apt-install.log
```
And in every case (put T0 for `<T0>`):
```
L=/var/log/task-1129-tql4; T=/var/tmp/task-1129-tql4
sudo -n mkdir -p $T $L/bin && sudo -n chown "$(id -un)" $T $L $L/bin
perf --version; perf record -h 2>&1 | grep -c -- '--kernel-callchains'
printf 'T0=%s\nSHAPE=B\n' "<T0>" > $L/env
```

### 1. Kit, fetched from the fork branch
```
L=/var/log/task-1129-tql4; T=/var/tmp/task-1129-tql4
cd $L/bin && git init -q . && git fetch -q --depth 2 https://github.com/tigerblue77/zfs vm-kit-tql4v2
git rev-parse FETCH_HEAD 'FETCH_HEAD^{tree}'; git rev-parse -q --verify 'FETCH_HEAD~1' || echo "no parent"
test "$(git rev-parse FETCH_HEAD)" = 4188e1961b2b6a76c8a6f4312450e9e0e430661f && echo kit commit OK
test "$(git rev-parse 'FETCH_HEAD^{tree}')" = 796cbdb6fa58e029238d3c69a2ed6a7cd9d6e6de && echo kit tree OK
git checkout -q FETCH_HEAD && git ls-files -s | awk '{print $1, $4}'
printf '%s  %s\n' \
    56cb515a431f6ba297466d6b3e6b0d11ec4eec2ebd17cac23d0d7a64592f53d6 tql4-bench.sh \
    55d0add5fafc97f25c8461470e5561f0ea9e6ccea699edfa3f819051ed96f18b tql4-lock.py \
    1a8df6418ae3a7ae7dab3fe69734f2a168533d1ec3fc748288aa2f22b4166c42 tql4-report.py > $T/kit.sha256
sha256sum -c $T/kit.sha256 && rm $T/kit.sha256
bash -n tql4-bench.sh && echo syntax-ok; for f in tql4-lock.py tql4-report.py; do python3 -I -c "import ast; ast.parse(open('$f').read())" && echo "$f py-ok"; done; git status --porcelain | wc -l; ls -l tql4-bench.sh
```
Expected: `no parent`; the two `OK` lines; exactly three entries, `100755 tql4-bench.sh`, `100644 tql4-lock.py` and `100644 tql4-report.py`; three `OK` from `sha256sum -c`; `syntax-ok`; two `py-ok`; 0; `-rwxr-xr-x`.

### 2. Trees, release builds and symbols (about 12 min)
```
T=/var/tmp/task-1129-tql4; L=/var/log/task-1129-tql4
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
Expected: four `OK` lines; the diff stat names only `module/os/linux/spl/spl-taskq.c` (35 insertions, 3 deletions); four `OK` from `sha256sum -c` (both `spl-taskq.c` hashes are TQL2's). Then build the two at once, release (no `--enable-debug`), `make -j12` each:
```
T=/var/tmp/task-1129-tql4; L=/var/log/task-1129-tql4; J=12
for a in master tql; do (cd $T/$a && t=$(date +%s) && ./autogen.sh > $L/autogen-$a.log 2>&1 && ./configure > $L/configure-$a.log 2>&1 && nice -n 10 make -j$J > $L/build-$a.log 2>&1; echo "$a rc=$? $(( $(date +%s) - t )) s") & done; wait
for a in master tql; do for m in spl zfs; do echo "$a $m $(modinfo -F vermagic $T/$a/module/$m.ko | cut -d' ' -f1) $(modinfo -F srcversion $T/$a/module/$m.ko)"; done; done
```
Expected: rc 0 twice; modules built for `uname -r`; the two spl srcversions different (equal: stop and report); the two zfs srcversions expected equal (srcversion hashes only the sources in each object's own directory). On a failed build, quote `grep -nE 'error:|Error [0-9]' <its log> | head -20` and stop. Then which of the functions the attribution reads are out of line, so that they can appear in a call chain (reads only):
```
T=/var/tmp/task-1129-tql4; L=/var/log/task-1129-tql4
for k in master/module/spl.ko master/module/zfs.ko tql/module/spl.ko; do echo "== $k"; nm $T/$k | awk '$2 ~ /^[tT]$/ && $3 ~ /^(taskq_thread|taskq_dispatch|taskq_dispatch_ent|taskq_thread_spawn|spa_taskq_dispatch|zio_taskq_dispatch|zio_taskq_dispatch_func|zio_issue_async|zio_interrupt|zio_delay_interrupt|zio_execute|__zio_execute|spa_select_allocator)$/ {print $3}' | sort; done 2>&1 | tee $L/symbols.txt
```
Quote $L/symbols.txt whole. Expected (report what you see): `taskq_thread`, `taskq_dispatch` and `taskq_dispatch_ent` in both spl.ko; `spa_taskq_dispatch` in zfs.ko. A function not listed is inlined into its callers and appears in no call chain: the dispatch caller column then names the function it was inlined into.

### 3. Setup and arm check (about 7 min, functional)
```
L=/var/log/task-1129-tql4; cd $L/bin
echo "task-1129-tql4: start" | sudo -n tee /dev/kmsg > /dev/null
t=$(date +%s); sudo -n env BRD_KB=8388608 JOBS_MAX=32 ./tql4-bench.sh setup; echo "rc=$? $(( $(date +%s) - t )) s"; tail -2 $L/driver.log
cat $L/setup-zpool-list.txt $L/setup-zfs-list.txt $L/setup-taskqs.txt; free -m
ls /proc/spl/taskq /proc/spl/taskq-all 2>&1; grep -E '^(taskq name|z_wr_)' /proc/spl/kstat/taskq/summary; ps -eo comm= | grep -E '^z_wr_' | sort | uniq -c
```
`setup` loads master's modules with the defaults (tpq16), loads brd, creates the pool and its four datasets and writes the files. If it stops, run `teardown` before trying once more. Expected: `wr_iss taskqs 1 (expected 1) threads_max 25 (expected 25 each)` and `wr_iss_h taskqs 0`; both `/proc/spl` files "No such file or directory"; in the summary `z_wr_iss.0` and `z_wr_int_0.0` to `z_wr_int_4.0`; threads named `z_wr_iss` and `z_wr_int_N` (each taskq starts with one thread and adds more on demand). Record the setup duration, the pool's size and allocated space, the datasets' compress ratios (tqlp/w near 2), and MemAvailable after setup. Then every arm once, without rows (it ends on tpq16):
```
L=/var/log/task-1129-tql4; cd $L/bin
t=$(date +%s); sudo -n ./tql4-bench.sh check "tql pct40 ish5 dyn0 tpq8 tpq4 tpq16"; echo "rc=$? $(( $(date +%s) - t )) s"
grep -H -E '^(arm|spl srcversion|zio_taskq_write_tpq|zio_taskq_batch_pct|zio_taskq_write=|spl_taskq_thread_dynamic|wr_iss|threads named z_wr_iss)' $L/check/*/layout.txt
```
Expected: rc 0, and each arm's write issue lines as in the arms table (the driver stops otherwise): tql with tql's spl srcversion; pct40 `zio_taskq_batch_pct=40` and 1 × 12; ish5 `zio_taskq_write=sync fixed,1,5 scale null` and `wr_iss_h taskqs 1 threads_max 5`; dyn0 `spl_taskq_thread_dynamic=0` and `wr_iss threads 25 (expected 25, no dynamic taskqs)`; tpq8 2 × 12; tpq4 4 × 6; tpq16 1 × 25. If it stops, quote its output and the last lines of driver.log, run `teardown` and report.

### 4. Note to main, then wait for GO

Steps 5 and 6 must run alone on the host, on a quiet VM: the three test VMs share one hypervisor, which also carries production load. You do not check the other VMs yourself; main does. End your turn with the interim results (step 0's cmdline, nproc, lscpu, gcc, lsblk and cpuidle lines; the build table with rc, times and srcversions; $L/symbols.txt; setup duration, pool size, MemAvailable and the step 3 taskq lines; the `check` lines) and, as the very last line, exactly:

`TASK-1129-TQL4 READY-TO-MEASURE (shape B: about 2 h alone on the host, at most 2 h 10). Waiting for GO.`

Then do nothing until main writes. Go on to step 5 only on a message from main that contains `GO TASK-1129-TQL4`; note the time of GO (the time rule counts from it). On `HOLD`, keep waiting. On `ABORT TASK-1129-TQL4`, go to step 7. Nothing runs while you wait (pool imported and idle).

### 5. Quiet check and warm-up (about 6 min)
```
L=/var/log/task-1129-tql4; cd $L/bin
date -u; sudo -n ./tql4-bench.sh quiet 60; tail -1 $L/driver.log
sudo -n ./tql4-bench.sh pass W1 "s32 wi1" "tpq16 tpq8 tpq4"; echo rc=$?
grep -H -E '^(arm|spl srcversion|zfs srcversion|nproc|numa nodes|zfs_arc_max|zfs_dirty_data_max|spa_asize_inflation|zio_taskq_write_tpq|zio_taskq_batch_pct|zio_taskq_write=|spa_num_allocators|spa_cpus_per_allocator|spl_taskq_thread_dynamic|brd|JOBS_MAX|wr_iss|threads named)' $L/raw/W1/*/layout.txt
grep -H -E '^(spa_asize_inflation|zio_taskq_write_tpq|arm)' $L/raw/W1/*/*.snap0
```
If steal is above 1 % or load1 above 2 at the end of the quiet check, wait 2 minutes, run it once more, and go on either way, saying so. After W1, check: every row `rc=0` in driver.log; each arm's `layout.txt` names the tree $T/master and the spl and zfs srcversions of step 2, nproc 32, 2 NUMA nodes, `zfs_arc_max=1073741824`, `zfs_dirty_data_max=268435456`, `spa_asize_inflation=24`, its own `zio_taskq_write_tpq` (16, 8, 4), `zio_taskq_batch_pct=80`, `zio_taskq_write=sync null scale null`, `spa_num_allocators=4`, `spa_cpus_per_allocator=4`, `spl_taskq_thread_dynamic=1`, `brd 16777216 sectors`, `JOBS_MAX=32 WMB=32 WB_MB=1024`, and the `wr_iss taskqs` line of the arms table; wi1's `.snap0` says `spa_asize_inflation 4` and s32's 24, and each `.snap0`'s `zio_taskq_write_tpq` and `arm` are its arm's. If one of these checks fails, run `teardown` and report.

### 6. The passes, then processing and the report (about 1 h 50)
```
L=/var/log/task-1129-tql4; cd $L/bin
sudo -n ./tql4-bench.sh lock L1 "s32 s8 wi32 wi1" "tpq16 tpq8 tpq4"; echo rc=$?
```
After L1, check before going on: every row `rc=0`; each arm's `layout.txt` as after W1; `ls -la /var/tmp/task-1129-tql4/perf` shows 12 non-empty captures; no `.rec.log` of L1 names an error or lost events (`grep -il -E 'error|invalid|not supported|lost' $L/raw/L1/*/*.rec.log`; quote any it lists). Then:
```
L=/var/log/task-1129-tql4; cd $L/bin
sudo -n ./tql4-bench.sh lock KL1 "s32 wi1" "tpq16 tql pct40 ish5 dyn0"; echo rc=$?
```
After KL1, check: every row `rc=0`; each arm's `layout.txt` matches its `check` lines of step 3; 22 non-empty captures in `$T/perf`; no `.rec.log` of KL1 names an error or lost events. Then:
```
L=/var/log/task-1129-tql4; cd $L/bin
sudo -n ./tql4-bench.sh pass P1 "s32 s8 wi32 wi1" "tpq16 tpq8 tpq4"; echo rc=$?
sudo -n ./tql4-bench.sh pass K1 "s32 wi1" "tpq16 tql pct40 ish5 dyn0"; echo rc=$?
```
After P1 and K1, check: every row `rc=0`; each arm's `layout.txt` as before; `ls $L/raw/P1/*/*.cpu | wc -l` is 12 and `ls $L/raw/K1/*/*.cpu | wc -l` is 10. Then:
```
L=/var/log/task-1129-tql4; cd $L/bin
for p in "P2|s32 s8 wi32 wi1|tpq8 tpq4 tpq16" "K2|s32 wi1|pct40 ish5 dyn0 tpq16 tql" "P3|s32 s8 wi32 wi1|tpq4 tpq16 tpq8" "K3|s32 wi1|dyn0 tpq16 tql pct40 ish5"; do IFS='|' read -r n r a <<< "$p"; sudo -n ./tql4-bench.sh pass "$n" "$r" "$a" || { echo "rc=$? at $n"; break; }; done
```
Then the second half, one pair at a time, each after the **time rule** (section Rows, arms and passes); write each decision's figures (dP, dK, now, projected end, the limit, run or dropped) into $L/time-rule.txt. The three pairs, in order:
```
L=/var/log/task-1129-tql4; cd $L/bin
sudo -n ./tql4-bench.sh pass P4 "s32 s8 wi32 wi1" "tpq4 tpq8 tpq16" && sudo -n ./tql4-bench.sh pass K4 "s32 wi1" "tql pct40 ish5 dyn0 tpq16"; echo rc=$?
```
```
L=/var/log/task-1129-tql4; cd $L/bin
sudo -n ./tql4-bench.sh pass P5 "s32 s8 wi32 wi1" "tpq16 tpq4 tpq8" && sudo -n ./tql4-bench.sh pass K5 "s32 wi1" "ish5 dyn0 tpq16 tql pct40"; echo rc=$?
```
```
L=/var/log/task-1129-tql4; cd $L/bin
sudo -n ./tql4-bench.sh pass P6 "s32 s8 wi32 wi1" "tpq8 tpq16 tpq4" && sudo -n ./tql4-bench.sh pass K6 "s32 wi1" "dyn0 ish5 pct40 tql tpq16"; echo rc=$?
```
Then, in every case:
```
L=/var/log/task-1129-tql4; cd $L/bin
free -m; t=$(date +%s); sudo -n ./tql4-bench.sh process; echo "rc=$? $(( $(date +%s) - t )) s"; ls /var/tmp/task-1129-tql4/perf | wc -l; grep -E 'process' $L/driver.log | head -1
python3 -I $L/bin/tql4-report.py $L > $L/summary.md; echo rc=$?
grep -h -i lost $L/raw/*L*/*/*.script.err | sort | uniq -c; head -1 $L/raw/*L*/*/*.agg.md
```
Expected: `process` rc 0 and no capture left (the driver.log line says how many captures it ran at a time); the report rc 0. If `process` stops, quote the last 20 lines of its output and of driver.log, then run it once more with `sudo -n env PROC_JOBS=2 ./tql4-bench.sh process` (it takes only the captures left); if it stops again, quote the same, run `teardown` and report.

### 7. Teardown, end
```
L=/var/log/task-1129-tql4; cd $L/bin
sudo -n ./tql4-bench.sh teardown; tail -2 $L/driver.log
lsmod | grep -E '^(zfs|spl|brd) '; ls /dev/ram0 2>&1
sudo -n dmesg | sed -n '/task-1129-tql4: start/,$p' > $L/kmsg.txt; grep -E 'BUG|WARNING|hung_task|blocked for more than|VERIFY|PANIC|Call Trace|Oops' $L/kmsg.txt | tail -40
grep -cE ' (check )?arm ' $L/driver.log
sudo -n rm -rf /var/tmp/task-1129-tql4 && sudo -n fstrim -av && df -h /var/tmp
```
Expected: no module loaded, no `/dev/ram0`, no kernel line (report any, with the step it happened in). Each arm switch reloaded spl and zfs (66 with every pass run, the 7 of `check` included): say how many ran and that none hung. Purge the packages $L/apt-install.log lists as NEW, if any. Keep /var/log/task-1129-tql4 (raw data, `.agg.md` and `.agg.tsv` included).

## Stop conditions (all in one place)

Step 0's list; a fetch failing twice; any commit, tree, parent, file list, mode or hash that differs; a failed build or equal spl srcversions; `check` stopping; a failed check after W1, L1, KL1, P1 or K1; a driver error (teardown, then report); `process` stopping twice (teardown, then report); any `VERIFY`, `PANIC`, `BUG:`, `Oops`, `Call Trace`, `WARNING:` or hung task in the kernel log (capture, report); more than 2 h 50 on the VM without the wait for GO (finish the current pass, run `process` and the report, then step 7, and say what did not run). A result against expectations, or passes dropped under the time rule, is a finding, not a stop.

## Report

/var/log/task-1129-tql4/report.md, and the same text as your final message:

1. **Answers first**, each with the figures it rests on, per the rules written before the run:
   a. **Decision**: the "Decision rules" table and the closing line of summary.md.
   b. **Throughput**: the "Verdicts (arm / tpq16, same pass)" table whole, and per arm and row one sentence on the metric, CPU per GiB and (s rows) p99.
   c. **Where the tq_lock wait is**: the "Lock passes" table whole, the "TQ by taskq" and "Dispatch callers" rows of s32, Q0 to Q3 with their figures. For s32 tpq16 (L1), s32 tpq4 (L1) and s32 ish5 (KL1): the first 10 rows of the "By taskq" table and of the "Taskq lock addresses" table of the `.agg.md`.
   d. **Taskqs**: the "Taskq layout per pass and arm" table whole and the s32 and wi1 rows of "Write taskqs per row and arm" (the share of tasks the busiest `z_wr_iss` taskq ran; `z_wr_iss_h` under ish5).
   e. **Noise**: the quiet check, the noise table and the arm-position table of summary.md, lost events, the "Capture heads" table.
2. summary.md whole.
3. Setup: kernel, /proc/cmdline, CPUs and lscpu lines, gcc, RAM, cpuidle driver and governor, lsblk, kit checks, code checks and file hashes, build times and rc, srcversions, $L/symbols.txt; setup duration, pool size, MemAvailable, the step 3 taskq lines and the `check` duration and lines; per pass its start and end time and arm order (driver.log); the time of GO, the time rule's figures ($L/time-rule.txt) and what it dropped; `process` duration and how many captures at a time; the measured time from GO to the end of step 6, and the time on the VM without the wait.
4. dmesg findings, the number of arm switches and whether any hung, deviations, what could not be run, packages installed and purged, any reboot, end state (modules, `/dev/ram0`, `fstrim -av`, `df -h /var/tmp`).
