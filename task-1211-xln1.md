TASK-1211-XLN1 (from the coordinator session "main"): functional, about 2 h 30; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1211-xln1/report.md and the same text as your final message, last line `TASK-1211-XLN1 DONE`.

Question: since master 2b5c17235b ("Log every itx of a file in an xattr directory as sync"), the truncate and the write that `zpl_xattr_set_dir()` logs for an xattr=dir value are sync itxs, so a commit for ANY file writes them. The write record of such a value usually takes its data at commit time (WR_NEED_COPY), so it can carry a later value's bytes at the earlier length ("mixed"), and the truncate can reach the log without the write ("empty"). Two prototype patches: C copies the data of a file in an xattr directory into its records when it is logged (WR_COPIED, in several records if needed); A keeps the truncate and the write async and moves them to the sync list together once both are logged. We want, on Linux, the counts of mixed and empty values on master (M), with C, and with C+A (AC), and whether AC still logs an xattr=dir value on fsync() of its owner (the bug 2b5c17235b fixed).

**Time limit:** the report must be your final message within 3 h of the start of step 0, whatever happened; say what was not run.

## Sources and builds

1. A fresh full clone of `https://github.com/openzfs/zfs` under /var/tmp/task-1211-xln1/zfs. Report `git rev-parse origin/master`; use `d77312f928e722b38e16ad882f312bfee40ddbe2` (tree `03e0ad64b7c4c89be148b58cc590ca364d619ba5`) whatever it is.
2. Download the four files next to this task file, check their sha256, stop and report on a mismatch:
   - `xln1-C.patch`: `b0588f18864134e5169871b3e280dd3dbe135d39710df433cd01929ad9266f88`
   - `xln1-A.patch`: `4078e244f687eeacada3fa9dd3890b280fd0a032f5c964cb1fa70be5f674f73b`
   - `xln1-natural.sh`: `0fd2ff85e6bf377cf934a1c53faeaa8312ad2abbb7233c42109ed56085f56114`
   - `xln1-frozen.sh`: `fb3e1efcf46a330a77a161be960fcf4f10d797a213f8f764040829d5bba9bded`
   The two scripts are a contributor's reproducers (kcid9660's gist 076a6f13d7fa0fa5758d95660e2058f8); read them before running them. They make and destroy pools named `xln` and `xlc` on files in /dev/shm, and `xln1-natural.sh` raises `zfs_txg_timeout` while it runs and restores it.
3. Three git worktrees, detached at M (any git identity):
   - M: nothing applied.
   - C: `git apply xln1-C.patch && git add -A && git write-tree` must print `6bb1700390f03de6f42d353c8dd74683ae601ed0`.
   - AC: `git apply xln1-C.patch && git apply xln1-A.patch && git add -A && git write-tree` must print `8dbdae97a0d417d899c4291c04f33ee969a8bf6d`.
   Stop and report on a conflict or a tree mismatch.
4. Each tree: `./autogen.sh && ./configure --enable-debug && make -j8`; rc 0 each; report warnings outside objtool notes.
5. One tree's module at a time, loaded with that tree's `scripts/zfs.sh` (`-u` to unload before loading the next); report the srcversion of built and loaded zfs.ko each time. Run each tree's tests with that tree's utilities: `BIN=<tree>` for the scripts (the top-level libtool wrappers `zpool`, `zfs`, `zinject` must be there; report if not and use `<tree>/cmd/...` wrappers instead), `<tree>/scripts/zfs-tests.sh` for ZTS.

## A. The reproducers (each tree, in the order M, C, AC)

- A1: `BIN=<tree> bash xln1-natural.sh 300` (XATTR=dir, SCALE=1).
- A2: `BIN=<tree> SCALE=100 bash xln1-natural.sh 100` (values of 3200 to 12800 bytes, most of them above the 7680-byte limit of a single copied record).
- A3: `BIN=<tree> bash xln1-frozen.sh 20`.
For each: the final line, and the "NEVER HAD" lines split into **empty** (0 bytes) and **mixed** (more than 0 bytes), with counts; for A3 the count of V0, V1, V2 and never-had per form. Keep the full outputs in the log directory.

## B. ZTS (as zts, `env -u DISKS`, trees writable by zts)

- On AC, 3 times each: `-t <AC>/tests/zfs-tests/tests/functional/slog/slog_replay_fs_xattr_dir.ksh` (the test of 2b5c17235b: fsync() of the owner must log the xattr file's write). Then once `-T slog` and once `-T xattr` on AC.
- On M, once: `slog_replay_fs_xattr_dir.ksh` (reference).
Report PASS/FAIL/SKIP/KILLED per run; quote the failing line and keep the log of any FAIL. Leave out any test that runs `zpool import -a`, `zfs mount -a` or acts on every pool (standing rule; list what you left out).

## Rules

- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from each load to its unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace, hung task (quote any, with the 30 lines before). If a panic or hang happens, report it and stop.

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m` (at least 4 GiB available, else stop and report), `df -h /var/tmp /dev/shm` (at least 25 GiB free in /var/tmp and 1 GiB in /dev/shm, else stop and report), `id zts`, `which setfattr getfattr python3`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool or zdb process, no leftover test files or `tunable-*` files; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source and tree checks; per build the configure line, rc and warnings; the srcversions; A as one table (rows: tree and run A1/A2/A3; columns: tested, last value, earlier value, empty, mixed, and for A3 V0/V1/V2); B counts; the kernel log check; then one line each: does C remove the mixed values; does AC remove the empty ones; does AC still pass `slog_replay_fs_xattr_dir`; what was not run.

## Cleanup

No pool `xln` or `xlc` left; `zfs_txg_timeout` back to its value at preflight; the module unloaded; no file left in /dev/shm by this task; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries, and point `current` back where it was); remove the work directory (/var/tmp/task-1211-xln1); keep the logs (/var/log/task-1211-xln1); `fstrim -av`. Leave the VM idle.
