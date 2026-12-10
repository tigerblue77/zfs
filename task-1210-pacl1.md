TASK-1210-PACL1 (from the coordinator session "main"): functional, about 75 minutes; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1210-pacl1/report.md and the same text as your final message, last line `TASK-1210-PACL1 DONE`.

Question: openzfs/zfs PR #19959 (head `43b042fa5f2bd328e58285d87511a85a79a852d2`) adds the test `functional/acl/posix/posix_010_pos` ("A commit writes the ACL that was set, not the one replacing it"). Its author says the test now fails on master because of commit `2b5c17235b` ("Log every itx of a file in an xattr directory as sync"): since that commit, a commit (an fsync of an unrelated file) writes an ACL's contents without a copy, so the contents written can be those of a later ACL. We want to know whether `posix_010_pos` passes just before `2b5c17235b`, fails with it, and passes with the PR.

**Time limit:** the report must be your final message within 100 minutes of the start of step 0, whatever happened; say what was not run.

## Sources and builds

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` under /var/tmp/task-1210-pacl1/zfs. Then `git fetch origin pull/19959/head`: FETCH_HEAD must be `43b042fa5f2bd328e58285d87511a85a79a852d2`. `2b5c17235b` must be an ancestor of it, and `2b5c17235b^` must be `2067734414`. Stop and report if a check fails.
2. Three trees (git worktrees beside the clone):
   - B0 = `2067734414`, detached, then `git checkout 43b042fa5f -- tests/zfs-tests/tests/functional/acl/` (uncommitted).
   - B1 = `2b5c17235b`, detached, then the same checkout.
   - P = `43b042fa5f`, detached.
   In B0 and B1, `git diff --stat HEAD` must name only files under `tests/zfs-tests/tests/functional/acl/`.
3. In each tree, `./autogen.sh && ./configure --enable-debug && make -j3`, modules and userspace; the three may build in parallel. rc 0 each; report warnings outside objtool notes.

## A. posix_010_pos, per tree

For each tree in turn (B0, then B1, then P): load that tree's module with its own `scripts/zfs.sh` (unload the previous tree's with its own `scripts/zfs.sh -u` first), report the srcversion of the built and loaded zfs.ko and the load line, then as zts (`env -u DISKS`, the tree writable by zts) run `scripts/zfs-tests.sh -t <full path of posix_010_pos.ksh in that tree>` 10 times.

Per tree, report the PASS, FAIL, UNSUPPORTED and KILLED counts. For each FAIL, quote the `log_fail` line (it names the state left by the replay) and keep the full test log. For each UNSUPPORTED, say which case ("same length" or "longer") was reached. If one tree gives 10 UNSUPPORTED, say so; do not change the test.

Then, on P only, run once each `posix_006_pos`, `posix_007_pos`, `posix_008_pos` and `posix_009_pos` (full paths), and report the results.

## Rules

- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from each load to its unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace (quote any, with the 30 lines before).

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 25 GiB free, else stop and report), `id zts`, `which getfacl setfacl python3`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool or zdb process, no leftover test files or `zpool.cache`; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source checks; per build the configure line, rc and warnings; per tree the srcversion and load line and the A counts with the failing lines; the posix_006 to 009 results on P; the kernel log check; one line each answering: does posix_010_pos pass on B0, does it fail on B1, does it pass on P; what was not run.

## Cleanup

Unload the modules; no pool, file or loop device left; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries, and point `current` back where it was); remove the work directory (/var/tmp/task-1210-pacl1); keep the logs (/var/log/task-1210-pacl1); `fstrim -av`. Leave the VM idle.
