TASK-1209-RV2 (from the coordinator session "main"): functional, about 60 minutes with its two builds. It checks the regression tests of an open upstream pull request that we are reviewing, openzfs/zfs#19692 "libzfs: replicate promotion cycles involving the send root": does its new test `rsend_promoted_origin` fail without the fix and pass with it, and does `rsend_008_pos`, which the PR re-enables (it removes a `log_unsupported "Occasionally hangs"` line), pass with the fix? Nothing is pushed or published. Report: /var/log/task-1209-rv2/report.md and the same text as your final message, last line `TASK-1209-RV2 DONE`.

**Time limit:** the report must be your final message within 90 minutes of the start of step 0, whatever happened; say what was not run. VMs 105 and 107 may run other functional tasks at the same time.

## Sources (verify every SHA, abort on mismatch)

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` under /var/tmp/task-1209-rv2/zfs, then `git fetch origin pull/19692/head`: FETCH_HEAD must be `d9b2d5131a5ec16253b98f44ad432dfbddffeddd`, one commit whose parent is `c913da86156eba3243cc1ef515e98d69887654a7` (BASE).
2. Two trees: FIX = a worktree at d9b2d5131a; NOFIX = a worktree at BASE with only the two test files taken from the PR (`git checkout d9b2d5131a -- tests/zfs-tests/tests/functional/rsend/rsend_promoted_origin.ksh tests/zfs-tests/tests/functional/rsend/rsend_008_pos.ksh`).

## Build (each tree)

`./autogen.sh && ./configure --enable-debug && make -j$(nproc)`: rc 0, and quote any `warning:` line outside objtool notes. Load with `scripts/zfs.sh` from that tree; the loaded srcversion must equal `modinfo -F srcversion` of that tree's `module/zfs.ko`, and the load line must say "(DEBUG mode)".

## Step 1: NOFIX (load the NOFIX build)

1. `rsend_promoted_origin` 3 runs: result and duration of each; for a FAIL, quote the log_fail line and the zfs send/recv command and error printed just before it.
2. `rsend_008_pos` 1 run (it may hang: the runner timeout bounds it).

## Step 2: FIX (unload, load the FIX build)

1. `rsend_promoted_origin` 3 runs.
2. `rsend_008_pos` 3 runs.
3. If at least 25 minutes remain before the time limit: `-T rsend` once, its summary and every non-PASS test.

## Rules

- One module load per build; unload (`scripts/zfs.sh -u`) before switching builds, and check the loaded srcversion again after each load.
- All ZTS runs as in earlier tasks: as zts, `env -u DISKS`, the tree writable by zts, `scripts/zfs-tests.sh -t <full path of the .ksh in the tree>` (or `-T <tag>`). A run that exceeds the runner timeout counts as KILLED; do not retry it.
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from each load to its unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace (quote any, with the 30 lines before).
- For every FAIL or KILLED: the log_fail line (or the last 40 lines of the test log) and the test log in full in the log directory.

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 15 GiB free, else stop and report), `id zts`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool process, no leftover test files or `zpool.cache`; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source checks; configure lines, rc, warnings, srcversion and "(DEBUG mode)" per build; a table test x build with each run's result and duration; every FAIL/KILLED with its log_fail line; the `-T rsend` summary if run; the kernel log check per load; what was not run.

## Cleanup

Unload the modules; no pool or loop device left; move the test results out of /var/tmp/test_results into the log directory; remove the work directory (/var/tmp/task-1209-rv2); keep the logs (/var/log/task-1209-rv2); `fstrim -av`. Leave the VM idle.
