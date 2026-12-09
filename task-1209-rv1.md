TASK-1209-RV1 (from the coordinator session "main"): functional, about 60 minutes with its two builds. It checks the regression test of an open upstream pull request that we are reviewing, openzfs/zfs#19847 "zvol: avoid write callbacks during minor replay": does its new test fail without the fix and pass with it, and do the zvol_misc tests that fail on upstream CI (zvol_misc_volmode_race, zvol_misc_zil) behave differently with the fix? Nothing is pushed or published. Report: /var/log/task-1209-rv1/report.md and the same text as your final message, last line `TASK-1209-RV1 DONE`.

**Time limit:** the report must be your final message within 90 minutes of the start of step 0, whatever happened; say what was not run. VMs 106 and 107 may run other functional tasks at the same time.

## Sources (verify every SHA, abort on mismatch)

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` under /var/tmp/task-1209-rv1/zfs, then `git fetch origin pull/19847/head`: FETCH_HEAD must be `59d31961f3dc0daf78e19db23a802d0c4fb57e50`. `git merge-base` of it with origin/master must be `c913da86156eba3243cc1ef515e98d69887654a7` (BASE). Its first commit above BASE must be `8e908b42f224015d22ea696bd670f78aa1e4b3ad` and change only module/os/freebsd/zfs/zvol_os.c and module/os/linux/zfs/zvol_os.c.
2. Two trees: FIX = a worktree at 59d31961f3 (`git worktree add --detach ../fix 59d31961f3`); NOFIX = a worktree at BASE with only the new test file taken from the PR (`git worktree add --detach ../nofix c913da8615`, then in it `git checkout 59d31961f3 -- tests/zfs-tests/tests/functional/zvol/zvol_misc/zvol_misc_snapdev_held.ksh`). `git diff 59d31961f3 --stat` in NOFIX must list only the two zvol_os.c files, common.run and Makefile.am.

## Build (each tree)

`./autogen.sh && ./configure --enable-debug && make -j$(nproc)`: rc 0, and quote any `warning:` line outside objtool notes. Load with `scripts/zfs.sh` from that tree; the loaded srcversion must equal `modinfo -F srcversion` of that tree's `module/zfs.ko`, and the load line must say "(DEBUG mode)".

## Step 1: NOFIX (load the NOFIX build)

1. `zvol_misc_snapdev_held` 3 runs: result and duration of each.
2. `zvol_misc_volmode_race` 3 runs and `zvol_misc_zil` 1 run: result and duration of each.

## Step 2: FIX (unload, load the FIX build)

Same as step 1, in the same order.

## Rules

- One module load per build; unload (`scripts/zfs.sh -u`) before switching builds, and check the loaded srcversion again after each load.
- All ZTS runs as in earlier tasks: as zts, `env -u DISKS`, the tree writable by zts, `scripts/zfs-tests.sh -t <full path of the .ksh in the tree>` (or `-T <tag>`). A run that exceeds the runner timeout counts as KILLED; do not retry it.
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from each load to its unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace (quote any, with the 30 lines before).
- For every FAIL or KILLED: the log_fail line (or the last 40 lines of the test log) and the test log in full in the log directory.

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 15 GiB free, else stop and report), `id zts`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool process, no leftover test files or `zpool.cache`; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source checks; configure lines, rc, warnings, srcversion and "(DEBUG mode)" per build; a table test x build (NOFIX, FIX) with each run's result and duration; every FAIL/KILLED with its log_fail line; the kernel log check per load; what was not run.

## Cleanup

Unload the modules; no pool or loop device left; move the test results out of /var/tmp/test_results into the log directory; remove the work directory (/var/tmp/task-1209-rv1); keep the logs (/var/log/task-1209-rv1); `fstrim -av`. Leave the VM idle.
