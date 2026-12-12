TASK-1212-XLN3 (from the coordinator session "main"): functional, about 60 min; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1212-xln3/report.md and the same text as your final message, last line `TASK-1212-XLN3 DONE`.

Question: the same measurement as TASK-1211-XLN1 and XLN2, on three trees built from upstream PR 19959 (kcid9660's "Linux: keep POSIX ACL modes across ZIL replay"), which copies the data of POSIX ACL xattr files into their log records (UIO_LOG_COPIED):
- **P**: the PR as it is.
- **K1**: P, with every xattr=dir value written with copied records, not only ACLs (one line, test only).
- **K**: K1, and the truncate and the write kept async and moved to the sync list together once both are logged (as XLN2's X did on master).
We want, on Linux, the counts of empty and mixed values on each tree, and whether K still passes the slog, xattr and acl tests.

**Time limit:** the report must be your final message within 2 h 30 of the start of step 0, whatever happened; say what was not run.

## Sources and builds

1. A fresh full clone of `https://github.com/openzfs/zfs` under /var/tmp/task-1212-xln3/zfs; `git fetch origin pull/19959/head` must give `7dbea19b48955b92be2db2a7a453009a14af16b9`, and `git rev-parse 7dbea19b48^{tree}` must print `04f1eeca0493b4520e80c2d0022bd34fdb1c3ea6`. Stop and report on a mismatch.
2. Download these files and check their sha256, stop and report on a mismatch; read the scripts before running them:
   - https://raw.githubusercontent.com/tigerblue77/zfs/9ec73e2ad9b1a23dd54a939a93da5823cba8bf68/xln3-K1.patch `12f8634390762d2fe59143fe70a4e761d033bde55c659237ce0cd030f09158e7`
   - https://raw.githubusercontent.com/tigerblue77/zfs/9ec73e2ad9b1a23dd54a939a93da5823cba8bf68/xln3-K.patch `bb7b8554b79a854b2672cb0993e4d2a3f965b94882d517b90b2c969f77f6e4e2`
   - https://raw.githubusercontent.com/tigerblue77/zfs/25e99429922da431e94f8e0d334a9224d9692840/xln1-natural.sh `0fd2ff85e6bf377cf934a1c53faeaa8312ad2abbb7233c42109ed56085f56114`
   - https://raw.githubusercontent.com/tigerblue77/zfs/25e99429922da431e94f8e0d334a9224d9692840/xln1-frozen.sh `fb3e1efcf46a330a77a161be960fcf4f10d797a213f8f764040829d5bba9bded`
   The scripts make and destroy pools named `xln` and `xlc` on files in /dev/shm, and `xln1-natural.sh` raises `zfs_txg_timeout` while it runs and restores it.
3. Three worktrees detached at 7dbea19b48. P: nothing applied. K1: `git apply xln3-K1.patch`. K: `git apply xln3-K.patch` (each patch applies to the PR on its own; K's includes K1's change). After `git add -A`, `git write-tree` must print: K1 `a3ce50a34f28aad01bff867f43c129e4f04096a5`, K `344c0f62621712aeebbd3e7592e7224c6279031e`. Both change only `module/os/linux/zfs/zpl_xattr.c`. Stop and report on a mismatch.
4. In each, one after another: `./autogen.sh && ./configure --enable-debug && make -j8`; rc 0; report warnings outside objtool notes.
5. Load one tree's module at a time with its own `scripts/zfs.sh`, unload it with the same tree's `scripts/zfs.sh -u` before the next; report the srcversion of built and loaded zfs.ko each time. Use that tree's utilities: `BIN=<tree>` for the scripts (the top-level libtool wrappers `zpool`, `zfs`, `zinject` must be there; report if not and use `<tree>/cmd/...` wrappers instead), `<tree>/scripts/zfs-tests.sh` for ZTS.

## A. The reproducers (on P, then K1, then K)

- A1: `BIN=<tree> bash xln1-natural.sh 300` (XATTR=dir, SCALE=1).
- A2: `BIN=<tree> SCALE=100 bash xln1-natural.sh 100`.
- A3: `BIN=<tree> bash xln1-frozen.sh 20`.
For each: the final line, and the "NEVER HAD" lines split into **empty** (0 bytes) and **mixed** (more than 0 bytes), with counts; for A3 the count of V0, V1, V2 and never-had per form. Keep the full outputs in the log directory, and quote two examples of each kind per tree where there are any.

## B. ZTS on K only (as zts, `env -u DISKS`, tree writable by zts)

- 3 times: `-t <K>/tests/zfs-tests/tests/functional/slog/slog_replay_fs_xattr_dir.ksh`.
- Once `-T slog`, once `-T xattr`, once `-T acl`.
Report PASS/FAIL/SKIP/KILLED per run; quote the failing line and keep the log of any FAIL. Leave out any test that runs `zpool import -a`, `zfs mount -a` or acts on every pool (standing rule; list what you left out).

## Rules

- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from each load to its unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace, hung task (quote any, with the 30 lines before). If a panic or hang happens, report it and stop.

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m` (at least 4 GiB available, else stop and report), `df -h /var/tmp /dev/shm` (at least 20 GiB free in /var/tmp and 1 GiB in /dev/shm, else stop and report), `id zts`, `which setfattr getfattr python3`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool or zdb process, no leftover test files or `tunable-*` files; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source and tree checks; the configure line, rc and warnings per tree; the srcversions; A as one table (rows: tree and run; columns: tested, last value, earlier value, never had, empty, mixed, and for A3 V0/V1/V2 per form); B counts; the kernel log check; then one line each: does K1 remove the mixed values; does K remove the empty and the mixed values; does K still pass `slog_replay_fs_xattr_dir`, `-T slog`, `-T xattr` and `-T acl`; what was not run.

## Cleanup

No pool `xln` or `xlc` left; `zfs_txg_timeout` back to its value at preflight; the module unloaded; no file left in /dev/shm by this task; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries, and point `current` back where it was); remove the work directory (/var/tmp/task-1212-xln3); keep the logs (/var/log/task-1212-xln3); `fstrim -av`. Leave the VM idle.
