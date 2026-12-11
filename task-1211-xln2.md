TASK-1211-XLN2 (from the coordinator session "main"): functional, about 45 min; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1211-xln2/report.md and the same text as your final message, last line `TASK-1211-XLN2 DONE`.

Question: the same measurement as TASK-1211-XLN1, on one tree X, the commit proposed upstream: it keeps the truncate and the write that `zpl_xattr_set_dir()` logs for an xattr=dir value async, and moves them to the sync list together once both are logged (it does not copy the data into the records). We want, on Linux, the counts of empty and mixed values on X, and whether X still logs an xattr=dir value on fsync() of its owner.

**Time limit:** the report must be your final message within 2 h 30 of the start of step 0, whatever happened; say what was not run.

## Sources and builds

1. A fresh full clone of `https://github.com/tigerblue77/zfs` under /var/tmp/task-1211-xln2/zfs; `git fetch origin rb1211-xattr-commit-together` and use `5ecb22cd031d61d44b1ab5525cf8060f0a06e5a3`: `git rev-parse 5ecb22cd03^{tree}` must print `a93ea492aecffb623def3add40d45b1e962d1b2b`, and `git show --stat 5ecb22cd03` must list only `module/os/freebsd/zfs/zfs_vnops_os.c` and `module/os/linux/zfs/zpl_xattr.c`. Its parent is upstream master `bab43fb11144d3fd0085bcf758ee7444e7a9ad79`. Stop and report on a mismatch.
2. Download the two scripts of TASK-1211-XLN1 (kcid9660's reproducers) and check their sha256, stop and report on a mismatch; read them before running them:
   - https://raw.githubusercontent.com/tigerblue77/zfs/25e99429922da431e94f8e0d334a9224d9692840/xln1-natural.sh `0fd2ff85e6bf377cf934a1c53faeaa8312ad2abbb7233c42109ed56085f56114`
   - https://raw.githubusercontent.com/tigerblue77/zfs/25e99429922da431e94f8e0d334a9224d9692840/xln1-frozen.sh `fb3e1efcf46a330a77a161be960fcf4f10d797a213f8f764040829d5bba9bded`
   They make and destroy pools named `xln` and `xlc` on files in /dev/shm, and `xln1-natural.sh` raises `zfs_txg_timeout` while it runs and restores it.
3. One worktree detached at X. `./autogen.sh && ./configure --enable-debug && make -j8`; rc 0; report warnings outside objtool notes.
4. Load its module with its `scripts/zfs.sh`; report the srcversion of built and loaded zfs.ko. Use its utilities: `BIN=<X>` for the scripts (the top-level libtool wrappers `zpool`, `zfs`, `zinject` must be there; report if not and use `<X>/cmd/...` wrappers instead), `<X>/scripts/zfs-tests.sh` for ZTS.

## A. The reproducers (on X)

- A1: `BIN=<X> bash xln1-natural.sh 300` (XATTR=dir, SCALE=1).
- A2: `BIN=<X> SCALE=100 bash xln1-natural.sh 100`.
- A3: `BIN=<X> bash xln1-frozen.sh 20`.
For each: the final line, and the "NEVER HAD" lines split into **empty** (0 bytes) and **mixed** (more than 0 bytes), with counts; for A3 the count of V0, V1, V2 and never-had per form. Keep the full outputs in the log directory.

## B. ZTS on X (as zts, `env -u DISKS`, tree writable by zts)

- 3 times: `-t <X>/tests/zfs-tests/tests/functional/slog/slog_replay_fs_xattr_dir.ksh`.
- Once `-T slog`, once `-T xattr`, once `-T acl`.
Report PASS/FAIL/SKIP/KILLED per run; quote the failing line and keep the log of any FAIL. Leave out any test that runs `zpool import -a`, `zfs mount -a` or acts on every pool (standing rule; list what you left out).

## Rules

- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from the load to the unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace, hung task (quote any, with the 30 lines before). If a panic or hang happens, report it and stop.

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m` (at least 4 GiB available, else stop and report), `df -h /var/tmp /dev/shm` (at least 15 GiB free in /var/tmp and 1 GiB in /dev/shm, else stop and report), `id zts`, `which setfattr getfattr python3`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool or zdb process, no leftover test files or `tunable-*` files; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source and tree checks; the configure line, rc and warnings; the srcversion; A as one table (rows: A1/A2/A3; columns: tested, last value, earlier value, empty, mixed, and for A3 V0/V1/V2); B counts; the kernel log check; then one line each: does X remove the empty values; does X still pass `slog_replay_fs_xattr_dir`; what was not run.

## Cleanup

No pool `xln` or `xlc` left; `zfs_txg_timeout` back to its value at preflight; the module unloaded; no file left in /dev/shm by this task; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries, and point `current` back where it was); remove the work directory (/var/tmp/task-1211-xln2); keep the logs (/var/log/task-1211-xln2); `fstrim -av`. Leave the VM idle.
