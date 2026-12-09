TASK-1209-RV3 (from the coordinator session "main"): functional, about 90 minutes with its three builds; 8 vCPU is enough. It checks two open upstream pull requests that we are reviewing. Nothing is pushed or published. Report: /var/log/task-1209-rv3/report.md and the same text as your final message, last line `TASK-1209-RV3 DONE`.

- openzfs/zfs#19674 "mount: preserve positive temporary mount overrides": `zfs get` should report a temporary `on` (source `temporary`) after `zfs mount -o exec` (or suid, dev, atime) on a dataset whose property is off. Do its changed tests fail without the fix and pass with it, and what does `zfs get` report in three manual cases, with and without the fix?
- openzfs/zfs#19676 "ZED: avoid replacing devices repaired by a concurrent clear": does its new unit test fail without the `spa_vdev_attach()` guard and pass with it?

**Time limit:** the report must be your final message within 120 minutes of the start of step 0, whatever happened; say what was not run. VMs 105 and 106 may run other functional tasks at the same time.

## Sources (verify every SHA, abort on mismatch)

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` under /var/tmp/task-1209-rv3/zfs, then fetch `pull/19674/head` and `pull/19676/head` from origin one at a time and check each FETCH_HEAD: #19674 = `5b047a1a3541cb07debafc2e7595ddf2f2345d70`, #19676 = `7bdefc2506afce1e994a6770ebe0fd90913b531a`; each is one commit whose parent is `c913da86156eba3243cc1ef515e98d69887654a7` (BASE).
2. Trees (git worktrees beside the clone):
   - M-FIX at 5b047a1a35.
   - M-NOFIX at BASE with only #19674's test files taken from it: `git checkout 5b047a1a35 -- tests/zfs-tests/tests/functional/cli_root/zfs_mount/zfs_mount_007_pos.ksh tests/zfs-tests/tests/functional/libzfs/libzfs_mnttab_cache.ksh tests/zfs-tests/cmd/libzfs_mnttab_cache_check.c`.
   - U at 7bdefc2506 (userspace only, step 3).

## Builds

M-NOFIX and M-FIX: `./autogen.sh && ./configure --enable-debug && make -j$(nproc)`: rc 0, quote any `warning:` line outside objtool notes. Load with `scripts/zfs.sh` from that tree; the loaded srcversion must equal `modinfo -F srcversion` of that tree's `module/zfs.ko`, and the load line must say "(DEBUG mode)".

## Step 1: M-NOFIX loaded, then step 2: M-FIX loaded (same content)

1. ZTS, 3 runs each: `cli_root/zfs_mount/zfs_mount_007_pos`, `libzfs/libzfs_mnttab_cache`, `cli_root/zfs_receive/receive-o-x_props_override`. Result and duration of each run.
2. Manual cases, on a pool of your own on two 1 GiB sparse files under the task directory, named `rv3pool`, destroyed afterwards. For each property P in exec, setuid, devices (mount option names: exec/noexec, suid/nosuid, dev/nodev), print `zfs get -H -o property,value,source P <ds>` and the options of that dataset's line in /proc/self/mounts:
   a. `zfs create rv3pool/a` (mounted), then `zfs set P=off rv3pool/a`.
   b. `zfs create -o mountpoint=legacy rv3pool/b`, `mount -t zfs rv3pool/b /var/tmp/task-1209-rv3/mnt-b`, then `zfs set P=off rv3pool/b`; umount afterwards.
   c. `zfs create -o P=off rv3pool/c`, `zfs unmount rv3pool/c`, `zfs mount -o <positive option> rv3pool/c`, then the same with `zfs unmount` and a plain `zfs mount`.
   Destroy the datasets between properties.

## Step 3: unit test of #19676 (userspace; modules unloaded)

In U: `./autogen.sh && ./configure --with-config=user --enable-debug && make -j$(nproc)`, then `make unit T=test_spa_vdev_attach` (if `T=` does not select it, run the built binary `tests/unit/test_spa_vdev_attach` directly and say so): its full output. Then `git checkout c913da8615 -- module/zfs/spa.c`, `make -j$(nproc)` (rc 0), the same unit run and its full output, and `git checkout 7bdefc2506 -- module/zfs/spa.c` to restore.

## Rules

- One module load per build; unload (`scripts/zfs.sh -u`) before switching builds, and check the loaded srcversion again after each load.
- All ZTS runs as in earlier tasks: as zts, `env -u DISKS`, the tree writable by zts, `scripts/zfs-tests.sh -t <full path of the .ksh in the tree>` (or `-T <tag>`). A run that exceeds the runner timeout counts as KILLED; do not retry it.
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from each load to its unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace (quote any, with the 30 lines before).
- For every FAIL or KILLED: the log_fail line (or the last 40 lines of the test log) and the test log in full in the log directory.

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 15 GiB free, else stop and report), `id zts`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool process, no leftover test files or `zpool.cache`; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source checks; configure lines, rc, warnings, srcversion and "(DEBUG mode)" per kernel build; a table test x build with each run's result and duration; every FAIL/KILLED with its log_fail line; the manual cases as a table (case, property, build, value, source, mount options); the two unit-test outputs; the kernel log check per load; what was not run.

## Cleanup

Unload the modules; no pool or loop device left; move the test results out of /var/tmp/test_results into the log directory; remove the work directory (/var/tmp/task-1209-rv3); keep the logs (/var/log/task-1209-rv3); `fstrim -av`. Leave the VM idle.
