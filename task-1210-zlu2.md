TASK-1210-ZLU2 (from the coordinator session "main"): functional, about 40 minutes; 8 vCPU. It follows TASK-1210-ZLU1. Nothing is pushed or published. Report: /var/log/task-1210-zlu2/report.md and the same text as your final message, last line `TASK-1210-ZLU2 DONE`.

Question: ZLU1 found that the jq filter of the new test `cli_user/zpool_list/zpool_list_003_pos` selected vdevs by `.type == "VDEV"`, which vdev objects do not have, so the test failed even with the change. Commit `fb009aa6a89f84c364a61c200ee18166347749d4` (fork branch rb1210-zlu2, parent `03a489c79c`) is the same change with the filter now `select(has("vdev_type"))`; `cmd/` is identical to `0c9c45edaf`. This task checks that the corrected test fails without the change and passes with it, on debug and release builds. Section B of ZLU1 is not repeated.

**Time limit:** the report must be your final message within 60 minutes of the start of step 0, whatever happened; say what was not run. No other VM runs a task meanwhile.

## Sources and builds

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` under /var/tmp/task-1210-zlu2/zfs; `origin/master` must contain `03a489c79c`. Then `git fetch https://github.com/tigerblue77/zfs rb1210-zlu2`: FETCH_HEAD must be `fb009aa6a89f84c364a61c200ee18166347749d4`, its parent `03a489c79c`, and `git diff --stat 03a489c79c FETCH_HEAD` must name only `cmd/zpool/zpool_main.c`, `tests/runfiles/common.run`, `tests/zfs-tests/tests/Makefile.am` and `tests/zfs-tests/tests/functional/cli_user/zpool_list/zpool_list_003_pos.ksh`. Also `git fetch https://github.com/tigerblue77/zfs rb1210-zlu` and report `git diff 0c9c45edaf fb009aa6a8 --stat` (expected: only the test file, one line changed). Stop and report if a check fails.
2. Four trees (git worktrees beside the clone), as in ZLU1:
   - FIX = `fb009aa6a8`, detached.
   - MT = `03a489c79c`, detached, then `git checkout fb009aa6a8 -- tests/` (uncommitted). `git diff --stat HEAD` of MT must show the three test files and not `cmd/`.
   - FIXR = `fb009aa6a8`, detached (release build).
   - MTR = like MT (release build).
3. Builds, rc 0 each; report warnings outside objtool notes:
   - FIX: `./autogen.sh && ./configure --enable-debug && make -j$(nproc)`, modules and userspace.
   - MT: `./autogen.sh && ./configure --enable-debug --with-config=user && make -j$(nproc)`.
   - FIXR and MTR: `./autogen.sh && ./configure --with-config=user && make -j$(nproc)`.
   The three user-only builds may run in parallel with `-j3` each once FIX has built. Load FIX's module with FIX's `scripts/zfs.sh`, once, and report the srcversion of the built and the loaded zfs.ko, the load line ("(DEBUG mode)"), and `zfs version` with each tree's binaries.

## A. The test, per tree

In each tree, as in ZLU1 (as zts, `env -u DISKS`, the tree writable by zts), `scripts/zfs-tests.sh -t <full path of zpool_list_003_pos.ksh in that tree>`, 3 runs per tree. Expected: FAIL on MT and MTR (zpool aborts or segfaults), PASS on FIX and FIXR, but report what happens. For each FAIL or KILLED: the log_fail or ERROR line and how zpool ended (rc, signal); the test log in full in the log directory. For each PASS: the test's own log lines showing the three formats were checked. Then on FIX only: `-T zpool_list` once, with results per test.

## Rules

- One module load for the whole task; unload (`scripts/zfs.sh -u` from FIX) at the end.
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from the load to the unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace (quote any, with the 30 lines before). Userspace `segfault` lines from MTR are expected: count them.

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 20 GiB free, else stop and report), `id zts`, `which jq`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool or zdb process, no leftover test files or `zpool.cache`; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source checks; per build the configure line, rc and warnings; srcversion and load line; A results per tree (and `-T zpool_list` on FIX); the kernel log check; one line each answering: does the test fail without the change, does it pass with it, on debug and on release; what was not run.

## Cleanup

Unload the modules; no pool, file or loop device left; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries); remove the work directory (/var/tmp/task-1210-zlu2); keep the logs (/var/log/task-1210-zlu2); `fstrim -av`. Leave the VM idle.
