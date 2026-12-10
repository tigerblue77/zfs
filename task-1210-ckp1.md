TASK-1210-CKP1 (from the coordinator session "main"): functional, about 90 minutes; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1210-ckp1/report.md and the same text as your final message, last line `TASK-1210-CKP1 DONE`.

Question: openzfs/zfs PR #19933 (head `78f30639e875e339c4659d57357996742f038b60`) runs the livelist-deletion sync tasks with ZFS_SPACE_CHECK_NONE, skips livelist deletion while `spa_suspend_async_destroy()` is true (pool has a checkpoint and less than a quarter of the slop space is free), wakes the livelist-delete thread from `dsl_scan_sync()` once that is over, and makes `dsl_scan_active()` return false while async destroy is suspended, so that the txg sync thread stops syncing back to back. Its own test has no checkpoint. We want to see what happens WITH a checkpoint:
- L (PR only): a clone's livelist is being deleted when the pool becomes "suspended"; deletion must stop without a panic, the sync thread must idle, and deletion must resume and finish when the space comes back (L1) or when the checkpoint is discarded (L2).
- B (master and PR): a filesystem's async destroy (bptree) is pending when the pool becomes "suspended"; on master we expect txgs back to back, on the PR an idle sync thread; both must finish once suspension ends.

"Suspended" is produced by lowering `spa_slop_shift` from 5 to 1 on a nearly full checkpointed pool: slop goes from 128 MiB to about half the pool, so a quarter of it exceeds the free space. This is a test device, not a claim about real pools.

**Time limit:** the report must be your final message within 120 minutes of the start of step 0, whatever happened; say what was not run.

## Sources and builds

1. A fresh full clone of `https://github.com/openzfs/zfs` under /var/tmp/task-1210-ckp1/zfs; `git fetch origin pull/19933/head`: FETCH_HEAD must be `78f30639e875e339c4659d57357996742f038b60`; `git rev-parse origin/master` is reported (expected `4e3962914905b4cc94649c454df919c3191b6402`; if different, use 4e39629149 anyway).
2. Two git worktrees:
   - M = `4e3962914905b4cc94649c454df919c3191b6402`, detached.
   - P = the same commit, detached, then `git diff 47d0a322063639ed85aebce0ca8dc3af2605a75d 78f30639e875e339c4659d57357996742f038b60 -- module/ > /var/tmp/task-1210-ckp1/pr.diff` (sha256 must be `a3c25cefc4cac2d77b8e9b967b2df857776304c65771cffa007b60454e6c62d1`; stop and report if not), `git apply` it, then `git checkout 78f30639e875e339c4659d57357996742f038b60 -- tests/zfs-tests/tests/functional/cli_root/zfs_destroy/zfs_destroy_clone_livelist_enospc.ksh`. `git status --short` must list only module/zfs/dsl_scan.c, module/zfs/spa.c and that test.
3. In each tree `./autogen.sh && ./configure --enable-debug && make -j4` (both in parallel is fine). rc 0 each; report warnings outside objtool notes.

## Common setup (fresh for every run below)

- Load the tree's module with its own `scripts/zfs.sh` (unload the other tree's with its own `scripts/zfs.sh -u` first); report srcversion of built and loaded zfs.ko once per load.
- Parameters via /sys/module/zfs/parameters: `zfs_dbgmsg_enable=1`, `zfs_livelist_max_entries=8`, `zfs_livelist_min_percent_shared=-1`; report `zfs_txg_timeout`, `spa_slop_shift` (must be 5) and `zfs_async_block_max_blocks` at load.
- Pool: `truncate -s 2G /var/tmp/task-1210-ckp1/vdev` (new file each run), `zpool create -O compression=off ckp1pool /var/tmp/task-1210-ckp1/vdev`.
- "txg now" = first column of the last line of /proc/spl/kstat/zfs/ckp1pool/txgs. "sync CPU" = cumulative CPU time of the `txg_sync` kernel thread (only one pool exists): `ps -eLo comm,time | awk '$1=="txg_sync"'`.
- Filler: `zfs create ckp1pool/fill`; A = `zfs get -Hp -o value available ckp1pool`; `dd if=/dev/zero of=/ckp1pool/fill/f bs=1M count=$(( (A - 32*1024*1024) / 1048576 ))`; `zpool sync ckp1pool`. Report A and `zpool list -p -o size,alloc,free,ckpoint ckp1pool` after it.
- Observation window W (30 s, starting 5 s after the trigger): txg now at start and end, sync CPU at start and end, and the specific counters named in each scenario at start and end; `timeout 20 zpool wait -t free ckp1pool` run once inside W (rc 124 = still waiting).
- After each run: restore `spa_slop_shift=5` and `zfs_async_block_max_blocks` to its load value if not already, `zpool checkpoint -d -w ckp1pool` if a checkpoint remains, `zpool export ckp1pool`, `zpool import -d /var/tmp/task-1210-ckp1 ckp1pool`, `zpool scrub -w ckp1pool`, report `zpool status -v ckp1pool` errors line, `zpool destroy ckp1pool`, `rm` the vdev file.

## L. Livelist with a checkpoint (P only; L1 then L2)

1. `zfs create ckp1pool/fs`; a 5 MiB file in it; `zfs snapshot ckp1pool/fs@snap`; `zfs clone -o recordsize=4k ckp1pool/fs@snap ckp1pool/clone`; write 3000 files of 32 KiB each from /dev/urandom into /ckp1pool/clone; `zpool sync ckp1pool`. `zdb -vvvvv ckp1pool/clone | grep -c Livelist` must be at least 1 (report it); stop scenario L if 0.
2. Filler (above). Then `zpool checkpoint ckp1pool`.
3. `echo 0 > /proc/spl/kstat/zfs/dbgmsg`. Trigger: `zfs destroy ckp1pool/clone && echo 1 > /sys/module/zfs/parameters/spa_slop_shift` in one command line. Report the destroy rc.
4. Window W. Counters: number of "deleting sublist" lines in /proc/spl/kstat/zfs/dbgmsg, last "remaining" value, `zpool get -H -o value feature@livelist ckp1pool`. If the "deleting sublist" count grows during W, suspension did not take effect: report `zfs get -Hp available ckp1pool`, `zpool list -p -o size,alloc,free,ckpoint ckp1pool`, stop L, go to B.
5. Resume: L1 = `echo 5 > /sys/module/zfs/parameters/spa_slop_shift`; L2 = `zpool checkpoint -d -w ckp1pool` (spa_slop_shift stays 1 until step 6). Then `time timeout 600 zpool wait -t free ckp1pool`: report rc and seconds, the dbgmsg "deletion of livelist ... completed" line, feature@livelist (expected `enabled`), `zdb -vvvvv ckp1pool | grep -c Livelist` (expected 0).
6. Cleanup of the run (above).

## B. Async destroy (bptree) with a checkpoint (M, then P; one run each)

1. `zfs create -o recordsize=4k ckp1pool/big`; `dd if=/dev/urandom of=/ckp1pool/big/f bs=1M count=128`; `zpool sync ckp1pool`.
2. Filler (above). Then `zpool checkpoint ckp1pool`. `echo 1 > /sys/module/zfs/parameters/zfs_async_block_max_blocks`.
3. Trigger: `zfs destroy ckp1pool/big && echo 1 > /sys/module/zfs/parameters/spa_slop_shift` in one command line. Report the destroy rc.
4. Window W. Counters: `zpool get -Hp -o value freeing ckp1pool`, `zpool get -H -o value feature@async_destroy ckp1pool`. Also note whether `freeing` dropped during W (it must not if suspended).
5. Resume: restore `zfs_async_block_max_blocks` to its load value, then `echo 5 > .../spa_slop_shift`; `time timeout 900 zpool wait -t free ckp1pool`: rc and seconds; `freeing` (expected 0) and feature@async_destroy (expected `enabled`).
6. Cleanup of the run.

## T. ZTS on P

As zts (`env -u DISKS`, tree writable by zts): `scripts/zfs-tests.sh -t <full path of zfs_destroy_clone_livelist_enospc.ksh>` 3 times, then `-T zfs_destroy` once and `-T pool_checkpoint` once. Report PASS/FAIL/SKIP/KILLED counts; quote the failing line and keep the log of any FAIL.

## Rules

- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from each load to its unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace, hung task (quote any, with the 30 lines before). If a panic or hang happens, report it with the dbgmsg tail and stop that tree's remaining runs.

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 25 GiB free, else stop and report), `id zts`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool or zdb process, no leftover test files or `zpool.cache`; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source checks; per build the configure line, rc and warnings; per load the srcversion; for L1 and L2: setup numbers, destroy rc, W counters (txg delta, sync CPU delta, sublist count start/end, wait rc), resume rc and seconds, final feature and zdb checks, scrub result; for B on M and on P: the same with `freeing` and feature@async_destroy; T counts; the kernel log check; then one line each: did L stop deletion while suspended without a panic; how many txgs did M and P sync during W in B; did every run finish once suspension ended, and how long it took; what was not run.

## Cleanup

Unload the modules; no pool, file or loop device left; restore every parameter changed; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries, and point `current` back where it was); remove the work directory (/var/tmp/task-1210-ckp1); keep the logs (/var/log/task-1210-ckp1); `fstrim -av`. Leave the VM idle.
