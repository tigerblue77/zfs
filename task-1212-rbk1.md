TASK-1212-RBK1 (from the coordinator session "main"): functional, about 2 h; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1212-rbk1/report.md and the same text as your final message, last line `TASK-1212-RBK1 DONE`.

Question: upstream PR 20148 (ours, "zfs rewrite -b": a file's data is copied into a shadow object of a larger block size, then the two objects exchange their block trees with `dmu_object_swap_data()`). We rebased it on master 47e36ce1d5, whose `dn_maxblkid` is now raised without a lock, and the swap now stores `dn_maxblkid` atomically. We want, on a debug build of that head: the zfs_rewrite tests, and a stress of `zfs rewrite -b` against concurrent readers, mappers, writers and snapshots, with data, block size and space accounting checked; and a clean kernel log.

**Time limit:** the report must be your final message within 3 h of the start of step 0, whatever happened; say what was not run.

The trees belong to tigerblue77. If you run as root, pass `-c safe.directory='*'` to every git command. The transport may show greater-than, less-than and ampersand as HTML entities: read them as the characters.

## Sources and build

1. Under /var/tmp/task-1212-rbk1: `git init -q zfs && cd zfs && git fetch -q https://github.com/tigerblue77/zfs rb1212b-20148 && git checkout -q FETCH_HEAD`. `git rev-parse HEAD 'HEAD^{tree}' HEAD~1 HEAD~2` must print `3fa0e78401b256500ec07eb5172747f39e6e93ba`, `225a732412cc7f321700f91ce10208d9194f1a61`, `26ba4776be8b35ff40bb8bd7118c167f53adf1c6`, `47e36ce1d587e8048b2a0596c4c95e95a932c99d`. Stop and report on a mismatch.
2. Download https://raw.githubusercontent.com/tigerblue77/zfs/ac5936fb418daf6550b0f79768cb7764118e3264/rbk1-stress.sh to /var/tmp/task-1212-rbk1/ and check its sha256 `6d4f959cfc72cf61fb7edfcc9122013e909fd3933ef528d58563b06a903337a8`; stop and report on a mismatch. Read it before running it: it makes and destroys a pool `rbk` on a 4 GiB file in /var/tmp/rbk1, runs readers, mmap readers and writers, a writer that overwrites a file with its own bytes, and a snapshot loop, while `zfs rewrite -b 1M` runs on 9 files; then checks each file's md5 and block size (`stat -c %o`) before and after export and import, the holes of a sparse file (`du`), every 7th snapshot's data, a scrub, and `zdb -e -p /var/tmp/rbk1 -bc rbk` ("No leaks").
3. `./autogen.sh && ./configure --enable-debug && make -j8`; rc 0; report warnings outside objtool notes.
4. Load with `scripts/zfs.sh`; report the srcversion of the built and the loaded zfs.ko. The top-level libtool wrappers `zpool`, `zfs`, `zdb` must be in the tree root (report if not, and use the `cmd/...` ones).

## A. ZTS (as zts, `env -u DISKS`, tree writable by zts)

- 3 times: `-t <tree>/tests/zfs-tests/tests/functional/cli_root/zfs_rewrite/zfs_rewrite_blocksize.ksh`.
- 3 times: `-t .../zfs_rewrite/zfs_rewrite_blocksize_snapshot.ksh`.
- Once `-T zfs_rewrite`.
Report PASS/FAIL/SKIP/KILLED per run; quote the failing line and keep the log of any FAIL. A single test still running after 20 min, or the group after 45 min, is a hang: see the rules.

## B. Stress (as root, after A, module still loaded)

- B1: `BIN=<tree> bash rbk1-stress.sh 10`.
- B2: `BIN=<tree> ENC=1 SNAP_SLEEP=2 bash rbk1-stress.sh 5`.
For each: the `round N: rewrite ok/busy/error` lines, every `FAIL:` line, the `zdb` tail and the `RESULT` line. Keep the full outputs in the log directory. A run still going after 40 min is a hang.

## Rules

- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave any other pool alone.
- Kernel log (`journalctl -k`) from the load to the unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace, hung task, "blocked for more than". Quote any with the 30 lines before.
- A hang: capture `ps -eLo pid,tid,stat,comm,wchan:32 | grep -E ' D|txg|zfs|zpool|ksh|python3'`, the kernel stacks of every D task (`cat /proc/<tid>/stack`) and `dmesg | tail -n 150` into the log directory, then stop and report; run no zpool, zfs or zdb command once a hang is suspected. A panic or a module that will not unload: report and stop. No reboot.

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m` (at least 4 GiB available, else stop and report), `df -h /var/tmp` (at least 20 GiB free, else stop and report), `id zts`, `which python3 md5sum`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool or zdb process, no leftover test files (`/var/tmp/file-vdev*`, `/var/tmp/testdir*`, `/var/tmp/rbk1`), `/etc/zfs/zpool.cache` absent or empty; the task directories /var/tmp/task-1212-rbk1 and /var/log/task-1212-rbk1 absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; the source and kit checks; the configure line, rc and warnings; the srcversions; A as one table (test, run, result, time); B1 and B2 (rounds: ok, busy, error; FAIL lines; zdb; RESULT); the kernel log check; then one line each: do the two new tests pass 3/3; does `-T zfs_rewrite` pass; does the stress keep every file's data, block size, holes and snapshots, with no leak; how many rewrites gave up busy; what was not run.

## Cleanup

No pool `rbk` left and /var/tmp/rbk1 removed; the module unloaded; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries, and point `current` back where it was); remove the work directory (/var/tmp/task-1212-rbk1); keep the logs (/var/log/task-1212-rbk1); `fstrim -av`. Leave the VM idle.
