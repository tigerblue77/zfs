TASK-1209-RV5 (from the coordinator session "main"): functional, about 60 minutes; 8 vCPU is enough. A follow-up to TASK-1209-RV4 on the same four trees. Nothing is pushed or published. Report: /var/log/task-1209-rv5/report.md and the same text as your final message, last line `TASK-1209-RV5 DONE`.

Question: in RV4, `cli_root/zfs_mount/zfs_mount_remount` failed on A (master + openzfs/zfs#19626 + openzfs/zfs#19674) inside the `-T zfs_mount` run (filtered runfile), at its first `mount_has_rw_option $MNTPFS`, but passed on C (master) when run alone. The two runs are not comparable (group run vs single run). Its `mount_is_rw` touch succeeded, which a plain directory with nothing mounted on it would also allow, so an earlier test of the group may have left testpool/testfs unmounted. Find out whether either PR causes the failure, or whether it comes from the group run.

**Time limit:** the report must be your final message within 90 minutes of the start of step 0, whatever happened; say what was not run. VMs 105 and 106 may run other functional tasks at the same time.

## Sources and builds

Exactly as in TASK-1209-RV4 (same fresh full clone procedure, same SHAs checked: MASTER `179bd25205744d24eb38186e44b90ab698be5c9d`, #19626 `4c5206510bf2d7ed7dd533391e75de06acc7a17c`, #19674 `5b047a1a3541cb07debafc2e7595ddf2f2345d70`; trees C, B, D, A by cherry-pick; `./configure --enable-debug`, rc 0, warnings, srcversion and "(DEBUG mode)" checks). Loads in the order C, B, D, A.

## Diagnostic copy of the test

In every tree, after `log_onexit cleanup` in `tests/zfs-tests/tests/functional/cli_root/zfs_mount/zfs_mount_remount.ksh`, insert these two lines (and nothing else; show `git diff` of that file):

```
log_note "mounts: $(grep -w zfs /proc/self/mounts | tr '\n' ';')"
log_note "props: $(zfs get -H -o property,value mounted,mountpoint,readonly,canmount $TESTPOOL/$TESTFS | tr '\n' ';')"
```

## ZTS per build (one load each)

1. `cli_root/zfs_mount/zfs_mount_remount` alone (`-t`), 3 runs, on each of C, B, D and A.
2. On C and on A only: `-T zfs_mount` once, with the same filtered runfile as RV4 (the seven tests that act on every pool removed; reuse /var/log/task-1209-rv4/rv4-common.run if it is still there, otherwise rebuild it the same way and show its diff against common.run).
3. For every FAIL of zfs_mount_remount: the two `NOTE: mounts:` / `NOTE: props:` lines, the log_fail line, and the name and result of the test that ran just before it in that run.

## Rules

- One module load per build; unload (`scripts/zfs.sh -u`) before switching builds, and check the loaded srcversion again after each load.
- All ZTS runs as in earlier tasks: as zts, `env -u DISKS`, the tree writable by zts, `scripts/zfs-tests.sh -t <full path of the .ksh in the tree>` (or `-T <tag>` with the filtered runfile). A run that exceeds the runner timeout counts as KILLED; do not retry it.
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from each load to its unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace (quote any, with the 30 lines before).

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 20 GiB free, else stop and report), `id zts`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool process, no leftover test files or `zpool.cache`; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source checks; per build the configure line, rc, warnings, srcversion and load line; a table build x run for zfs_mount_remount alone (result, duration); the two group runs as a table (test, C result, A result) with totals; for each FAIL the diagnostic notes and log_fail line; the kernel log check per load; what was not run.

## Cleanup

Unload the modules; no pool or loop device left; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries); remove the work directory (/var/tmp/task-1209-rv5); keep the logs (/var/log/task-1209-rv5); `fstrim -av`. Leave the VM idle.
