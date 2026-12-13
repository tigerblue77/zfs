TASK-1213-XDR2 (from the coordinator session "main"): functional, about 1 h 30; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1213-xdr2/report.md and the same text as your final message, last line `TASK-1213-XDR2 DONE`.

Question: the fork branch of TASK-1212-XDR1 was reordered and its test changed. It now holds, on top of upstream PR 19959's commit b85ef47905: the ZTS test `slog_replay_fs_xattr_dir_replace` (now on a 256 MB vdev instead of 64 MB), the fix, and an older test commit re-applied on top. The code is the same as XDR1's F; only the test's vdev size changed. We want: the test still FAILS on the tree without the fix (T) and PASSES on the tree with it (F), and how long a run takes now.

**Time limit:** the report must be your final message within 2 h 30 of the start of step 0, whatever happened; say what was not run.

The trees belong to tigerblue77. If you run as root, pass `-c safe.directory='*'` to every git command. The transport may show greater-than, less-than and ampersand as HTML entities: read them as the characters.

## Sources and build

1. Under /var/tmp/task-1213-xdr2: `git init -q F && cd F && git fetch -q https://github.com/tigerblue77/zfs xattr-dir-copy-commit-together && git checkout -q FETCH_HEAD`. `git rev-parse HEAD HEAD~1 HEAD~2 HEAD~3` must print `612f4459fd3039fbf1468d381cef2a8a603878f6`, then the fix, then the test, then `b85ef47905...` (report the four full SHAs). `git log -1 --format=%s HEAD~2` must be `ZTS: test xattr=dir values replaced during a commit`, and `grep -n 'truncate -s 256M' tests/zfs-tests/tests/functional/slog/slog_replay_fs_xattr_dir_replace.ksh` must print one line. Stop and report on a mismatch.
2. `git worktree add -q --detach ../T HEAD~2`. In T, `git diff --stat HEAD HEAD~1 -- module include` (run in F) is the fix; T must have the test file and `git -C ../T diff --stat HEAD 612f4459fd -- tests/zfs-tests/tests/functional/slog/slog_replay_fs_xattr_dir_replace.ksh` must print nothing.
3. In each of T and F: `./autogen.sh && ./configure --enable-debug && make -j8`; rc 0; report warnings outside objtool notes.
4. Each part below loads its own tree with `scripts/zfs.sh` (unload the other first with `scripts/zfs.sh -u`); report the srcversion of the built and the loaded zfs.ko each time.

## A. T, the tree without the fix (as zts, `env -u DISKS`, tree writable by zts)

- 3 times: `-t <T>/tests/zfs-tests/tests/functional/slog/slog_replay_fs_xattr_dir_replace.ksh`.
This should FAIL. For each run report PASS/FAIL/KILLED, the time, and from its log every `Frozen pool:` and `Round` note and the `log_fail` line.

## B. F, the tree with the fix

- 10 times: `-t <F>/tests/zfs-tests/tests/functional/slog/slog_replay_fs_xattr_dir_replace.ksh`. This should PASS; for each run the same detail as in A.

A single test still running after 20 min is a hang: see the rules.

## Rules

- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave any other pool alone.
- Kernel log (`journalctl -k`) from each load to its unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace, hung task, "blocked for more than". Quote any with the 30 lines before.
- A hang: capture `ps -eLo pid,tid,stat,comm,wchan:32 | grep -E ' D|txg|zfs|zpool|ksh|python3'`, the kernel stacks of every D task (`cat /proc/<tid>/stack`) and `dmesg | tail -n 150` into the log directory, then stop and report; run no zpool, zfs or zdb command once a hang is suspected. A panic or a module that will not unload: report and stop. No reboot.

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m` (at least 4 GiB available, else stop and report), `df -h /var/tmp` (at least 20 GiB free, else stop and report), `id zts`, `which python3`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool or zdb process, no leftover test files (`/var/tmp/file-vdev*`, `/var/tmp/testdir*`), `/etc/zfs/zpool.cache` absent or empty; the task directories /var/tmp/task-1213-xdr2 and /var/log/task-1213-xdr2 absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; the source checks; the configure lines, rc and warnings; the srcversions; A and B as one table (tree, run, result, time); the notes of A and of B's ten runs; the kernel log check per load; then one line each: does the test fail 3/3 on T; does it pass 10/10 on F; the median run time on F; what was not run.

## Cleanup

The module unloaded; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries, and point `current` back where it was); remove the work directory (/var/tmp/task-1213-xdr2); keep the logs (/var/log/task-1213-xdr2); `fstrim -av`. Leave the VM idle.
