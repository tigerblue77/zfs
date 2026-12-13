TASK-1213-MIR1 (from the coordinator session "main"): functional, about 1 h 45; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1213-mir1/report.md and the same text as your final message, last line `TASK-1213-MIR1 DONE`.

Question: upstream issue 8688 reports checksum errors on a disk just re-attached to a mirror while scrubs run, with a reproducer: two 200 MB RAM disks in a mirror, a dd rewrite loop, a zpool scrub loop and a detach/attach loop running together. Upstream PR 20149 (head 2f7c882243, "Don't count copies known to be stale as scrub checksum errors") is said to fix it. We want that reproducer's numbers on master 47e36ce1d5 (M) and on that master with the PR's commit (P): how often CKSUM shows during the loops, whether a scrub after the loops still finds errors, and whether any checksum ereport is posted.

**Time limit:** the report must be your final message within 2 h 45 of the start of step 0, whatever happened; say what was not run.

The trees belong to tigerblue77. If you run as root, pass `-c safe.directory='*'` to every git command. The transport may show greater-than, less-than and ampersand as HTML entities: read them as the characters.

## Sources and build

1. Under /var/tmp/task-1213-mir1: `git init -q M && cd M && git fetch -q https://github.com/openzfs/zfs 47e36ce1d587e8048b2a0596c4c95e95a932c99d && git checkout -q FETCH_HEAD`; `git rev-parse HEAD` must print `47e36ce1d587e8048b2a0596c4c95e95a932c99d`.
2. `git worktree add -q --detach ../P HEAD`; in P: `git fetch -q https://github.com/openzfs/zfs refs/pull/20149/head`, `git rev-parse FETCH_HEAD` must print `2f7c8822436add7f849ec7f4bfb38e9229d1e9c9` (report it if not, and use that SHA as fetched only if `git log -1 --format=%s FETCH_HEAD` is the subject above), then `git -c user.name=t -c user.email=t@t cherry-pick FETCH_HEAD`; rc 0; `git diff --stat HEAD~1 HEAD | tail -1` should print 8 files changed, 336 insertions, 5 deletions.
3. In each of M and P: `./autogen.sh && ./configure --enable-debug && make -j8`; rc 0; report warnings outside objtool notes.
4. The script: `curl -fsSL -o /var/tmp/task-1213-mir1/mir1-run.sh https://raw.githubusercontent.com/tigerblue77/zfs/vm-tasks-1118/mir1-run.sh`; `sha256sum` must print `5c6796f2df8d622bebb93529f14322762bccf721128e843a4909d06fc74fb691`. Read it before running it.
5. RAM disks: `modprobe brd rd_nr=2 rd_size=204800`; /dev/ram0 and /dev/ram1 must exist, 200 MiB each (`blockdev --getsize64`: 209715200).

## Runs

Four runs, in this order: M, P, M, P. For each: load the tree with `scripts/zfs.sh` (unload the other first with `scripts/zfs.sh -u`; report the srcversion of the built and the loaded zfs.ko), then as root `BIN=<tree> bash /var/tmp/task-1213-mir1/mir1-run.sh 600 /var/log/task-1213-mir1/<n>-<M|P>`. Each run takes about 11 min. Report its SUMMARY line, the last 5 lines of its `cycles` file, its `fail` file if any, and the `scan:` and config lines of `status-loops` and `status-final`.

A run still going after 20 min is a hang: see the rules.

## Rules

- Touch no block device of the VM other than /dev/ram0 and /dev/ram1, and no pool this task did not create; never `zpool import -a`; leave any other pool alone.
- Kernel log (`journalctl -k`) from each load to its unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace, hung task, "blocked for more than". Quote any with the 30 lines before.
- A hang: capture `ps -eLo pid,tid,stat,comm,wchan:32 | grep -E ' D|txg|zfs|zpool|dd'`, the kernel stacks of every D task (`cat /proc/<tid>/stack`) and `dmesg | tail -n 150` into the log directory, then stop and report; run no zpool, zfs or zdb command once a hang is suspected. A panic or a module that will not unload: report and stop. No reboot.

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m` (at least 4 GiB available, else stop and report), `df -h /var/tmp` (at least 20 GiB free, else stop and report); no zfs or spl module, no brd module and no /dev/ram*, no pool, no loop device, no zed, no stuck zpool or zdb process, `/etc/zfs/zpool.cache` absent or empty; the task directories /var/tmp/task-1213-mir1 and /var/log/task-1213-mir1 absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; the source checks; the configure lines, rc and warnings; the srcversions; one table of the four runs (tree, polls, polls with CKSUM, max CKSUM, cycles, cycles ending with CKSUM on ram1, failures, checksum ereports, ranged scrubs, final CKSUM of ram0 and ram1, final scan line); the details above per run; the kernel log check per load; then one line each: does M show CKSUM during the loops; does P; does the final scrub find errors on M; on P; are checksum ereports posted on M; on P; what was not run.

## Cleanup

The module unloaded; `rmmod brd`; remove the work directory (/var/tmp/task-1213-mir1); keep the logs (/var/log/task-1213-mir1). Leave the VM idle.
