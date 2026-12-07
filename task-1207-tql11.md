TASK-1207-TQL11 (from the coordinator session "main"): performance, the follow-up of TASK-1206-TQL9 (with its six-pass rerun TQL9B), TASK-1206-TQL8, TASK-1206-TQL7 and TASK-1205-TQL6, for the pull request "Lower the default of zio_taskq_write_tpq from 16 to 8". VM 107 at 40 vCPUs (2 sockets of 20) and 32 GiB, one release build of the fork branch `wr-iss-spread-bench` of https://github.com/tigerblue77/zfs, commit `26de9b1f79a56c65989aaa03994d08688dafb35d` (upstream master `6847a04cb96fa007494085febecb2dee06a6d581` plus one commit that adds the tunable `zio_taskq_write_spread`). About 30 min on the VM before the wait for main's GO, then the measured part (steps 5 and 6), about 2 h 15 from GO, alone on the host and on a quiet VM (a day run: see the time rule): before it you send main a note and wait for main's GO; you never check the other VMs yourself. Steps 0 to 3 are functional and may run while other VMs work. The question: with two write issue taskqs (`zio_taskq_write_tpq=12`: 2x12 at 32 online CPUs, 2x14 at 36), does picking the taskq per zio (`zio_taskq_write_spread=1`) keep the gain of `tpq=12` on `sJ` (4K random O_SYNC writes, one file per job) while losing nothing on the rows that write ONE object, against `base` (the default, one `z_wr_iss`)? And does it change how contiguously one file is allocated? The VM is run at 2 CPU counts (32 and 36 online CPUs, set by taking CPUs offline while the modules are unloaded), with 3 arms each, `base`, `t12` and `r12`: 6 arm-points. A throughput pass visits all of them, with six rows. After the last pass and the report, one lock capture of `sJ` at 32 CPUs per arm (three) gives the share of CPU time spent waiting on the write issue taskqs' `tq_lock`, and then a fragmentation step (step 6c, 32 CPUs only) writes fresh files in each arm and reads their block layout with `zdb`. Nothing is published on GitHub, no credential files, fstrim at the end. Report: /var/log/task-1207-tql11/report.md and the same text as your final message.

End this task with your final report as your last message (the full text, nothing after it), then stay idle until main writes. Every note for main is the end of a turn in your own chat.

The transport may show the characters greater-than, less-than and ampersand as HTML entities: read them as the characters.

Shell variables do not survive from one of your commands to the next: start each command with the assignments it needs (`T`, `L`); the blocks below do.

Reboot when needed, without waiting for main (a module that will not unload, a hung task once its diagnostics are saved): save the diagnostics first, say in the report that you rebooted and why. A reboot brings every CPU back online. A measured pass is never resumed after a reboot: go to step 7.

## Background

TASK-1205-TQL6 (VM 107 at 8 to 40 CPUs, master `17d376863dfa`, six passes) found that two write issue taskqs (`zio_taskq_write_tpq=12`: 2x12 at 32 CPUs, 2x14 at 36) gain on `sJ` (4K random O_SYNC writes, J jobs, one file each: x1.1478 at n32, x1.1275 at n36), because the single `z_wr_iss` taskq's `tq_lock` is contended. TASK-1206-TQL7 showed that the same 2x12 / 2x14 loses heavily on ONE object (zstd-9, one object: x0.58 to x0.62) and about 8 % with lz4. TASK-1206-TQL8 (two taskqs of the full thread count, `fixed,2,25`) gained less on `sJ` (x1.0638 at n32, x1.0488 at n36) and measured the single `z_wr_iss` taskq's `tq_lock` at 27.27 % of CPU time on `sJ` at n32. TASK-1206-TQL9B (six passes) tested giving the sync writes a `z_wr_iss_h` taskq of their own: x1.0263 at n32, x1.0449 at n36 on `sJ` (other runs, quoted for reference only), and showed that the `z_wr_iss` `tq_lock` wait on `sJ` (about 28 % of CPU time at 32 CPUs) does not come from the SYNC_WRITE zios: the separate high-priority taskq took 0.01 %. TASK-1207-TQL10 (the same idea with several high-priority taskqs) was aborted after its steps 0 to 3 and measured nothing.

**Why splitting loses on one object.** One object is synced by one sync thread, whose allocator (`zio->io_allocator`) is one; `spa_taskq_dispatch()` (`module/zfs/spa.c` around lines 1698-1725) sends a write zio of the ISSUE queue to the taskq `stqs_taskq[io_allocator % stqs_count]` (the commit 645b833079 binds one file to one taskq "to reduce fragmentation"), so all the compression and issue work of one object goes to ONE of the two taskqs, which has half the issue threads. Every other taskq, and the write zios without an allocator, take `gethrtime() % count`.

**The fork's change.** The fork branch's only change against upstream master (`git diff 6847a04cb9..26de9b1f79 --stat` lists only `module/zfs/spa.c`, 10 insertions and 1 deletion) is a new tunable `zio_taskq_write_spread` (int, `ZMOD_RW`, default 0, in `/sys/module/zfs/parameters/`). With 0, `spa_taskq_dispatch()` is exactly master's. With 1, a write zio of the ISSUE queue goes to `gethrtime() % count` like every other taskq's; **the allocator is unchanged** (the zio still gets its `io_allocator`, and the allocator keeps ordering its allocations by bookmark in its own tree), so the one thing that changes is which taskq runs the zio. It is read at each dispatch, but the taskqs themselves are created at the pool import (`zio_taskq_write_tpq`, `spa_taskqs_init()`), so the driver sets both parameters before the import.

**The three arms.** In every arm `zio_taskq_write` is the default row `sync null scale null` (no `z_wr_iss_h`) and `spl_taskq_thread_dynamic` is 1 (spl is loaded without parameters):

- `base`: `zio_taskq_write_tpq=16`, `zio_taskq_write_spread=0` (master's defaults): 1 `z_wr_iss` taskq (1x25 at n32, 1x28 at n36);
- `t12`: `zio_taskq_write_tpq=12`, `zio_taskq_write_spread=0`: TQL6's `tpq12`, 2 taskqs (2x12, 2x14), a write zio goes to `io_allocator % 2`;
- `r12`: `zio_taskq_write_tpq=12`, `zio_taskq_write_spread=1`: the same 2 taskqs, a write zio goes to `gethrtime() % 2`.

**The layouts, from the code** (`spa_taskqs_init()`, `ZTI_MODE_SYNC`, `module/zfs/spa.c` around lines 1219-1245; `spa_alloc_count = max(min(spa_num_allocators 4, boot_ncpus / spa_cpus_per_allocator 4), 1)` = 4 at both points, `module/zfs/spa_misc.c` around line 880; `zio_taskq_batch_pct` 80): threads = `boot_ncpus` x 80 / 100 = 25 (n32), 28 (n36); count = max(1, threads / tpq), at least 1, at most `spa_alloc_count`, then reduced while `spa_alloc_count % count != 0` and `spa_alloc_count < 2 x count`; value = (80 + count / 2) / count %, each taskq gets `boot_ncpus` x value / 100 threads (`TASKQ_THREADS_CPU_PCT`). `tpq` 16: n32 25 / 16 = 1 taskq, value 80, 25 threads: **1x25**; n36 28 / 16 = 1, 28 threads: **1x28**. `tpq` 12: n32 25 / 12 = 2, 4 % 2 = 0, value (80 + 1) / 2 = 40, 32 x 40 / 100 = 12 threads: **2x12**; n36 28 / 12 = 2, value 40, 36 x 40 / 100 = 14: **2x14**. The two taskqs of a count of 2 are named `z_wr_iss_0` and `z_wr_iss_1` (`"%s_%s_%u"`), one kstat each (`z_wr_iss_0.0`, `z_wr_iss_1.0`). `base` 25 and 28 issue threads in all, `t12` and `r12` 24 and 28. The kit's `plan` command proves the layouts (the formula for every arm, the hand-written expectation beside it, that `t12` and `r12` differ only in `zio_taskq_write_spread`, that `base` is the default and differs from `t12`).

`boot_ncpus` is `num_online_cpus()` (a macro), read at the pool import for the write issue taskqs and when each SPL taskq is created, so a smaller machine is emulated by taking CPUs offline before the modules are loaded. The driver does that at every arm switch: it exports the pool, unloads zfs and spl, sets the CPU set (n/2 CPUs of each package, lowest ids first, cpu0 always online), loads the modules (spl and zfs with `insmod`, no parameter for either), checks that `spl_taskq_thread_dynamic` reads back as 1, writes and reads back the parameters (ARC 1 GiB, `zfs_dirty_data_max` 256 MiB, the arm's `zio_taskq_write_tpq` and `zio_taskq_write_spread`, `zio_taskq_write`) and imports the pool. It then checks `nproc`, `getconf _NPROCESSORS_ONLN`, the kernel's online list and the per-CPU lines of /proc/stat against n, reads `zio_taskq_write_tpq` and `zio_taskq_write_spread` back from `/sys/module/zfs/parameters/` once more, and checks the `z_wr_iss` taskqs and their threads_max against the arm's layout (`base`: 1 taskq; `t12` and `r12`: 2 taskqs named `z_wr_iss_0` and `z_wr_iss_1`; no `z_wr_iss_h` taskq in any arm), and stops on a mismatch.

**The mechanism check (new).** Just before and just after the measured part of each row the driver reads `tasks_dispatched` of every `z_wr_iss` taskq kstat (`/proc/spl/kstat/taskq/<name>.<instance>`) into `<row>.disp` (the same two instants as the CPU window and the pool bytes; the `snap0`/`snap1` of the row also carry the counter over the whole row, ramp included), and the report gives, per row and arm, the share of the busiest taskq (1.000 for a single taskq). Expected: `t12` near 1.0 on the one-object rows (z1, zJ, vJ, lJ: one object, one allocator, one taskq), `r12` near 0.5 everywhere. It is a measurement, not a stop condition.

**The fragmentation step (new, step 6c).** The commit that binds one object to one taskq did so to reduce fragmentation. `r12` gives up that binding; the allocator is kept, so the allocations may stay in order, which is the thing to look at. After the lock captures, at 32 CPUs only, outside the throughput data: 3 rounds, the arm order rotated each round (R1 `base t12 r12`, R2 `t12 r12 base`, R3 `r12 base t12`). For each arm the driver loads it as a pass does, creates a fresh dataset `tqlp/fr` (recordsize 128K, zstd-9, primarycache=metadata), writes one 1 GiB file with the `z1` row's fio parameters (one job) and one 1 GiB file with `zJ`'s (32 jobs on regions of ONE file), runs `zpool sync`, runs `zdb -ddddd tqlp/fr <object>` for each file (the object is the file's inode number; `zdb` is the tree's) and parses its L0 block lines: the file offset and `DVA[0]` (vdev, offset, asize, hex). Sorted by file offset, a pair of neighbours is contiguous when the vdev is the same and the next DVA offset is the previous offset plus its asize. The report gives, per arm and file kind, the L0 blocks, the contiguous pairs, the contiguous fraction (pairs / (blocks - 1)), the runs (blocks minus pairs) and the number of distinct 1 GiB-aligned DVA regions touched, for each round and their mean, and the ratio of `t12` and `r12` to `base`. The dataset is destroyed after each arm; the raw `zdb` output is kept compressed. Lines with no data DVA (embedded blocks, gang block headers) are skipped.

What stays at the VM's size, whatever the online CPUs: `num_possible_cpus()` and what is sized from it, the memory, the ARC cap and the RAM disk. That includes the zvol's own request threads (`zvol_threads` and `zvol_num_taskqs` at 0 are sized from `max_ncpus`, `num_possible_cpus()` on Linux): all arms and both points get the same zvol taskqs. An offline-CPU machine is not a smaller VM in those details; the report says so.

## What you fetch (fork https://github.com/tigerblue77/zfs)

| What | Source | Commit | Tree |
|---|---|---|---|
| tree (the build) | fork branch `wr-iss-spread-bench` of https://github.com/tigerblue77/zfs | `26de9b1f79a56c65989aaa03994d08688dafb35d` | `3c7251b0049a32026804539d7b80162a22a4e11d` |
| its parent (upstream master) | https://github.com/openzfs/zfs, branch `master` | `6847a04cb96fa007494085febecb2dee06a6d581` | `de296518414f4d017ada00d94d3d292ab4040796` |
| kit | fork branch `vm-kit-tql11` | `1165c5399aa106bdde3c12023053b9058f42c300` (no parent) | `e4902f5b70080cce38d0f5be3940c94f219c4ca1` |

The kit holds three files: `tql11-bench.sh` (the driver: `plan`, `setup`, `check`, `smoke`, `lockprobe`, `fragprobe`, `quiet SECONDS`, `pass NAME [N ...]`, `timerule NAME`, `lock`, `frag`, `teardown`; read its header), `tql11-report.py` (the summary and the rules below; `--plan` prints the same plan as the driver; `--frag-parse FILE` is the parser of one `zdb` dump that the driver calls) and `tql4-lock.py` (TASK-1129-TQL4's lock tool, byte for byte, which `lock` calls; the report does not import it).

## Rows, arms and passes

One pool `tqlp` on one 8 GiB brd RAM disk (`/dev/ram0`), ashift 12, recordsize 128K; at each module load the ARC is capped at 1 GiB, `zfs_dirty_data_max` set to 256 MiB, the arm's `zio_taskq_write_tpq` and `zio_taskq_write_spread` and the row `zio_taskq_write='sync null scale null'` written, before the import (spl is loaded without parameters in every arm and `spl_taskq_thread_dynamic` reads back as 1). A row runs fio 5 s of ramp and 20 s measured (time based, so every row takes the same time), on the online CPUs (`--cpus_allowed` set to the online list). `spa_asize_inflation` is 4 during every row except `sJ`, which keeps the default 24 as TQL6's `sJ` did (24 again after each row). At a point of n online CPUs, J = n. Every object has `primarycache=metadata`; the metric is fio's MiB/s, except `sJ` (IOPS):

| Row | Workload | Where |
|---|---|---|
| z1 | 128K sequential writes of half-compressible data (`--buffer_compress_percentage=50 --refill_buffers`), one job, one file | `tqlp/z1`, file `z1.0.0` of 1 GiB (more than `zfs_dirty_data_max`: one writer never comes back to a block within one txg), recordsize 128K, zstd-9 |
| zJ | the same writes, J jobs on disjoint regions of ONE file (same `--filename`, `--size` 32M, `--offset_increment` 32M) | `tqlp/zf`, file `f` of 1152M (36 regions), recordsize 128K, zstd-9 |
| vJ | the same writes, J jobs on disjoint regions of ONE zvol, through its block device, O_DIRECT | `tqlp/zv`, 1152M sparse, volblocksize 128K, zstd-9 |
| lJ | the same writes, J jobs on disjoint regions of ONE file | `tqlp/lf`, file `f` of 1152M, recordsize 128K, lz4 |
| sJ | 4K random writes with `--sync=1 --norandommap --randrepeat=0`, one 32M file per job (as TQL6's sJ), IOPS | `tqlp/sw`, files `s.<i>.0` (36 laid, the first J used), recordsize 4K, no compression |
| wiJ | 128K sequential buffered writes of half-compressible data, one 32M file per job (as TQL6's wiJ) | `tqlp/wi`, files `w.<i>.0` (36 laid, the first J used), recordsize 128K, lz4 |

Room: the six objects hold about 5.7 GiB logical (z1 1 GiB; zf, lf, zv, sw and wi 1152M each), about 4 GiB allocated (sw is incompressible, the rest about half), with the 256 MiB dirty limit and a few txgs in flight, in 8 GiB: no tunable changes. The fragmentation step adds two 1 GiB files (about 1 GiB allocated) for the time of one arm. A one-object job's region (32 MiB) is more than its share of a txg (256 MiB / J, about 8 MiB), so a job comes back to a block after several txgs, not inside one; likewise a one-file-per-job row's 32 MiB file.

Besides fio's figures every throughput row records the bytes written to the pool: at the two ends of the CPU window, the pool's io kstat (`nwritten`) and the write sectors of the RAM disk (`<row>.pio`), which the report turns into MiB/s at the pool; and, at the same two instants, the `tasks_dispatched` of each `z_wr_iss` taskq (`<row>.disp`).

The arms (layout = `z_wr_iss` taskqs x threads each):

| Online CPUs | `base` (tpq 16, spread 0) | `t12` (tpq 12, spread 0) | `r12` (tpq 12, spread 1) |
|---|---|---|---|
| 32 | 1x25 (`z_wr_iss`) | 2x12 (`z_wr_iss_0`, `z_wr_iss_1`) | 2x12 (`z_wr_iss_0`, `z_wr_iss_1`) |
| 36 | 1x28 (`z_wr_iss`) | 2x14 (`z_wr_iss_0`, `z_wr_iss_1`) | 2x14 (`z_wr_iss_0`, `z_wr_iss_1`) |

Passes. W1 is the warm-up (n=32, `base`, `t12`, `r12`, rows z1, z32 and s32, not reported). P1 to P6 are the throughput passes, each visiting both points: odd passes with n ascending, even passes descending; the arms of a point rotated by the pass number (the arm order of P_k is the point's list, rotated left by (k - 1) modulo 3), so that each arm takes each position twice in six passes. The driver derives all of it from the pass name; the order that ran is in `raw/P<k>/order.txt`. A visit is: the arm switch, then the rows z1, zJ, vJ, lJ, sJ, wiJ.

**Lock capture** (step 6b, after the report, outside the measured data): `tql11-bench.sh lock` first runs `lockprobe` (1 s of `perf` on the idle VM: the `lock:contention_begin` events exist and their call chains have resolved kernel frames); if it fails it prints why and exits 4 without doing anything, and the task reports the reason (never install anything for it without saying so in the report: `perf` and its package are not on the allowed list of "Packages" below, so a missing `perf` is a skip, not an install). Otherwise it switches to n=32 `base`, runs `sJ` for 5 s of ramp plus 18 s and records 10 s of `lock:contention_begin` and `lock:contention_end` on every CPU from 2 s after the ramp (16-frame kernel call chains), then the same for `t12` and `r12`; `tql4-lock.py agg` turns each capture into `$L/lock/n32/<arm>/sJ.agg.md` and `.agg.tsv`, and the capture is deleted. The report's section 5 gives, per arm, the share of CPU time spent waiting on the `z_wr_iss` taskqs' `tq_lock` (summed over the arm's taskqs: two in `t12` and `r12`) and on all taskq `tq_lock`s. The fio figures of these three rows are not used.

**Fragmentation** (step 6c, after the lock captures and their report): `tql11-bench.sh frag`, described above, 9 arm switches. Before GO, `tql11-bench.sh fragprobe` runs one round with 64 MiB files into `$L/fragprobe` (not data) to see that fio, `zdb` and the parser work on this VM.

Projected, from TQL9B's measured passes (its three arms of two points, with their arm switches and six rows each, took 1074 to 1077 s per pass) and TQL8's (a row about 26.5 s, an arm switch about 20 s): a pass of 6 arm-points about 18 min (1075 s), W1 about 5 min (3 x (20 + 3 x 26.5) s), the quiet check 1 min, each report 1 min, the lock captures about 6 min (3 x about 55 s with the arm switch, the processing), the fragmentation step about 10 min (9 x about 65 s: arm switch, two writes of 1 GiB, `zpool sync`, `zdb`, destroy; no measurement exists): **about 2 h 12 from GO** (1 + 5 + 6 x 17.9 + 1 + 6 + 1 + 10 + 1 = 132 min) to the end of step 6c. Before GO: build about 5 min, setup about 4 min (zstd-9 writes of the objects), `check` (6 arm switches, about 2 min), `smoke` about 2 min, `fragprobe` about 2 min, `lockprobe` 1 min.

**Time rule** (the VM is the only one running; this is a day run, all of it inside one UTC day: it must be left idle before 21:45Z of the UTC day of W1's start). The rule is computed from epoch seconds. Before P4, P5 and P6, in this order: `tql11-bench.sh timerule Pk` prints, and appends to $L/time-rule.txt, the number of passes done and their mean duration (from the passes' `t0` and `t1`), now, the projected end = now + that mean + 5 min, and the limit 21:30Z of W1's UTC day; it exits 0 (run the pass) or 3 (the projected end is after the limit: run neither this pass nor the later ones, and go on to the report). With the pass at about 17.9 min and its margin at 5 min, a pass runs if it starts by about 21:07Z (P_k starts 1 + 5 + (k - 1) x 17.9 min after GO, so P6 is dropped for a GO later than about 19:31Z, P5 after about 19:49Z and P4 after about 20:07Z; the lock captures, about 6 min after the report, are refused after 21:35Z, which holds for a GO up to about 19:40Z after six passes; the fragmentation step is refused after 21:30Z and needs about 10 min before 21:45Z, which holds for a GO up to about 19:28Z after six passes and the lock captures). The pass duration is the least certain number (TQL9B's measurement, three more arm-points than TQL8's): the time rule measures it. Say in the report what was dropped and why: a pass not run is reported as dropped, below 6 passes the sign-flip p cannot reach 0.05, so only the every-pass condition below can give a verdict, and the arm-position balance is incomplete. P1 to P3 are not subject to this rule (only to the hard stop). **Hard stop, for every pass, the lock captures and the fragmentation step** (the driver enforces it and refuses with an error): never start a pass when `date -u` plus 25 minutes is after 21:45Z of the UTC day of W1's start, that is after 21:20Z (the lock captures: plus 10 minutes, after 21:35Z; the fragmentation step: plus 15 minutes, after 21:30Z); go on to the report (and, if the lock captures and the fragmentation step cannot start either, to step 7) instead.

## Written before the run: what the results decide

`tql11-report.py` applies these rules; quote its figures, recompute none by eye. An arm is a value of `zio_taskq_write_tpq` and `zio_taskq_write_spread` at a point n (`base` the baseline; the row and spl are the same in every arm); every comparison is of `t12` or `r12` against `base` at the same n in the same pass, and `r12` against `t12` as the ratio of the two arms' ratios to base (r12 / t12 of the same pass).

- **Throughput verdict** per point n and row: over the passes that hold both arms, ratio = arm / base of the row's metric (fio's MiB/s, IOPS for sJ) in the same pass; the geometric mean and the exact sign-flip permutation p (two-sided) of the ratios; **spread** = (max - min) / (2 x median) of base's metric over the same passes. With at least 3 passes: "higher" if geo >= 1.03 and (p <= 0.05 or every ratio above 1 + max(3 %, spread)); "lower" if geo <= 0.97 and (p <= 0.05 or every ratio below 1 - max(3 %, spread)); otherwise "no difference shown". The pool's MiB/s, p99 and CPU-seconds per GiB are listed as ratios, not part of the decision.
- **Best layout** per point and row: the arm with the highest geometric mean (`base` counts as 1.0).
- **Does r12 keep both?** (section 3 and the closing line: one sentence per arm answering (a), (b) and (c), then the r12-against-t12 line, the lock sentence and the fragmentation sentence), per arm (`t12` and `r12`):
  - (a) whether it loses on any one-object row z1, zJ, vJ, lJ (a "lower" verdict or a ratio below 0.97), and by how much (every such row, the worst first);
  - (b) its ratio and verdict on sJ at n32 and n36, with TQL6's tpq12 ratios (x1.1478 at n32, x1.1275 at n36), TQL8's f2 ratios (x1.0638, x1.0488) and TQL9B's h ratios (x1.0263, x1.0449) quoted beside it, labelled as other runs, cross-run references only;
  - (c) its ratio and verdict on wiJ, with its CPU-seconds per GiB and p99 ratios, and every row with those two ratios; then the dispatch-share table (per row and arm, the share of the busiest `z_wr_iss` taskq: mean and range over the passes) and the fragmentation tables (a measurement, no verdict);
  and then, per row, `r12` against `t12` (r12 / t12 of the same pass, the exact sign-flip p and the same verdict rule with base's spread over the same passes) as a line of the closing and a table of section 3.
- **Lock capture** (section 5, one capture per arm, a figure and not a verdict): the share of CPU time spent waiting on the `z_wr_iss` taskqs' `tq_lock` (summed over the arm's taskqs) and on all taskq `tq_lock`s, sJ at n32, `base`, `t12` and `r12`. The closing line's lock sentence gives the `z_wr_iss` `tq_lock` % per arm.
- **Fragmentation** (outside the measured data, no verdict): per arm and file kind (z1, zJ) the contiguous fraction, runs and regions of the three rounds and their mean, and the ratio of `t12` and `r12` to `base`. The closing line ends with the mean contiguous fraction per arm and file kind.
- **Noise:** steal above 1 % on a row is listed with its pass; the arm-position tables; the layout table (the arm's expected layout, parameters and no `z_wr_iss_h` against what the pool had, every row `yes`).

## Rules for this task

- **Tree:** /var/tmp/task-1207-tql11/repo (one blob-less clone of the fork branch) with the worktree /var/tmp/task-1207-tql11/tree (release build only).
- **Logs and results:** /var/log/task-1207-tql11/.
- **Root:** work as root through `sudo -n` as usual.
- **What the driver checks:** it puts the tree first in PATH, checks that `zpool` and `zdb` come from it, and at each arm switch:
  - checks that the loaded spl and zfs srcversions are the tree's (the build-ids are recorded in `layout.txt`);
  - sets the CPU set, reads each `online` file back, and checks `nproc`, `getconf _NPROCESSORS_ONLN`, the online list and /proc/stat against n;
  - loads zlib with `modprobe` and the tree's spl and zfs with `insmod` (spl with no parameter in every arm), and checks that `/sys/module/spl/parameters/spl_taskq_thread_dynamic` reads back as 1 in every arm;
  - writes the arm's parameters (`zio_taskq_write_tpq`, `zio_taskq_write_spread` and `zio_taskq_write`, a string, included) and reads each back before the import, and reads `zio_taskq_write_tpq` and `zio_taskq_write_spread` back again after it;
  - checks the write issue taskqs and their threads_max after the import against the arm's layout: the formula at the arm's tpq; 1 taskq `z_wr_iss` in `base`, exactly 2 named `z_wr_iss_0` and `z_wr_iss_1` in `t12` and `r12`; no `z_wr_iss_h` taskq in any arm (and that `zio_taskq_write` reads back as the default row, and that the layout is the plan's);
  - waits for the zvol's block device after the import.
- **CPUs:** the driver writes `/sys/devices/system/cpu/cpu<N>/online` for every CPU but cpu0, and puts every CPU back online at `teardown`. Nothing else touches CPU hotplug; `smpboot: CPU n is now offline` and `... is up` lines in the kernel log are expected.
- **Devices:** the pool sits on `/dev/ram0` from the brd module, which the driver loads and unloads; it refuses to start if `/dev/ram0` exists. The only zvol is `tqlp/zv` on that pool. VM 107's disks are never touched: no `zpool create`, `zpool import`, `zpool labelclear`, `wipefs`, `mkfs`, `dd` or partitioning on any disk. Touch no other pool, disk or device; never `zpool import -a`. `zdb` is run only on the pool `tqlp`, read-only, by the driver.
- **Alone:** this is a performance measurement. Nothing else runs on this VM from step 5 to the end of step 6, the report included (no build, ztest, ZTS, second fio, bpftrace or perf), except the driver's own `perf` in the lock captures of step 6b and its `zdb` in step 6c, which run after the report.
- **Packages:** `fio` may be installed if missing; keep the apt output in $L/apt-install.log and at the end purge exactly the packages it lists as NEW. Nothing else is installed: `perf` (the `linux-perf` package) is not installed for the lock captures, and a missing `perf` is a skip that the report states (main decides about an install).
- **Fetch failures and mismatches:** if a fetch or the clone fails, wait 1 minute and try once more, then stop and report. If a commit, a tree, a parent, the kit's file list, a mode or a hash differs, stop and report the outputs as they are: do not edit, retype or repair any file, and compare each value with the program, not by eye.
- **Long commands** (a build, `setup`, `check`, a pass, a chain of passes): if your shell tool cannot wait for one in the foreground, start that one command with the tool's own background mode and wait until it exits (no `&`, no `nohup`), reading `tail -3 $L/driver.log` every few minutes. Several passes may run as one background chain that stops at the first non-zero exit status, as long as the checks after W1 and P1 and the time rule before each of P4 to P6 are applied where they stand.
- **Driver errors:** if the driver stops with an error (driver.log then ends with an `error:` line), run `teardown`, then report; do not retry a measured pass on your own (the driver refuses a pass name that already exists, and `frag` refuses to run when `$L/frag` exists).
- **Kernel log:** if it shows `VERIFY`, `PANIC`, `BUG:`, `Oops`, `Call Trace`, `WARNING:` or a hung task, stop, capture `sudo -n dmesg | tail -100` into $L/dmesg-stop.txt and report (reboot first only if the VM is unusable, as said above).
- **Hangs:** a hang in `zpool export`, `zpool import`, a module unload or a CPU offline (an arm switch) is a finding to report with `cat /proc/<pid>/stack` of the hung command, not something to work around.

## Steps

### 0. State (T0 = when you start this step)
```
echo "T0=$(date +%s)"; date -u; uname -r; cat /proc/cmdline; nproc; lscpu | grep -E '^(Socket|Core|Thread|NUMA node)'; grep -m1 'model name' /proc/cpuinfo; free -m; df -h /var/tmp; gcc --version | head -1
lsmod | grep -E '^(zfs|spl|brd) '; ls /dev/ram0 2>&1; ls -d /var/tmp/task-1207-tql11 /var/log/task-1207-tql11 2>&1; lsblk -d -o NAME,SIZE,TYPE
ls -d /var/log/task-1206-tql9 /var/log/task-1207-tql10 /var/tmp/task-1207-tql10 2>&1
ls -d /lib/modules/$(uname -r)/build; modinfo -F filename brd
command -v fio python3 git make gcc getconf nproc awk dd udevadm gzip stat truncate perf; fio --version; python3 --version; perf --version 2>&1 | head -1
cat /sys/devices/system/cpu/online; ls /sys/devices/system/cpu/cpu*/online | wc -l; ls /sys/devices/system/cpu/cpu0/online 2>&1
for p in /sys/devices/system/cpu/cpu[0-9]*/topology/physical_package_id; do cat $p; done | sort -n | uniq -c
cat /sys/devices/system/cpu/cpuidle/current_driver /sys/devices/system/cpu/cpuidle/current_governor 2>&1
ps -eo pid=,comm= | grep -wE 'fio|make|cc1|ztest|zfs-tests.sh|zloop.sh|configure|bpftrace|perf|zdb'
```
VM 107 may still hold `/var/log/task-1206-tql9` and `/var/log/task-1207-tql10` (TASK-1206-TQL9's logs; and TASK-1207-TQL10's, which was aborted after its steps 0 to 3: its tree `/var/tmp/task-1207-tql10` may be there too): **keep them**, touch nothing in them, and say in the report which of the three exist. They are not a stop.

Stop and report, changing nothing, if any of these holds:
- `nproc` is not 40, `/sys/devices/system/cpu/online` is not `0-39`, the package count is not 20 CPUs in package 0 and 20 in package 1, fewer than 39 `online` files exist, or less than 24000 MB are available;
- `uname -r` does not start with `6.12.`;
- a zfs, spl or brd module is loaded, or `/dev/ram0` exists;
- one of the two task directories (`/var/tmp/task-1207-tql11`, `/var/log/task-1207-tql11`) exists;
- the kernel build directory, the brd module, `getconf`, `dd`, `udevadm`, `gzip`, `stat` or `truncate` is missing;
- /var/tmp has less than 20 GiB free;
- /proc/cmdline holds `slub_debug`, `kasan`, `kmemleak`, `page_poison`, `init_on_free` or `init_on_alloc=1`, or `nosmt`, `maxcpus`, `nr_cpus`, `isolcpus`, `nohz_full`;
- a build, test, fio, bpftrace, perf or zdb runs.

Record threads per core and NUMA nodes as lscpu says them (not a stop). Then, only if `fio` is missing:
```
L=/var/log/task-1207-tql11; sudo -n mkdir -p $L && sudo -n chown "$(id -un)" $L
sudo -n apt-get install -y fio > $L/apt-install.log 2>&1; echo rc=$?; grep -A3 'NEW packages' $L/apt-install.log
```
And in every case (put T0 for `<T0>`):
```
L=/var/log/task-1207-tql11; T=/var/tmp/task-1207-tql11
sudo -n mkdir -p $T $L/bin && sudo -n chown "$(id -un)" $T $L $L/bin
printf 'T0=%s\nSHAPE=40x2\n' "<T0>" > $L/env
```

### 1. Kit, fetched from the fork branch
```
L=/var/log/task-1207-tql11; T=/var/tmp/task-1207-tql11
cd $L/bin && git init -q . && git fetch -q --depth 2 https://github.com/tigerblue77/zfs vm-kit-tql11
git rev-parse FETCH_HEAD 'FETCH_HEAD^{tree}'; git rev-parse -q --verify 'FETCH_HEAD~1' || echo "no parent"
test "$(git rev-parse FETCH_HEAD)" = 1165c5399aa106bdde3c12023053b9058f42c300 && echo kit commit OK
test "$(git rev-parse 'FETCH_HEAD^{tree}')" = e4902f5b70080cce38d0f5be3940c94f219c4ca1 && echo kit tree OK
git checkout -q FETCH_HEAD && git ls-files -s | awk '{print $1, $4}'
printf '%s  %s\n' \
    fadd845aace68c1490d0b20e3716d0c9c787b5e9446e9d5e54241a147936cfc3 tql11-bench.sh \
    c9311837701cd9a2b0140e3a355812bd229afda119f12a99ac8aea234da6496d tql11-report.py \
    55d0add5fafc97f25c8461470e5561f0ea9e6ccea699edfa3f819051ed96f18b tql4-lock.py > $T/kit.sha256
sha256sum -c $T/kit.sha256 && rm $T/kit.sha256
bash -n tql11-bench.sh && echo syntax-ok; for f in tql11-report.py tql4-lock.py; do python3 -I -c "import ast; ast.parse(open('$f').read())" && echo "$f py-ok"; done; git status --porcelain | wc -l; ls -l tql11-bench.sh
```
Expected: `no parent`; the two `OK` lines; exactly three entries, `100755 tql11-bench.sh`, `100644 tql4-lock.py` and `100644 tql11-report.py`; three `OK` from `sha256sum -c`; `syntax-ok`; two `py-ok`; 0; `-rwxr-xr-x`.

### 2. Tree and release build (about 6 min)
```
T=/var/tmp/task-1207-tql11; L=/var/log/task-1207-tql11
git clone -q --filter=blob:none --no-checkout --single-branch --branch wr-iss-spread-bench https://github.com/tigerblue77/zfs.git $T/repo
cd $T/repo && git log --oneline -2 26de9b1f79a56c65989aaa03994d08688dafb35d
test "$(git rev-parse HEAD)" = 26de9b1f79a56c65989aaa03994d08688dafb35d && echo tree commit OK
test "$(git rev-parse 'HEAD^{tree}')" = 3c7251b0049a32026804539d7b80162a22a4e11d && echo tree tree OK
test "$(git rev-parse 'HEAD~1')" = 6847a04cb96fa007494085febecb2dee06a6d581 && echo parent commit OK
test "$(git rev-parse 'HEAD~1^{tree}')" = de296518414f4d017ada00d94d3d292ab4040796 && echo parent tree OK
git diff --stat HEAD~1 HEAD; test "$(git diff --name-only HEAD~1 HEAD)" = module/zfs/spa.c && echo "only module/zfs/spa.c changed"
git remote add upstream https://github.com/openzfs/zfs.git && git fetch -q --filter=blob:none upstream master
git merge-base --is-ancestor 6847a04cb96fa007494085febecb2dee06a6d581 upstream/master && echo "parent is an ancestor of upstream master"; git rev-parse upstream/master
git worktree add -q --detach $T/tree 26de9b1f79a56c65989aaa03994d08688dafb35d
printf '%s  %s\n' \
    a99b0aa96019b9220beee6ebb02ac42725c5d6d1a03fe6e11933f296591d3184 $T/tree/module/zfs/spa.c \
    85d49ddbb567e460411a446504213d2275fbf46ce099cf1f8fc48c5b399bbf35 $T/tree/module/zfs/spa_misc.c \
    b8b0089493527d63dc1769efae43b92a69561a533cd50e081dd23b794f79d32d $T/tree/module/os/linux/spl/spl-taskq.c \
    be31510828342e582cdc11c93ed51d175c177e3d10b7ffe7d285ad1d5876e32d $T/tree/module/zfs/zio.c > $T/code.sha256
sha256sum -c $T/code.sha256 && rm $T/code.sha256
grep -n 'define.boot_ncpus' $T/tree/include/os/linux/spl/sys/sysmacros.h
grep -n 'zio_taskq_write_spread' $T/tree/module/zfs/spa.c
```
Expected: `tree commit OK`, `tree tree OK`, `parent commit OK`, `parent tree OK`, `git diff --stat` listing only `module/zfs/spa.c | 11 ++++++++++-` and `1 file changed, 10 insertions(+), 1 deletion(-)`, `only module/zfs/spa.c changed`, `parent is an ancestor of upstream master` (upstream master may have moved on: only the ancestry matters), four `OK` from `sha256sum -c`, `boot_ncpus` defined as `num_online_cpus()`, and the tunable at four places of `spa.c` (the variable, its use in `spa_taskq_dispatch()` and the `ZFS_MODULE_PARAM`). Then build, release (no `--enable-debug`), `make -j24`:
```
T=/var/tmp/task-1207-tql11; L=/var/log/task-1207-tql11
cd $T/tree && t=$(date +%s) && ./autogen.sh > $L/autogen.log 2>&1 && ./configure > $L/configure.log 2>&1 && nice -n 10 make -j24 > $L/build.log 2>&1; echo "tree rc=$? $(( $(date +%s) - t )) s"
for m in spl zfs; do echo "$m $(modinfo -F vermagic $T/tree/module/$m.ko | cut -d' ' -f1) $(modinfo -F srcversion $T/tree/module/$m.ko)"; done
modinfo -F parm $T/tree/module/zfs.ko | grep -E '^zio_taskq_write(_spread|_tpq):'
ls -l $T/tree/zpool $T/tree/zfs $T/tree/zdb $T/tree/scripts/zfs.sh
```
Expected: rc 0; modules built for `uname -r`; the two parameters listed (`zio_taskq_write_spread` and `zio_taskq_write_tpq`); `zpool`, `zfs`, `zdb` and `scripts/zfs.sh` present. On a failed build, quote `grep -nE 'error:|Error [0-9]' $L/build.log | head -20` and stop. Record both srcversions.

### 3. Plan, setup, arm check, smoke test, fragmentation probe and lock probe (about 20 min, functional)
```
L=/var/log/task-1207-tql11; cd $L/bin
./tql11-bench.sh plan | tee $L/plan.txt | tail -3; echo "rc=${PIPESTATUS[0]}"
python3 -I tql11-report.py --plan | diff - $L/plan.txt && echo "report plan = driver plan"
grep -c '^| [0-9]' $L/plan.txt
```
Expected: the last line `PLAN OK: 6 arm-points over 2 points; ...`, rc 0, `report plan = driver plan`, and 6 table rows (`base` 1x25, `t12` 2x12 and `r12` 2x12 at 32; `base` 1x28, `t12` 2x14 and `r12` 2x14 at 36, each equal to its `expected` column; tpq 16, 12, 12 and spread 0, 0, 1). If the plan fails or the two differ, stop and report them: the formula, the rows and the arms disagree. (If your own derivation from `spa_taskqs_init()` disagrees with these layouts, stop and say so rather than forcing the kit.)
```
L=/var/log/task-1207-tql11; cd $L/bin
echo "task-1207-tql11: start" | sudo -n tee /dev/kmsg > /dev/null
t=$(date +%s); sudo -n env BRD_KB=8388608 JOBS_MAX=40 ./tql11-bench.sh setup; echo "rc=$? $(( $(date +%s) - t )) s"; tail -2 $L/driver.log
cat $L/setup-zpool-list.txt $L/setup-zfs-list.txt $L/setup-taskqs.txt; free -m
```
`setup` loads the tree's modules with every CPU online and the defaults (`base`), loads brd, creates the pool, the datasets `z1`, `zf`, `lf`, `sw` (recordsize 4K, no compression), `wi` (lz4) and the sparse zvol `zv` (it reads each compression, each recordsize that matters and the zvol's volblocksize back, and stops on a difference) and writes the six objects (`sw` and `wi` as 36 files of 32M each). If it stops, run `teardown` before trying once more.

Expected: `wr_iss taskqs 2 (expected 2) threads_max 16 16 (expected 16 each) at n=40 arm=base` (at 40 CPUs tpq 16 gives two taskqs; the arms' points are 32 and 36), `wr_iss kstats z_wr_iss_0.0 z_wr_iss_1.0` and `wr_iss_h taskqs 0 (expected 0)`. Record the setup duration, the pool's size and allocated space, the objects' compress ratios and used space (`lused` of z1 1 GiB, of zf, lf, zv, sw and wi 1152M), and MemAvailable after setup. Allocated space above 5 GiB is a stop (the rows would not have room).

Then every arm-point once, without rows (6 switches; it ends on 36 CPUs, `r12`):
```
L=/var/log/task-1207-tql11; cd $L/bin
t=$(date +%s); sudo -n ./tql11-bench.sh check; echo "rc=$? $(( $(date +%s) - t )) s"
for f in $(printf '%s\n' $L/check/n*/*/layout.txt | sort -V); do printf '%s | %s | %s | %s | %s | %s | %s | %s | %s\n' "${f#$L/check/}" "$(grep -m1 '^nproc' $f)" "$(grep -m1 '^packages online' $f)" "$(grep -m1 '^zio_taskq_write_tpq=' $f)" "$(grep -m1 '^zio_taskq_write_spread=' $f)" "$(grep -m1 '^zio_taskq_write=' $f)" "$(grep -m1 '^spl_taskq_thread_dynamic=' $f)" "$(grep -m1 '^wr_iss taskqs' $f)" "$(grep -m1 '^wr_iss_h taskqs' $f)"; grep -m1 '^wr_iss kstats' $f; done
nproc; cat /sys/devices/system/cpu/online
```
Expected rc 0 and 6 lines (each followed by its `wr_iss kstats` line); each arm-point as in the arms table (the driver stops otherwise): `nproc` n, `packages online 0:<n/2> 1:<n/2>`, `zio_taskq_write_tpq=16` and `zio_taskq_write_spread=0` for `base`, `zio_taskq_write_tpq=12` and `zio_taskq_write_spread=0` for `t12`, `zio_taskq_write_tpq=12` and `zio_taskq_write_spread=1` for `r12`, `zio_taskq_write=sync null scale null` in every arm, `spl_taskq_thread_dynamic=1` in every arm, `wr_iss taskqs C (expected C) threads_max ... (expected M each)`: `1 (expected 1) threads_max 25` / `28` (`base`, kstat `z_wr_iss.0`) or `2 (expected 2) threads_max 12 12` / `14 14` (`t12` and `r12`, kstats `z_wr_iss_0.0 z_wr_iss_1.0`), and `wr_iss_h taskqs 0 (expected 0)` in every arm. If it stops, quote its output and the last lines of driver.log, run `teardown` and report.

Then the smoke test: one visit of n=32 `base` with the six rows at 1 s of ramp and 4 s measured, to see that fio takes the rows' options on this VM (shared `--filename` with `--offset_increment`, the zvol's block device, O_DIRECT, `--sync=1` random 4K writes, the per-job files of `sw` and `wi`). Its data is kept in $L/smoke, not in the report:
```
L=/var/log/task-1207-tql11; cd $L/bin
t=$(date +%s); sudo -n ./tql11-bench.sh smoke; echo "rc=$? $(( $(date +%s) - t )) s"
ls -l /dev/zvol/tqlp/zv; ls $L/smoke | head -40; tail -4 $L/driver.log
for f in $L/smoke/*.fio.log; do echo "== $f"; head -5 $f; done
cat $L/smoke/z32.disp
```
Expected: rc 0, six lines (`z1`, `z32`, `v32`, `l32`, `s32`, `wi32`) each with `bw_bytes` (and `iops`) figures of the write section above 0, and pool figures in `pio` (the kstat value, or `-` where the pool has no io kstat, and the RAM disk's sectors, or `-` where brd keeps no statistics; if both are `-` or unchanged for a row, say so, the report then has no pool column for it, which is not a stop), the `.fio.log` files empty or with warnings only, and in `z32.disp` two lines for the one `z_wr_iss` kstat (`base`) whose `tasks_dispatched` value grew between them (if it did not, say so: the report then has no dispatch share, not a stop). If fio refuses an option or a row fails (rc not 0, `bw_bytes` 0), run `teardown`, quote the `.fio.log` and the driver.log tail, and report: do not edit the kit. A fio line that says a size or an offset was adjusted is quoted in the report.

Then the fragmentation probe: one round of the fragmentation step (the three arms at n=32, files of 64 MiB, into $L/fragprobe, not data), to see that fio, `zdb -ddddd` and the parser work on this VM's real `zdb`:
```
L=/var/log/task-1207-tql11; cd $L/bin
t=$(date +%s); sudo -n ./tql11-bench.sh fragprobe; echo "rc=$? $(( $(date +%s) - t )) s"; tail -8 $L/driver.log
ls $L/fragprobe/R1/*; zcat $L/fragprobe/R1/base/z1.zdb.gz | sed -n '1,12p' | cut -c1-200; zcat $L/fragprobe/R1/base/z1.zdb.gz | grep -c ' L0 '; cat $L/fragprobe/R1/*/z1.frag $L/fragprobe/R1/*/z32.frag | tr '\n' ' '; echo; zfs list -r tqlp | grep -c '/fr'
```
Expected: rc 0; for each of the three arms and the two files a driver.log line `frag z1 obj N: blocks B pairs P fraction F runs R regions G skipped S gang Q` with B near 512 (64 MiB in 128K blocks, a little fewer when a block is a hole or has no DVA); the zdb dump showing `Indirect blocks:` and lines ` L0 <vdev>:<offset>:<asize> ...`; no `tqlp/fr` left. The probe stops with an error (driver.log ends with `error:`) if `zdb` fails or its dump has no L0 block with a DVA: then run `teardown`, quote the error, `$L/fragprobe/R1/<arm>/*.zdb.err` and the first lines of the dump, and report (`zdb`'s output format is the one thing the kit could not test here). Anything the dump shows that the parser skips (`skipped` above 0) is quoted.

Last, whether the lock capture can work here (1 s of `perf` on the idle VM; no pool is needed, nothing is installed):
```
L=/var/log/task-1207-tql11; cd $L/bin
sudo -n ./tql11-bench.sh lockprobe; echo "rc=$?"
cat /proc/sys/kernel/perf_event_paranoid /proc/sys/kernel/kptr_restrict; ls /sys/kernel/tracing/events/lock/contention_begin 2>&1 | head -2
```
Expected: rc 0 and `lock capture possible: ...`. On rc 4 it prints the reason (no `perf`, the events cannot be recorded, no kernel frames, no symbols): that is not a stop. `lock` in step 6b will then skip, and the report says so with the reason quoted. Never install `perf` or anything else for it without main's say-so.

### 4. Note to main, then wait for GO

Steps 5 and 6 must run alone on the host, on a quiet VM: the test VMs share one hypervisor, which also carries production load. You do not check the other VMs yourself; main does.

End your turn with the interim results:
- step 0's cmdline, nproc, lscpu, gcc, lsblk, the CPU topology lines and the cpuidle lines, and which of `/var/log/task-1206-tql9`, `/var/log/task-1207-tql10` and `/var/tmp/task-1207-tql10` exist (kept);
- the build line (rc, time), the srcversions and the `modinfo` parameter lines;
- the tree checks (commit, tree, parent, only `spa.c`, ancestry) and the plan's last line;
- setup duration, pool size, allocated space, the compress ratios and MemAvailable;
- the 6 `check` lines and the `check` duration;
- the smoke test's six lines and its duration, and the `z32.disp` lines;
- the `fragprobe` result (its six driver.log lines, the duration, what `zdb` printed for the first lines);
- the `lockprobe` result (its line and the three figures above);
- the current UTC time, and the projected figures: GO to the end of step 6c about 2 h 12, P6 dropped after a GO of about 19:31Z, P5 after about 19:49Z, P4 after about 20:07Z, the lock captures only for a GO up to about 19:40Z after six passes, the fragmentation step only for a GO up to about 19:28Z after six passes and the lock captures; the hard stop for starting a pass is 21:20Z.

As the very last line, write exactly:

`TASK-1207-TQL11 READY-TO-MEASURE (VM 107, 40 vCPUs: about 2 h 12 alone on the host from GO, six passes with the lock captures and the fragmentation step need a GO by 19:25Z). Waiting for GO.`

Then do nothing until main writes. Go on to step 5 only on a message from main that contains `GO TASK-1207-TQL11`; note the time of GO. On `HOLD`, keep waiting. On `ABORT TASK-1207-TQL11`, go to step 7. Nothing runs while you wait (pool imported and idle, 32 CPUs online after the fragmentation probe: the first `pass` puts its CPU set in place itself).

### 5. Quiet check and warm-up (about 7 min)
```
L=/var/log/task-1207-tql11; cd $L/bin
date -u; sudo -n ./tql11-bench.sh quiet 60; tail -1 $L/driver.log
sudo -n ./tql11-bench.sh pass W1; echo rc=$?
grep -H -E '^(arm|spl srcversion|zfs srcversion|nproc|cpus online|packages online|zfs_arc_max|zfs_dirty_data_max|spa_asize_inflation|zio_taskq_write_tpq|zio_taskq_write_spread|zio_taskq_batch_pct|zio_taskq_write|brd|JOBS_MAX|wr_iss)' $L/raw/W1/n32/*/layout.txt
grep -H -E '^(spa_asize_inflation|arm)' $L/raw/W1/n32/*/*.snap0
```
If steal is above 1 % or load1 above 2 at the end of the quiet check, wait 2 minutes, run it once more, and go on either way, saying so.

After W1, check:
- every row `rc=0` in driver.log;
- the three arms' `layout.txt` name the tree $T/tree and the srcversions of step 2, `nproc 32`, `zfs_arc_max=1073741824`, `zfs_dirty_data_max=268435456`, `spa_asize_inflation=24`, `zio_taskq_write=sync null scale null` in all, `zio_taskq_write_tpq=16` and `zio_taskq_write_spread=0` (base), `zio_taskq_write_tpq=12` and `zio_taskq_write_spread=0` (t12), `zio_taskq_write_tpq=12` and `zio_taskq_write_spread=1` (r12), `spl_taskq_thread_dynamic=1` in all three, `brd 16777216 sectors`, `JOBS_MAX=40 REGION_MB=32 FILE_MB=1152 Z1_MB=1024 ZV_DIRECT=1`, 1 `wr_iss` taskq of 25 threads (base) and 2 of 12 (t12, r12), `wr_iss_h taskqs 0` in every arm;
- every `.snap0` says `spa_asize_inflation 4` (24 for the `s32` row) and its own `arm`;
- each W1 row has a `.pio` with two lines and a `.disp` with two lines per `z_wr_iss` taskq.

If one of these checks fails, run `teardown` and report.

### 6. The passes, the report, the lock captures and the fragmentation step (about 2 h 5)
```
L=/var/log/task-1207-tql11; cd $L/bin
sudo -n ./tql11-bench.sh pass P1; echo rc=$?
```
After P1, check before going on:
- every row `rc=0` in driver.log (`grep -c 'row .* rc=0' $L/driver.log` is 51: the smoke test's 6, W1's 9 and P1's 36);
- `cat $L/raw/P1/order.txt` is two lines, n ascending (32 then 36), each point's arms in the order `base t12 r12`; `ls $L/raw/P1/n*/*/*.cpu | wc -l` is 36, `ls $L/raw/P1/n*/*/*.pio | wc -l` is 36 and `ls $L/raw/P1/n*/*/*.disp | wc -l` is 36;
- the layout table is all `yes`: `python3 -I $L/bin/tql11-report.py $L | sed -n '/^## Taskq layout/,/^## Per point/p'` (6 rows, no `NO`, each with its CPU set, its two parameters and its spl parameter);
- the pool table has figures: `python3 -I $L/bin/tql11-report.py $L | sed -n '/^## Bytes written/,/^## Appendix/p'` (36 rows with a `src` that is not `n/a`; say which counter was used);
- the dispatch-share table has figures: `python3 -I $L/bin/tql11-report.py $L | grep -A45 '^Dispatch share'` (36 rows; say if any is missing). It is a measurement: a share far from the expected one (`t12` near 1.0 on z1, zJ, vJ, lJ; `r12` near 0.5) is a finding, not a stop.

Then P2 and P3, and the rest as one chain, each of P4 to P6 after its time rule:
```
L=/var/log/task-1207-tql11; cd $L/bin
for p in P2 P3; do sudo -n ./tql11-bench.sh pass $p || { echo "rc=$? at $p"; break; }; done
```
```
L=/var/log/task-1207-tql11; cd $L/bin
for p in P4 P5 P6; do
    sudo -n ./tql11-bench.sh timerule $p; r=$?
    if [ "$r" -eq 3 ]; then echo "dropped from $p"; break; fi
    if [ "$r" -ne 0 ]; then echo "timerule rc=$r at $p"; break; fi
    sudo -n ./tql11-bench.sh pass $p || { echo "rc=$? at $p"; break; }
done
```
`timerule` writes its figures into $L/time-rule.txt (the report quotes them). The driver itself refuses to start any pass (P1 to P6) when now + 25 minutes is after 21:45Z of the UTC day of W1's (an `error:` line, rc 1: that is the hard stop, not a failure: go on to the report). Then, in every case:
```
L=/var/log/task-1207-tql11; cd $L/bin
python3 -I $L/bin/tql11-report.py $L > $L/summary.md; echo rc=$?
grep -c . $L/summary.md; sed -n '/^## Closing line/,$p' $L/summary.md
```
Expected: the report rc 0 and the closing line (one sentence per arm, `t12` then `r12`, each answering (a), (b) and (c), then the `r12` against `t12` line, then the `tq_lock` sentence and the fragmentation sentence, whose figures read n/a until steps 6b and 6c).

### 6b. The lock captures (about 6 min, after the report; skipped as `lockprobe` says)
```
L=/var/log/task-1207-tql11; cd $L/bin
t=$(date +%s); sudo -n ./tql11-bench.sh lock; echo "rc=$? $(( $(date +%s) - t )) s"; tail -6 $L/driver.log
ls -l $L/lock/n32/*/
python3 -I $L/bin/tql11-report.py $L > $L/summary.md; echo rc=$?
sed -n '/^## 5\./,/^## Appendix/p' $L/summary.md; head -3 $L/lock/n32/*/sJ.agg.md | cut -c1-300
```
`lock` re-runs `lockprobe` itself. rc 4 means it skipped (nothing was changed on the VM; quote its reason, the report then has no section 5 data, which is not a stop). Another non-zero rc is a driver error (as in "Driver errors": `teardown`, then report). The tables of the report's section 5 go into the report whole, with `$L/lock/n32/*/sJ.agg.md`'s "By taskq" table (the first 20 rows) of each arm. If a capture is empty or its `.rec.log` names an error or lost events (`grep -il -E 'error|invalid|not supported|lost' $L/lock/n32/*/*.rec.log`), quote it. Do not build a conclusion on the lock figures beyond the numbers: one capture per arm.

### 6c. The fragmentation step (about 10 min, after the lock captures and their report; refused after 21:30Z)
```
L=/var/log/task-1207-tql11; cd $L/bin
t=$(date +%s); sudo -n ./tql11-bench.sh frag; echo "rc=$? $(( $(date +%s) - t )) s"; tail -8 $L/driver.log
ls $L/frag/R*/*/ | head -40; cat $L/frag/R*/order.txt
python3 -I $L/bin/tql11-report.py $L > $L/summary.md; echo rc=$?
sed -n '/^### Fragmentation/,/^r12 against t12/p' $L/summary.md; sed -n '/^## Closing line/,$p' $L/summary.md
```
It runs 3 rounds of the three arms at n=32 (9 arm switches), in the arm orders `base t12 r12`, `t12 r12 base` and `r12 base t12`, each as described under "The fragmentation step"; `frag` refuses to start when `$L/frag` exists or when now + 15 minutes is after 21:45Z of the UTC day of W1's start (an `error:` line, rc 1: the hard stop, not a failure: say so and go to step 7). Any other non-zero rc is a driver error (as in "Driver errors": `teardown`, then report; what ran stays in `$L/frag`). The report reads `$L/frag/R<r>/<arm>/<file>.zdb.gz` itself. Report the tables whole. The step is functional: it is not a pass, takes no time rule, and its fio figures are not used. A dump whose parser figures look wrong (a block count far from 8192, `skipped` above 0, regions above the pool's size in GiB) is quoted with the first lines of the raw dump.

### 7. Teardown, end (the VM is left idle, every CPU online)
```
L=/var/log/task-1207-tql11; cd $L/bin
sudo -n ./tql11-bench.sh teardown; tail -2 $L/driver.log
lsmod | grep -E '^(zfs|spl|brd) '; ls /dev/ram0 2>&1; nproc; cat /sys/devices/system/cpu/online; ls /sys/devices/system/cpu/cpu[0-9]*/online | while read f; do cat $f; done | sort | uniq -c
sudo -n dmesg | sed -n '/task-1207-tql11: start/,$p' > $L/kmsg.txt; grep -E 'BUG|WARNING|hung_task|blocked for more than|VERIFY|PANIC|Call Trace|Oops' $L/kmsg.txt | tail -40
grep -cE '^[0-9:]+ (check|smoke|lock|frag|fragprobe|pass [PW][0-9]+) n=[0-9]+ arm ' $L/driver.log
ps -eo pid=,comm= | grep -wE 'fio|make|cc1|ztest|zfs-tests.sh|zloop.sh|configure|bpftrace|perf|zdb'
sudo -n rm -rf /var/tmp/task-1207-tql11 && sudo -n fstrim -av && df -h /var/tmp
```
Expected:
- no module loaded, no `/dev/ram0`, `nproc` 40, the online list `0-39`, all 39 `online` files at 1, no process listed, no kernel line other than CPU hotplug messages (report any, with the step it happened in);
- 61 arm switches with every pass, the lock captures and the fragmentation step run (6 in `check`, 1 in `smoke`, 3 in `fragprobe`, 3 in W1, 6 in each of the six passes, 3 in `lock`, 9 in `frag`; the `smoke` line of driver.log reads `smoke n=32 arm base` and is counted by the pattern above), each a reload of spl and zfs with a CPU set: say how many ran and that none hung.

Purge the packages $L/apt-install.log lists as NEW, if any. Keep /var/log/task-1207-tql11 (raw data included, and the `zdb` dumps), and keep `/var/log/task-1206-tql9` and `/var/log/task-1207-tql10` if they exist. When this step is done the VM is idle with all its CPUs online and the modules unloaded; the owner reshapes it from the host.

## Stop conditions (all in one place)

- step 0's list;
- a fetch failing twice;
- any commit, tree, parent, file list, mode or hash that differs, or a parent that is not an ancestor of upstream master;
- a failed build, or a module without the `zio_taskq_write_spread` parameter;
- the plan failing or differing between driver and report, or your own derivation of the layouts disagreeing with it;
- `setup` stopping, or more than 5 GiB allocated after it;
- `check`, the smoke test or `fragprobe` stopping or failing as step 3 says (a failed `lockprobe` is not a stop);
- a failed check after W1 or P1;
- a driver error (teardown, then report), including a CPU that will not go offline or online, or `zdb` failing in step 6c;
- any `VERIFY`, `PANIC`, `BUG:`, `Oops`, `Call Trace`, `WARNING:` or hung task in the kernel log (capture, report);
- more than 4 h on the VM without the wait for GO, or 21:20Z with no pass running (finish the current pass, run the report, then step 6b if its 10 minute margin before 21:45Z holds, then step 6c if its 15 minute margin holds, then step 7, and say what did not run).

A result against expectations (a dispatch share far from the expected, a loss, a gain), or passes dropped under the time rule, is a finding, not a stop.

## Report

/var/log/task-1207-tql11/report.md, and the same text as your final message:

1. **Answers first**, each with the figures it rests on, per the rules written before the run:
   a. **Does r12 keep both?** The summary's closing line (one sentence per arm, `t12` then `r12`, answering (a) does it lose on any one-object row z1, zJ, vJ, lJ, and by how much; (b) its ratio and verdict on sJ at n32 and n36, with TQL6's tpq12 ratios (x1.1478, x1.1275), TQL8's f2 ratios (x1.0638, x1.0488) and TQL9B's h ratios (x1.0263, x1.0449) beside them, all other runs; (c) it on wiJ, with its CPU-s/GiB and p99 ratios; then the `r12` against `t12` line per row; then the `z_wr_iss` `tq_lock` % per arm; then the fragmentation sentence), then section 3 whole (the layouts, the ratio grid of the six rows at the two points for each arm, the tables (a), (b) and (c), the dispatch-share table, the fragmentation tables and the `r12` against `t12` table). Say that `r12` picks the write issue taskq per zio (`gethrtime()` modulo the count) where `t12` picks it by allocator, that the allocator is unchanged, and what the dispatch shares show of it.
   b. **Throughput**: the "Verdicts" table (section 1) whole; the "Best layout" table (section 2) whole; per row, one sentence on what `t12` and `r12` do against base at n32 and n36 and whether it is shown; the pool table ("Bytes written to the pool") whole, with the counter used, and one sentence on whether the pool's throughput says the same as fio's.
   c. **Taskqs**: the "Taskq layout per point and arm" table whole, the dispatch-share table whole with one sentence on whether `t12` is near 1.0 and `r12` near 0.5 as expected, and the cost of the layouts as the CPU-s/GiB ratios show it (`t12` and `r12` have 24 and 28 issue threads, `base` 25 and 28).
   d. **Lock capture**: section 5 whole (or why it was skipped, with `lockprobe`'s reason), the "By taskq" table (first 20 rows) of each arm's `sJ.agg.md`, and one sentence on how the `z_wr_iss` and all-taskq shares compare between the three arms (one capture each: a figure, not a verdict; TQL8's 27.27 % for the single `z_wr_iss` on sJ at n32 is another run).
   e. **Fragmentation**: the fragmentation tables whole (per arm and file kind: the three rounds, their mean, the ratio of `t12` and `r12` to `base`; every dump) and one sentence on how the contiguous fraction and the runs compare between the arms for z1 and zJ (a measurement over 3 rounds: say how far the rounds of one arm differ from each other), and what `zdb` printed that the parser skipped.
   f. **Noise**: the quiet check, section 4 whole (the noise table and the arm-position tables), and what the offline-CPU emulation does not reproduce (possible CPUs and what is sized from them, the zvol's request threads included, memory), in one sentence.
2. summary.md whole, except its final Appendix (the per-pass metrics), which stays in the file.
3. Setup:
   - kernel, /proc/cmdline, CPUs, packages and lscpu lines, gcc, RAM, cpuidle driver and governor, lsblk, fio version;
   - kit checks, tree checks (commit, tree, parent, the diff stat, ancestry of upstream master and its tip), code checks and file hashes, the build time and rc, the srcversions, the plan;
   - setup duration, pool size and allocated space, the objects' compress ratios, MemAvailable, the `check` duration and its 6 lines, the smoke test's 6 lines, the `fragprobe` lines, the `lockprobe` result;
   - per pass its start and end time and arm orders (`raw/P*/order.txt`, driver.log), the lock captures' and the fragmentation step's start, end and duration;
   - the time of GO, the time rule's figures ($L/time-rule.txt) and what it dropped;
   - the measured time from GO to the end of step 6c, and the time on the VM without the wait.
4. dmesg findings, the number of arm switches and whether any hung, deviations, what could not be run (the lock captures and the fragmentation step, if skipped, and why), whether `/var/log/task-1206-tql9` and `/var/log/task-1207-tql10` were there and kept, packages installed and purged, any reboot, end state (modules, `/dev/ram0`, CPUs online, `fstrim -av`, `df -h /var/tmp`).

The last line of the report, and of your final message: `TASK-1207-TQL11 DONE`.
