TASK-1210-ZLV2 (from the coordinator session "main"): functional, about 45 minutes; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1210-zlv2/report.md and the same text as your final message, last line `TASK-1210-ZLV2 DONE`.

Question: TASK-1210-ZLV1 found that the new test `cli_root/zpool_get/zpool_list_vdev_props` of commit `5807106f8c` failed on every tree, because it called `paste`, which is not in the ZTS constrained PATH. Commit `0e8e259590c9bba3e3eea9fa71fb43caa15c0278` (fork branch rb1210-19913m, parent `03a489c79c`) replaces `5807106f8c`: the same change with the test rewritten without `paste`. We want to know whether the test now passes, and whether its JSON loop really compares every vdev row.

**Time limit:** the report must be your final message within 60 minutes of the start of step 0, whatever happened; say what was not run.

## Sources and builds

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` under /var/tmp/task-1210-zlv2/zfs; `origin/master` must contain `03a489c79c`. Then `git fetch https://github.com/tigerblue77/zfs rb1210-19913m rb1210-zlu2`. rb1210-19913m must be `0e8e259590c9bba3e3eea9fa71fb43caa15c0278` and rb1210-zlu2 `fb009aa6a89f84c364a61c200ee18166347749d4`, both with parent `03a489c79c`. `git diff --stat 5807106f8c5ef77343b70c881ececa76eb752fd8 0e8e259590c9bba3e3eea9fa71fb43caa15c0278` (fetch `rb1210-19913l` too for this) must name only `.../cli_root/zpool_get/zpool_list_vdev_props.ksh`, and `grep -n paste` on that file in `0e8e259590` must print nothing. Stop and report if a check fails.
2. Three trees (git worktrees beside the clone):
   - N = `0e8e259590`, detached.
   - NM = `0e8e259590`, detached, then `git merge --no-edit fb009aa6a8` (with a throwaway committer identity). Report whether it merged without conflict; if not, stop NM there and report the conflict.
   - NR = `0e8e259590`, detached (release build).
3. Builds, rc 0 each; report warnings outside objtool notes:
   - N: `./autogen.sh && ./configure --enable-debug && make -j$(nproc)`, modules and userspace.
   - NM: `./autogen.sh && ./configure --enable-debug --with-config=user && make -j4`.
   - NR: `./autogen.sh && ./configure --with-config=user && make -j4`.
   NM and NR may build in parallel once N has built. Load N's module with N's `scripts/zfs.sh`, once, and report the srcversion of the built and loaded zfs.ko and the load line.

## A. Tests

As zts (`env -u DISKS`, the tree writable by zts), `zpool_list_vdev_props` (full path of the tree's own copy): 3 times in N, once in NM, once in NR, waiting at least 2 seconds between runs. For each run: PASS or FAIL, and for a FAIL the `log_fail` or ERROR line and the full test log in the log directory.

For the first N run, from the test's log, report:
- the count of `zpool list -j` notes (the test logs one per vdev row and per JSON mode; 20 expected) and the count of `SUCCESS: diff` lines;
- the `SUCCESS` line of the check that compares the first row of `zpool list -v -H -o name,size,allocated,free,capacity,health` with `zpool get` (it is the one that failed in ZLV1), verbatim.

## B. The test still fails when the output is wrong

In a copy of N's tree only (`cp -a` of the built N tree to /var/tmp/task-1210-zlv2/nbad, or a second worktree built the same way as N with `--with-config=user`), edit `cmd/zpool/zpool_main.c` so that `zpool list -j` leaves one vdev property out: in `collect_vdev_only_prop()`, at the start of the `if (cb->cb_json)` branch, add `if (strcmp(pl->pl_user_prop, "read_errors") == 0) return;` (show the diff). Rebuild userspace there. Run its `zpool_list_vdev_props` once as zts, using N's loaded module. Report whether it FAILS, and the failing line. Then remove that copy.

## Rules

- One module load for the whole task (N's); unload with N's `scripts/zfs.sh -u` at the end.
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from the load to the unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace (quote any, with the 30 lines before). Report any userspace `segfault` line.

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 20 GiB free, else stop and report), `id zts`, `which jq`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool or zdb process, no leftover test files or `zpool.cache`; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source checks and full SHAs; per build the configure line, rc and warnings; srcversion and load line; A results per run and the counts and line asked for; B diff, result and failing line; the kernel log check; one line each answering: does `zpool_list_vdev_props` pass on N, NM and NR; does its JSON loop compare all 20 rows; does it fail when a vdev property is left out of `-j`; what was not run.

## Cleanup

Unload the modules; no pool, file or loop device left; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries, and point `current` back where it was); remove the work directory (/var/tmp/task-1210-zlv2); keep the logs (/var/log/task-1210-zlv2); `fstrim -av`. Leave the VM idle.
