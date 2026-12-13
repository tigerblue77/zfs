TASK-1213-RVR1 (from the coordinator session "main"): functional, about 2 h 30 with two builds; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1213-rvr1/report.md and the same text as your final message, last line `TASK-1213-RVR1 DONE`.

Question: upstream PR 20235 ("raidz: skip empty columns when a read cannot be reconstructed", one commit `4649dc0ff7`, on master `47e36ce1d5`) says that a block written before a raidz expansion finished, read with the expanded map, can have columns of size 0 in its last row; when one copy of the block cannot be reconstructed and another copy is good, `vdev_raidz_io_done_unrecoverable()` starts a checksum report for those empty columns and `annotate_ecksum()` later fails `VERIFY3U(c < SPA_MAXBLOCKSIZE >> SPA_MINBLOCKSHIFT)` in `zio_buf_alloc()`. The PR skips columns of size 0 there and adds the test `raidz/raidz_expand_bad_copy`. We want: (1) with a build that logs each column the fix skips, does the PR's test reach that case, and how often; (2) does the test pass 3/3 on the PR as is; (3) does the raidz group pass on the PR.

The unfixed master is NOT run here: without the fix this test is expected to panic the module (spl_panic), which would leave the VM needing a reboot. Do not run any tree other than F and I below.

**Time limit:** the report must be your final message within 3 h 30 of the start of step 0, whatever happened; say what was not run.

The trees belong to tigerblue77. If you run as root, pass `-c safe.directory='*'` to every git command. The transport may show greater-than, less-than and ampersand as HTML entities: read them as the characters.

**This VM holds an exported pool named `tank` on its own disks. Leave it alone: never import it, never `zpool import -a`, never `zpool import` without `-d <this task's directory>`, never touch a block device.**

## Sources (verify every SHA and hash, stop and report on a mismatch)

1. Under /var/tmp/task-1213-rvr1: `git init -q zfs && cd zfs && git fetch -q https://github.com/openzfs/zfs refs/heads/master:refs/remotes/up/master refs/pull/20235/head:refs/remotes/up/pr20235`. `47e36ce1d587e8048b2a0596c4c95e95a932c99d` must be an ancestor of `up/master` (`git merge-base --is-ancestor`). Show `git rev-parse up/pr20235`: if it is not `4649dc0ff7af8fa309eb32bb9a69a4648856b454`, the author pushed a new head; say so in the report, and go on with the commits below.
2. `git fetch -q https://github.com/tigerblue77/zfs vm-tasks-1118`. Its head carries this file and `rv1213.bundle`: `git cat-file blob FETCH_HEAD:rv1213.bundle > /var/tmp/task-1213-rvr1/rv1213.bundle`; sha256 must be `afad2c016e84dc125c2e3b3373fe0cd404df76799f7a1a4df3d65268928fef37`. `git bundle verify` must say okay, with four refs; `git fetch -q <bundle> 'refs/heads/*:refs/heads/*'`.

| tag | commit | tree | parent | what |
|---|---|---|---|---|
| F | `4649dc0ff7af8fa309eb32bb9a69a4648856b454` (= `rvr-i^`) | — | `47e36ce1d587e8048b2a0596c4c95e95a932c99d` | PR 20235 as is |
| I | `rvr-i` = `d64c41c1e67bd6d6efd8df799d200f3bdc118d16` | `2068f14bd2a8481cfedfd93e0d946e27bbea0b2e` | F | F plus one `zfs_dbgmsg()` line "RVR1 empty column skipped" for each column the fix skips because its size is 0 |

- `git diff --name-only 47e36ce1d5 F` must list exactly `module/zfs/vdev_raidz.c`, `tests/runfiles/common.run`, `tests/zfs-tests/tests/Makefile.am` and `tests/zfs-tests/tests/functional/raidz/raidz_expand_bad_copy.ksh`; `git diff --name-only F I` only `module/zfs/vdev_raidz.c`. Show `git diff F I`.
- `tests/zfs-tests/tests/functional/raidz/raidz_expand_bad_copy.ksh` must be mode 100755 with sha256 `e73b0fcbbc3530e0910ad64b443e48cab43470ec68b803ee6e232df26d8db97c` in F and I.
- One worktree per tag: `git worktree add -q /var/tmp/task-1213-rvr1/F <F>` and `.../I <I>`.

## Builds

In each worktree: `./autogen.sh && ./configure --enable-debug && make -j$(nproc)`; rc 0; quote any `warning:` line outside objtool notes. Both builds may run before any load.

## Runs

As zts (`env -u DISKS`, the trees writable by zts), with the loaded tree's own `scripts/zfs-tests.sh`, at least 2 seconds between runs. One tree loaded at a time: load with that tree's `scripts/zfs.sh` and check that the loaded srcversion equals `modinfo -F srcversion` of that tree's `module/zfs.ko` and that the load line says "(DEBUG mode)"; unload with that tree's `scripts/zfs.sh -u` before loading the other.

**I first.** Load I; `echo 1 > /sys/module/zfs/parameters/zfs_dbgmsg_enable`. Three times: `echo 0 > /proc/spl/kstat/zfs/dbgmsg`, run `-t .../raidz/raidz_expand_bad_copy`, then save `/proc/spl/kstat/zfs/dbgmsg` to the log directory (`dbgmsg-I-<n>.txt`), and give the number of "RVR1 empty column skipped" lines and the first 5 of them. Unload I.

**Then F.** Load F. `-t .../raidz/raidz_expand_bad_copy` 3 times; then `-T raidz` once. Unload F.

For each run: PASS/FAIL/SKIP/KILLED counts and the name of every test not PASS. For `raidz_expand_bad_copy`, quote its `log_note` line "first copy ...: sectors ..." from each run's log. For each FAIL or KILLED: the `log_fail` or ERROR line, stderr, and the last 40 lines of the test log; say whether the same test failed in another run.

## Rules

- Touch no block device of the VM and no pool this task did not create (see `tank` above); never `zpool import -a` or `zfs-tests.sh -x`.
- Kernel log (`journalctl -k`) from each load to its unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace, hung task, "blocked for more than" (quote any, with the 30 lines before). If a test hangs past its timeout, capture `tail -n 200 /proc/spl/kstat/zfs/dbgmsg` and the stacks of its processes (`cat /proc/<pid>/stack`) into the log directory before it is killed. A panic or a module that will not unload: report and stop. No reboot.

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 20 GiB free, else stop and report), `id zts`; no zfs or spl module, no imported pool, no loop device, no zed, no stuck zpool or zdb process, no leftover test files; say whether `/etc/zfs/zpool.cache` exists and its size; /var/tmp/task-1213-rvr1 and /var/log/task-1213-rvr1 absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; the source checks (fetches, bundle sha256 and verify, SHAs, trees, parents, file lists, the F..I diff, test hash and mode); per build: rc, warnings, srcversion, "(DEBUG mode)"; one table (tree, run, PASS, FAIL, SKIP, KILLED, time); the dbgmsg counts and lines for I; the sector lines; the details of anything not PASS; the kernel log per load; then one line each: does the test reach the empty-column case on I, how many lines per run; does `raidz_expand_bad_copy` pass 3/3 on F; does the raidz group pass on F (name any test that does not, with its counts); what was not run.

## Cleanup

Unload the module; no pool of this task, file or loop device left; `tank` untouched; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries, and point `current` back where it was); remove the work directory (/var/tmp/task-1213-rvr1); keep the logs (/var/log/task-1213-rvr1); `fstrim -av`. Leave the VM idle.
