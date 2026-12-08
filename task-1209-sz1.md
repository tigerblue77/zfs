TASK-1209-SZ1 (from the coordinator session "main"): functional, short (about 20 minutes with its build), no ZTS run. PR #19913 adds `zpool status -o`, which shows vdev properties as `zpool get` reports them. A maintainer found that, for a 100M file vdev, `zpool list -v -o size` shows 100M and `zpool status -o size` shows 80M. Reading the code: the vdev property `size` is the vdev's `vs_dspace`, while `zpool list -v` shows a leaf's `vs_pspace` (the vdev property `psize`) and a non-leaf's `vs_space`. The point: confirm, on real pools, what `zpool list -v`, `zpool status -o` and `zpool get ... all-vdevs` print for the same vdevs, on a single file vdev, a mirror and a raidz1. Nothing is pushed or published. Report: /var/log/task-1209-sz1/report.md and the same text as your final message, last line `TASK-1209-SZ1 DONE`.

**Time limit:** the report must be your final message within 40 minutes of the start of step 0, whatever happened. VMs 105 and 106 may run functional tasks at the same time.

## Sources (verify every SHA, abort on mismatch)

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` master under /var/tmp/task-1209-sz1/zfs. `9a9729c0d15ef20266fb3dc46f033715409354ca` must be an ancestor of it.
2. `git fetch https://github.com/tigerblue77/zfs zpool-status-json-rotational`: FETCH_HEAD must be `eb8873a2abd8bd62770b6330903e5a070bcec9f0`, tree `0b9d9ce1683ecfa6071f5b2dd5ce101a31bed1c6`, parent `9a9729c0d15ef20266fb3dc46f033715409354ca`.

## Build

`git checkout -q --detach eb8873a2ab`, `./autogen.sh && ./configure --enable-debug && make -j$(nproc)`: rc 0, and quote any `warning:` line outside objtool notes. Load with `scripts/zfs.sh`; the loaded srcversion must equal `modinfo -F srcversion` of the tree's `module/zfs.ko`, and the load line must say "(DEBUG mode)". Use the tree's `zpool` (`./zpool` at the top of the tree, or `cmd/zpool/zpool` via the tree's wrapper), and say which binary you used and that `zpool status -o` is accepted by it.

## Step 1: three pools, one at a time

Files under /var/tmp/task-1209-sz1 (S below). For each pool in this order:

- **sz1a**: `truncate -s 100M $S/a1`, `zpool create -f -o cachefile=none sz1a $S/a1`.
- **sz1m**: `truncate -s 256M $S/m1 $S/m2`, `zpool create -f -o cachefile=none sz1m mirror $S/m1 $S/m2`.
- **sz1r**: `truncate -s 256M $S/r1 $S/r2 $S/r3`, `zpool create -f -o cachefile=none sz1r raidz1 $S/r1 $S/r2 $S/r3`.

then write 20M of random data (`dd if=/dev/urandom of=/<pool>/f bs=1M count=20`, `zpool sync <pool>`), and record the full output of each of these commands, with the tree's zpool:

1. `zpool list -v <pool>`
2. `zpool list -v -o name,size,alloc,free,cap <pool>`
3. `zpool list -v -p -o name,size,alloc,free <pool>`
4. `zpool status -o size <pool>`
5. `zpool status -p -o size,psize,asize,allocated,free,capacity <pool>`
6. `zpool get -p size,psize,asize,allocated,free,capacity <pool> all-vdevs`
7. `zpool get -p size,allocated,free,capacity <pool>` (the pool properties)

then `zpool destroy <pool>` and remove its files.

## Rules

- One module load for the whole task. Before each pool: no other pool (`zpool list -H -o name` empty), no leftover files under S.
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a`; no null_blk or brd module.
- Kernel log (journalctl -k) from the load to the unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace (quote any).

## Step 0: preflight

`date -u`, `uname -r`, PRETTY_NAME, nproc, `free -m`, `df -h /var/tmp` (at least 10 GiB free, else stop and report); no zfs or spl module, no pool, no loop device, no zed, no stuck zpool process; `/var/tmp/task-1209-sz1` and `/var/log/task-1209-sz1` absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source checks; configure line, rc, warnings, srcversion, "(DEBUG mode)", the zpool binary used; then for each pool the seven outputs verbatim in code blocks; then one table per pool with one row per vdev (the pool row included) and the columns: `zpool list -v -p` size, `zpool status -p -o` size, psize, asize, and `zpool get -p` size, psize, asize; then the kernel log check.

## Cleanup

Destroy the pools, unload the modules (`scripts/zfs.sh -u`); no pool, loop device or file left under S; remove /var/tmp/task-1209-sz1; keep the logs under /var/log/task-1209-sz1; `fstrim -av`. Leave the VM idle.
