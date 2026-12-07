TASK-1207-TQL10 (from the coordinator session "main"): performance, the follow-up of TASK-1206-TQL9, TASK-1206-TQL8, TASK-1206-TQL7 and TASK-1205-TQL6, for the pull request "Lower the default of zio_taskq_write_tpq from 16 to 8". VM 107 at 40 vCPUs (2 sockets of 20) and 32 GiB, one release build of upstream master `17d376863dfa66061ee6e0fa9c57ab6948eef47e`. About 25 min on the VM before the wait for main's GO, then the measured part (steps 5 and 6), about 2 h from GO, alone on the host and on a quiet VM (a day run: see the time rule): before it you send main a note and wait for main's GO; you never check the other VMs yourself. Steps 0 to 3 are functional and may run while other VMs work. The question: TASK-1206-TQL9 found that giving the sync writes a write issue taskq of their own (one `z_wr_iss_h` of the size of `z_wr_iss`, `zio_taskq_write='sync fixed,1,25 scale null'` at 32 online CPUs) gained on `sJ` (x1.0605 at n32, 4 passes) with no significant loss on the one-object rows, while splitting `z_wr_iss` itself (TQL6's tpq12, 2x12) gains more on `sJ` (x1.1478) but loses on the one-object rows, because a single object's async writes then land on one smaller taskq. Does spreading only the SYNC_WRITE zios over SEVERAL `z_wr_iss_h` taskqs (arm `hs`, `zio_taskq_write='sync scale scale null'`: 5 taskqs of 5 threads at both points) keep `h`'s safety on the one-object rows and get closer to tpq12's gain on `sJ`? The VM is run at 2 CPU counts (32 and 36 online CPUs, set by taking CPUs offline while the modules are unloaded), with 3 arms each, `base` (master's defaults, one `z_wr_iss` of 25 or 28 threads, no `z_wr_iss_h`), `h` and `hs`: 6 arm-points. A throughput pass visits all of them, with six rows. After the last pass and the report, one lock capture of `sJ` at 32 CPUs per arm (three) gives the share of CPU time spent waiting on the write issue taskqs' `tq_lock`. Nothing is published on GitHub, no credential files, fstrim at the end. Report: /var/log/task-1207-tql10/report.md and the same text as your final message.

End this task with your final report as your last message (the full text, nothing after it), then stay idle until main writes. Every note for main is the end of a turn in your own chat.

The transport may show the characters greater-than, less-than and ampersand as HTML entities: read them as the characters.

Shell variables do not survive from one of your commands to the next: start each command with the assignments it needs (`T`, `L`); the blocks below do.

Reboot when needed, without waiting for main (a module that will not unload, a hung task once its diagnostics are saved): save the diagnostics first, say in the report that you rebooted and why. A reboot brings every CPU back online. A measured pass is never resumed after a reboot: go to step 7.

## Background

TASK-1205-TQL6 (VM 107 at 8 to 40 CPUs, master `17d376863dfa`, six passes) found that two write issue taskqs (`zio_taskq_write_tpq=12`: 2x12 at 32 CPUs, 2x14 at 36) gain on `sJ` (4K random O_SYNC writes, J jobs, one file each: x1.1478 at n32, x1.1275 at n36), because the single `z_wr_iss` taskq's `tq_lock` is contended. TASK-1206-TQL7 showed that the same 2x12 / 2x14 loses about 40 % on ONE object with zstd-9 and about 8 % with lz4: all writes of one object go to ONE `wr_iss` taskq, and splitting the taskq also splits its threads. TASK-1206-TQL8 (two taskqs of the full thread count, `fixed,2,25`) gained less on `sJ` (x1.0638 at n32, x1.0488 at n36) and measured the single `z_wr_iss` taskq's `tq_lock` at 27.27 % of CPU time on `sJ` at n32 (these figures are other runs, quoted for reference only). TASK-1206-TQL9 (VM 107, 40 vCPUs, the same master, 4 passes) tested two ways to cut that wait that leave the async write path of one object alone: arm `h` below gained on `sJ` (x1.0605 at n32, x1.0387 at n36) with no significant loss on the one-object rows, and a second arm (SPL taskq threads not dynamic) did nothing (these figures are other runs, quoted for reference only). TQL10 tests a third way, which needs no code change either: arm `hs`, below.

**Arm `h` (as in TQL9): sync writes get an issue taskq of their own.** From the code (upstream master `17d376863dfa66061ee6e0fa9c57ab6948eef47e`, tree `c97825e5ebccba992d0855652aa07bd9e203f3b4`): `module/zfs/zio.c` around line 2245: a zio with `io_priority` `ZIO_PRIORITY_SYNC_WRITE` goes to the ISSUE_HIGH taskq (`wr_iss_h`) when it exists, else it cuts in line (`TQ_FRONT`) in `wr_iss`. The default `zio_taskq_write='sync null scale null'` has no `wr_iss_h`, so on `sJ` the ZIL's lwb writes and the txg's async writes share one `tq_lock`. `zio_taskq_write` has four fields: ISSUE, ISSUE_HIGH, INTR, INTR_HIGH (`module/zfs/spa.c` around lines 1360-1480: the parser; `null` is accepted only on the high queues). Arm `h` is `'sync fixed,1,25 scale null'` at n32 and `'sync fixed,1,28 scale null'` at n36: `wr_iss` unchanged (sync mode, 1x25 and 1x28, `tpq` 16), plus one `wr_iss_h` of the same number of threads (`fixed,1,T`: `threads_max` exactly T, no CPU share). `spa_taskq_dispatch_select` (`spa.c` around lines 1700-1716) takes `stqs_taskq[0]` when the count is 1, so the write path of one object is as in `base`. The cost to watch: 50 and 56 issue threads on 32 and 36 CPUs (master caps the total at 80 % of the CPUs on purpose).

**Arm `hs`: the sync writes spread over several issue taskqs.** `zio_taskq_write='sync scale scale null'` at both points: `wr_iss` unchanged (ISSUE field `sync`: 1x25 at n32, 1x28 at n36) and the ISSUE_HIGH field in `scale` mode (`spa_taskqs_init()` around lines 1205-1290, `ZTI_MODE_SCALE` with no minimum, `zio_taskq_batch_tpq` 0 and `zio_taskq_batch_pct` 80). By the code: threads = `boot_ncpus` x 80 / 100 = 25 at n32 and 28 at n36; count = 1 + threads / 6 = 5 (and 5 x 5 <= min(threads, `boot_ncpus`), so it is not reduced); value = (threads x 100 + `boot_ncpus` x count / 2) / (`boot_ncpus` x count) = 2580 / 160 = 16 % at n32 and 2890 / 180 = 16 % at n36, between 5 and 100, so the taskqs are created with `TASKQ_THREADS_CPU_PCT` and `taskq_create()` gives each `num_online_cpus()` x 16 / 100 = 5 threads at both points (`threads_max` 5, `tq_cpu_pct` 16). So **`wr_iss_h` is 5 taskqs of 5 threads** at both points: 25 threads in all, 50 issue threads at n32 (as `h`) and 53 at n36 (`h`: 56). A zio_taskq count above one is named with a suffix, one kstat each: `z_wr_iss_h_0` to `z_wr_iss_h_4` (kstats `z_wr_iss_h_0.0` ...), which the driver counts by name. For ISSUE_HIGH with more than one taskq, `spa_taskq_dispatch()` (`spa.c` around lines 1690-1716) picks the taskq by `gethrtime()` modulo the count, NOT by allocator (the allocator branch applies to ZIO_TASKQ_ISSUE only): the sync writes of one object are spread at random over the five taskqs, and its async writes still take `wr_iss`, one taskq of all its threads, as in `base`. The report says so with arm `hs`.

The layouts (wr_iss taskqs x threads each, `+h` for the `wr_iss_h` taskqs; n online CPUs, pct = `zio_taskq_batch_pct` 80, alloc = min(4, n / 4)): at 32 CPUs `base` 1x25, `h` 1x25+h1x25, `hs` 1x25+h5x5; at 36 CPUs `base` 1x28, `h` 1x28+h1x28, `hs` 1x28+h5x5. The kit's `plan` command proves it (the formula for `wr_iss` in every arm, the ISSUE_HIGH field's own numbers for `h`, the formula for `scale` for `hs`, that the arms of a point differ, that `h` keeps `base`'s `wr_iss` and adds one `wr_iss_h` of its threads, and that `hs` keeps `base`'s `wr_iss` and adds several `wr_iss_h` taskqs of no more threads in all than `base`'s `wr_iss`).

`boot_ncpus` is `num_online_cpus()` (a macro), read at the pool import for the write issue taskqs and when each SPL taskq is created, so a smaller machine is emulated by taking CPUs offline before the modules are loaded. The driver does that at every arm switch: it exports the pool, unloads zfs and spl, sets the CPU set (n/2 CPUs of each package, lowest ids first, cpu0 always online), loads the modules (spl and zfs with `insmod`, no parameter for either), checks that `spl_taskq_thread_dynamic` reads back as 1, writes and reads back the parameters (ARC 1 GiB, `zfs_dirty_data_max` 256 MiB, `zio_taskq_write_tpq` 16, `zio_taskq_write` of the arm) and imports the pool. It then checks `nproc`, `getconf _NPROCESSORS_ONLN`, the kernel's online list and the per-CPU lines of /proc/stat against n, and the `z_wr_iss` and `z_wr_iss_h` taskqs and their threads_max against the arm's layout (`base`: 1 `wr_iss`, no `wr_iss_h`; `h`: the same `wr_iss` plus exactly one `wr_iss_h` of `threads_max` 25 or 28; `hs`: the same `wr_iss` plus exactly 5 taskqs `z_wr_iss_h_0` to `z_wr_iss_h_4` of `threads_max` 5 each), and stops on a mismatch.

What stays at the VM's size, whatever the online CPUs: `num_possible_cpus()` and what is sized from it, the memory, the ARC cap and the RAM disk. That includes the zvol's own request threads (`zvol_threads` and `zvol_num_taskqs` at 0 are sized from `max_ncpus`, `num_possible_cpus()` on Linux): all arms and both points get the same zvol taskqs. An offline-CPU machine is not a smaller VM in those details; the report says so.

## What you fetch (fork https://github.com/tigerblue77/zfs)

| What | Source | Commit | Tree |
|---|---|---|---|
| master (upstream) | https://github.com/openzfs/zfs, branch `master` | `17d376863dfa66061ee6e0fa9c57ab6948eef47e` | `c97825e5ebccba992d0855652aa07bd9e203f3b4` |
| kit | fork branch `vm-kit-tql10` | `a80606cbe38319c2a824eb6772d2bb4ed7b501c4` (no parent) | `a041f0338faae282c66df4732cc51ec39aa1279c` |

The kit holds three files: `tql10-bench.sh` (the driver: `plan`, `setup`, `check`, `smoke`, `lockprobe`, `quiet SECONDS`, `pass NAME [N ...]`, `timerule NAME`, `lock`, `teardown`; read its header), `tql10-report.py` (the summary and the rules below; `--plan` prints the same plan as the driver) and `tql4-lock.py` (TASK-1129-TQL4's lock tool, byte for byte, which `lock` calls; the report does not import it).

## Rows, arms and passes

One pool `tqlp` on one 8 GiB brd RAM disk (`/dev/ram0`), ashift 12, recordsize 128K; at each module load the ARC is capped at 1 GiB, `zfs_dirty_data_max` set to 256 MiB, `zio_taskq_write_tpq` set to 16 (every arm) and the arm's `zio_taskq_write` written, before the import (spl is loaded without parameters in every arm and `spl_taskq_thread_dynamic` reads back as 1). A row runs fio 5 s of ramp and 20 s measured (time based, so every row takes the same time), on the online CPUs (`--cpus_allowed` set to the online list). `spa_asize_inflation` is 4 during every row except `sJ`, which keeps the default 24 as TQL6's `sJ` did (24 again after each row). At a point of n online CPUs, J = n. Every object has `primarycache=metadata`; the metric is fio's MiB/s, except `sJ` (IOPS):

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

The arms (layout = `wr_iss` taskqs x threads each, `+h` = `wr_iss_h` taskqs x threads each):

| Online CPUs | `base` (`zio_taskq_write='sync null scale null'`) | `h` | `hs` |
|---|---|---|---|
| 32 | 1x25 | `sync fixed,1,25 scale null`: 1x25+h1x25 | `sync scale scale null`: 1x25+h5x5 (`z_wr_iss_h_0` to `_4`, 5 threads each) |
| 36 | 1x28 | `sync fixed,1,28 scale null`: 1x28+h1x28 | `sync scale scale null`: 1x28+h5x5 (`z_wr_iss_h_0` to `_4`, 5 threads each) |

Passes. W1 is the warm-up (n=32, `base`, `h`, `hs`, rows z1, z32 and s32, not reported). P1 to P6 are the throughput passes, each visiting both points: odd passes with n ascending, even passes descending; the arms of a point rotated by the pass number (the arm order of P_k is the point's list, rotated left by (k - 1) modulo 3), so that each arm takes each position twice in six passes. The driver derives all of it from the pass name; the order that ran is in `raw/P<k>/order.txt`. A visit is: the arm switch, then the rows z1, zJ, vJ, lJ, sJ, wiJ.

**Lock capture** (step 6b, after the report, outside the measured data): `tql10-bench.sh lock` first runs `lockprobe` (1 s of `perf` on the idle VM: the `lock:contention_begin` events exist and their call chains have resolved kernel frames); if it fails it prints why and exits 4 without doing anything, and the task reports the reason (never install anything for it without saying so in the report: `perf` and its package are not on the allowed list of "Packages" below, so a missing `perf` is a skip, not an install). Otherwise it switches to n=32 `base`, runs `sJ` for 5 s of ramp plus 18 s and records 10 s of `lock:contention_begin` and `lock:contention_end` on every CPU from 2 s after the ramp (16-frame kernel call chains), then the same for `h` and `hs`; `tql4-lock.py agg` turns each capture into `$L/lock/n32/<arm>/sJ.agg.md` and `.agg.tsv`, and the capture is deleted. The report's section 5 gives, per arm, the share of CPU time spent waiting on the `z_wr_iss` taskqs' `tq_lock` (for `h` and `hs`, `z_wr_iss_h` as its own family beside it, summed over its taskqs: five in `hs`) and on all taskq `tq_lock`s. The fio figures of these three rows are not used.

Projected, from TQL8's measured passes (its four arm-points, each with its arm switch and six rows, took 716 s: 179 s per arm-point; a row about 26.5 s, an arm switch about 20 s): a pass of 6 arm-points about 18 min (6 x 179 s + about 10 s for the CPU-count changes = 1084 s), W1 about 5 min (3 x (20 + 3 x 26.5) s), the quiet check 1 min, the report 1 min, the lock captures about 5 min (3 x about 55 s with the arm switch, the processing): **about 2 h from GO** (1 + 5 + 6 x 18.1 + 1 + 5 + 1 = 121 min) to the end of step 6b; nothing in the layouts of this task costs measurable time over TQL9's (an `hs` import creates five more taskqs, a few ms), and TQL9 has not been run on the VM as of this writing, so the figures are TQL8's. Before GO: build about 5 min, setup about 4 min (zstd-9 writes of the objects), `check` (6 arm switches, about 2 min) and `smoke` about 2 min, `lockprobe` 1 min.

**Time rule** (the VM is the only one running; this is a day run, all of it inside one UTC day: it must be left idle before 21:45Z of the UTC day of W1's start). The rule is computed from epoch seconds. Before P4, P5 and P6, in this order: `tql10-bench.sh timerule Pk` prints, and appends to $L/time-rule.txt, the number of passes done and their mean duration (from the passes' `t0` and `t1`), now, the projected end = now + that mean + 5 min, and the limit 21:30Z of W1's UTC day; it exits 0 (run the pass) or 3 (the projected end is after the limit: run neither this pass nor the later ones, and go on to the report). With the pass at about 18 min and its margin at 5 min, a pass runs if it starts by about 21:07Z (P_k starts 1 + 5 + (k - 1) x 18.1 min after GO, so P6 is dropped for a GO later than about 19:30Z, P5 after about 19:48Z and P4 after about 20:06Z; the lock captures, about 6 min after the report, need all of it before 21:45Z, which holds for a GO up to about 19:39Z after six passes). The pass duration is the least certain number (TQL8's rows, three more arm-points per pass): the time rule measures it. Say in the report what was dropped and why: a pass not run is reported as dropped, below 6 passes the sign-flip p cannot reach 0.05, so only the every-pass condition below can give a verdict, and the arm-position balance is incomplete. P1 to P3 are not subject to this rule (only to the hard stop). **Hard stop, for every pass and for the lock captures** (the driver enforces it and refuses with an error): never start a pass when `date -u` plus 25 minutes is after 21:45Z of the UTC day of W1's start, that is after 21:20Z (the lock captures: plus 10 minutes, after 21:35Z); go on to the report (and, if the lock captures cannot start either, to step 7) instead.

## Written before the run: what the results decide

`tql10-report.py` applies these rules; quote its figures, recompute none by eye. An arm is a value of `zio_taskq_write` at a point n (`base` the baseline; spl is loaded without parameters in every arm); every comparison is of `h` or `hs` against `base` at the same n in the same pass, and `hs` against `h` as the ratio of the two arms' ratios to base (hs / h of the same pass).

- **Throughput verdict** per point n and row: over the passes that hold both arms, ratio = arm / base of the row's metric (fio's MiB/s, IOPS for sJ) in the same pass; the geometric mean and the exact sign-flip permutation p (two-sided) of the ratios; **spread** = (max - min) / (2 x median) of base's metric over the same passes. With at least 3 passes: "higher" if geo >= 1.03 and (p <= 0.05 or every ratio above 1 + max(3 %, spread)); "lower" if geo <= 0.97 and (p <= 0.05 or every ratio below 1 - max(3 %, spread)); otherwise "no difference shown". The pool's MiB/s, p99 and CPU-seconds per GiB are listed as ratios, not part of the decision.
- **Best layout** per point and row: the arm with the highest geometric mean (`base` counts as 1.0).
- **Does h or hs keep both?** (section 3 and the closing line: one sentence per arm answering (a), (b) and (c), then the lock figures), per arm:
  - (a) whether it loses on any one-object row z1, zJ, vJ, lJ (a "lower" verdict or a ratio below 0.97), and by how much (every such row, the worst first);
  - (b) its ratio and verdict on sJ at n32 and n36, with TQL6's tpq12 ratios (x1.1478 at n32, x1.1275 at n36) TQL8's f2 ratios (x1.0638 at n32, x1.0488 at n36) and TQL9's h ratios (4 passes: x1.0605 at n32, x1.0387 at n36) quoted beside it, labelled as other runs, cross-run references only;
  - (c) its ratio and verdict on wiJ, with its CPU-seconds per GiB and p99 ratios.
  and then, per row, `hs` against `h` (the ratio of the two arms' ratios to base, same pass pairing) as a line of the closing and a table of section 3. For `hs` the report says that the sync writes of one object are spread over the five `wr_iss_h` taskqs by `gethrtime()` modulo the count, not by allocator.
- **Lock capture** (section 5, one capture per arm, a figure and not a verdict): the share of CPU time spent waiting on the `z_wr_iss` taskqs' `tq_lock` (for `h` and `hs`, `z_wr_iss_h` as its own family, summed over its taskqs, and the two together) and on all taskq `tq_lock`s, sJ at n32, `base`, `h` and `hs`. The closing line ends with the `z_wr_iss` (+ `z_wr_iss_h`) `tq_lock` % per arm.
- **Noise:** steal above 1 % on a row is listed with its pass; the arm-position tables; the layout table (the arm's expected layout against what the pool had, every row `yes`).

## Rules for this task

- **Tree:** /var/tmp/task-1207-tql10/repo (one blob-less clone) with the worktree /var/tmp/task-1207-tql10/master (release build only).
- **Logs and results:** /var/log/task-1207-tql10/.
- **Root:** work as root through `sudo -n` as usual.
- **What the driver checks:** it puts the tree first in PATH, checks that `zpool` comes from it, and at each arm switch:
  - checks that the loaded spl and zfs srcversions are the tree's (the build-ids are recorded in `layout.txt`);
  - sets the CPU set, reads each `online` file back, and checks `nproc`, `getconf _NPROCESSORS_ONLN`, the online list and /proc/stat against n;
  - loads zlib with `modprobe` and the tree's spl and zfs with `insmod` (spl with no parameter in every arm), and checks that `/sys/module/spl/parameters/spl_taskq_thread_dynamic` reads back as 1 in every arm;
  - writes the arm's parameters (`zio_taskq_write_tpq` 16 and `zio_taskq_write`, a string, included) and reads each back before the import;
  - checks the write issue taskqs and their threads_max after the import against the arm's layout: the formula for `wr_iss` in every arm; no `wr_iss_h` in `base`, exactly one of `threads_max` 25 or 28 in `h`, exactly 5 of `threads_max` 5, named `z_wr_iss_h_0` to `z_wr_iss_h_4`, in `hs` (and that `zio_taskq_write` reads back as the arm's row, and that the layout is the plan's);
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
lsmod | grep -E '^(zfs|spl|brd) '; ls /dev/ram0 2>&1; ls -d /var/tmp/task-1207-tql10 /var/log/task-1207-tql10 2>&1; lsblk -d -o NAME,SIZE,TYPE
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
L=/var/log/task-1207-tql10; sudo -n mkdir -p $L && sudo -n chown "$(id -un)" $L
sudo -n apt-get install -y fio > $L/apt-install.log 2>&1; echo rc=$?; grep -A3 'NEW packages' $L/apt-install.log
```
And in every case (put T0 for `<T0>`):
```
L=/var/log/task-1207-tql10; T=/var/tmp/task-1207-tql10
sudo -n mkdir -p $T $L/bin && sudo -n chown "$(id -un)" $T $L $L/bin
printf 'T0=%s\nSHAPE=40x2\n' "<T0>" > $L/env
```

### 1. Kit, fetched from the fork branch
```
L=/var/log/task-1207-tql10; T=/var/tmp/task-1207-tql10
cd $L/bin && git init -q . && git fetch -q --depth 2 https://github.com/tigerblue77/zfs vm-kit-tql10
git rev-parse FETCH_HEAD 'FETCH_HEAD^{tree}'; git rev-parse -q --verify 'FETCH_HEAD~1' || echo "no parent"
test "$(git rev-parse FETCH_HEAD)" = a80606cbe38319c2a824eb6772d2bb4ed7b501c4 && echo kit commit OK
test "$(git rev-parse 'FETCH_HEAD^{tree}')" = a041f0338faae282c66df4732cc51ec39aa1279c && echo kit tree OK
git checkout -q FETCH_HEAD && git ls-files -s | awk '{print $1, $4}'
printf '%s  %s\n' \
    b4b7e7551d4d26c68e3254bd3193a6a0580e169ea6b2901a78c63c5523e451e3 tql10-bench.sh \
    806e2665289ee36333d8e8bd395d03188f4f92cedd71f36acd039296480a5e98 tql10-report.py \
    55d0add5fafc97f25c8461470e5561f0ea9e6ccea699edfa3f819051ed96f18b tql4-lock.py > $T/kit.sha256
sha256sum -c $T/kit.sha256 && rm $T/kit.sha256
bash -n tql10-bench.sh && echo syntax-ok; for f in tql10-report.py tql4-lock.py; do python3 -I -c "import ast; ast.parse(open('$f').read())" && echo "$f py-ok"; done; git status --porcelain | wc -l; ls -l tql10-bench.sh
```
Expected: `no parent`; the two `OK` lines; exactly three entries, `100755 tql10-bench.sh`, `100644 tql4-lock.py` and `100644 tql10-report.py`; three `OK` from `sha256sum -c`; `syntax-ok`; two `py-ok`; 0; `-rwxr-xr-x`.

### 2. Tree and release build (about 6 min)
```
T=/var/tmp/task-1207-tql10; L=/var/log/task-1207-tql10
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
T=/var/tmp/task-1207-tql10; L=/var/log/task-1207-tql10
cd $T/master && t=$(date +%s) && ./autogen.sh > $L/autogen.log 2>&1 && ./configure > $L/configure.log 2>&1 && nice -n 10 make -j24 > $L/build.log 2>&1; echo "master rc=$? $(( $(date +%s) - t )) s"
for m in spl zfs; do echo "$m $(modinfo -F vermagic $T/master/module/$m.ko | cut -d' ' -f1) $(modinfo -F srcversion $T/master/module/$m.ko)"; done
ls -l $T/master/zpool $T/master/zfs $T/master/scripts/zfs.sh
```
Expected: rc 0; modules built for `uname -r`; `zpool`, `zfs` and `scripts/zfs.sh` present. On a failed build, quote `grep -nE 'error:|Error [0-9]' $L/build.log | head -20` and stop. Record both srcversions.

### 3. Plan, setup, arm check, smoke test and lock probe (about 15 min, functional)
```
L=/var/log/task-1207-tql10; cd $L/bin
./tql10-bench.sh plan | tee $L/plan.txt | tail -3; echo "rc=${PIPESTATUS[0]}"
python3 -I tql10-report.py --plan | diff - $L/plan.txt && echo "report plan = driver plan"
grep -c '^| [0-9]' $L/plan.txt
```
Expected: the last line `PLAN OK: 6 arm-points over 2 points; ...`, rc 0, `report plan = driver plan`, and 6 table rows (`base` 1x25, `h` 1x25+h1x25 and `hs` 1x25+h5x5 at 32; `base` 1x28, `h` 1x28+h1x28 and `hs` 1x28+h5x5 at 36, each equal to its `expected` column). If the plan fails or the two differ, stop and report them: the formula, the rows and the arms disagree.
```
L=/var/log/task-1207-tql10; cd $L/bin
echo "task-1207-tql10: start" | sudo -n tee /dev/kmsg > /dev/null
t=$(date +%s); sudo -n env BRD_KB=8388608 JOBS_MAX=40 ./tql10-bench.sh setup; echo "rc=$? $(( $(date +%s) - t )) s"; tail -2 $L/driver.log
cat $L/setup-zpool-list.txt $L/setup-zfs-list.txt $L/setup-taskqs.txt; free -m
```
`setup` loads master's modules with every CPU online and the defaults (`base`), loads brd, creates the pool, the datasets `z1`, `zf`, `lf`, `sw` (recordsize 4K, no compression), `wi` (lz4) and the sparse zvol `zv` (it reads each compression, each recordsize that matters and the zvol's volblocksize back, and stops on a difference) and writes the six objects (`sw` and `wi` as 36 files of 32M each). If it stops, run `teardown` before trying once more.

Expected: `wr_iss taskqs 2 (expected 2) threads_max 16 16 (expected 16 each) at n=40 arm=base` and `wr_iss_h taskqs 0`. Record the setup duration, the pool's size and allocated space, the objects' compress ratios and used space (`lused` of z1 1 GiB, of zf, lf, zv, sw and wi 1152M), and MemAvailable after setup. Allocated space above 5 GiB is a stop (the rows would not have room).

Then every arm-point once, without rows (6 switches; it ends on 36 CPUs, `hs`):
```
L=/var/log/task-1207-tql10; cd $L/bin
t=$(date +%s); sudo -n ./tql10-bench.sh check; echo "rc=$? $(( $(date +%s) - t )) s"
for f in $(printf '%s\n' $L/check/n*/*/layout.txt | sort -V); do printf '%s | %s | %s | %s | %s | %s | %s\n' "${f#$L/check/}" "$(grep -m1 '^nproc' $f)" "$(grep -m1 '^packages online' $f)" "$(grep -m1 '^zio_taskq_write=' $f)" "$(grep -m1 '^spl_taskq_thread_dynamic=' $f)" "$(grep -m1 '^wr_iss taskqs' $f)" "$(grep -m1 '^wr_iss_h taskqs' $f)"; grep -m1 '^wr_iss_h kstats' $f; done
nproc; cat /sys/devices/system/cpu/online
```
Expected rc 0 and 6 lines (each followed by its `wr_iss_h kstats` line); each arm-point as in the arms table (the driver stops otherwise): `nproc` n, `packages online 0:<n/2> 1:<n/2>`, the `zio_taskq_write` row of the arm (`sync null scale null` for `base`, `sync fixed,1,25 scale null` at n=32 and `sync fixed,1,28 scale null` at n=36 for `h`, `sync scale scale null` for `hs`), `spl_taskq_thread_dynamic=1` in every arm, `wr_iss taskqs C (expected C) threads_max ... (expected M each)`: 1 of 25 at n=32 and 1 of 28 at n=36 in every arm, and `wr_iss_h taskqs 0` (`base`), `1 ... threads_max 25` / `28` (`h`) or `5 (expected 5) threads_max 5 5 5 5 5 (expected 5 each)` (`hs`, kstats `z_wr_iss_h_0.0` to `z_wr_iss_h_4.0`). If it stops, quote its output and the last lines of driver.log, run `teardown` and report.

Then the smoke test: one visit of n=32 `base` with the six rows at 1 s of ramp and 4 s measured, to see that fio takes the rows' options on this VM (shared `--filename` with `--offset_increment`, the zvol's block device, O_DIRECT, `--sync=1` random 4K writes, the per-job files of `sw` and `wi`). Its data is kept in $L/smoke, not in the report:
```
L=/var/log/task-1207-tql10; cd $L/bin
t=$(date +%s); sudo -n ./tql10-bench.sh smoke; echo "rc=$? $(( $(date +%s) - t )) s"
ls -l /dev/zvol/tqlp/zv; ls $L/smoke | head -30; tail -4 $L/driver.log
for f in $L/smoke/*.fio.log; do echo "== $f"; head -5 $f; done
```
Expected: rc 0, six lines (`z1`, `z32`, `v32`, `l32`, `s32`, `wi32`) each with `bw_bytes` (and `iops`) figures of the write section above 0, and pool figures in `pio` (the kstat value, or `-` where the pool has no io kstat, and the RAM disk's sectors, or `-` where brd keeps no statistics; if both are `-` or unchanged for a row, say so, the report then has no pool column for it, which is not a stop), and the `.fio.log` files empty or with warnings only. If fio refuses an option or a row fails (rc not 0, `bw_bytes` 0), run `teardown`, quote the `.fio.log` and the driver.log tail, and report: do not edit the kit. A fio line that says a size or an offset was adjusted is quoted in the report.

Last, whether the lock capture can work here (1 s of `perf` on the idle VM; no pool is needed, nothing is installed):
```
L=/var/log/task-1207-tql10; cd $L/bin
sudo -n ./tql10-bench.sh lockprobe; echo "rc=$?"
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
- the 6 `check` lines and the `check` duration;
- the smoke test's six lines and its duration;
- the `lockprobe` result (its line and the three figures above);
- the current UTC time, and the projected figures: GO to the end of step 6b about 2 h, P6 dropped after a GO of about 19:30Z, P5 after about 19:48Z, P4 after about 20:06Z, the lock captures only for a GO up to about 19:39Z after six passes; the hard stop for starting a pass is 21:20Z.

As the very last line, write exactly:

`TASK-1207-TQL10 READY-TO-MEASURE (VM 107, 40 vCPUs: about 2 h alone on the host from GO, six passes need a GO by 19:30Z). Waiting for GO.`

Then do nothing until main writes. Go on to step 5 only on a message from main that contains `GO TASK-1207-TQL10`; note the time of GO. On `HOLD`, keep waiting. On `ABORT TASK-1207-TQL10`, go to step 7. Nothing runs while you wait (pool imported and idle, 32 CPUs online after the smoke test: the first `pass` puts its CPU set in place itself).

### 5. Quiet check and warm-up (about 7 min)
```
L=/var/log/task-1207-tql10; cd $L/bin
date -u; sudo -n ./tql10-bench.sh quiet 60; tail -1 $L/driver.log
sudo -n ./tql10-bench.sh pass W1; echo rc=$?
grep -H -E '^(arm|spl srcversion|zfs srcversion|nproc|cpus online|packages online|zfs_arc_max|zfs_dirty_data_max|spa_asize_inflation|zio_taskq_write_tpq|zio_taskq_batch_pct|zio_taskq_write|brd|JOBS_MAX|wr_iss)' $L/raw/W1/n32/*/layout.txt
grep -H -E '^(spa_asize_inflation|arm)' $L/raw/W1/n32/*/*.snap0
```
If steal is above 1 % or load1 above 2 at the end of the quiet check, wait 2 minutes, run it once more, and go on either way, saying so.

After W1, check:
- every row `rc=0` in driver.log;
- the three arms' `layout.txt` name the tree $T/master and the srcversions of step 2, `nproc 32`, `zfs_arc_max=1073741824`, `zfs_dirty_data_max=268435456`, `spa_asize_inflation=24`, `zio_taskq_write_tpq=16` in all, `zio_taskq_write=sync null scale null` (base), `zio_taskq_write=sync fixed,1,25 scale null` (h) and `zio_taskq_write=sync scale scale null` (hs), `spl_taskq_thread_dynamic=1` in all three, `brd 16777216 sectors`, `JOBS_MAX=40 REGION_MB=32 FILE_MB=1152 Z1_MB=1024 ZV_DIRECT=1`, 1 `wr_iss` taskq of 25 threads in every arm, `wr_iss_h taskqs 0` (base), 1 of 25 (h) and 5 of 5 (hs);
- every `.snap0` says `spa_asize_inflation 4` (24 for the `s32` row) and its own `arm`;
- each W1 row has a `.pio` with two lines.

If one of these checks fails, run `teardown` and report.

### 6. The passes, the report and the lock captures (about 1 h 55)
```
L=/var/log/task-1207-tql10; cd $L/bin
sudo -n ./tql10-bench.sh pass P1; echo rc=$?
```
After P1, check before going on:
- every row `rc=0` in driver.log (`grep -c 'row .* rc=0' $L/driver.log` is 51: the smoke test's 6, W1's 9 and P1's 36);
- `cat $L/raw/P1/order.txt` is two lines, n ascending (32 then 36), each point's arms in the order `base h hs`; `ls $L/raw/P1/n*/*/*.cpu | wc -l` is 36, and `ls $L/raw/P1/n*/*/*.pio | wc -l` is 36;
- the layout table is all `yes`: `python3 -I $L/bin/tql10-report.py $L | sed -n '/^## Taskq layout/,/^## Per point/p'` (6 rows, no `NO`, each with its CPU set and its spl parameter);
- the pool table has figures: `python3 -I $L/bin/tql10-report.py $L | sed -n '/^## Bytes written/,/^## Appendix/p'` (36 rows with a `src` that is not `n/a`; say which counter was used).

Then P2 and P3, and the rest as one chain, each of P4 to P6 after its time rule:
```
L=/var/log/task-1207-tql10; cd $L/bin
for p in P2 P3; do sudo -n ./tql10-bench.sh pass $p || { echo "rc=$? at $p"; break; }; done
```
```
L=/var/log/task-1207-tql10; cd $L/bin
for p in P4 P5 P6; do
    sudo -n ./tql10-bench.sh timerule $p; r=$?
    if [ "$r" -eq 3 ]; then echo "dropped from $p"; break; fi
    if [ "$r" -ne 0 ]; then echo "timerule rc=$r at $p"; break; fi
    sudo -n ./tql10-bench.sh pass $p || { echo "rc=$? at $p"; break; }
done
```
`timerule` writes its figures into $L/time-rule.txt (the report quotes them). The driver itself refuses to start any pass (P1 to P6) when now + 25 minutes is after 21:45Z of the UTC day of W1's (an `error:` line, rc 1: that is the hard stop, not a failure: go on to the report). Then, in every case:
```
L=/var/log/task-1207-tql10; cd $L/bin
python3 -I $L/bin/tql10-report.py $L > $L/summary.md; echo rc=$?
grep -c . $L/summary.md; sed -n '/^## Closing line/,$p' $L/summary.md
```
Expected: the report rc 0 and the closing line (one sentence per arm, `h` then `hs`, each answering (a), (b) and (c), then the `hs` against `h` line, then the `tq_lock` sentence, whose figures read n/a until step 6b).

### 6b. The lock captures (about 5 min, after the report; skipped as `lockprobe` says)
```
L=/var/log/task-1207-tql10; cd $L/bin
t=$(date +%s); sudo -n ./tql10-bench.sh lock; echo "rc=$? $(( $(date +%s) - t )) s"; tail -6 $L/driver.log
ls -l $L/lock/n32/*/
python3 -I $L/bin/tql10-report.py $L > $L/summary.md; echo rc=$?
sed -n '/^## 5\./,/^## Appendix/p' $L/summary.md; head -3 $L/lock/n32/*/sJ.agg.md | cut -c1-300
```
`lock` re-runs `lockprobe` itself. rc 4 means it skipped (nothing was changed on the VM; quote its reason, the report then has no section 5 data, which is not a stop). Another non-zero rc is a driver error (as in "Driver errors": `teardown`, then report). The tables of the report's section 5 go into the report whole, with `$L/lock/n32/*/sJ.agg.md`'s "By taskq" table (the first 20 rows: hs has five wr_iss_h taskqs) of each arm. If a capture is empty or its `.rec.log` names an error or lost events (`grep -il -E 'error|invalid|not supported|lost' $L/lock/n32/*/*.rec.log`), quote it. Do not build a conclusion on the lock figures beyond the numbers: one capture per arm.

### 7. Teardown, end (the VM is left idle, every CPU online)
```
L=/var/log/task-1207-tql10; cd $L/bin
sudo -n ./tql10-bench.sh teardown; tail -2 $L/driver.log
lsmod | grep -E '^(zfs|spl|brd) '; ls /dev/ram0 2>&1; nproc; cat /sys/devices/system/cpu/online; ls /sys/devices/system/cpu/cpu[0-9]*/online | while read f; do cat $f; done | sort | uniq -c
sudo -n dmesg | sed -n '/task-1207-tql10: start/,$p' > $L/kmsg.txt; grep -E 'BUG|WARNING|hung_task|blocked for more than|VERIFY|PANIC|Call Trace|Oops' $L/kmsg.txt | tail -40
grep -cE '^[0-9:]+ (check|smoke|lock|pass [PW][0-9]+) n=[0-9]+ arm ' $L/driver.log
ps -eo pid=,comm= | grep -wE 'fio|make|cc1|ztest|zfs-tests.sh|zloop.sh|configure|bpftrace|perf'
sudo -n rm -rf /var/tmp/task-1207-tql10 && sudo -n fstrim -av && df -h /var/tmp
```
Expected:
- no module loaded, no `/dev/ram0`, `nproc` 40, the online list `0-39`, all 39 `online` files at 1, no process listed, no kernel line other than CPU hotplug messages (report any, with the step it happened in);
- 49 arm switches with every pass and the lock captures run (6 in `check`, 1 in `smoke`, 3 in W1, 6 in each of the six passes, 3 in `lock`; the `smoke` line of driver.log reads `smoke n=32 arm base` and is counted by the pattern above), each a reload of spl and zfs with a CPU set: say how many ran and that none hung.

Purge the packages $L/apt-install.log lists as NEW, if any. Keep /var/log/task-1207-tql10 (raw data included). When this step is done the VM is idle with all its CPUs online and the modules unloaded; the owner reshapes it from the host.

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
- more than 3 h 30 on the VM without the wait for GO, or 21:20Z with no pass running (finish the current pass, run the report, then step 6b if its 10 minute margin before 21:45Z holds, then step 7, and say what did not run).

A result against expectations, or passes dropped under the time rule, is a finding, not a stop.

## Report

/var/log/task-1207-tql10/report.md, and the same text as your final message:

1. **Answers first**, each with the figures it rests on, per the rules written before the run:
   a. **Does h or hs keep both?** The summary's closing line (one sentence per arm answering (a) does it lose on any one-object row z1, zJ, vJ, lJ, and by how much; (b) its ratio and verdict on sJ at n32 and n36, with TQL6's tpq12 ratios (x1.1478, x1.1275), TQL8's f2 ratios (x1.0638, x1.0488) and TQL9's h ratios (x1.0605, x1.0387) beside them, all other runs; (c) it on wiJ, with its CPU-s/GiB and p99 ratios; then the `hs` against `h` line per row; then the `z_wr_iss` (+ `z_wr_iss_h`) `tq_lock` % per arm), then section 3 whole (the layouts, the ratio grid of the six rows at the two points for each arm, the tables (a), (b) and (c) and the `hs` against `h` table). Say that for `hs` the sync writes of one object are spread over the five `wr_iss_h` taskqs by `gethrtime()` modulo the count, not by allocator.
   b. **Throughput**: the "Verdicts" table (section 1) whole; the "Best layout" table (section 2) whole; per row, one sentence on what `h` and `hs` do against base at n32 and n36 and whether it is shown; the pool table ("Bytes written to the pool") whole, with the counter used, and one sentence on whether the pool's throughput says the same as fio's.
   c. **Taskqs**: the "Taskq layout per point and arm" table whole, for `h` the cost of the extra `wr_iss_h` threads (50 and 56 issue threads on 32 and 36 CPUs) and for `hs` the cost of its five taskqs (50 and 53 issue threads), as the CPU-s/GiB ratios show it.
   d. **Lock capture**: section 5 whole (or why it was skipped, with `lockprobe`'s reason), the "By taskq" table (first 20 rows) of each arm's `sJ.agg.md`, and one sentence on how the z_wr_iss (+ z_wr_iss_h) and all-taskq shares compare between the three arms (one capture each: a figure, not a verdict; TQL8's 27.27 % for the single `z_wr_iss` on sJ at n32 is another run).
   e. **Noise**: the quiet check, section 4 whole (the noise table and the arm-position tables), and what the offline-CPU emulation does not reproduce (possible CPUs and what is sized from them, the zvol's request threads included, memory), in one sentence.
2. summary.md whole, except its final Appendix (the per-pass metrics), which stays in the file.
3. Setup:
   - kernel, /proc/cmdline, CPUs, packages and lscpu lines, gcc, RAM, cpuidle driver and governor, lsblk, fio version;
   - kit checks, code checks and file hashes, the build time and rc, the srcversions, the plan;
   - setup duration, pool size and allocated space, the objects' compress ratios, MemAvailable, the `check` duration and its 6 lines, the smoke test's 6 lines, the `lockprobe` result;
   - per pass its start and end time and arm orders (`raw/P*/order.txt`, driver.log);
   - the time of GO, the time rule's figures ($L/time-rule.txt) and what it dropped;
   - the measured time from GO to the end of step 6b, and the time on the VM without the wait.
4. dmesg findings, the number of arm switches and whether any hung, deviations, what could not be run (the lock captures, if skipped, and why), packages installed and purged, any reboot, end state (modules, `/dev/ram0`, CPUs online, `fstrim -av`, `df -h /var/tmp`).
