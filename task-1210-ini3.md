TASK-1210-INI3 (from the coordinator session "main"): functional, about 90 minutes with its two builds; 8 vCPU. It follows TASK-1209-INI2. Nothing is pushed or published. Report: /var/log/task-1210-ini3/report.md and the same text as your final message, last line `TASK-1210-INI3 DONE`.

Question: openzfs/zfs#20097 ("Fix the last offset recorded by zpool initialize and trim") failed `cli_root/zpool_initialize/zpool_initialize_verify_checksums` on upstream CI with checksum errors from `zdb -cc`, which that test runs on the imported pool while initializing is running. INI2 did not reproduce it. One explanation to test, not to assume: `zdb` reads the pool as of the txg it opens, the imported pool keeps freeing and reusing space meanwhile, and initializing writes its pattern over free space, so `zdb` may read blocks that were freed and overwritten after it opened the pool, without the pool itself being damaged. This task makes that window wide on purpose, by stopping `zdb` with SIGSTOP once it has opened the pool, and checks, on master and on the PR: (1) whether `zdb` then reports checksum errors, (2) whether the pool itself is damaged (scrub, then `zdb -cc` of the exported pool), and (3) where the blocks it fails on sit. It also runs a candidate test change that checks the exported pool instead.

**Time limit:** the report must be your final message within 110 minutes of the start of step 0, whatever happened; say what was not run. No other VM runs a task meanwhile.

## Sources and builds

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` under /var/tmp/task-1210-ini3/zfs; `origin/master` must contain `03a489c79c`. Then `git fetch https://github.com/tigerblue77/zfs rb1210-20097`: FETCH_HEAD must be `1b7fc10757f3cc545cbe4b6914b1ddb783685ab6`, whose parent is `4b3dbddd66` (the head of #20097). That commit only changes `tests/zfs-tests/tests/functional/cli_root/zpool_initialize/zpool_initialize_verify_checksums.ksh`.
2. Two trees (git worktrees beside the clone):
   - MASTER = `03a489c79c`, detached.
   - PRT = a local branch at `03a489c79c` with `git merge --no-ff --no-edit 1b7fc10757` (it must merge without conflict; pass an identity with `-c user.name=ini3 -c user.email=ini3@localhost`). Show `git diff --stat 03a489c79c` of PRT: module/zfs/vdev_initialize.c, module/zfs/vdev_trim.c and five test files.
3. In each tree: `./autogen.sh && ./configure --enable-debug && make -j$(nproc)` (both trees may build in parallel with `-j4` each), rc 0; report warnings outside objtool notes, the srcversion of the built zfs.ko, and that after load `zfs version` names the module just built and "(DEBUG mode)" is in the kernel log.

## Per build (one load each; MASTER first, then PRT)

Run every command with that tree's binaries first in PATH (as in INI2), as root.

### D. The stopped-zdb script

```sh
#!/bin/bash
# usage: stopped.sh <logdir> <variant: rm|test|rm-noinit> <type: plain|anymirror0> <n>
L=$1; V=$2; T=$3; N=$4; W=/var/tmp/task-1210-ini3; mkdir -p $L
type=; [ "$T" = anymirror0 ] && type=anymirror0
for i in $(seq 1 $N); do
  o=$L/$V-$T-$i; mkdir -p $o
  truncate -s 4G $W/d0; dev=$(losetup -f --show $W/d0)
  zpool create -f ini3 $type $dev || { echo "create failed"; losetup -d $dev; exit 1; }
  dd if=/dev/urandom of=/ini3/file1 bs=1M count=30 status=none; zpool sync ini3
  [ $i = 1 ] && zdb -m ini3 > $o/metaslabs.txt 2>&1
  [ "$V" = test ] && zpool initialize ini3
  setsid stdbuf -oL -eL zdb -cc ini3 > $o/zdb-live.txt 2>&1 &
  zpid=$!; seen=no
  for s in $(seq 1 240); do
    grep -q "Traversing all blocks" $o/zdb-live.txt && { seen=yes; break; }
    kill -0 $zpid 2>/dev/null || break; sleep 0.5
  done
  kill -STOP -- -$zpid 2>/dev/null; ps -o pid,stat,args -g $zpid > $o/zdb-stopped-ps.txt
  zpool status -i ini3 > $o/status-at-stop.txt
  case $V in
    rm)        rm /ini3/file1; for k in 1 2 3 4; do zpool sync ini3; done
               zpool initialize ini3; timeout 600 zpool wait -t initialize ini3 ;;
    test)      timeout 600 zpool wait -t initialize ini3; zpool sync ini3; zpool sync ini3 ;;
    rm-noinit) rm /ini3/file1; for k in 1 2 3 4; do zpool sync ini3; done; sleep 30 ;;
  esac
  zpool status -i ini3 > $o/status-at-cont.txt
  kill -CONT -- -$zpid; timeout 600 tail --pid=$zpid -f /dev/null; wait $zpid; rclive=$?
  zpool scrub -w ini3; zpool status -v ini3 > $o/status-after-scrub.txt
  zpool export ini3
  zdb -e -cc ini3 > $o/zdb-exported.txt 2>&1; rcexp=$?
  zpool import ini3 && zpool destroy ini3 || zpool labelclear -f $dev
  echo "$V $T $i seen=$seen rclive=$rclive rcexp=$rcexp" | tee -a $L/summary.txt
  losetup -d $dev; rm -f $W/d0
done
```

Run it, per build, in this order: `rm plain 3`, `test plain 5`, `test anymirror0 3`, `rm-noinit plain 2`. Before the anymirror0 run, set the AnyRAID minimum tile size to 64 MiB as the ZTS setup of this test group does (`vdev_anyraid_min_tile_size` = 67108864, module parameter) and restore its previous value after it; say how you set it. If a step does not behave as the script expects (the "Traversing all blocks" line never appears, the process is not stopped, a `zpool wait` times out), say so for that iteration and keep going; do not change the script beyond fixing an outright error in it, and report any fix.

Report for D, per build: the summary lines; for each iteration where `rclive` or `rcexp` is not 0: every line of `zdb-live.txt` (or `zdb-exported.txt`) that reports an error, the counts at its end, the `scan:` and `errors:` lines and the READ/WRITE/CKSUM counters of `status-after-scrub.txt`; and the initializing progress in `status-at-stop.txt` and `status-at-cont.txt`.

**Where the failing blocks sit.** From `metaslabs.txt` of each layout, the metaslab size (the offset of metaslab 1). For every block a live `zdb` reported an error on, take each of its DVAs (`DVA[n]=<vdev:offset:asize>`, offset in hex), and give: block type and level as zdb prints them, metaslab index (offset / metaslab size), offset within that metaslab, and whether it lies in the first 4 MiB (0x400000) of a metaslab other than metaslab 0. Tabulate per build and variant: blocks with errors, DVAs, and how many of those DVAs are in the first 4 MiB of a metaslab other than 0. For anymirror0, these DVA offsets are logical offsets of the AnyRAID vdev; classify them the same way and say so.

### E. The candidate test change

On PRT only: `cli_root/zpool_initialize/zpool_initialize_verify_checksums` (the PRT tree's version, which exports the pool before running `zdb -e -cc`) with `-t`, 10 runs. On MASTER, copy the PRT tree's version of that file over MASTER's, uncommitted, and run it 3 runs; restore the file afterwards (`git checkout`). Report results and durations; for each FAIL or KILLED the log_fail line and the test log in full in the log directory.

## Rules

- One module load per build; unload (`scripts/zfs.sh -u`) before switching builds, and check the loaded srcversion again after each load.
- All ZTS runs as in earlier tasks: as zts, `env -u DISKS`, the tree writable by zts, `scripts/zfs-tests.sh -t <full path of the .ksh in the tree>`. A run that exceeds the runner timeout counts as KILLED; do not retry it.
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present. Script D uses only the pool `ini3` and the loop device it creates; `zpool import ini3` and `zdb -e ini3` must find only that pool (check `zpool import` lists no other pool named ini3 before the first run).
- Kernel log (journalctl -k) from each load to its unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace (quote any, with the 30 lines before).

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 25 GiB free, else stop and report), `id zts`, `which stdbuf setsid`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool or zdb process, no leftover test files or `zpool.cache`; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source checks; per build the configure line, rc, warnings, srcversion and load line; D summary and failure details per build; the DVA table; E results; the kernel log check per load; answers to questions (1) to (3) in one line each, built from the measurements only; what was not run.

## Cleanup

Unload the modules; restore the tile size if changed; no pool, loop device or stopped zdb left; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries); remove the work directory (/var/tmp/task-1210-ini3); keep the logs (/var/log/task-1210-ini3); `fstrim -av`. Leave the VM idle.
