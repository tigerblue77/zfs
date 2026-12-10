TASK-1210-ACF2 (from the coordinator session "main"): functional, about 40 minutes; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1210-acf2/report.md and the same text as your final message, last line `TASK-1210-ACF2 DONE`.

Question: the master test `functional/anyraid/anyraid_create_child_fails` fails now and then in CI at `log_must umount $MNT` with "target is busy": the vdev file that failed to open is closed by a `vdev_open` taskq thread, and the kernel releases a file closed by a kernel thread a few milliseconds later (TASK-1210-ACF1 on another VM traced this). Commit `f4d530cefd71f665fb2802fd0c148a8d6345b733` (fork branch rb1210-acf, parent `03a489c79c`) changes that line to `log_must_busy umount $MNT`. On a fast VM the test passes anyway, because the commands between `zpool create` and `umount` take longer than the release. This task checks the change on a variant of the test where `umount` comes right after `zpool create`.

**Time limit:** the report must be your final message within 60 minutes of the start of step 0, whatever happened; say what was not run.

## Sources and build

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` under /var/tmp/task-1210-acf2/zfs; `origin/master` must contain `03a489c79c`. `git fetch https://github.com/tigerblue77/zfs rb1210-acf`: FETCH_HEAD must be `f4d530cefd71f665fb2802fd0c148a8d6345b733`, its parent `03a489c79c`, and `git diff --stat 03a489c79c FETCH_HEAD` must name only `tests/zfs-tests/tests/functional/anyraid/anyraid_create_child_fails.ksh`. Stop and report if a check fails. Check it out detached.
2. `./autogen.sh && ./configure --enable-debug && make -j$(nproc)`, modules and userspace; rc 0, report warnings outside objtool notes. Load the module once with the tree's `scripts/zfs.sh`; report the srcversion of the built and loaded zfs.ko and the load line.

## A. The test as committed

As zts (`env -u DISKS`, the tree writable by zts), `scripts/zfs-tests.sh -t <full path of anyraid_create_child_fails.ksh>` 20 times, waiting at least 2 seconds between runs (two runs started in the same second collide on the results directory). Report PASS and FAIL counts, and for each FAIL the ERROR line.

## B. Two variants, umount right after zpool create

In the same directory as the test, create two uncommitted copies, `acf2_old.ksh` and `acf2_new.ksh` (mode 0755), identical to the committed test except:
- The three lines `cat $OUT`, `log_must grep -q "one or more devices could not be opened" $OUT` and `log_mustnot poolexists $TESTPOOL` move to just after the umount line, so the umount directly follows the `log_mustnot eval "timeout ..."` command.
- `acf2_old.ksh` uses `log_must umount $MNT` (as on master); `acf2_new.ksh` keeps `log_must_busy umount $MNT` (and its comment).
Show `diff -u` of each copy against the committed test in the report. Run each 10 times as in A (full path), alternating old and new. Report, per variant, PASS and FAIL counts; for each FAIL the ERROR line; and for `acf2_new.ksh`, how many runs logged a `Retry in 1 seconds` line for the umount and whether any needed a second retry. Remove both copies afterwards and check that `git status --short` is empty.

## Rules

- One module load for the whole task; unload (`scripts/zfs.sh -u`) at the end.
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from the load to the unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace (quote any, with the 30 lines before).

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 10 GiB free, else stop and report), `id zts`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool or zdb process, no tmpfs mounted under /var/tmp, no leftover test files or `zpool.cache`; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source checks; build rc, warnings, srcversion and load line; A counts; B diffs and counts per variant with the failing lines and the retry counts; the kernel log check; one line each answering: does the committed test pass 20 of 20; does `acf2_old.ksh` fail with "target is busy"; does `acf2_new.ksh` pass, and after how many retries; what was not run.

## Cleanup

Unload the modules; no pool, file, tmpfs mount or loop device left; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries, and point `current` back where it was); remove the work directory (/var/tmp/task-1210-acf2); keep the logs (/var/log/task-1210-acf2); `fstrim -av`. Leave the VM idle.
