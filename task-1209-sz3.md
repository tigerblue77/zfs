TASK-1209-SZ3 (from the coordinator session "main"): functional, about 20 minutes with its build. It follows TASK-1209-SZ2 (this VM), whose report showed that `zpool list -v` and `zpool status -o` now agree on every pool and vdev row, but that the changed test `zpool_status_-o` failed 3/3 on its own parsing (`only 3 rows of 'zpool list -v'`): it dropped the pool row of `zpool list -v -H`, which has no leading tab, and required 5 rows of a pool that has 4. Commit 3646c3cadb replaces 3f8b0fda91 with only that test fixed: it keeps every row with at least 5 tab-separated fields and requires exactly one row per word of the pool's layout plus one for the pool. The point: does the test now pass, and does the `zpool_status` group pass? Nothing is pushed or published. Report: /var/log/task-1209-sz3/report.md and the same text as your final message, last line `TASK-1209-SZ3 DONE`.

**Time limit:** the report must be your final message within 45 minutes of the start of step 0, whatever happened; say what was not run. VMs 106 and 107 may run other functional tasks at the same time.

## Sources (verify every SHA, abort on mismatch)

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` master under /var/tmp/task-1209-sz3/zfs. `9a9729c0d15ef20266fb3dc46f033715409354ca` must be an ancestor of it.
2. `sz3.bundle` from the same vm-tasks-1118 commit as this file (`git cat-file blob FETCH_HEAD:sz3.bundle > ...`): sha256 `d2f7244bed98ed787b7f0fdab75808fe723fb3e77f1ccc1d2195a277360fb456`. `git bundle verify` must say it is okay, with one ref `refs/heads/status-o-listv` requiring `9a9729c0d1`. Fetch it into the clone.
3. The ref must be `3646c3cadb4c85f06243c9a30082b814366e951c`, tree `4ee9349ef3ea7940427bb91c5a4c730b90f47a10`, parent `eb8873a2abd8bd62770b6330903e5a070bcec9f0`. `tests/zfs-tests/tests/functional/cli_root/zpool_status/zpool_status_-o.ksh` at the ref: mode 100755, sha256 of its content `761dbf7d30c0fa24444bc7d6a58f3766201cc1bcbe8351a8a8e69aa43123c241`. Against 3f8b0fda91 (not in the bundle), only that test changed.

## Build

`git checkout -q --detach 3646c3cadb`, `./autogen.sh && ./configure --enable-debug && make -j$(nproc)`: rc 0, and quote any `warning:` line outside objtool notes. Load with `scripts/zfs.sh`; the loaded srcversion must equal `modinfo -F srcversion` of the tree's `module/zfs.ko`, and the load line must say "(DEBUG mode)".

## Step 1: ZTS

All runs with zts and `env -u DISKS`, the tree writable by zts, as in TASK-1209-SZ2.

1. `zpool_status_-o` alone (`-t` with its path), 3 runs: per run, result and duration; quote from the first run's log the four `log_note` blocks of `check_list_space` (`zpool list -v ...:` and `zpool status ... -o:` for the mirror and the raidz1 pool, with and without -p). For a FAIL, the log_fail line and the 40 lines before it, and the test's log in full in the log directory.
2. `-T zpool_status` once: the summary, and every non-PASS test with its log_fail line.

## Rules

- One module load for both steps.
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from the load to the unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace (quote any).

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 15 GiB free, else stop and report), `id zts`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool process, no leftover test files or `zpool.cache`; `/var/tmp/task-1209-sz3` and `/var/log/task-1209-sz3` absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source checks; configure line, rc, warnings, srcversion, "(DEBUG mode)"; step 1 results with the quoted notes; the kernel log check; what was not run.

## Cleanup

Unload the modules (`scripts/zfs.sh -u`); no pool or loop device left; move the test results out of /var/tmp/test_results into the log directory; remove /var/tmp/task-1209-sz3; keep the logs under /var/log/task-1209-sz3; `fstrim -av`. Leave the VM idle.
