TASK-1210-INI4 (second version: the first had a wrong commit count in step 1) (from the coordinator session "main"): functional, about 45 minutes; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1210-ini4/report.md and the same text as your final message, last line `TASK-1210-INI4 DONE`.

Question: the test `functional/cli_root/zpool_initialize/zpool_initialize_verify_checksums` was changed to export the pool, run `zdb -e -cc`, and import it again. In CI that version failed on two jobs with:

    SUCCESS: zpool export testpool
    failed to find config for pool 'testpool': more than one matching pool
    zdb: can't open 'testpool': Invalid argument
    ERROR: zdb -e -cc testpool exited 1

because another test disk still carried the label of an exported pool named `testpool`. Commit `80635fa98fadb45b279ec4495c3e9c341be932fc` names the pool by its guid instead (`zdb -e -cc $guid`, `zpool import $guid`), as the master test `functional/fault/suspend_zil_keep_first` does. This task checks that the old version fails and the new one passes when such a stale label exists, and that the new one passes normally.

**Time limit:** the report must be your final message within 60 minutes of the start of step 0, whatever happened; say what was not run.

## Sources and build

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` under /var/tmp/task-1210-ini4/zfs; `origin/master` must contain `03a489c79c`. `git fetch https://github.com/tigerblue77/zfs rb1210-20097`: FETCH_HEAD must be `80635fa98fadb45b279ec4495c3e9c341be932fc`; `git log --oneline --reverse 03a489c79c..FETCH_HEAD` must list exactly 3 commits, oldest first `5710c9dbdf`, `4b3dbddd66`, `80635fa98f` (the branch is based on an older master, `a1f4465b17`; that is expected, test that tree as it is); and `git diff --stat FETCH_HEAD~1 FETCH_HEAD` must name only `tests/zfs-tests/tests/functional/cli_root/zpool_initialize/zpool_initialize_verify_checksums.ksh`. Stop and report if a check fails. Check FETCH_HEAD out detached.
2. Save the old version of the test for part B: `git fetch https://github.com/tigerblue77/zfs 1b7fc10757f3cc545cbe4b6914b1ddb783685ab6` (if the fetch by SHA is refused, report it and skip `ini4_old.ksh` in B) and `git show 1b7fc10757f3cc545cbe4b6914b1ddb783685ab6:tests/zfs-tests/tests/functional/cli_root/zpool_initialize/zpool_initialize_verify_checksums.ksh > /var/tmp/task-1210-ini4/old.ksh`.
3. `./autogen.sh && ./configure --enable-debug && make -j$(nproc)`, modules and userspace; rc 0, report warnings outside objtool notes. Load the module once with the tree's `scripts/zfs.sh`; report the srcversion of the built and loaded zfs.ko and the load line.

## A. The test as committed

As zts (`env -u DISKS`, the tree writable by zts), `scripts/zfs-tests.sh -t <full path of zpool_initialize_verify_checksums.ksh>` 5 times, waiting at least 2 seconds between runs (two runs started in the same second collide on the results directory). Then once `scripts/zfs-tests.sh -T zpool_initialize`. Report PASS and FAIL counts, and for each FAIL the ERROR line and the 10 lines before it.

## B. With a stale label of an exported `testpool` on another disk

In the test's directory, create two uncommitted copies (mode 0755):
- `ini4_new.ksh`: the committed test;
- `ini4_old.ksh`: `/var/tmp/task-1210-ini4/old.ksh`.

In each copy, insert these lines just after the `log_onexit cleanup` line:

```
DISK2=$(echo $DISKS | awk '{print $2}')
log_must zpool create -f $TESTPOOL $DISK2
typeset stale=$(get_pool_prop guid $TESTPOOL)
log_must zpool export $TESTPOOL
log_note "stale exported $TESTPOOL on $DISK2, guid $stale"
```

and at the end of the copy's `cleanup` function:

```
	if [[ -n "$stale" ]] && zpool import -N $stale stalepool; then
		zpool destroy stalepool
	fi
```

Show `diff -u` of each copy against the committed test in the report. Run each 3 times as in A (full path), alternating new and old. Report per variant PASS and FAIL counts, and for each FAIL the ERROR line and the 10 lines before it. After each run, check that `zpool list -H` is empty and no loop device is left (`losetup -a`); report and stop B if not. Remove both copies afterwards and check that `git status --short` is empty.

## Rules

- One module load for the whole task; unload (`scripts/zfs.sh -u`) at the end.
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from the load to the unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace (quote any, with the 30 lines before).

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 10 GiB free, else stop and report), `id zts`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool or zdb process, no tmpfs mounted under /var/tmp, no leftover test files or `zpool.cache`; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source checks; build rc, warnings, srcversion and load line; A counts (single test and group); B diffs and counts per variant with the failing lines; the kernel log check; one line each answering: does the committed test pass 5 of 5 and the zpool_initialize group pass; does `ini4_old.ksh` fail with "more than one matching pool"; does `ini4_new.ksh` pass 3 of 3; what was not run.

## Cleanup

Unload the modules; no pool, file, tmpfs mount or loop device left; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries, and point `current` back where it was); remove the work directory (/var/tmp/task-1210-ini4); keep the logs (/var/log/task-1210-ini4); `fstrim -av`. Leave the VM idle.
