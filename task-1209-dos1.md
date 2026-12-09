TASK-1209-DOS1 (from the coordinator session "main"): functional, about 35 minutes with its builds. It checks an upstream pull request by another author before we review it: openzfs/zfs pull 20187, "Linux: attribute ioctls honour read-only mounts". Commit 7fed7d2810 adds the test `write_dos_attrs_ro_bind` (attribute changes through a read-only bind mount of a writable dataset: chattr, `zfs project`, `zfs rewrite`, and the ZFS DOS-flag ioctl through `write_dos_attributes`); commit fbeed6c431 makes `zpl_ioctl_setflags`, `zpl_ioctl_setxattr` and `zpl_ioctl_setdosflags` return EROFS when the file was opened through a read-only mount. Expected: on master plus the test commit only, the test FAILS, and only at its `write_dos_attributes` steps (on recent kernels the VFS already refuses chattr and project changes through a read-only mount, and `zfs rewrite` fails at its write open); with both commits it PASSES; nothing else in the related groups changes. Nothing is pushed or published. Report: /var/log/task-1209-dos1/report.md and the same text as your final message, last line `TASK-1209-DOS1 DONE`.

**Time limit:** the report must be your final message within 60 minutes of the start of step 0, whatever happened; say what was not run. VMs 105 and 107 may run other functional tasks at the same time.

## Sources (verify every SHA, abort on mismatch)

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` master under /var/tmp/task-1209-dos1/zfs. `94882dbc350335150bd32c8e2fdfbd724777478a` must be an ancestor of it.
2. In that clone, `git fetch https://github.com/openzfs/zfs pull/20187/head`: FETCH_HEAD must be `fbeed6c43101d4fbb9400c4c18c813c39242fd11`, with parent `7fed7d2810c3a0caa1bad721163c5292aaf8175c`.

## Trees

- A: `git checkout -q -b dos1-a 94882dbc35`, then `git cherry-pick 7fed7d2810` (test only). It must apply without conflict.
- B: on top of A, `git cherry-pick fbeed6c431` (the fix). It must apply without conflict.

`git diff --stat 94882dbc35` must list, for A, `tests/runfiles/linux.run`, `tests/zfs-tests/cmd/linux_dos_attributes/write_dos_attributes.c`, `tests/zfs-tests/tests/Makefile.am` and the new `write_dos_attrs_ro_bind.ksh` (mode 100755); for B, those plus `include/os/linux/kernel/linux/vfs_compat.h` and `module/os/linux/zfs/zpl_file.c`.

## Builds

A: `./autogen.sh && ./configure --enable-debug && make -j$(nproc)`; B: `make -j$(nproc)` after the cherry-pick. rc 0 each; quote any `warning:` line outside objtool notes. Load with `scripts/zfs.sh` (B: `scripts/zfs.sh -u` first); the loaded srcversion must equal `modinfo -F srcversion` of the tree's `module/zfs.ko`, and the load line must say "(DEBUG mode)".

## Step 1: ZTS

All runs with zts and `env -u DISKS`, the tree writable by zts, as in earlier tasks; `uname -r` in the report.

1. On A: `write_dos_attrs_ro_bind` (`-t` with its absolute path) 3 runs. Per run: result, duration, and for a FAIL the log_fail line with the 30 lines before it. Say which assertions passed before the failing one (chattr, `zfs project`, `zfs rewrite`, `write_dos_attributes`), i.e. whether the failure is at a `write_dos_attributes` step.
2. On B: the same test 3 runs (expected PASS), then `-T dos_attributes` once and the `[tests/functional/projectquota]` group of `common.run` once (`-T projectquota` if that tag selects it, else list what you ran). Per run: summary and every non-PASS test with its log_fail line.
3. On B, by hand on a scratch pool of 3 file vdevs under /var/tmp/task-1209-dos1 (not a block device): make a dataset and a file in it, bind-mount the dataset's mountpoint read-only elsewhere (`mount --bind` then `mount -o remount,bind,ro`), and quote the exact errors of `chattr +d` and `write_dos_attributes offline` (the tree's `tests/zfs-tests/cmd/write_dos_attributes`) through the read-only bind; then `mount -o remount,bind,rw` the bind and show that both now succeed. Unmount and destroy the pool.

## Rules

- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from each load to its unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace, WARNING (quote any).

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 15 GiB free, else stop and report), `id zts`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool process, no leftover test files or `zpool.cache`; `/var/tmp/task-1209-dos1` and `/var/log/task-1209-dos1` absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source checks; per build: configure line, rc, warnings, srcversion, "(DEBUG mode)"; step 1 results as a table (tree, test, run, result, duration) with the quoted failing steps; the step 1.3 transcript; the kernel log checks; what was not run.

## Cleanup

Unload the modules; no pool, bind mount or loop device left; move the test results out of /var/tmp/test_results into the log directory; remove /var/tmp/task-1209-dos1; keep the logs under /var/log/task-1209-dos1; `fstrim -av`. Leave the VM idle.
