TASK-1212-ZLR1 (from the coordinator session "main"): userspace only, about 2 h; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1212-zlr1/report.md and the same text as your final message, last line `TASK-1212-ZLR1 DONE`.

Question: upstream PR 20148 (ours, "zfs rewrite -b"), rebased on master 47e36ce1d5, whose `dn_maxblkid` is now raised without a lock. Its first commit adds `dmu_object_swap_data()`, which exchanges the block trees of two objects, and a ztest function `ztest_dmu_object_swap_data` that calls it among the other ztest functions; the swap now stores `dn_maxblkid` atomically. We want a debug userspace build of that head (libzpool is built with assertions) run under `scripts/zloop.sh` for 90 minutes: how many ztest runs, how many crashes or assertion failures, and the details of any.

**Time limit:** the report must be your final message within 2 h 30 of the start of step 0, whatever happened; say what was not run.

The trees belong to tigerblue77. If you run as root, pass `-c safe.directory='*'` to every git command. The transport may show greater-than, less-than and ampersand as HTML entities: read them as the characters.

## Sources and build

1. Under /var/tmp/task-1212-zlr1: `git init -q zfs && cd zfs && git fetch -q https://github.com/tigerblue77/zfs rb1212b-20148 && git checkout -q FETCH_HEAD`. `git rev-parse HEAD 'HEAD^{tree}' HEAD~1` must print `3fa0e78401b256500ec07eb5172747f39e6e93ba`, `225a732412cc7f321700f91ce10208d9194f1a61`, `26ba4776be8b35ff40bb8bd7118c167f53adf1c6`. Stop and report on a mismatch.
2. `./autogen.sh && ./configure --enable-debug --with-config=user && make -j8`; rc 0; report warnings. `./ztest -h` must print its usage (the libtool wrapper in the tree root).

## A. zloop (as root, so that it can set the core pattern)

Record `cat /proc/sys/kernel/core_pattern` and `ulimit -c` first. Then, from a new empty directory /var/tmp/task-1212-zlr1/run (zloop writes ztest.out and ztest.history in its current directory, and deletes its work directory between runs):

`cd /var/tmp/task-1212-zlr1/run && setsid nohup /var/tmp/task-1212-zlr1/zfs/scripts/zloop.sh -t 5400 -f /var/tmp/task-1212-zlr1/run/work -c /var/tmp/task-1212-zlr1/run/cores -m 3 > zloop.log 2>&1 &`

Poll it every few minutes. It is a hang if no new line reaches ztest.history for 20 min: then capture `ps -eLo pid,tid,stat,comm,wchan:32 | grep -E 'ztest|zdb'` and `tail -n 50 ztest.out` into the log directory, kill that ztest (only that pid; zloop goes on with the next run) and say so. If zloop is still running 1 h 50 after its start, kill it and say so.

Then report: the `zloop finished, N crashes found` line; the number of ztest runs (`grep -c '^.*ztest ' ztest.history` or the lines that start a run); every line of ztest.history that holds `===` or `WARNING`; for each crash directory under `cores/`: its `ztest.out` tail (40 lines), the assertion or signal, and `gdb -batch -ex 'thread apply all bt' <ztest binary> <core>` if gdb is installed (install nothing). Keep ztest.history, zloop.log and every crash directory in the log directory; `grep -n swap_data ztest.out cores/*/ztest.out 2>/dev/null | head` (any mention of the swap in the outputs).

## Rules

- Userspace only: load no module, touch no pool, block device or loop device. Never `zpool import`. ztest's file vdevs live under the run directory.
- Leave `/proc/sys/kernel/core_pattern` as it was at preflight when you finish (zloop restores it if it ends normally; restore it yourself if it was killed).

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m` (at least 4 GiB available, else stop and report), `df -h /var/tmp` (at least 15 GiB free, else stop and report); no ztest, zdb or zloop process running; /var/tmp/task-1212-zlr1 and /var/log/task-1212-zlr1 absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; the source check; the configure line, rc and warnings; the core pattern before and after; A (runs, crashes, `===`/`WARNING` lines, crash details); then one line each: did any ztest run fail, and on what; what was not run.

## Cleanup

Copy the logs and crash directories to /var/log/task-1212-zlr1; remove /var/tmp/task-1212-zlr1 (with the core files once copied: keep at most 3 cores, compressed); `fstrim -av`. Leave the VM idle.
