TASK-1209-MB1 (from the coordinator session "main"): functional, about 60 minutes; use at most 8 vCPU (night rules). Nothing is pushed or published. Report: /var/log/task-1209-mb1/report.md and the same text as your final message, last line `TASK-1209-MB1 DONE`.

Question: openzfs/zfs#20190 ("Make dn_maxblkid growth lockless", head c24f5733fc) now takes the maximum of `dn_next_maxblkid[txg]` instead of overwriting it, while a whole-file free (`truncate -s 0`, which ends in `dmu_free_long_range(..., 0, DMU_OBJECT_END)`) lowers only the in-core `dn_maxblkid`. Measure the `maxblkid` that `zdb` shows on disk after these sequences, each done inside ONE txg, on master and with the PR:
- A: write block 100, truncate to 0.
- B: write block 100, truncate to 0, write block 5.
Reading of the code: A gives 100 on both; B gives 5 on master and 100 with the PR. File data must be correct in every case.

**Time limit:** the report must be your final message within 90 minutes of the start of step 0, whatever happened; say what was not run.

## Sources and builds

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` under /var/tmp/task-1209-mb1/zfs; `origin/master` must contain `9583d95688`. `git fetch origin pull/20190/head`: FETCH_HEAD must be `c24f5733fc` (full SHA: show it).
2. Two trees (git worktrees beside the clone, detached): MASTER = `9583d95688`; PR = `9583d95688` + `git -c user.name=mb1 -c user.email=mb1@invalid cherry-pick c24f5733fc` (must apply without conflict, else stop and report). Show `git log --oneline -2` and `git diff --stat 9583d95688` of each.
3. In each tree: `./autogen.sh && ./configure --enable-debug && make -j8`, rc 0; report warnings and the srcversion of the built zfs.ko; after load, `zfs version` names the module just built and "(DEBUG mode)" is in the kernel log.

## Procedure per build (one load each; MASTER first, then PR)

Use the tree's own `zpool`, `zfs` and `zdb` (`./zpool` etc. or the tree's `cmd/` binaries via `scripts/zfs.sh` / `zfs-helpers.sh` as in earlier tasks; say which).

1. A file vdev /var/tmp/task-1209-mb1/vdev (2 GiB, truncate -s), pool `mb1pool` on it (`-O compression=off -O recordsize=128k -O atime=off`), dataset `mb1pool/fs`. Save `/sys/module/zfs/parameters/zfs_txg_timeout`, then set it to 60 (restore it before unloading).
2. For each sequence (A, then B) and each repetition 1..3, on a new file `/mb1pool/fs/<seq><rep>`:
   - `zpool sync mb1pool`; note the last line of `/proc/spl/kstat/zfs/mb1pool/txgs` (the open txg);
   - A: `dd if=/dev/urandom of=F bs=128k seek=100 count=1 conv=notrunc`, then `truncate -s 0 F`;
     B: the same two commands, then `dd if=/dev/urandom of=F bs=128k seek=5 count=1 conv=notrunc` (keep a copy of the 128 KiB written to block 5 in the log directory to compare);
   - note the open txg again: it must be the same as before the first dd, else the repetition does not count (say so and repeat it, at most twice);
   - `zpool sync mb1pool`; then `zdb -dddd mb1pool/fs <inode number of F>`: record `maxblkid`, `lsize`/`dsize`/size lines and the `Indirect blocks` list (`zdb -ddddd`) for that object;
   - check the file: `stat -c %s F` (A: 0; B: 6*128 KiB), and for B `cmp` block 5 of F with the saved copy, and that blocks 0-4 read as zeros.
3. After both sequences: `zpool scrub -w mb1pool`, `zpool status -v mb1pool` (no errors), `zpool export mb1pool`, `zdb -e -p /var/tmp/task-1209-mb1 -bcc mb1pool` (no leaks, no errors; quote its summary), then destroy the pool (`zpool import -d /var/tmp/task-1209-mb1 mb1pool && zpool destroy mb1pool`).

## Rules

- One module load per build; unload (`scripts/zfs.sh -u`) before switching builds, and check the loaded srcversion again after each load.
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from each load to its unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace (quote any, with the 30 lines before).

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 15 GiB free, else stop and report); no zfs or spl module, no pool, no loop device, no zed, no stuck zpool process, no leftover test files or `zpool.cache`; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source checks; per build the configure line, rc, warnings, srcversion and load line; a table build x sequence x repetition: txg before/after, maxblkid, file size, data check; the indirect block lists of one A and one B per build; scrub, zdb -bcc summaries; kernel log check per load; what was not run.

## Cleanup

Restore zfs_txg_timeout; destroy the pool; unload the modules; no pool or loop device left; remove the work directory (/var/tmp/task-1209-mb1); keep the logs (/var/log/task-1209-mb1); `fstrim -av`. Leave the VM idle.
