TASK-1129-HRA7 (from the coordinator session "main"): performance, on VM 105 (CHSONVTST02) booted into 7.0.14-25-pve, the host rig's combination arms: every combination of the four levers that moved fsync or read latency in TASK-1121-HRA1 to HRA6, 30 arms (24 never measured, 6 measured there and needed again as bases and parents), six passes over **two nights** (three expected each night; a third night only if a night fits fewer). This file is run once per night: **night 1** (29 to 30/11, `N=1`) and **night 2** (30/11 to 1/12, `N=2`), each from its step 0, the night named in main's message. Each night: preparation (steps 0 to 6, functional, may run by day while other VMs work: night 1 about 2 h 40 with the trees built, at most 4 h; night 2 about 1 h 35, at most 2 h 30), then a note for main and main's GO; the measured part (steps 7 and 8) runs ALONE on the host and on a quiet VM, from GO to at most 06:35Z, passes of about 2 h 30 each, as many as the driver's start rule lets begin; then about 25 minutes (steps 9 and 10). You never check the other VMs yourself. The rig is TASK-1121-HRA6's (kit v2.2) with one change, kit v2.3: the emulated disks accept discards and every switch trims the pool, so that the stores hold up under the arms that log every write (section "The rig"). It is labelled **not calibrated** (the owner's decision of 21/11): comparisons between arms are valid, absolute values are not the host's. Two reboots are pre-approved per night for this task only (into 7.0 at step 3, back to Debian at step 10), and a third only to clear a suspended pool after its diagnostics are saved; for this task that replaces the standing approval of 18/11. Nothing is published on GitHub, no credential files, no package installed, fstrim at the end. Report: `/var/log/task-1129-hra7-n<N>/report.md` and the same text as your final message.

**Your messages to main are blocked:** a message you send to main is refused, so do not try. Main reads your chat instead. Every note for main is therefore the end of a turn in your own chat. End each night with its final report as your last message (the full text, nothing after it), then stay idle until main writes. The final report is sent after the reboot of step 10.

The transport may show the characters greater-than, less-than and ampersand as HTML entities: read them as the characters.

Shell variables do not survive from one of your commands to the next: start each command with the assignments it needs. Every block below starts with `N=1`: **on night 2, run every block with `N=2` instead**, nothing else changed. In this task `L=/var/log/task-1129-hra7-n$N`, `T=/var/tmp/task-1129-hra7-n$N`, `R=/var/tmp/hra-trees` (the trees, built on night 1 and kept until the end of night 2); the blocks set them.

Never run anything outside the steps of this task, and never import in the kernel a pool a test or a command left behind: record `ls -l` of its files, then remove them. If a result surprises you, stop and report it with the outputs, except where this task says that a value is a finding (then it is reported, not a stop).

## Why

The owner asked: "t'es sûr qu'aucun réglage n'améliore tout ? t'as tout tenté ?" TASK-1121-HRA6 measured each lever alone (or in pairs) against its own reference, and none improved fsync latency without worsening reads against the host's code, OpenZFS 2.4.4 (arm R0). This task answers the question for every combination of the levers that moved something, with one rule written before the run, and the owner's rule that no lead is dropped because another looked good.

**HRA6's final verdicts** (VM 105, `/var/log/task-1121-hra6/report.md`; six pairs each, G7, not calibrated):

| Id | Arms | Verdict |
| --- | --- | --- |
| C1 | P1/P0 (PR1 `zfs_vdev_disk_sync_writes=1` against 0) | fsync p50 better (g 0.828); read p99 worse (2.284) |
| C5 | P1I/P1 (`zfs_immediate_write_sz=2097152` on PR1) | read p99 better (0.739), syncq w p99 better (0.281); txg sync mean worse (1.667) |
| C7 | R0W/R0 (blk-wbt off on 2.4.4) | fsync p99 better (0.667); read p99 worse (2.112) |
| C8 | P1W/P1 (blk-wbt off on PR1) | HELPS (z_wr_int in blk-wbt) |
| C11 | QR2/QM (PR2 v2 `rt_mask=1`, disks `ncq_prio=2`) | read p99 better (0.193); fsync p99 1.127 (p 0.094) |
| C10, C13, C14, C15 | `ncq_prio=1`; NCQ priority on PR1 at level 1; `rt_mask` 3 against 1 at level 1; PR3's window | no effect shown |
| C16 | pr3o/R0 (PR1's 2.4.4 backport, `sync_writes=2`) | fsync better; read p99 worse (1.932) |

Medians, fsync p99 / read p99 (ms): R0 2897.81 / 402.14; P1 2353.21 / 907.30; P1I 1884.90 / 669.74; QR2 3444.89 / 77.69; R0W 1995.37 / 825.13; PQR 2371.01 / 1045.27.

So four levers moved a target metric: **PR1** (fsync), **the ZIL copies** (`zfs_immediate_write_sz`, reads and the sync queue), **blk-wbt off** (fsync) and **NCQ priority at level 2** for synchronous reads (reads). Every fsync lever cost reads, and the only read lever was not combined with any fsync lever. This task measures all their combinations, at the levels that moved something, plus two levels the code shows are distinct and HRA never measured:

- **Copies of the small writes only, `zfs_immediate_write_sz=131072` (S).** In both trees (`zil_write_state()`, unchanged between 2.4.4 and PR1) a zvol write is logged indirect when its size is at least `zfs_immediate_write_sz` (none of the guest's writes is synchronous by itself, so the half-block condition never applies). The guest writes 512 KiB media writes and 4, 16, 32 and 64 KiB small writes. The default (32768) logs the 32 and 64 KiB small writes indirect: at the next fsync each costs a `dmu_sync()` of its whole 1 MiB block. 131072 logs every small write as a copy and keeps the media writes indirect, so it can keep C5's gain on the sync queue without copying the 50 MB/s media stream that cost C5 its txg time. Any value above 524288 does exactly what 2097152 does with this guest, so **1 MiB is not an arm**: it would repeat the I arms.
- **Synchronous writes marked too at level 2, `rt_mask=3` with `ncq_prio=2`, on PR1 (PQ32).** C14 compared `rt_mask` 3 and 1 at level 1 only, where the model gives a host-like leaf nothing (priotest, G7: 44.6 / 432.2 ms at levels 0 and 1, 15.4 / 34.9 at level 2); at level 2 a marked ZIL write also passes the drive's forced destaging. On 2.4.4 it cannot be measured: the rig marker marks a write only when it carries REQ_SYNC|REQ_IDLE (marking a write blk-wbt throttles would raise blk-wbt's limit for it), which no 2.4.4 write carries, so `rt_mask=3` there equals `rt_mask=1` at the disks (HRA armcheck: QM marked no write).

**Not arms, and why:** `zfs_immediate_write_sz=1048576` (identical to 2097152 for this guest, above); `rt_mask=3` on 2.4.4 (cannot be marked on the rig, above); `ncq_prio=1` (C10, C13: no effect; G7's model gives level 1 nothing); PR3's window (C15: no effect); `zfs_vdev_disk_sync_writes=2` on PR1 (PR1's own measurement: the same as blk-wbt off, which W covers); the age guard (tree A): HRA6's C6 verdict is quoted at step 0, and if it is not "NO EFFECT SHOWN" main decides a follow-up (the age guard has no tree with `rt_mask`). PR1 runs on master (c913da86), as in HRA: a 2.4.4 backport with `rt_mask` does not exist.

**The rule (written before the run).** An arm **improves both** when, against R0 over the passes where both ran validly, **fsync p99 g < 1 with p ≤ 0.05, and read p99 g ≤ 1.05** (g and p as HRA6: geometric mean of the per-pass ratios, exact two-sided sign-flip p; with six pairs p ≤ 0.05 needs all six on the same side). Every arm but R0 is judged by it, and every arm is also compared with each of its parents (the arms one lever below it), by HRA6's verdict rules. The bases R0, P1I and QR2 run in the same passes. With 29 arms judged, about 0.3 arms are expected to pass the rule by chance alone if no lever does anything: a winner is a candidate for the host, to be confirmed (a spare pass on the winners, or the host's own A/B), not a host fact, the rig being not calibrated.

**Calibration** stays as HRA: the closest point measured, `grid/G7.conf`, whose only failing criterion is P1 (disk busy 38 % against the host's 22 %; TASK-1122-HRIG3 `NOT CALIBRATED g7-50mbs: P1`). The FAILs of HRA's `calib-f.md` (P3, P3b, P5, S1, S4, score 5.80) come from a 30-s functional run that those tasks call too short to judge; they are not the calibration's verdict. No step within this task brings the rig closer: what lowers disk busy (a lighter load, faster or shorter-stroke disks) also shortens the sync-queue tail P3 needs (TASK-1122-HRIG3's model analysis), and HRIG3's lighter points did not score better than G7. Step 0 quotes HRIG3's verdict for the record.

## What you fetch

| What | Source | Commit | Tree |
| --- | --- | --- | --- |
| kit v2.3 | https://github.com/tigerblue77/zfs, by commit (branch `vm-kit-hra7`) | `7c8d6894547240640498b7e1392428213496c729` (no parent) | `17de156b8338f69a5982d490f58cebca75e59884` |
| R, OpenZFS 2.4.4 | https://github.com/openzfs/zfs tag `zfs-2.4.4` (tag object `f75f3256a0916c5ba090b088e6ea5a9528f6f956`) | `71a9f9578616a90c3c14bb59629fb4d31bfd68d1` | `d2a62ec4527f872ce840ba60f50248e66fcc080b` |
| P, PR1 | the fork, by commit (branch `vdev-disk-bio-sync-flags`; fetched with A, whose parent it is) | `846b9194b4a3eb54f601c1bda0382b68d785b0ef` | `9a4214cf8f0887e110763ef53c666c8527c2ca9e` |
| RQ, R + the kit's `patches/r244-rt` (PR2 v2 and the rig marker) | made here (`git am`) | `d14d9bebae01bc853919777c731cac4d416aefd1` | `e4620bb6a674b72ae1391f946e8c521b7eec7e0c` |
| PQ, P + the kit's `patches/pr1-rt` | made here (`git am`) | `f8c8df27e4a729b99c2f0ebf7c517a39fb6a3861` | `0ee3a37d70b16485259adf6139684279a4b1666c` |

`hr-trees.sh` (in the kit) fetches, checks and builds these: kit v2.3 makes only the trees `arms.txt` uses (R, P, RQ, PQ; M, A and P3W are fetched as commits, not checked out or built), and compares every value with the program, printing `OK` or `FAIL`. RQ and PQ are HRA's trees, byte for byte (same patches, same commits). TASK-1121-HRA6's step 10 removed `/var/tmp/hra-trees`: night 1 builds the four trees again (about 15 min each); night 2 reuses them.

## The rig (`hr-bench.sh`, kit v2.3)

TASK-1121-HRA6's rig in every respect (disks `/dev/ublkb70` to `74`, 16 GiB, 4K, rotational, volatile write cache, scheduler `none`; the model `grid/G7.conf` plus each arm's `ncq_prio`; pool `hrp` raidz2, ashift 12, compression off, `cachefile=none`, zvol `hrp/vm` 1M filled whole, filler to 66 %; the same common ZFS settings after every module load; the same guest at its defaults, sampler and counters; one run is 45 s of ramp and 180 s measured, a warm-up run of the pass's last arm first), with these differences, all in kit v2.3 (orphan commit above; the other files are kit v2.2's byte for byte):

- **The disks accept discards** (`hddsim.c`: UBLK_PARAM_TYPE_DISCARD, 4 KiB granularity, at most 128 MiB per request; a discarded page leaves the store; a discard costs the model one command overhead). Nothing else in the disk changes: `selftest` and `priotest` print exactly kit v2.2's lines (checked at step 4 by their sha256). The pool's `autotrim` stays off, so ZFS sends no discard during a run; the report counts the disks' discards inside each measured window, and a run with any is not valid.
- **Every switch trims the pool** (`zpool trim -w hrp`, on fast disks, after the import and before the prewarm), then reads each disk's store: the live pages must hold at most 220,000 KiB (`STORE_LIVE_MAX_KIB`; else one more trim, then a driver STOP). Why: an arm with `zfs_immediate_write_sz=2097152` copies every guest write into the ZIL, and the ZIL's freed blocks stay in the disks' memory until data overwrite them (about 96,000 KiB per disk per run by TASK-1123-HRAS's projection, up to about 292,000 if nothing is reused, against 524,288). HRA ran one such arm per pass; this series runs 10 in each pass, and the trim gives their memory back before each run. The trim's seconds and the largest live store are in each run's `arm.txt` (`trim ... s, live_max ... KiB`) and in driver.log's `arm` line; the switch's total is `switch ... s`.
- **A guard per run**: once a second during the guest's load, if a disk's store passes 460,000 KiB or a disk has refused a request, the driver stops the guest (a `guard:` line in driver.log; the run then ends with `STOP: a load stream failed (rc 143)`), so that the pool is never suspended.
- **The night chain** (`hr-bench.sh night DEADLINE PASS...`): the passes in order; each begins only if now plus its projection ends by DEADLINE (its 30 arms and its warm-up at the mean duration of the points measured so far that night, before any at 240 s plus the mean switch of armcheck; plus 5 %); the first pass refused ends the night (`night: pass Bn not begun ...`). Inside a pass, HRA's time rule stays (no run that could end after DEADLINE, counting 225 + 150 s).
- `hr-bench.sh trim`, `fast` and `store TAG` (setup checks), `setup-devices.txt` and `arm.txt` record each disk's `discard_max_bytes`, `arm.txt` the pool's `autotrim` and each disk's store (`store ublkb7N full F runs R store_kib K live_kib L err E rej J`; `store_kib` is the store's memory, never given back; `live_kib` the pages it holds now).
- `hr-report.py arms7` (passes `B<n>`): HRA6's run validity plus the discard check, per arm medians, then the decision against R0 and the comparisons with the parents (below).

## The arms

Side R is 2.4.4 (tree R, or RQ when an arm sets `rt_mask`); side P is PR1 with `zfs_vdev_disk_sync_writes=1` (tree P, or PQ). Suffixes: S `zfs_immediate_write_sz=131072`, I `=2097152`, W blk-wbt off (`wbt_lat_usec=0`); QR2 and PQR2 `rt_mask=1` with `ncq_prio=2`; PQ32 `rt_mask=3` with `ncq_prio=2`. Every other parameter is at its tree's default.

| Arms | Tree | blk-wbt | `ncq_prio` | Parameters written | Why |
| --- | --- | --- | --- | --- | --- |
| R0, R0S, R0I | R | 75000 | 0 | -, `zfs_immediate_write_sz=131072`, `=2097152` | R0 is the reference; R0S and R0I are the copies alone on the host's code, settable on the host today by a module parameter, never measured (C5 measured them on PR1 only) |
| R0W, R0SW, R0IW | R | 0 | 0 | the same three | R0W is C7's arm (parent); with copies, blk-wbt's fsync gain (C7) and the copies' read gain (C5) together, also settable on the host today |
| QR2, QR2S, QR2I | RQ | 75000 | 2 | `zfs_vdev_disk_rt_mask=1`, plus the copies | QR2 is the best read arm (C11, base); copies added to it (C5's syncq gain, against QR2's fsync p99 1.127) |
| QR2W, QR2SW, QR2IW | RQ | 0 | 2 | the same three | NCQ level 2 may take away the read cost of blk-wbt off (C7's 2.112), keeping its fsync gain (C7 0.667) |
| P1, P1S, P1I | P | 75000 | 0 | `zfs_vdev_disk_sync_writes=1`, plus the copies | P1 and P1I are HRA6's arms (parents, P1I a base); P1S the small copies on PR1 |
| P1W, P1SW, P1IW | P | 0 | 0 | the same three | P1W is C8's HELPS (parent); P1IW is P1I with C8's lever, the best fsync candidate without NCQ |
| PQR2, PQR2S, PQR2I | PQ | 75000 | 2 | `zfs_vdev_disk_sync_writes=1 zfs_vdev_disk_rt_mask=1`, plus the copies | PR1's fsync gain (C1) with level 2's read gain (C11), never combined (PQR was level 1) |
| PQR2W, PQR2SW, PQR2IW | PQ | 0 | 2 | the same three | every lever at once |
| PQ32, PQ32S, PQ32I, PQ32W, PQ32SW, PQ32IW | PQ | 75000 or 0 | 2 | `zfs_vdev_disk_sync_writes=1 zfs_vdev_disk_rt_mask=3`, plus the copies | the sync writes marked too, at the level where marks pass the forced destaging |

`arms.txt` in the kit is the authority (30 lines, in this order). Each arm's parents are the arms one lever lower: blk-wbt on instead of off; the default `zfs_immediate_write_sz` instead of S or I; no NCQ priority instead of `rt_mask=1` at level 2; `rt_mask=1` instead of 3; 2.4.4 instead of PR1 (where 2.4.4 has the same arm). That is 65 comparisons with parents, and 29 against R0.

## The plan

| Pass | Order (the warm-up is the row's last arm) |
| --- | --- |
| B1 | R0 R0S PQ32IW R0I PQ32SW R0W PQ32W R0SW PQ32I R0IW PQ32S QR2 PQ32 QR2S PQR2IW QR2I PQR2SW QR2W PQR2W QR2SW PQR2I QR2IW PQR2S P1 PQR2 P1S P1IW P1I P1SW P1W |
| B2 | P1W P1SW P1I P1IW P1S PQR2 P1 PQR2S QR2IW PQR2I QR2SW PQR2W QR2W PQR2SW QR2I PQR2IW QR2S PQ32 QR2 PQ32S R0IW PQ32I R0SW PQ32W R0W PQ32SW R0I PQ32IW R0S R0 |
| B3 | R0S R0I R0 R0W PQ32IW R0SW PQ32SW R0IW PQ32W QR2 PQ32I QR2S PQ32S QR2I PQ32 QR2W PQR2IW QR2SW PQR2SW QR2IW PQR2W P1 PQR2I P1S PQR2S P1I PQR2 P1W P1IW P1SW |
| B4 | P1SW P1IW P1W PQR2 P1I PQR2S P1S PQR2I P1 PQR2W QR2IW PQR2SW QR2SW PQR2IW QR2W PQ32 QR2I PQ32S QR2S PQ32I QR2 PQ32W R0IW PQ32SW R0SW PQ32IW R0W R0 R0I R0S |
| B5 | R0I R0W R0S R0SW R0 R0IW PQ32IW QR2 PQ32SW QR2S PQ32W QR2I PQ32I QR2W PQ32S QR2SW PQ32 QR2IW PQR2IW P1 PQR2SW P1S PQR2W P1I PQR2I P1W PQR2S P1SW PQR2 P1IW |
| B6 | P1IW PQR2 P1SW PQR2S P1W PQR2I P1I PQR2W P1S PQR2SW P1 PQR2IW QR2IW PQ32 QR2SW PQ32S QR2W PQ32I QR2I PQ32W QR2S PQ32SW QR2 PQ32IW R0IW R0 R0SW R0S R0W R0I |

Rows 0, 1 and 2 of a Williams design for the 30 arms, each followed by its reverse (`plan.txt`): over B1 to B6 every arm sits in mean position 14.5 of 0-29 and follows six different arms. B7 and B8 (row 3 and its reverse) are spares, run only when main's GO names them. Comparisons pair the runs of the same pass, so each pair is measured on the same rig, at most about 2 h 30 apart.

**Nights.** One point (switch with trim, 45 + 180 s, the pass's bookkeeping) is expected at about 4 min 55, a pass at about 2 h 30 (30 points and a warm-up). Night 1: GO at about 21:30Z, B1 to B3, the last ending about 05:10Z, before the 06:35Z deadline (the measured part ends by 06:35Z so that steps 9 and 10 end by about 07:00Z). Night 2: main's GO names the passes not run (B4 to B6 expected); from 19:45Z, three passes end about 03:20Z, and four fit if night 1 ran only two. A third night is needed only if the two nights fit fewer than six passes (a late GO, or points much longer than 5 min); main then decides.

**Time rule** (the driver applies it): the night chain begins no pass whose projection ends after the deadline, and inside a pass starts no run that could end after it (`dropped by the deadline` in driver.log, a finding). The deadline is 06:35Z of the morning after GO.

## Written before the run

**Validity of a run** (`hr-report.py arms7`): HRA6's (the guest ended, `END` and no `ERROR`; models `1`; completions more than 2 ms late at most 1 % and no store error; no request refused; `arm.txt` shows the arm's tree, srcversion loaded = built = the stamp's, every parameter the arm writes, blk-wbt at the arm's value and `ncq_prio` at the arm's on all five disks; marked reads exactly when the loaded `rt_mask` has bit 1, marked writes exactly when it has bit 2 and `sync_writes` is 1 or more, that is PQ32 arms only), plus **no discard or other request inside the measured window**. Only valid runs count.

**Fixed metrics** (per arm: median, lowest-highest, valid runs): HRA6's (guest fsync p50, p90, p99, max; guest read p99; syncq_wait write p50 and p99 and disk_wait read p99; disk busy; txg sync mean and p95; `z_wr_int` asleep in blk-wbt; guest media MB/s; pool write MB/s; shown: lateness, marked reads and writes per second, the sync queue's occupancy, ZIL commits, needcopy records, skipped operations, steal, load1, PSI), plus shown: discards in the window, the switch's trim seconds and the largest live store after it.

**Decision against R0**: the rule above, one line per arm: `IMPROVES BOTH`, or `no:` and why (`fsync p99 not shown better`, `read p99 g above 1.05`, `n pairs, fewer than 6`); then `WINNERS: <arms>` or `WINNERS: none`. Shown beside it: fsync p50, disk read p99, syncq w p99 and txg mean, each with g and p.

**Against the parents**: X/parent for each of the 65 steps; primary fsync p99, fsync p50, read p99; guards disk read p99, syncq w p99, txg mean, guest MB/s; HRA6's comparison and verdict rules (better if g ≤ 0.97 and p ≤ 0.05, worse if g ≥ 1.031 and p ≤ 0.05; HELPS, TRADE-OFF, HURTS, NO EFFECT SHOWN).

Night 1's report gives these over B1 to B3 (three pairs: interim, nothing can be shown); night 2's over all the passes of both nights: the verdicts the plan was made for.

**Expected, from HRA6 (report what you see, not this).** The bases keep HRA6's directions against R0: QR2's read p99 far below R0's (HRA6 77.69 against 402.14 ms), P1I's fsync p99 below R0's and its read p99 above (1884.90 and 669.74), R0W's fsync below and read above (1995.37 and 825.13). The trim at every switch is new, so the absolute values may move from HRA6's; a base whose direction differs from HRA6's is a finding, reported first. On the new arms nothing is known on this rig.

## VM rules for this task

- Nothing is published on GitHub (fetching is fine). Never display, copy or create a credential file. No package is installed.
- The pool lives on `/dev/ublkb70` to `/dev/ublkb74` only; the driver creates them and the pool and removes them. Touch no other pool, disk or ublk device; never `zpool import -a` (the driver imports `hrp` by name from the five disks only); the pool has `cachefile=none`. Discards go to these five disks only, through `hr-bench.sh` (`trim` and every switch); never run `fstrim`, `blkdiscard` or `zpool trim` on anything yourself, the `fstrim -av` of step 10 excepted (after teardown: no pool imported, no ublk device).
- The ZTS test `zpool_import_all_001_pos` once imported VM 105's exported measurement pool `tank`, which may still be on this VM's disks, exported. Nothing in this task imports it; the driver stops (`STOP: a pool this task did not create is imported`) if `zpool list` shows any pool but `hrp`. Such a pool is a stop: report it and leave it as it is.
- `/etc/zfs/zpool.cache`: steps 0, 3 and 10. A non-empty one names a pool the module would import at load: never load the module while one exists.
- **The disks are user processes.** If an `hddsim` server dies while the pool is imported, every I/O of the pool fails and the pool suspends; `zpool` commands then hang. Never kill or signal an `hddsim` process yourself, never run `hddsim del`, and never stop `ublk_drv`, except through `hr-bench.sh teardown`. If `ps -C hddsim` shows fewer than five, or `$L/dev/*.out` has a line after `ready`, or the disk check (below) shows anything but its expected output: the stop path.
- **The disk check** is the block below, read-only, HRA6's with this task's directory. Expected: `5`; five lines `70 E 0 err 0 rej 0` to `74 E 0 err 0 rej 0`; `0`; `0`. Anything else is the stop path: fewer than five servers, an `E ` line, a non-zero `err` or `rej`, `rej -`, a line after `ready` in a `.out` file, or a kernel I/O error (`error, dev ublkb7N`) since this night's start marker.

```
N=1; L=/var/log/task-1129-hra7-n$N
ps -C hddsim -o pid= | wc -l
for i in 70 71 72 73 74; do awk -v d=$i '/^E / {e++} /^S / {for (k = 6; k < NF; k++) if ($k == "err" || $k == "rej") v[$k] = $(k + 1)} END {printf "%s E %d err %s rej %s\n", d, e, ("err" in v) ? v["err"] : "-", ("rej" in v) ? v["rej"] : "-"}' $L/dev/$i.stats; done
for i in 70 71 72 73 74; do sed -n '/ready/,$p' $L/dev/$i.out | sed 1d; done | wc -l
sudo -n dmesg | tac | sed "/$(basename $L): start/q" | grep -c 'error, dev ublkb'
```

- **The pool's state, lock-free** (TASK-1123-HRAS's; `G` a tag): it never blocks, even on a suspended pool. Expected `ONLINE`; `SUSPENDED`, anything else, or an empty file after 3 s is the stop path.

```
N=1; L=/var/log/task-1129-hra7-n$N; G=tag
(sudo -n cat /proc/spl/kstat/zfs/hrp/state > $L/state-$G.txt 2>&1 &); sleep 3; cat $L/state-$G.txt
```

- **The trees** stay in `/var/tmp/hra-trees` from night 1 to night 2; only night 2's step 10 removes them. Never edit a file in them; a tree that fails `hr-trees.sh check` is a stop.
- Every build, setup step, scrub and the night chain run detached (`setsid nohup ... &`) and are polled, by your own arrangement (one-shot scheduled tasks of your own session, as in your earlier night tasks). A hang is: the trees' build still going after 90 minutes; `disks` after 5 minutes; `pool` after 30 minutes; a scrub after 30 minutes; `armcheck` after 70 minutes; a functional run after 10 minutes; `driver.log` unchanged for 15 minutes while the chain runs. Then the stop path.
- This is a performance measurement: nothing else on this VM from step 7 to the end of step 8 (no build, ztest, ZTS, second load, bpftrace, blktrace, apt or fstrim).
- If a fetch fails, wait 1 minute and try once more, then stop and report. If a commit, a tree, a parent, the kit's file list, a mode or a hash differs, stop and report the outputs as they are: do not edit, retype or repair any file, and compare each value with the program, not by eye.
- If the driver stops (`STOP:` in driver.log), or a `guard:` line appears: the stop path. Never retry a measured run on your own.

## The stop path (steps 4 to 10)

1. Capture, with no `zpool`, `zfs` or `zdb` command, since each blocks for good on a suspended pool:

```
N=1; L=/var/log/task-1129-hra7-n$N
{ date -u; tail -n 30 $L/driver.log; ps -eLo pid,tid,stat,etime,comm,wchan:32 | grep -E ' D|txg|z_|zpool|zvol|python3|hddsim|kworker'; tail -n 3 $L/dev/7*.stats | cut -c1-700; cat $L/dev/7*.out; grep -E 'MemAvailable|MemFree' /proc/meminfo; } > $L/stop.txt 2>&1
for p in $(ps -eLo tid=,stat= | awk '$2 ~ /^D/ {print $1}'); do echo "== $p $(cat /proc/$p/comm)"; sudo -n cat /proc/$p/stack; done >> $L/stop.txt 2>&1
sudo -n dmesg | tail -n 150 >> $L/stop.txt; sync -f $L/stop.txt; wc -l $L/stop.txt
```

   Then the lock-free state read with `G=stop`, the disk check, and `cd $L/bin && sudo -n bash ./hr-bench.sh store stop`.
2. **The pool is `ONLINE` or `DEGRADED`, or there is no pool yet**, and a second `ps -eLo pid,tid,stat,comm,wchan:32 | grep -E ' D'` 60 s later shows no `zpool`, `txg_sync`, `zvol` or `z_` thread in D state: if the driver runs, wait for it to end (`STOP:` in driver.log; at most 6 minutes), then step 9 (the report data so far), then step 10 from its `teardown`.
3. **Otherwise** (`SUSPENDED`, an unreadable state, D-state threads that stay, or `teardown` hung after 5 minutes): no `zpool` command and no `teardown`. Run step 10's `dmesg` line (into `$L/kmsg.txt`) and `sync -f $L/kmsg.txt`, then reboot at once and forced, since a graceful one can hang on the suspended pool: `sudo -n systemctl reboot -ff` (the third pre-approved reboot, to clear a suspended pool; it lands on the default entry, Debian, and replaces step 10's). After it, step 10's checks after the boot, then the report.

## Steps

### 0. State, on Debian 6.12 (T0 = when you start this step)

```
N=1; echo "T0=$(date +%s)"; date -u; hostname; uname -r; cat /proc/cmdline; nproc; grep -m1 'model name' /proc/cpuinfo; free -m; df -h / /var/tmp; uptime -s; swapon --show
lsmod | grep -E '^(zfs|spl|ublk_drv|null_blk) '; ls -l /dev/zfs /dev/ublk-control 2>&1; ls /dev/ublkb* /dev/ublkc* 2>&1; losetup -a; ls -d /var/tmp/task-1129-hra7-n$N /var/log/task-1129-hra7-n$N 2>&1
ls -d /var/tmp/hra-trees /var/log/task-1121-hra6 /var/log/task-1122-hrig3 /var/log/task-1129-hra7-n1 2>&1; ls /var/tmp/hra-trees 2>&1; cut -d' ' -f1-3,6-9 /var/tmp/hra-trees/*.stamp 2>&1
grep -E 'CONFIG_BLK_DEV_UBLK|CONFIG_BLK_WBT=|CONFIG_BLK_WBT_MQ|CONFIG_IO_URING=|CONFIG_PSI=' /boot/config-7.0.14-25-pve
ls -d /usr/src/linux-headers-7.0.14-25-pve /lib/modules/7.0.14-25-pve/kernel/drivers/block/ublk_drv.ko* 2>&1; grep -c "7.0.14-25-pve" /boot/grub/grub.cfg; sudo -n grub-editenv list; grep -E '^GRUB_(DEFAULT|SAVEDEFAULT)=' /etc/default/grub
command -v python3 git make gcc modinfo; python3 --version; gcc --version | head -1; git --version; ls /usr/include/linux/io_uring.h; pgrep -a -x zed || echo NO-ZED
ps -eo pid=,comm= | grep -wE 'fio|make|cc1|ztest|zfs-tests.sh|zloop.sh|configure|bpftrace|hddsim|apt|apt-get|dpkg|unattended-upgr'
ls -l /etc/zfs/zpool.cache 2>&1
```

Stop and report, changing nothing, if: `uname -r` does not start with `6.12.`; a zfs, spl, ublk_drv or null_blk module is loaded, `/dev/zfs` or a `/dev/ublk*` exists; `losetup -a` is not empty; `$T` or `$L` exists; less than 6000 MB available; /var/tmp has less than 10 GiB free (night 1) or 5 GiB (night 2); /proc/cmdline holds `slub_debug`, `kasan`, `kmemleak`, `page_poison`, `init_on_free` or `init_on_alloc=1`; `/boot/config-7.0.14-25-pve` lacks `CONFIG_BLK_DEV_UBLK=m` or `=y`, or `CONFIG_BLK_WBT` or `CONFIG_PSI`; the 7.0 headers or the 7.0 `ublk_drv` module are missing; no grub entry names 7.0.14-25-pve; `grub-editenv list` shows a `next_entry`; python3 is older than 3.8; a build, test or load runs. An `apt`, `apt-get`, `dpkg` or `unattended-upgr` process: wait, polling every 2 minutes, up to 30 minutes, then go on and say so; still running after 30 minutes: stop and report.
Expected on night 1: `/var/tmp/hra-trees` absent (TASK-1121-HRA6's step 10 removed it; if present, list it and go on: step 2 checks what it holds); `/var/log/task-1121-hra6` and `/var/log/task-1122-hrig3` present. On night 2: `/var/tmp/hra-trees` with the stamps of R, P, RQ and PQ, and `/var/log/task-1129-hra7-n1` present; a missing one is a stop.
Note, without stopping: swap, zed (do not start or stop it), the GRUB lines. `/etc/zfs/zpool.cache`: absent is expected; size 0: `N=1; L=/var/log/task-1129-hra7-n$N; sudo -n mkdir -p $L && sudo -n mv /etc/zfs/zpool.cache $L/zpool.cache.step0` and say so; size above 0: stop and report its `ls -l`, load nothing.

```
N=1; L=/var/log/task-1129-hra7-n$N; T=/var/tmp/task-1129-hra7-n$N; R=/var/tmp/hra-trees
sudo -n mkdir -p $T $L/bin $R && sudo -n chown "$(id -un)" $T $L $L/bin $R && ls -ld $T $L $L/bin $R
```

**Night 1 only**, read-only, for the record (a file missing is a finding, not a stop): HRA6's verdict lines (C6 among them, see "Why"), HRIG3's verdict, and the stores of HRA6's pass during its P1I run and at its end.

```
H6=/var/log/task-1121-hra6
sed -n '/^## Verdicts/,$p' $H6/arms.md
grep -h 'VERDICT' /var/log/task-1122-hrig3/report.md | head -3
t0=$(awk '$1 == "time" {print int($2)}' $H6/raw/A6/P1I/snap0.txt); t1=$(awk '$1 == "time" {print int($2)}' $H6/raw/A6/P1I/snap1.txt); echo "A6 P1I window $t0 $t1"
for i in 70 71 72 73 74; do awk -v a=$((t0 - 90)) -v b=$((t1 + 5)) -v d=$i '/^S / && $3 >= a && $3 <= b {for (k = 6; k < NF; k++) {if ($k == "store_kib") s = $(k + 1); if ($k == "runs") r = $(k + 1); if ($k == "full") f = $(k + 1)} if (n++ == 0) {s0 = s; r0 = r; f0 = f}} END {printf "ublkb%s A6 P1I: store_kib %s -> %s, runs %s -> %s, full %s -> %s\n", d, s0, s, r0, r, f0, f}' $H6/dev/$i.stats; grep '^S ' $H6/dev/$i.stats | tail -n 1 | awk -v d=$i '{for (k = 6; k < NF; k++) if ($k ~ /^(full|runs|store_kib)$/) v[$k] = $(k + 1)} END {printf "ublkb%s A6 end: full %s runs %s store_kib %s\n", d, v["full"], v["runs"], v["store_kib"]}'; done
```

Expected: sixteen verdict lines, C1 to C16 (quote all; C6's in your step 6 note); the line `TASK-1122-HRIG3 VERDICT: NOT CALIBRATED g7-50mbs: P1; closest: grid/G7.conf ...`; a window and ten store lines (what one P1I run left in the stores without a trim, and what was left at the end of the pass).

### 1. Kit v2.3, fetched by commit from the fork

```
N=1; L=/var/log/task-1129-hra7-n$N; T=/var/tmp/task-1129-hra7-n$N
cd $L/bin && git init -q . && git fetch -q --depth 1 https://github.com/tigerblue77/zfs 7c8d6894547240640498b7e1392428213496c729
test "$(git rev-parse FETCH_HEAD)" = 7c8d6894547240640498b7e1392428213496c729 && echo kit commit OK
test "$(git rev-parse 'FETCH_HEAD^{tree}')" = 17de156b8338f69a5982d490f58cebca75e59884 && echo kit tree OK
test "$(git cat-file -p FETCH_HEAD | grep -c '^parent')" = 0 && echo kit parent OK
git checkout -q FETCH_HEAD && git ls-files -s | awk '{print $1, $4}'
printf '%s  %s\n' \
    0d6eed42240207869fcd26b5efb7d4979933518926fb9ad6463b05a5132d87c1 arms.txt \
    f79f57a7cec57a602c0c71acad38f1803af1d63ed0a1558c5ca91429142f056b grid/G1.conf \
    eec8a376ff13d234b3c14935f0ec4e25242c4cb4d7ceea5f9509f014daf42256 grid/G2.conf \
    bb601f6e7c4ead34391e2e8d55ffa8a210b250fc298243ce39cd2349bebd537f grid/G3.conf \
    d879b967ac50153f9b52f5ef5cbe6bcc44beb0154c4a173820e35c8084ce0b93 grid/G4.conf \
    0b721c92bb9fc53f4cc257a1a2f2ac591e0c48871c1e06310c31efabd340ad4b grid/G5.conf \
    3ee3cb3731b5323064c03ea239185fa63ad3a157ba2d7a1a185796b39147285b grid/G6.conf \
    538b4c3b879d8e69b0c9a7b3e6d8f2fe2bb3d6337c9b5fa7ba3625ddb12af7b8 grid/G7.conf \
    fa7ec5a6b920725373c83e78321824294366859058633fa35a892fc213dfb875 grid/G8.conf \
    ba2267bacf0bf60dc531c2d0431633737017553b17a761fbdfd08844a856b251 grid/fast.conf \
    a9235bd0d22c7d6c575b324d7a8d11bde7687b8f8f4bbbe9b3422980d14d0003 hddsim.c \
    97c67035028bf82c2f18480c5b13839f871b53560b5cb7f81d966019c357550d hr-bench.sh \
    b259d0f15f7df96326179564088e6f80433c501eca9723d69770f20e2ce44669 hr-load.py \
    c42722ddcf30e9116973187be951a669d1b7199c82fe30947593184806829c7f hr-report.py \
    f6df70024895b41f9ddff492ed127e6e2a60d69d0301f6c53f8737535b11aa46 hr-sample.py \
    492d6b8aef2f17941c9b569cbc34576916b75ecf89c881e3550364b87296e8fc hr-trees.sh \
    b9e80d514452154be77af2246c5f2ae9343e94f6d3dac68ed8a66fd7e6db1cdc patches/p3w-244/0001-vdev_disk-keep-blk-wbt-off-sync-writes-and-flushes.patch \
    72e52afa7b42f2ba8568111e7ef1a8c048a38e2d522a192043dc31de8c1fb5af patches/p3w-244/0002-vdev_disk-add-zfs_vdev_disk_sync_writes.patch \
    298eb484a36e3570f495f927f8bf0d4811382cd9e5b97664e17562d9f68781a2 patches/p3w-244/0003-vdev_queue-add-zfs_vdev_queue_window-capping-active-.patch \
    5b54875c268b72d913be43074f192c3f4b6ec43a09af2948f3a8dedd8b9297cc patches/p3w-244/0004-vdev_queue-adjust-zfs_vdev_queue_window-to-read-late.patch \
    c41836711d2aac9d4dd734e4101c85df87ded0f920443a49a842124273785ebe patches/p3w-244/0005-vdev_queue-trace-the-window-of-zfs_vdev_queue_window.patch \
    e5a2957ab1c02c544fea28c33af277cba6ba3442e875c0214113685e1f60d0a5 patches/p3w-244/0006-vdev_disk-2.4-test-backport-zfs_vdev_disk_sync_write.patch \
    69915cc83e61254f1ac9e663a71cdeda947a7e1ebc3f9ad21dd2d660bf03d48b patches/pr1-rt/0001-vdev_disk-add-zfs_vdev_disk_rt_mask.patch \
    f62b946632a92b2dc58c21ce9809c4df5892d5ef290da1046ffef6c0e5a80504 patches/pr1-rt/0002-RIG-ONLY-carry-the-real-time-class-to-ublk-as-REQ_ME.patch \
    5b00170ec7d4e69b6e226d752a3ad1038a4c7930ecc44e44d1bfce0e229472df patches/r244-rt/0001-vdev_disk-add-zfs_vdev_disk_rt_mask.patch \
    87a68f49a3ea7e54cbf56cd9583f20d618627cbe3cad5ca0c9c2bd98805df095 patches/r244-rt/0002-RIG-ONLY-carry-the-real-time-class-to-ublk-as-REQ_ME.patch \
    af70420a67976739284ef7657a724363bd4e7e533313849fefef96d65f740d3b plan.txt > $T/kit.sha256
sha256sum -c $T/kit.sha256 && rm $T/kit.sha256
bash -n hr-bench.sh && bash -n hr-trees.sh && echo syntax-ok; git status --porcelain | wc -l; ls -l hr-bench.sh hr-trees.sh
awk '$1 !~ /^#/' arms.txt | wc -l; awk '$1 ~ /^B[1-6]$/ {print $1, NF - 1}' plan.txt | tr '\n' ' '; echo
cp grid/G7.conf $L/best.conf && echo "538b4c3b879d8e69b0c9a7b3e6d8f2fe2bb3d6337c9b5fa7ba3625ddb12af7b8  $L/best.conf" | sha256sum -c
echo '-' > $L/best.guest && cat $L/best.guest
```

Expected: the three `OK` lines; 27 entries, all `100644` but `100755 hr-bench.sh` and `100755 hr-trees.sh` (HRA6's file list); 27 `OK` from `sha256sum -c`; `syntax-ok`; 0; `-rwxr-xr-x` twice; `30`; `B1 30 B2 30 B3 30 B4 30 B5 30 B6 30`; `best.conf: OK`; `-`.

### 2. Trees, on 6.12

```
N=1; L=/var/log/task-1129-hra7-n$N; R=/var/tmp/hra-trees
cd $L/bin && bash ./hr-trees.sh fetch $R > $L/trees-fetch.txt 2>&1; echo rc=$?; grep -c ' OK$' $L/trees-fetch.txt; grep -v ' OK$' $L/trees-fetch.txt
cd $L/bin && setsid nohup bash -c './hr-trees.sh build '$R' /usr/src/linux-headers-7.0.14-25-pve; echo "build rc=$?"; echo build-done' > $L/build.log 2>&1 < /dev/null &
```

Expected: rc=0, 19 `OK` lines and nothing else (night 2: the same, the trees checked again, not made again). Poll `cat $L/build.log` until `build-done`: night 1 four builds, `R build rc=0 ...`, `P ...`, `RQ ...`, `PQ ...` (about 15 min each), then `build rc=0`; night 2 four `<name> built before OK`, then `build rc=0`. On a failed build, quote `grep -nE 'error:|Error [0-9]' $R/build-<name>.log | head -20` and stop. Then:

```
N=1; L=/var/log/task-1129-hra7-n$N; R=/var/tmp/hra-trees
cd $L/bin && bash ./hr-trees.sh check $R > $L/trees-check.txt 2>&1; echo rc=$?; grep -v ' OK$' $L/trees-check.txt
for n in R P RQ PQ; do echo "$n: $(modinfo -p $R/$n/module/zfs.ko | grep -oE '^(zfs_vdev_disk_sync_writes|zfs_vdev_disk_rt_mask|zfs_immediate_write_sz|zfs_vdev_queue_age_ms|zfs_vdev_queue_window):' | tr -d : | sort | tr '\n' ' ')"; done
grep -h 'warning:' $R/build-*.log | grep -E 'vdev_disk\.c|vdev_queue\.c|zil\.c|zio\.h' | sort -u | head
sha256sum $R/R.stamp $R/P.stamp $R/RQ.stamp $R/PQ.stamp > $L/stamps.txt; [ $N = 2 ] && sha256sum -c /var/log/task-1129-hra7-n1/stamps.txt
```

Expected: rc=0; four lines `<name> <name> commit ... tree ... srcversion ... vermagic 7.0.14-25-pve kdir /usr/src/linux-headers-7.0.14-25-pve` (R, P, RQ, PQ), all srcversions different (the program checks); `R: zfs_immediate_write_sz`, `P: zfs_immediate_write_sz zfs_vdev_disk_sync_writes`, `RQ: zfs_immediate_write_sz zfs_vdev_disk_rt_mask`, `PQ: zfs_immediate_write_sz zfs_vdev_disk_rt_mask zfs_vdev_disk_sync_writes`; quote any warning in those files; night 2: four `OK` (the trees night 1 measured with).

### 3. Boot 7.0.14-25-pve once (pre-approved reboot 1 of 2)

As TASK-1121-HRA6's step 3: write `$L/RESUME.md` ("TASK-1129-HRA7 night N: steps 0-2 done, continue at step 3 after the boot"), boot 7.0.14-25-pve once with `grub-reboot` and the menu entry K35 used (Debian stays the default), and resume by your own arrangement. Before the reboot, quote `sudo -n grub-editenv list` (it must now show that `next_entry`). After the boot: `uname -r` is `7.0.14-25-pve`, `sudo -n grub-editenv list` shows no `next_entry`, `cat /proc/cmdline` (same stop list as step 0), `lsmod | grep -E '^(zfs|spl|ublk_drv) '` empty, `ls -l /etc/zfs/zpool.cache` (as step 0), `free -m`, `swapon --show`, `ls -d /sys/kernel/debug/block`. Do not change swap, sysctls or GRUB's configuration. If the VM comes back on another kernel: stop, no further reboot, quote `uname -r`, `sudo -n grub-editenv list`, the GRUB lines and the `grub-reboot` command you ran.

### 4. Disks and the model, offline (about 3 min, functional)

```
N=1; L=/var/log/task-1129-hra7-n$N
cd $L/bin && setsid nohup sudo -n bash ./hr-bench.sh disks > $L/disks.nohup 2>&1 < /dev/null &
```

Poll `tail -n 2 $L/driver.log` until `disks done` or `STOP`. Then `gcc --version | head -1; grep 'hddsim built' $L/driver.log; cat $L/disks.nohup $L/setup-devices.txt $L/hddsim-build.txt; cat $L/dev/7*.out; ps -o pid,stat,ni,rss,comm -C hddsim`, the disk check, and:

```
N=1; L=/var/log/task-1129-hra7-n$N
cd $L/bin && sudo -n bash ./hr-bench.sh selftest; tail -n 1 $L/driver.log; sha256sum $L/selftest.txt $L/priotest.txt
test -r /var/log/task-1122-hrig3/selftest-G7.txt && { sed 1d $L/selftest.txt | diff - <(sed 1d /var/log/task-1122-hrig3/selftest-G7.txt) && echo selftest as calibrated; }
sed 1d $L/priotest.txt | sed -E 's/: read n [0-9]+ mean ([0-9.]+) p50 [0-9.]+ p99 ([0-9.]+) .*/: \1 \/ \2/'
grep -o 'discard_max_bytes [0-9]*' $L/setup-devices.txt | sort | uniq -c
```

Expected: `hddsim built: 0 warnings` and an empty `hddsim-build.txt`; five lines `hddsim 7N: /dev/ublkb7N ready pid ...`; five `hddsim` processes; `setup-devices.txt` with kernel 7.0.14-25-pve, the ublk_drv vermagic, `hddsim.c a9235bd0d22c7d6c575b324d7a8d11bde7687b8f8f4bbbe9b3422980d14d0003`, `best.conf 538b4c3b879d8e69b0c9a7b3e6d8f2fe2bb3d6337c9b5fa7ba3625ddb12af7b8 ... store_mb=512 ncq_prio=0`, `best.guest -`, R's srcversion from step 2, and for each disk `size_mib 16384 sched ... [none] rot 1 wbt_lat_usec 75000 write_cache write_back ... max_sectors_kb 1024 lbs 4096 iostats 1 discard_max_bytes 134217728` and a number after `wbt_debugfs` (if `-`: `sudo -n mount -t debugfs none /sys/kernel/debug`, say so, rerun nothing); `selftest done`; the sha256 `2cbbd8c6d57b89db7003514545198a9b72106d911ea8e506cf62ab63b93cbd04` (selftest) and `a2de6280d86ab288f37dc5d7ac367908c0d4dfa19f41015f63652bd304b06de3` (priotest), kit v2.2's on this VM; `selftest as calibrated`; the five priotest values `277.4 / 790.5`, `65.1 / 438.8`, `44.6 / 432.2`, `44.6 / 432.2`, `15.4 / 34.9` (G7's row); `5 discard_max_bytes 134217728`. A warning, a sha256 or a priotest value that differs, a disk without discards (`discard_max_bytes 0`) or a disk not as expected: `teardown`, stop and report.

### 5. Probe, pool, trim check, functional run, arms check, scrub (about 80 min, functional)

```
N=1; L=/var/log/task-1129-hra7-n$N
cd $L/bin && sudo -n bash ./hr-bench.sh probe; tail -n 1 $L/driver.log; cat $L/probe.txt
cd $L/bin && setsid nohup sudo -n bash ./hr-bench.sh pool > $L/pool.nohup 2>&1 < /dev/null &
```

Probe as HRA6's (a finding if off, not a stop, unless 3 ms or more above the model's QD1 mean). Poll `tail -n 2 $L/driver.log` until `pool done` or `STOP` (10 to 20 min). Then `cat $L/pool.nohup $L/setup-zpool-list.txt $L/setup-props.txt`, the disk check. Expected: size about 79.5G, cap 60 to 68 %, frag 20 to 45 % (else a finding), MemAvailable at least 2500 MiB; `full_pages` per disk below 50000.

**The trim check** (new in kit v2.3; the disks are fast after `pool`):

```
N=1; L=/var/log/task-1129-hra7-n$N
cd $L/bin && sudo -n bash ./hr-bench.sh store pool && sudo -n bash ./hr-bench.sh trim; tail -n 1 $L/driver.log; sudo -n bash ./hr-bench.sh store trim0
```

Expected: five store lines and MemAvailable, twice, with `err 0 rej 0`; between them the driver's line `trim: <s> s, live_max <KiB> KiB`; each disk's `live_kib` in `store-trim0.txt` at most its value in `store-pool.txt` (the trim drops only space the pool freed: the filler's holes), `store_kib` unchanged. Then the disk check and a scrub of everything the pool holds, on fast disks:

```
N=1; L=/var/log/task-1129-hra7-n$N; T=/var/tmp/task-1129-hra7-n$N; Z=$(cat $T/cur-tree)
date -u +%T; setsid nohup sudo -n $Z/zpool scrub -w hrp > $L/scrub1.nohup 2>&1 < /dev/null &
```

Poll every 2 minutes: the lock-free state with `G=scrub1` first (`SUSPENDED`: the stop path), then `N=1; T=/var/tmp/task-1129-hra7-n$N; Z=$(cat $T/cur-tree); sudo -n $Z/zpool status hrp | grep -A2 'scan:'`, until `scrub repaired`. Then `cat $L/scrub1.nohup; sudo -n $Z/zpool status -v hrp` (with `Z` set as above) and the disk check. Expected: `scrub repaired 0B in ... with 0 errors` (never timed on fast disks: a few minutes), every vdev `0 0 0`, `errors: No known data errors`, an empty `scrub1.nohup`. Any repaired byte, checksum error or data error is a stop (FAIL of the trim: a discard dropped a page the pool still held).

**The functional run**: arm P1I (every write copied into the ZIL), 10 s of ramp and 50 s measured, then a switch to R0, whose trim must give the run's log pages back:

```
N=1; L=/var/log/task-1129-hra7-n$N
cd $L/bin && setsid nohup sudo -n env RAMP=10 MEAS=50 bash ./hr-bench.sh point F P1I > $L/point-F.nohup 2>&1 < /dev/null &
```

Poll until `point F P1I done` or `STOP` (about 3 min). Then:

```
N=1; L=/var/log/task-1129-hra7-n$N
cd $L/bin && sudo -n bash ./hr-bench.sh store F
python3 -I $L/bin/hr-report.py calib $L/raw F > $L/calib-f.md; echo rc=$?; sed -n '/^## Criteria/,/^- F/p' $L/calib-f.md; tail -n 3 $L/raw/F/P1I/guest.txt; cat $L/raw/F/P1I/guest.err; head -14 $L/raw/F/P1I/arm.txt
cd $L/bin && sudo -n bash ./hr-bench.sh arm R0 $L/arm-trimcheck.txt; tail -n 1 $L/driver.log; sudo -n bash ./hr-bench.sh store F-trimmed
```

Then the disk check. **Stop and report** (after `teardown`) if: rc is not 0; the guest's `END` line is missing or there is an `ERROR` line; V1 fails on store errors; `models` is not `1`; the `zpool iostat` streams are empty; `arm.txt`'s `pool` line does not end with `cachefile none autotrim off` or its srcversion is not P's; a `guard:` line; a disk's `live_kib` in `store-F-trimmed.txt` above 220,000. Expected otherwise: `store-F.txt`'s `live_kib` above `store-trim0.txt`'s on every disk (the run's log copies; the size is a finding: about 25,000 KiB per disk for 60 s of load by HRAS's projection), and `store-F-trimmed.txt`'s within about 20,000 KiB of `store-trim0.txt`'s (more is a finding, not a stop, up to the driver's own 220,000); `store_kib` never above 300,000. Every other FAIL in calib-f.md is a finding (60 s is too short to judge).

**Every arm once, unmeasured** (each switch with its trim, then 256 MiB of library reads and 16 synchronous 64 KiB writes to the journal area, whose marks the disks count):

```
N=1; L=/var/log/task-1129-hra7-n$N
cd $L/bin && setsid nohup sudo -n bash ./hr-bench.sh armcheck > $L/armcheck.nohup 2>&1 < /dev/null &
```

Poll until `armcheck done` or `STOP` (about 40 min). Then `cat $L/armcheck.txt; grep -h '^switch\|^trim' $L/armcheck/*.txt | awk '$1 == "switch" {s += $2; n++} $1 == "trim" {t += $2; m++} END {printf "mean switch %.1f s over %d, mean trim %.1f s over %d\n", s / n, n, t / m, m}'`, then the disk check. Expected: 30 lines, each `ok`, its srcversion the stamp's of its tree, `5 wbt_lat_usec 75000;` (`0` on the 15 W arms), `5 ncq_prio=K;` with the arm's K, its parameters as in `arms.txt`, `rt_mask` and `sync_writes` as loaded; marked reads above 0 on the 18 arms QR2*, PQR2* and PQ32* and 0 elsewhere; marked writes above 0 on the 6 PQ32* arms only. A `FAIL` stops the driver: `teardown`, report. The mean switch is a finding (HRA's switch took about 40 s; the trim adds to it): above 120 s, say that fewer than three passes may fit a night.

**The second scrub**, on fast disks, after 30 switches and their trims:

```
N=1; L=/var/log/task-1129-hra7-n$N; T=/var/tmp/task-1129-hra7-n$N
cd $L/bin && sudo -n bash ./hr-bench.sh fast; Z=$(cat $T/cur-tree); date -u +%T; setsid nohup sudo -n $Z/zpool scrub -w hrp > $L/scrub2.nohup 2>&1 < /dev/null &
```

Poll and check as the first scrub (`G=scrub2`, `scrub2.nohup`); expected the same; then `cd $L/bin && sudo -n bash ./hr-bench.sh store prep-end` and the disk check. Any repaired byte or error: stop.

### 6. Note to main, then wait for GO

Steps 7 and 8 must run alone on the host, on a quiet VM. End your turn with the interim results (step 0's kernel lines and, night 1, the HRA6 verdict lines (C6 first), HRIG3's verdict and the HRA6 store lines; the trees' check lines and their modinfo lines; the build times; the selftest and priotest sha256 and lines, `selftest as calibrated`; `setup-devices.txt`; the probe; `setup-zpool-list.txt`'s last lines; the store files `pool`, `trim0`, `F`, `F-trimmed` and `prep-end`; both scrub lines; calib-f.md's criteria; `armcheck.txt` and the mean switch and trim) and, as the very last line, exactly:

`TASK-1129-HRA7 N1 READY-TO-MEASURE (passes of about 2 h 30 each, alone on the host, as many as end by 06:35Z). Waiting for GO.`

(night 2: `N2` in place of `N1`). No scheduled resumption of yours may be pending when you end that turn. Then do nothing until main writes. Go on to step 7 only on a message from main that contains `GO TASK-1129-HRA7 N1` (night 2: `N2`), followed by the passes to run, in order (night 1: `B1 B2 B3 B4 B5 B6`; night 2: the passes night 1 did not run, and `B7`, `B8` only if main names them); note the time of GO and the passes. On `HOLD`, keep waiting. On `ABORT TASK-1129-HRA7`, go to step 10 without running anything. Nothing runs while you wait (pool imported and idle, disks fast).

### 7. Quiet check (about 1 min)

```
N=1; L=/var/log/task-1129-hra7-n$N
date +%s > $L/go.txt; date -u; cd $L/bin && sudo -n bash ./hr-bench.sh quiet 60; tail -1 $L/driver.log
```

If steal is above 2 % or load1 above 2 at the end of the quiet check, wait 2 minutes, run it once more, and go on either way, saying so.

### 8. The night chain (about 2 h 30 a pass, until 06:35Z at the latest)

The deadline (06:35:00 UTC of the morning after GO):

```
N=1; L=/var/log/task-1129-hra7-n$N
DL=$(date -u -d "$(date -u -d '+11 hours' +%F)T06:35:00Z" +%s); echo $DL > $L/deadline.txt; date -u -d @$DL; echo "$(( (DL - $(date +%s)) / 60 )) min from now"
```

Expected: 06:35:00 UTC of the morning after GO, between 0 and 670 minutes from now; otherwise start nothing and report. Then the chain, with `PASSES` the passes GO named, in order (night 1 `B1 B2 B3 B4 B5 B6`):

```
N=1; L=/var/log/task-1129-hra7-n$N; PASSES="B1 B2 B3 B4 B5 B6"; DL=$(cat $L/deadline.txt)
cd $L/bin && setsid nohup sudo -n bash -c './hr-bench.sh night '$DL' '"$PASSES"'; echo chain-done' > $L/chain.nohup 2>&1 < /dev/null &
```

Poll every 10 to 15 minutes: `tail -n 3 $L/driver.log; grep -cE 'point B[0-9]+ .* done' $L/driver.log; grep -E 'STOP|guard:|dropped|not begun' $L/driver.log`, then the disk check (its expected output, or the stop path). After each `pass <P> done`, also the largest live stores after the pass's trims (with `P` set to that pass):

```
N=1; L=/var/log/task-1129-hra7-n$N; P=B1
grep -h '^store ublkb' $L/raw/$P/*/arm.txt | awk '{print $2, $10, $8}' | sort -k2 -n | tail -n 3
```

(disk, `live_kib`, `store_kib`; expected below 220,000 and 460,000). When `chain-done` is in `chain.nohup` (after `night done`), write in your chat the line `TASK-1129-HRA7 N1 MEASURED <UTC time>: the runs are over, the host is free.` (night 2: `N2`) and go on without waiting.

### 9. Report data

```
N=1; L=/var/log/task-1129-hra7-n$N
grep -E 'night|pass B|point B|point WB|dropped|not begun|guard:|STOP' $L/driver.log
python3 -I $L/bin/hr-report.py arms7 $(ls -d /var/log/task-1129-hra7-n1 /var/log/task-1129-hra7-n2 2>/dev/null) > $L/arms7.md; echo rc=$?
sed -n '/^## Runs/,/^## Per arm/p' $L/arms7.md | grep -c '| yes |'; grep '| no |' $L/arms7.md; sed -n '/^## Verdicts/,$p' $L/arms7.md
awk '$1 !~ /^W/ {s += $3; n++} END {printf "points %d, mean %.0f s\n", n, s / n}' /var/tmp/task-1129-hra7-n$N/durations
```

Expected: rc 0; 30 valid runs per pass run tonight (fewer if the time rule dropped some), and on night 2 every run of night 1 counted as its report said. A run that is not valid is a finding: quote its line. On night 1 the verdicts are interim (three pairs: no difference can be shown); night 2's are final.

### 10. Teardown, back to Debian, end

Run the disk check, then:

```
N=1; L=/var/log/task-1129-hra7-n$N; cd $L/bin
sudo -n bash ./hr-bench.sh teardown; tail -2 $L/driver.log
lsmod | grep -E '^(zfs|spl|ublk_drv) '; ls /dev/ublk* 2>&1; ps -C hddsim -o pid= | wc -l; tail -n 1 $L/dev/7*.stats
sudo -n dmesg | sed -n "/$(basename $L): start/,\$p" > $L/kmsg.txt; grep -E 'BUG|WARNING|hung_task|blocked for more than|VERIFY|PANIC|Call Trace|Oops|ublk|suspended' $L/kmsg.txt | tail -40
cd / && sudo -n tar -czf $L/raw.tar.gz -C $L $(cd $L && ls -d raw dev armcheck 2>/dev/null) && sudo -n rm -rf /var/tmp/task-1129-hra7-n$N
[ $N = 2 ] && sudo -n rm -rf /var/tmp/hra-trees
sudo -n fstrim -av && df -h /var/tmp
ls -l /etc/zfs/zpool.cache 2>&1
```

Expected: the `teardown done` line naming no module and no device; no module loaded, no `/dev/ublk*`, 0 `hddsim` processes, each stats file ending with `I ... hddsim 7N stopped (stop 0 del 0 io_err 0)`, no kernel line but `ublk` lines (quote every line, with the step it happened in). `teardown` not returned after 5 minutes: the stop path's case 3. `/etc/zfs/zpool.cache`: size 0: `sudo -n mv /etc/zfs/zpool.cache $L/zpool.cache.end`; above 0: report it and leave it.
Keep `/var/log/task-1129-hra7-n$N` (with `raw.tar.gz`), and every earlier HRA directory as it is. Night 1 keeps `/var/tmp/hra-trees` for night 2; night 2 removes it.
Then boot back into the default entry, Debian 6.12, by a plain reboot (`sudo -n systemctl reboot`, pre-approved reboot 2 of 2), resuming by your own arrangement; then `uname -r` (step 0's), `sudo -n grub-editenv list` (no `next_entry`), `lsmod | grep -E '^(zfs|spl|ublk_drv) '` (empty), `sudo -n fstrim -av`, `df -h / /var/tmp`, and send the report.

## Stop conditions (all in one place)

Step 0's list; a fetch failing twice; any commit, tree, tag, parent, file list, mode or hash that differs, or a `FAIL` from `hr-trees.sh`; a failed build; selftest or priotest other than expected, hddsim warnings, a disk without discards; a disk not as expected after `disks`; step 5's stop lists (the trim check, either scrub, the functional run, an `armcheck` FAIL); a driver `STOP:` or a `guard:` line; a pool this task did not create; a disk check other than expected; a state other than `ONLINE`; a hang; any `VERIFY`, `PANIC`, `BUG:`, `Oops`, `Call Trace`, `WARNING` or hung task in the kernel log; an OOM kill; more time before the READY line than the header's maximum (finish the current step, then step 10, and say what did not run). Every stop after step 3 goes through the stop path. A run that is not valid, an arm or a pass dropped by the time rule, the trim's duration, the stores' sizes within the driver's limits, or any verdict is a finding, not a stop.

## Report

`/var/log/task-1129-hra7-n<N>/report.md`, and the same text as your final message:

1. **Answers first**, each with the figures it rests on, quoted from arms7.md (recompute nothing by eye):
   a. **The decision against R0** (arms7.md's "Decision against R0" table and its `WINNERS` line), with the pairs each rests on; on night 1 say that it is interim (three pairs).
   b. **Against the parents**: the 65 verdict lines of "Verdicts" after the `WINNERS` line, grouped by the lever the step adds (blk-wbt off, S, I, NCQ level 2, rt_mask 3, PR1).
   c. **The bases against HRA6**: R0, QR2, P1I (and R0W, P1, P1W) per arm medians of fsync p99, fsync p50 and read p99 beside HRA6's medians (section "Why"), and whether each base's direction against R0 is HRA6's.
   d. **Per arm**, from "Per arm": guest fsync p50, p99 and max, read p99, syncq_wait w p99, disk_wait r p99, disk busy, txg sync mean, `z_wr_int` in blk-wbt, guest MB/s, and the trim seconds and the largest live store.
   e. **This night's passes and runs**: the `night` and `pass` lines of driver.log (begun, done, not begun and why), each run's line of "Runs" (valid or why not), the warm-ups, what the time rule dropped, the mean point duration; which passes remain for night 2 (night 1), or whether six passes are complete (night 2).
   f. **NCQ priority on the disks**: marked reads and writes per second per arm, with armcheck's lines.
   g. **Emulation health and the stores**: per run the lateness and the discards in the window (0 expected); every disk check; the store files of step 5; per pass the largest live store after a trim and the largest `store_kib`; the lowest MemAvailable before a run (layout.txt's `memavail`); any `guard:` line.
   h. **Noise**: the quiet check; per run the steal and load1; any run with steal above 1 %; the time of GO.
2. arms7.md whole, then calib-f.md's "Criteria" table and armcheck.txt.
3. Setup: kernel (both boots), /proc/cmdline, CPUs, RAM, swap, the kernel config lines, kit checks and file hashes, `best.conf`'s name and sha256, trees-fetch.txt's non-OK lines (none expected), trees-check.txt, the modinfo lines, build times (from build.log), `stamps.txt`, the selftest and priotest lines, setup-devices.txt, the probe, setup-zpool-list.txt, setup-props.txt; night 1: step 0's HRA6 and HRIG3 lines; per run its start and end time (driver.log); the measured time from GO to the end of step 8, and the time on the VM without the wait.
4. dmesg findings, deviations, what could not be run, end state (modules, devices, processes, `fstrim -av`, `df -h /var/tmp`), what happened to `/etc/zfs/zpool.cache` at steps 0, 3 and 10, the reboots with their UTC times and how you resumed, then End.
