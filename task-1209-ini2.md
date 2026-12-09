TASK-1209-INI2 (from the coordinator session "main"): functional, about 90 minutes; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1209-ini2/report.md and the same text as your final message, last line `TASK-1209-INI2 DONE`.

Question: on the upstream CI of openzfs/zfs#20097 ("Fix the last offset recorded by zpool initialize and trim"), `cli_root/zpool_initialize/zpool_initialize_verify_checksums` failed on two distributions with checksum errors reported by `zdb -cc`, and a maintainer asks whether the change makes initialize overwrite allocated space. That test runs `zdb -cc` on the imported pool while initializing is still running. Find out (1) whether the failure reproduces here with the change and not without it, and (2) when it does, whether the live pool is damaged (a scrub and a `zdb -cc` once initializing is done and the pool idle) or only the `zdb` that ran during initializing saw errors.

**Time limit:** the report must be your final message by 02:30Z, whatever happened; say what was not run. The VM must be idle (modules unloaded) by 02:30Z.

## Sources and builds

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` under /var/tmp/task-1209-ini2/zfs; `origin/master` must contain `03a489c79c`. Then `git fetch origin pull/20097/head`: FETCH_HEAD must be `4b3dbddd66aeb5a44549695bc45614ba602e4dd3`.
2. Two trees (git worktrees beside the clone):
   - MASTER = `03a489c79c`, detached.
   - PR = a local branch at `03a489c79c` with `git merge --no-ff --no-edit 4b3dbddd66` (it must merge without conflict; this is what the upstream CI tested). Show `git diff --stat 03a489c79c` of PR: module/zfs/vdev_initialize.c, module/zfs/vdev_trim.c and four test files.
3. In each tree: `./autogen.sh && ./configure --enable-debug && make -j$(nproc)`, rc 0; report warnings, the srcversion of the built zfs.ko, and that after load `zfs version` names the module just built and "(DEBUG mode)" is in the kernel log.

## Per build (one load each; MASTER first, then PR)

A. ZTS: `cli_root/zpool_initialize/zpool_initialize_verify_checksums` alone (`-t`), 10 runs. For each failed run, the `zdb -cc` output lines that report errors (`Got error`, `errors`, checksum lines) and which of the two `zdb -cc` calls of which loop (plain disk or `anymirror0`) failed.

B. Diagnostic loop (not ZTS), as root, with the script below, 15 iterations for each pool layout ("" and "anymirror0"), 30 in all. It uses a loop device over a 4 GiB sparse file under /var/tmp/task-1209-ini2, the same size as the ZTS file vdevs.

```sh
#!/bin/bash
# usage: diag.sh <logdir> <iterations>
L=$1; N=$2; W=/var/tmp/task-1209-ini2; mkdir -p $L
for type in "" "anymirror0"; do
  for i in $(seq 1 $N); do
    t=${type:-plain}; o=$L/$t-$i; mkdir -p $o
    truncate -s 4G $W/d0; dev=$(losetup -f --show $W/d0)
    zpool create -f ini2 $type $dev || { echo "create failed"; exit 1; }
    dd if=/dev/urandom of=/ini2/file1 bs=1M count=30 status=none; zpool sync ini2
    zpool initialize ini2
    zpool status -i ini2 > $o/status-before-zdb1.txt
    zdb -cc ini2 > $o/zdb1.txt 2>&1; rc1=$?
    zpool status -i ini2 > $o/status-after-zdb1.txt
    dd if=/dev/urandom of=/ini2/file2 bs=1M count=30 status=none; zpool sync ini2
    zdb -cc ini2 > $o/zdb2.txt 2>&1; rc2=$?
    rc3=-; scrub=-
    if [ $rc1 != 0 ] || [ $rc2 != 0 ]; then
      zpool wait -t initialize ini2; zpool sync ini2
      zdb -cc ini2 > $o/zdb3.txt 2>&1; rc3=$?
      zpool scrub -w ini2; zpool status -v ini2 > $o/status-after-scrub.txt
      scrub=$(grep -c . $o/status-after-scrub.txt)
    fi
    echo "$t $i rc1=$rc1 rc2=$rc2 rc3=$rc3" | tee -a $L/summary.txt
    zpool destroy ini2; losetup -d $dev; rm -f $W/d0
  done
done
```

For B report, per build: the summary lines; for every iteration with rc1 or rc2 non-zero, the error lines of that zdb output, the initialize progress in status-before-zdb1.txt, rc3 (the idle `zdb -cc`), and from status-after-scrub.txt the READ/WRITE/CKSUM counters and the `scan:` and `errors:` lines.

## On PR only, after A and B

C. A candidate test change. In the PR tree, write `tests/zfs-tests/tests/functional/cli_root/zpool_initialize/zpool_initialize_verify_checksums_q.ksh` (mode 755, not committed): a copy of `zpool_initialize_verify_checksums.ksh` where each `log_must zdb -cc $TESTPOOL` is replaced by the three lines

```sh
	zpool initialize -s $TESTPOOL 2>/dev/null; sync_pool $TESTPOOL
	log_must zdb -cc $TESTPOOL
	zpool status -i $TESTPOOL | grep -q suspended && log_must zpool initialize $TESTPOOL
```

(it suspends initializing, if still running, while zdb reads the pool, then resumes it). Run it with `-t` (full path of the new file), 10 runs. Report the results and, for one passing run, the `zpool status -i` lines showing that initializing was suspended and resumed (add `log_note "$(zpool status -i $TESTPOOL)"` after each suspend and each resume if needed).

## Rules

- One module load per build; unload (`scripts/zfs.sh -u`) before switching builds, and check the loaded srcversion again after each load.
- All ZTS runs as in earlier tasks: as zts, `env -u DISKS`, the tree writable by zts, `scripts/zfs-tests.sh -t <full path of the .ksh in the tree>`. A run that exceeds the runner timeout counts as KILLED; do not retry it.
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present. The diagnostic loop uses only the pool `ini2` and the loop device it creates.
- Kernel log (journalctl -k) from each load to its unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace (quote any, with the 30 lines before).
- For every ZTS FAIL or KILLED: the log_fail line (or the last 40 lines of the test log) and the test log in full in the log directory.

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 25 GiB free, else stop and report), `id zts`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool process, no leftover test files or `zpool.cache`; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source checks; per build the configure line, rc, warnings, srcversion and load line; table A (build x run: result, which zdb call failed, error lines); table B (build x layout: iterations, rc1/rc2 failures, and for each failure rc3 and the scrub result); C results; the kernel log check per load; what was not run.

## Cleanup

Unload the modules; no pool or loop device left; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries); remove the work directory (/var/tmp/task-1209-ini2); keep the logs (/var/log/task-1209-ini2); `fstrim -av`. Leave the VM idle.
