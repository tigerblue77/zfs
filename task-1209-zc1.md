TASK-1209-ZC1 (from the coordinator session "main"): functional, about 45 minutes; 8 vCPU is enough. Nothing is pushed or published. Report: /var/log/task-1209-zc1/report.md and the same text as your final message, last line `TASK-1209-ZC1 DONE`.

Question: a maintainer asked us to replace the new test of openzfs/zfs#20071 ("vdev_clear: Clear cache devices on a pool-wide clear") by a rewrite of `cli_root/zpool_clear/zpool_clear_001_pos`, which now injects write errors with zinject and also checks a cache device, cleared by name and by `zpool clear <pool>`. Show that the rewritten test FAILS without the vdev.c fix (only at the pool-wide clear of the cache device) and PASSES with it, and that the zpool_clear group still passes.

**Time limit:** the report must be your final message by 21:55Z, whatever happened; say what was not run. The VM must be idle (modules unloaded) by 22:00Z.

## Sources and builds

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` under /var/tmp/task-1209-zc1/zfs; `origin/master` must contain `9583d95688`. Then `git fetch https://github.com/tigerblue77/zfs rb1209-20071`: FETCH_HEAD must be `51908ad2d27717ab581a2d1a82fb46094e990c6c`, its parent must be `9583d956880` (show `git log --oneline -2 FETCH_HEAD`).
2. Two trees (git worktrees beside the clone, detached):
   - FIX = `51908ad2d2` as it is.
   - NOFIX = `9583d95688` with only the test taken from the fix: `git checkout 51908ad2d2 -- tests/zfs-tests/tests/functional/cli_root/zpool_clear/zpool_clear_001_pos.ksh`. Show `git diff --stat 9583d95688` of each tree: FIX changes module/zfs/vdev.c and that test, NOFIX only that test.
3. In each tree: `./autogen.sh && ./configure --enable-debug && make -j$(nproc)`, rc 0; report warnings, the srcversion of the built zfs.ko, and that `zfs version` (after load) says the module is the one just built and "(DEBUG mode)" is in the kernel log at load.

## ZTS per build (one load each; NOFIX first, then FIX)

1. `cli_root/zpool_clear/zpool_clear_001_pos` alone (`-t`), 3 runs.
2. On FIX only: `-T zpool_clear` once.
3. For each run of zpool_clear_001_pos, from its test log: for the two cache-device cases (the first two `do_testing` calls), the `test <n> -gt 0` line (errors seen before the clear) and the `test <n> -eq 0` line or the log_fail after the clear; the time each `while` loop took if visible. Expected: NOFIX fails at the `-eq 0` check after `zpool clear $TESTPOOL1` with no device (the second call); FIX passes all.
4. For every FAIL or KILLED: the log_fail line (or the last 40 lines of the test log) and the test log in full in the log directory.

## Rules

- One module load per build; unload (`scripts/zfs.sh -u`) before switching builds, and check the loaded srcversion again after each load.
- All ZTS runs as in earlier tasks: as zts, `env -u DISKS`, the tree writable by zts, `scripts/zfs-tests.sh -t <full path of the .ksh in the tree>` (or `-T zpool_clear`). A run that exceeds the runner timeout counts as KILLED; do not retry it.
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from each load to its unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace (quote any, with the 30 lines before).

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 15 GiB free, else stop and report), `id zts`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool process, no leftover test files or `zpool.cache`; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source checks; per build the configure line, rc, warnings, srcversion and load line; a table build x run for zpool_clear_001_pos (result, duration, the cache-case lines of step 3); the FIX group run (test, result) with totals; the kernel log check per load; what was not run.

## Cleanup

Unload the modules; no pool or loop device left; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries); remove the work directory (/var/tmp/task-1209-zc1); keep the logs (/var/log/task-1209-zc1); `fstrim -av`. Leave the VM idle.
