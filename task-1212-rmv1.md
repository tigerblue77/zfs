TASK-1212-RMV1 (from the coordinator session "main"): functional, about 2 h 30; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1212-rmv1/report.md and the same text as your final message, last line `TASK-1212-RMV1 DONE`.

Question: upstream PR 19373 (ours, "zpool remove: turn any empty top-level vdev into a hole") is rebased on master `47e36ce1d5` and gets a fourth commit, `8add974f1f` "Return allocation_classes to enabled when a class vdev becomes a hole": an empty special or dedup vdev turned into a hole must give back the `allocation_classes` feature, and its test `removal/remove_empty_vdev` now checks that the feature is `enabled` after the removal and after an export and import. We want to know whether that check fails without the new commit (on its parent `46428a3aa7`) and passes with it, and whether the removal tests and their neighbours pass on the new head.

**Time limit:** the report must be your final message within 3 h of the start of step 0, whatever happened; say what was not run.

The trees belong to tigerblue77. If you run as root, pass `-c safe.directory='*'` to every git command. The transport may show greater-than, less-than and ampersand as HTML entities: read them as the characters.

## Sources and builds

1. Under /var/tmp/task-1212-rmv1: `git init -q zfs && cd zfs && git fetch -q https://github.com/tigerblue77/zfs rb1212-19373 && git checkout -q FETCH_HEAD`. `git rev-parse HEAD 'HEAD^{tree}' HEAD~1 HEAD~4` must print `8add974f1f519658c4b0ff83e5cca253aed6f602`, `567b51e3cd876993e3855af0b972b9cc812ff0a1`, `46428a3aa7f8dc43b94460610dd2d80a9c35289e` and a commit starting with `47e36ce1d5`. Stop and report on a mismatch. Show `git log --oneline -5` and `git diff --stat HEAD~1 HEAD`.
2. Two trees (git worktrees beside the clone), each detached:
   - B = `46428a3aa7` (without the new commit);
   - P = `8add974f1f` (the head).
   In each: `./autogen.sh && ./configure --enable-debug && make -j$(nproc)`, modules and userspace, one after the other. rc 0 each; report warnings outside objtool notes.

## A. The check without the new commit (B's module)

Load B's module with B's `scripts/zfs.sh`; report the srcversion of the built and loaded zfs.ko and the load line. As zts (`env -u DISKS`, the trees writable by zts), run P's copy of the test (full path, `-t .../P/tests/zfs-tests/tests/functional/removal/remove_empty_vdev`) with B's `scripts/zfs-tests.sh`, once. We expect a FAIL on one of the new `feature@allocation_classes` lines: report the result, the `log_fail` or ERROR line verbatim and the full test log. Then unload with B's `scripts/zfs.sh -u`.

## B. The head (P's module)

Load P's module with P's `scripts/zfs.sh`; report srcversion and the load line. As zts, with P's `scripts/zfs-tests.sh`, at least 2 seconds between runs:
- `-t .../removal/remove_empty_vdev` 3 times;
- then once each: `-T removal`, `-T alloc_class`, `-T zpool_remove`, `-T zpool_add`, `-T anyraid`.
For each run: PASS/FAIL/SKIP/KILLED counts and the name of every test not PASS. For each FAIL or KILLED: the `log_fail` or ERROR line, stderr, and the full test log in the log directory. For the first `remove_empty_vdev` run, quote its `feature@allocation_classes` lines (`grep -n allocation_classes` on its log).

## Rules

- Two module loads (B's for A, P's for B), each unloaded with its own tree's `scripts/zfs.sh -u`.
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from the first load to the last unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace (quote any, with the 30 lines before). If a test hangs past its timeout, capture `cat /proc/spl/kstat/zfs/dbgmsg | tail -n 200` and the stacks of its processes (`cat /proc/<pid>/stack`) into the log directory before it is killed.

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 25 GiB free, else stop and report), `id zts`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool or zdb process, no leftover test files or `zpool.cache`; /var/tmp/task-1212-rmv1 and /var/log/task-1212-rmv1 absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; the source check and full SHAs; per build the configure line, rc and warnings; srcversion and load line per load; A: result, failing line, log; B: results per run with the lines asked for; the kernel log check; one line each answering: does `remove_empty_vdev` fail on B, and on which line; does it pass 3/3 on P; do the groups removal, alloc_class, zpool_remove, zpool_add and anyraid pass on P (name any test that does not); what was not run.

## Cleanup

Unload the modules; no pool, file or loop device left; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries, and point `current` back where it was); remove the work directory (/var/tmp/task-1212-rmv1); keep the logs (/var/log/task-1212-rmv1); `fstrim -av`. Leave the VM idle.
