TASK-1210-CVX1 (from the coordinator session "main"): investigation, about 45 minutes; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1210-cvx1/report.md and the same text as your final message, last line `TASK-1210-CVX1 DONE`.

Background: the test `functional/removal/removal_condense_export` fails now and then in upstream CI on AlmaLinux 8. The CI VM keeps the loop-device backing files in /var/tmp, an XFS filesystem on /dev/vdb. The test creates `testpool` on loop0 loop1 loop2, removes loop0, exports, and runs `zdb -e -p /dev testpool`, which fails:

    disk vdev '/dev/vdb': vdev_validate: failed reading config for txg 18446744073709551615
    spa_load(testpool, config untrusted): FAILED: cannot open vdev tree after invalidating some vdevs
      vdev 0: disk, guid: 9390404714460681396, path: /dev/vdb, can't open

So the label scan took /dev/vdb (the XFS disk) as the removed vdev 0. Hypothesis to test: `zpool_read_label()` in lib/libzutil/zutil_import.c accepts any label slot whose nvlist unpacks and never checks the label's embedded checksum, whose verifier is the label's own offset. A copy of a vdev label lying at another device's label slot (here, a block of a backing file that XFS placed there) is therefore accepted by the scan, then rejected by the kernel-side `vdev_label_read_config()`, which does check it. With loop0 removed its own labels are cleared, so the copy is the only candidate for vdev 0. Second question: right after `zpool remove`, is the old label of the removed loop device still on the backing disk, because the loop device writes through the page cache and nothing flushes it?

**Time limit:** the report must be your final message within 60 minutes of the start of step 0, whatever happened; say what was not run.

## Sources and build

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` under /var/tmp/task-1210-cvx1/zfs; check out `03a489c79c1e6c04028f59bf5397946f6db5e8a5` detached (report `git log -1 --oneline`).
2. `./autogen.sh && ./configure --enable-debug && make -j$(nproc)`; rc 0. Load the module once with the tree's `scripts/zfs.sh`; report the srcversion of the built and loaded zfs.ko. Use the tree's binaries for everything below (`cmd/zpool`, `cmd/zdb` wrappers or `export PATH=<tree>:$PATH` as `scripts/zfs-helpers.sh -i` would; say which).

All pools below are named `cvxpool` or `cvxpool2`, on loop devices over files under /var/tmp/task-1210-cvx1; record each loop device name when you create it and use only those. `losetup -l -O NAME,BACK-FILE,DIO` after creating them (report the DIO column).

## A. A label copy at another device's label slot (deterministic)

1. Files `f0 f1 f2 decoy`, 1 GiB each (`truncate -s 1G`); `losetup --show -f` each (no --direct-io), call them L0 L1 L2 LD.
2. `zpool create -f cvxpool L0 L1 L2`; write 64 MiB of random data into a file of the pool; `zpool sync cvxpool`.
3. Save L0's first label: `dd if=L0 of=/var/tmp/task-1210-cvx1/l0.bin bs=256K count=1 iflag=direct`. Report `zdb -l L0 | head -20`.
4. `zpool remove cvxpool L0`, `zpool wait -t remove cvxpool`, `zpool sync cvxpool`, `zpool export cvxpool`. Report `zdb -l L0` (are its labels gone?).
5. Control (LD all zeros): `zdb -e -p /dev cvxpool` (rc, last 15 lines), then `zpool import -d /dev cvxpool` (rc), `zpool export cvxpool`.
6. D1, copy at another slot: `dd if=l0.bin of=LD bs=256K seek=1 oflag=direct conv=notrunc` (L0's first label now sits at LD's second label slot, offset 256 KiB). Report `zdb -l LD` (all of it: which labels it prints, and whether it says "Bad label cksum"). Then:
   - `zdb -e -p /dev cvxpool` and `zdb -e -p /dev -cudi cvxpool` (rc, last 30 lines of each; does the dbgmsg name LD with "failed reading config"?);
   - `zpool import -d /dev cvxpool` (rc and full message); if it imports, `zpool status -v cvxpool` and export it;
   - the same two commands restricted to the pool's own devices: `zdb -e -p L1 -p L2 cvxpool` and `zpool import -d L1 -d L2 cvxpool` (rc; export again if imported).
7. D2, copy at the same slot: zero LD (`dd if=/dev/zero of=LD bs=1M count=1 oflag=direct conv=notrunc`), then `dd if=l0.bin of=LD bs=256K seek=0 oflag=direct conv=notrunc` (offset 0, the checksum verifier now matches). Report `zdb -l LD | head -30`, then `zdb -e -p /dev cvxpool` and `zpool import -d /dev cvxpool` (rc, last 30 lines, `zpool status -v` if imported, then export).
8. Zero LD's first 1 MiB again, `zpool import -d /dev cvxpool`, `zpool destroy cvxpool`; detach L0 L1 L2 LD.

## B. Is the cleared label of a removed loop vdev on the backing disk yet?

1. File `xfsimg` of 4 GiB, `losetup --show -f` it (LX), `mkfs.xfs -f LX`, mount it on /var/tmp/task-1210-cvx1/xfs. In it, `truncate -s 1G g0 g1 g2`; `losetup --show -f` each (M0 M1 M2, no --direct-io).
2. `zpool create -f cvxpool2 M0 M1 M2`; write 64 MiB random; `zpool sync cvxpool2`.
3. `filefrag -v` on g0: the physical block (4 KiB units) of file offset 0, call it P. Define `rawlabel` as `dd if=LX bs=4K skip=P count=64 iflag=direct 2>/dev/null | grep -a -c cvxpool2` (does the raw XFS device still hold the label nvlist at that place?) and `looplabel` as the same read through M0 (`dd if=M0 bs=256K count=1 iflag=direct | grep -a -c cvxpool2`). Report both now (expect non-zero).
4. `zpool remove cvxpool2 M0; zpool wait -t remove cvxpool2`; within one second, report `rawlabel` and `looplabel`, and `grep -E 'Dirty|Writeback' /proc/meminfo`. Then `zpool export cvxpool2`; report both again. Then wait 40 seconds without syncing; report both again. Then `sync`; report both again. Give each with `date +%T.%N`.
5. Repeat steps 2 to 4 once more with fresh files (destroy/recreate as needed), to see if it is consistent.
6. Clean up: import and destroy cvxpool2 if it exists, detach M*, unmount, detach LX.

## Rules

- One module load for the whole task; unload (`scripts/zfs.sh -u`) at the end.
- Touch no block device of the VM except the loop devices this task created; never `zpool import -a`, never a search path other than the ones given; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from the load to the unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace (quote any, with the 30 lines before).

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 15 GiB free, else stop and report), `losetup -V`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool or zdb process, no tmpfs mounted under /var/tmp; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; checkout; build rc and srcversion; A step by step with the outputs asked; B with the timed table of `rawlabel`/`looplabel` for both rounds; the kernel log check; one line each answering: does the scan accept a label copy at another slot (D1) and does `zdb -e -p /dev` then fail as in CI; does `zpool import -d /dev` fail too; do the restricted searches succeed; what happens with D2; is the cleared label still on the XFS device after removal and after export, and when does it go; what was not run.

## Cleanup

Unload the modules; no pool, file, mount or loop device left; remove the work directory (/var/tmp/task-1210-cvx1); keep the logs (/var/log/task-1210-cvx1); `fstrim -av`. Leave the VM idle.
