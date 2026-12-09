TASK-1209-SZ2 (from the coordinator session "main"): functional, about 35 minutes with its build. It follows TASK-1209-SZ1 (VM 107). `zpool status -o` (the PR of commit eb8873a2ab) showed the vdev properties `size`, `allocated`, `free` and `capacity`, which disagree with `zpool list -v` (a 100M file vdev: 80M vs 100M; mirror and raidz leaves: 0). Commit 3f8b0fda91, on top of it, makes `zpool status -o` take those four values for vdev rows from the vdev stats with the rules `zpool list -v` uses, and changes the test `zpool_status_-o` to compare the two commands. Only `cmd/zpool`, a man page and that test change; the kernel modules are as in eb8873a2ab. The point: does the changed test pass, does the `zpool_status` group still pass, and do `zpool list -v` and `zpool status -o` now print the same four values on every row, including log, cache and spare rows? Nothing is pushed or published. Report: /var/log/task-1209-sz2/report.md and the same text as your final message, last line `TASK-1209-SZ2 DONE`.

**Time limit:** the report must be your final message within 70 minutes of the start of step 0, whatever happened; say what was not run. VMs 106 and 107 may run other functional tasks at the same time.

## Sources (verify every SHA, abort on mismatch)

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` master under /var/tmp/task-1209-sz2/zfs. `9a9729c0d15ef20266fb3dc46f033715409354ca` must be an ancestor of it.
2. `sz2.bundle` from the same vm-tasks-1118 commit as this file (`git cat-file blob FETCH_HEAD:sz2.bundle > ...`): sha256 `b95152c755df29a0d219b2b199b1421d8cdf1c7162bb37a62d37fe283d0be0b6`. `git bundle verify` must say it is okay, with one ref `refs/heads/status-o-listv` requiring `9a9729c0d1`. Fetch it into the clone.
3. The ref must be `3f8b0fda9190908c6b7fe5bb65f2999fbb3cd1ec`, tree `bc0b1a98e1b96e963e39eba330a7c3b06d7005c0`, parent `eb8873a2abd8bd62770b6330903e5a070bcec9f0`. `tests/zfs-tests/tests/functional/cli_root/zpool_status/zpool_status_-o.ksh` at the ref: mode 100755, sha256 of its content `b090aa4ffde4172189786656875bb41679f26b18470d424bdc9afb471504ab53`.

## Build

`git checkout -q --detach 3f8b0fda91`, `./autogen.sh && ./configure --enable-debug && make -j$(nproc)`: rc 0, and quote any `warning:` line outside objtool notes. Load with `scripts/zfs.sh`; the loaded srcversion must equal `modinfo -F srcversion` of the tree's `module/zfs.ko`, and the load line must say "(DEBUG mode)". Use the tree's `zpool` for step 2 (say which binary).

## Step 1: ZTS

All runs with zts and `env -u DISKS`, the tree writable by zts, as in TASK-1209-EXC2.

1. `zpool_status_-o` alone (`-t` with its path), 3 runs: per run, result and duration; for a FAIL, the log_fail line and the 40 lines before it, and the test's log in full in the log directory.
2. `-T zpool_status` once: the summary, and every non-PASS test with its log_fail line.

## Step 2: four pools, one at a time

Files under /var/tmp/task-1209-sz2 (S below). For each pool in this order:

- **sz2a**: `truncate -s 100M $S/a1`, `zpool create -f -o cachefile=none sz2a $S/a1`.
- **sz2m**: `truncate -s 256M $S/m1 $S/m2`, `zpool create -f -o cachefile=none sz2m mirror $S/m1 $S/m2`.
- **sz2r**: `truncate -s 256M $S/r1 $S/r2 $S/r3`, `zpool create -f -o cachefile=none sz2r raidz1 $S/r1 $S/r2 $S/r3`.
- **sz2x**: `truncate -s 256M $S/x1 $S/x2 $S/xs`, `truncate -s 128M $S/xl $S/xc`, `zpool create -f -o cachefile=none sz2x mirror $S/x1 $S/x2 log $S/xl cache $S/xc spare $S/xs`.

then write 20M of random data (`dd if=/dev/urandom of=/<pool>/f bs=1M count=20`, `zpool sync <pool>`), and record the full output of each of these commands, with the tree's zpool:

1. `zpool list -v -Hp -o name,size,alloc,free,cap <pool>`
2. `zpool status -p -o size,allocated,free,capacity <pool>`
3. `zpool list -v -o name,size,alloc,free,cap <pool>`
4. `zpool status -o size,allocated,free,capacity <pool>`
5. `zpool status -j -p -o size,allocated,free,capacity <pool>`
6. `zpool get -p size,allocated,free,capacity <pool> all-vdevs`

then `zpool destroy <pool>` and remove its files.

## Rules

- One module load for steps 1 and 2 together. Before each pool of step 2: no other pool (`zpool list -H -o name` empty), no leftover files under S.
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from the load to the unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace (quote any).

## Step 0: preflight

`date -u`, `uname -r`, PRETTY_NAME, nproc, `free -m`, `df -h /var/tmp` (at least 15 GiB free, else stop and report), `id zts`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool process, no leftover test files or `zpool.cache`; `/var/tmp/task-1209-sz2` and `/var/log/task-1209-sz2` absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source checks; configure line, rc, warnings, srcversion, "(DEBUG mode)", the zpool binary used; step 1 results; then for each pool of step 2 the six outputs verbatim in code blocks, followed by one table with one row per row of `zpool list -v` (the pool row and the class headers such as `logs`, `cache`, `spares` included) and the columns: name, then for each of size, allocated, free, capacity the `list -v -p` value and the `status -p -o` value, then "same" yes/no. List every row where they differ, and every row that one command prints and the other does not. Then the kernel log check.

## Cleanup

Destroy the pools, unload the modules (`scripts/zfs.sh -u`); no pool, loop device or file left under S; move the test results out of /var/tmp/test_results into the log directory; remove /var/tmp/task-1209-sz2; keep the logs under /var/log/task-1209-sz2; `fstrim -av`. Leave the VM idle.
