TASK-1212-XDR1 (from the coordinator session "main"): functional, about 2 h; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1212-xdr1/report.md and the same text as your final message, last line `TASK-1212-XDR1 DONE`.

Question: a fork branch adds two commits on top of upstream PR 19959's head (7dbea19b48). The first adds a ZTS test, `slog_replay_fs_xattr_dir_replace`, which replaces an xattr=dir user xattr while the fsync(2) of another file is committed, then replays the log from a copy of the device and checks that the xattr holds a value it had. The second is the fix: an xattr file's log records hold their data from the start, and the truncate and the write are moved to the sync list together once both are logged. We want: the new test FAILS on the tree without the fix (T) and PASSES on the tree with it (F), and the slog, xattr and acl groups pass on F, with a clean kernel log.

**Time limit:** the report must be your final message within 3 h of the start of step 0, whatever happened; say what was not run.

The trees belong to tigerblue77. If you run as root, pass `-c safe.directory='*'` to every git command. The transport may show greater-than, less-than and ampersand as HTML entities: read them as the characters.

## Sources and build

1. Under /var/tmp/task-1212-xdr1: `git init -q F && cd F && git fetch -q https://github.com/tigerblue77/zfs xattr-dir-copy-commit-together && git checkout -q FETCH_HEAD`. `git rev-parse HEAD HEAD~1 HEAD~2` must print `4f5c03c48136da73f90d41a78c1e5dfa2570458f`, `5dd834d7afda9635d7b1155ad7aff4e39965e5b0`, `7dbea19b48955b92be2db2a7a453009a14af16b9`. Stop and report on a mismatch.
2. `git worktree add -q --detach ../T HEAD~1`. In T, `git rev-parse HEAD` must print `5dd834d7afda9635d7b1155ad7aff4e39965e5b0`, and `git diff --stat HEAD 4f5c03c481 -- tests` must print nothing (T has the test and not the fix).
3. In each of T and F: `./autogen.sh && ./configure --enable-debug && make -j8`; rc 0; report warnings outside objtool notes.
4. Each part below loads its own tree with `scripts/zfs.sh` (unload the other first with `scripts/zfs.sh -u`); report the srcversion of the built and the loaded zfs.ko each time.

## A. T, the tree without the fix (as zts, `env -u DISKS`, tree writable by zts)

- 3 times: `-t <T>/tests/zfs-tests/tests/functional/slog/slog_replay_fs_xattr_dir_replace.ksh`.
This should FAIL. For each run report PASS/FAIL/KILLED, the time, and from its log every `Frozen pool:` and `Live pool:` note and the `log_fail` line.

## B. F, the tree with the fix

- 5 times: `-t <F>/tests/zfs-tests/tests/functional/slog/slog_replay_fs_xattr_dir_replace.ksh`. This should PASS; for each run the same detail as in A.
- Once each: `-T slog`, `-T xattr`, `-T acl`. Report every test that is not PASS, with its failing line, and keep its log.

A single test still running after 20 min, or a group after 60 min, is a hang: see the rules.

## Rules

- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave any other pool alone.
- Kernel log (`journalctl -k`) from each load to its unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace, hung task, "blocked for more than". Quote any with the 30 lines before.
- A hang: capture `ps -eLo pid,tid,stat,comm,wchan:32 | grep -E ' D|txg|zfs|zpool|ksh|python3'`, the kernel stacks of every D task (`cat /proc/<tid>/stack`) and `dmesg | tail -n 150` into the log directory, then stop and report; run no zpool, zfs or zdb command once a hang is suspected. A panic or a module that will not unload: report and stop. No reboot.

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m` (at least 4 GiB available, else stop and report), `df -h /var/tmp` (at least 20 GiB free, else stop and report), `id zts`, `which python3`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool or zdb process, no leftover test files (`/var/tmp/file-vdev*`, `/var/tmp/testdir*`), `/etc/zfs/zpool.cache` absent or empty; the task directories /var/tmp/task-1212-xdr1 and /var/log/task-1212-xdr1 absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; the source checks; the configure lines, rc and warnings; the srcversions; A and B as one table (tree, test, run, result, time); the notes of A and of B's five runs; the kernel log check per load; then one line each: does the new test fail 3/3 on T; does it pass 5/5 on F; do `-T slog`, `-T xattr` and `-T acl` pass on F; what was not run.

## Cleanup

The module unloaded; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries, and point `current` back where it was); remove the work directory (/var/tmp/task-1212-xdr1); keep the logs (/var/log/task-1212-xdr1); `fstrim -av`. Leave the VM idle.
