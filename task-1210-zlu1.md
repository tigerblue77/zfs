TASK-1210-ZLU1 (from the coordinator session "main"): functional, about 60 minutes; 8 vCPU. It follows TASK-1210-INI3. Nothing is pushed or published. Report: /var/log/task-1210-zlu1/report.md and the same text as your final message, last line `TASK-1210-ZLU1 DONE`.

Question: on master, `zpool list -v -o name,<feature or user property>` aborts on a debug build (TASK-1210-RV6, scenario U). Commit `0c9c45edaffdf8b6373d0b27a769707544d8a498` (fork branch rb1210-zlu, parent `03a489c79c`) makes the vdev rows print `-` for such a column and adds the test `cli_user/zpool_list/zpool_list_003_pos`. This task checks that the test fails without the change and passes with it, on debug and release builds, records what master prints on a release build, and records the exact output with the change.

**Time limit:** the report must be your final message within 75 minutes of the start of step 0, whatever happened; say what was not run. No other VM runs a task meanwhile.

## Sources and builds

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` under /var/tmp/task-1210-zlu1/zfs; `origin/master` must contain `03a489c79c`. Then `git fetch https://github.com/tigerblue77/zfs rb1210-zlu`: FETCH_HEAD must be `0c9c45edaffdf8b6373d0b27a769707544d8a498`, its parent `03a489c79c`, and `git diff --stat 03a489c79c FETCH_HEAD` must name only `cmd/zpool/zpool_main.c`, `tests/runfiles/common.run`, `tests/zfs-tests/tests/Makefile.am` and `tests/zfs-tests/tests/functional/cli_user/zpool_list/zpool_list_003_pos.ksh`. Stop and report if any check fails.
2. Four trees (git worktrees beside the clone):
   - FIX = `0c9c45edaf`, detached.
   - MT (master with the test only) = `03a489c79c`, detached, then `git checkout 0c9c45edaf -- tests/` (uncommitted). `git diff --stat HEAD` of MT must show the three test files and not `cmd/`.
   - FIXR = `0c9c45edaf`, detached (release build).
   - MTR = like MT (release build).
3. Builds, rc 0 each; report warnings outside objtool notes:
   - FIX: `./autogen.sh && ./configure --enable-debug && make -j$(nproc)`, modules and userspace.
   - MT: `./autogen.sh && ./configure --enable-debug --with-config=user && make -j$(nproc)`.
   - FIXR and MTR: `./autogen.sh && ./configure --with-config=user && make -j$(nproc)`.
   The three user-only builds may run in parallel with `-j3` each once FIX has built. The kernel code is the same in all four (step 1 checked it), so one module serves every tree: load FIX's with FIX's `scripts/zfs.sh`, once, and report the srcversion of the built and the loaded zfs.ko, the load line ("(DEBUG mode)"), and `zfs version`.

## A. The test, per tree

In each tree, as in earlier tasks (as zts, `env -u DISKS`, the tree writable by zts), `scripts/zfs-tests.sh -t <full path of zpool_list_003_pos.ksh in that tree>`, 3 runs per tree. Expected: FAIL on MT and MTR, PASS on FIX and FIXR, but report what happens. For each FAIL or KILLED: the log_fail line, and whether zpool aborted (rc 134, `ASSERT at` line) or printed something else; the test log in full in the log directory. Then on FIX only: `-T zpool_list` once (the cli_user and cli_root zpool_list groups), with results per test.

## B. The commands, per tree

As root, on a pool you make for this step: `truncate -s 1G /var/tmp/task-1210-zlu1/f1 /var/tmp/task-1210-zlu1/f2`, `zpool create zlu1 mirror /var/tmp/task-1210-zlu1/f1 /var/tmp/task-1210-zlu1/f2`, `zpool set org.test:x=1 zlu1`. Then with each tree's own `zpool` binary (its `cmd/zpool/zpool` libtool wrapper or `.libs` binary run with that tree's `.libs` in `LD_LIBRARY_PATH`; say which, and show with `ldd` or the wrapper that the binary loads that tree's libzfs), run:

```
zpool list -v -o name,size,feature@async_destroy zlu1
zpool list -v -o name,org.test:x zlu1
zpool list -vH -o name,org.test:x zlu1
zpool list -vp -o name,size,org.test:x zlu1
zpool list -vj -o name,org.test:x zlu1 | jq .
zpool list -o name,org.test:x zlu1
```

Report for each tree and command: rc, and the full output (stdout and stderr) verbatim in a code block. For MTR (master, release build) say plainly what it printed or how it ended (rc, signal), since that is what users of a release build see. Destroy `zlu1` and remove the files afterwards.

## Rules

- One module load for the whole task; unload (`scripts/zfs.sh -u` from FIX) at the end.
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from the load to the unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace (quote any, with the 30 lines before). The aborts expected in A and B are userspace aborts; list any core files or `coredumpctl` entries they left, if the tool exists.

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 20 GiB free, else stop and report), `id zts`, `which jq`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool or zdb process, no leftover test files or `zpool.cache`; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source checks; per build the configure line, rc and warnings; srcversion and load line; A results per tree (and `-T zpool_list` on FIX); B outputs per tree and command; the kernel log check; one line each answering: does the test fail without the change, does it pass with it, on debug and on release; what master's release build does; what was not run.

## Cleanup

Unload the modules; no pool, file or loop device left; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries); remove the work directory (/var/tmp/task-1210-zlu1); keep the logs (/var/log/task-1210-zlu1); `fstrim -av`. Leave the VM idle.
