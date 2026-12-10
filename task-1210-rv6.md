TASK-1210-RV6 (from the coordinator session "main"): functional, about 70 minutes with its two builds; 8 vCPU is enough. It checks three claims an automated reviewer made about an open upstream pull request we approved, openzfs/zfs#19692 "libzfs: replicate promotion cycles involving the send root", and whether each describes a regression of the PR or a case master already refuses. Do not assume either answer; measure it. Nothing is pushed or published. Report: /var/log/task-1210-rv6/report.md and the same text as your final message, last line `TASK-1210-RV6 DONE`.

**Time limit:** the report must be your final message within 100 minutes of the start of step 0, whatever happened; say what was not run. No other VM runs a task meanwhile.

## Sources (verify every SHA, abort on mismatch)

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` under /var/tmp/task-1210-rv6/zfs, then `git fetch origin pull/19692/head`: FETCH_HEAD must be `090b639c64fe54e5fc8f4b362f75b6978f0e28db`, one commit whose parent is `c913da86156eba3243cc1ef515e98d69887654a7` (BASE).
2. Two worktrees: FIX at 090b639c64, NOFIX at BASE (unchanged).

## Build (each tree)

`./autogen.sh && ./configure --enable-debug && make -j$(nproc)`: rc 0, and quote any `warning:` line outside objtool notes. Load with `scripts/zfs.sh` from that tree; the loaded srcversion must equal `modinfo -F srcversion` of that tree's `module/zfs.ko`, and the load line must say "(DEBUG mode)". Run every `zfs`/`zpool` command below with that tree's binaries (`$TREE/zfs`, `$TREE/zpool`, or `scripts/` wrappers), and say which.

## Pools

For each build, fresh pools on sparse files: `truncate -s 2G /var/tmp/task-1210-rv6/{p,q}.img`, `zpool create -R /var/tmp/task-1210-rv6/alt -o cachefile=none rv6p /var/tmp/task-1210-rv6/p.img`, same for `rv6q` on q.img. Destroy both and remove the files before unloading. Write data with `dd if=/dev/urandom bs=1M count=1` into the mounted dataset where a step says "data".

For every scenario and build record: `zfs list -r -t all -o name,origin,guid` of the source tree before sending; `zfs send -nvR` (rc, stderr); `zfs send -R ... > stream` (rc, stderr, stream size); if a stream was written: `zfs receive -un <dst> < stream` (rc, stderr, whether <dst> exists afterwards) then `zfs receive -u <dst> < stream` (rc, stderr) and `zfs list -r -t all -o name,origin,guid` of the destination. Compare the received tree with the source: every dataset and snapshot present, the same guids, the same origins (mapped to the destination names). Destroy what each scenario created on both pools before the next one (`zfs destroy -R`, after renaming if needed).

## Scenario H (claim: "if the seed's own origin is another unsent dataset inside the replication tree, the seed is sent first with fromorigin and the stream cannot be received into a fresh pool because its origin is missing")

```
zfs create rv6p/ext; data into it; zfs snapshot rv6p/ext@base
zfs clone rv6p/ext@base rv6p/src; data into it; zfs snapshot rv6p/src@a
zfs clone rv6p/src@a rv6p/src/clone
zfs promote rv6p/src/clone
zfs rename rv6p/ext rv6p/src/ext
zfs snapshot -r rv6p/src@final
send: zfs send -R rv6p/src@final ; destination rv6q/dstH
```
Also run the same with the steps up to `zfs promote` only and no rename (so rv6p/ext stays outside the tree), with `zfs snapshot -r rv6p/src@final`, and receive the stream after first replicating rv6p/ext@base to rv6q/ext (`zfs send rv6p/ext@base | zfs receive -u rv6q/ext`): this is the external-origin case the PR supports, as a control (H-ctl).

## Scenario M2 (claim: "promoting src/clone from src@base, recreating src@base and sending -R src@base makes the seed snapshot equal to tosnap, so the descendant's same-snapshot incremental fails, and receive never restores the clone relationship")

```
zfs create rv6p/s2; data; zfs snapshot rv6p/s2@base
zfs clone rv6p/s2@base rv6p/s2/clone
zfs promote rv6p/s2/clone
zfs snapshot rv6p/s2@base
send: zfs send -R rv6p/s2@base ; destination rv6q/dstM2
```
If received, also report `zfs get -H -o value origin rv6q/dstM2` against the source's.

## Scenario M3, FIX only (claim: "a dry-run receive of a full recursive stream with -unF into an existing empty root whose clone child already has snapshots succeeds, while the real receive rejects the child's snapshots")

Source: the layout of the PR's own test `tests/zfs-tests/tests/functional/rsend/rsend_promoted_origin.ksh`, unencrypted pass only, rebuilt on rv6p/s3 with the same commands (read them from the FIX tree; quote them in the report). Stream: `zfs send -R rv6p/s3@final`. Destination prepared on rv6q: `zfs create rv6q/d3; zfs create rv6q/d3/clone; zfs snapshot rv6q/d3/clone@x`. Then `zfs receive -nuF rv6q/d3 < stream` (rc, stderr), `zfs list -r -t all rv6q/d3` (unchanged?), then `zfs receive -uF rv6q/d3 < stream` (rc, stderr) and the list again. Repeat once with `rv6q/d3/clone` created but holding no snapshot. Report whether the dry run and the real receive agree each time.

## Scenario U, NOFIX only, unrelated to the pull request (5 minutes)

A separate question about master's `zpool list`: with `-v`, a column that is a pool user property or a `feature@` property reaches `zprop_width()` with ZPROP_USERPROP on every vdev row, which a debug build asserts against. Measure it on rv6p (a plain one-file pool is enough) with the NOFIX binaries, each command on its own, recording rc, stdout, stderr, and any abort or assertion message (and `coredumpctl list`/the last journal lines if it dumps core):
```
zpool list -o name,feature@async_destroy rv6p
zpool list -v -o name,feature@async_destroy rv6p
zpool set org.test:x=1 rv6p
zpool list -v -o name,org.test:x rv6p
zpool list -v -H -o name,org.test:x rv6p
zpool list -v -j -o name,org.test:x rv6p
```

## Step order

Step 0 preflight. Step 1 NOFIX: build, load, scenarios H, H-ctl, M2, U, unload. Step 2 FIX: build, load, scenarios H, H-ctl, M2, M3, unload. If time runs short, drop M3's repeat first, then H-ctl on NOFIX.

## Rules

- One module load per build; unload (`scripts/zfs.sh -u`) before switching builds, and check the loaded srcversion again after each load.
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from each load to its unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace (quote any, with the 30 lines before).
- No ZTS run is needed; do not run zfs-tests.sh.
- A command that hangs for more than 120 seconds: record it, get the stack of the blocked process (`cat /proc/<pid>/stack`) and `echo w > /proc/sysrq-trigger` output from the kernel log, then stop that scenario and go on if the system still responds.

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 15 GiB free, else stop and report); no zfs or spl module, no pool, no loop device, no zed, no stuck zpool process, no leftover `zpool.cache`; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source checks; configure lines, rc, warnings, srcversion and "(DEBUG mode)" per build; for each scenario a table NOFIX vs FIX: send -nvR rc, send rc, dry receive rc, receive rc, received tree complete and lineage preserved (yes/no, with what differs); every non-zero rc with its stderr verbatim; the kernel log check per load; for scenario U each command with its rc and what it printed; for each claim (H, M2, M3) one line: "regression of the PR" (master handles it, FIX does not), "not handled by either" (and how each fails: refused at send, stream written but not receivable, receive succeeds with lineage lost), "FIX handles it", or "claim not reproduced"; what was not run.

## Cleanup

Unload the modules; no pool or loop device left; remove the work directory (/var/tmp/task-1210-rv6); keep the logs (/var/log/task-1210-rv6); `fstrim -av`. Leave the VM idle.
