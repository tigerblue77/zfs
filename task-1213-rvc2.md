TASK-1213-RVC2 (from the coordinator session "main"): functional, about 1 h 45 with one build; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1213-rvc2/report.md and the same text as your final message, last line `TASK-1213-RVC2 DONE`.

Question: two open upstream PRs fix the same bug in `dbuf_free_range()`: a block cloned and then freed in the same txg, while an older dirty record of the block is still syncing, leaves the dbuf `DB_NOFILL` without its clone record, and reads or partial writes of the block fail with EIO. PR 20013 (`41479a87f6`, test `block_cloning_free_while_syncing`) was written on an older master and conflicts with today's; the tree R below is that commit cherry-picked onto master `47e36ce1d5`, with only the two test lists merged (`tests/runfiles/common.run`, `tests/zfs-tests/tests/Makefile.am`). PR 20236 fixes the same bug with test `block_cloning_clone_trunc_write` (six variants). This task runs both tests and the neighbouring groups on R. Another VM runs master and PR 20236 at the same time; do not wait for it.

**Time limit:** the report must be your final message within 2 h 45 of the start of step 0, whatever happened; say what was not run.

The trees belong to tigerblue77. If you run as root, pass `-c safe.directory='*'` to every git command. The transport may show greater-than, less-than and ampersand as HTML entities: read them as the characters.

## Sources (verify every SHA and hash, stop and report on a mismatch)

1. Under /var/tmp/task-1213-rvc2: `git init -q zfs && cd zfs && git fetch -q https://github.com/openzfs/zfs refs/heads/master:refs/remotes/up/master refs/pull/20013/head:refs/remotes/up/pr20013`. `47e36ce1d587e8048b2a0596c4c95e95a932c99d` must be an ancestor of `up/master`. Show `git rev-parse up/pr20013`: if it is not `41479a87f6a908743b29772c8dc5ff06395422d5`, the author pushed a new head; say so in the report, and go on with the commits below.
2. `git fetch -q https://github.com/tigerblue77/zfs vm-tasks-1118`. Its head carries this file and `rv1213.bundle`: `git cat-file blob FETCH_HEAD:rv1213.bundle > /var/tmp/task-1213-rvc2/rv1213.bundle`; sha256 must be `afad2c016e84dc125c2e3b3373fe0cd404df76799f7a1a4df3d65268928fef37`. `git bundle verify` must say okay, with four refs; `git fetch -q <bundle> 'refs/heads/*:refs/heads/*'`.

| tag | commit | tree | parent | what |
|---|---|---|---|---|
| R | `rvc-r` = `fca0ea841ff4132471eee6c5520cbd1c910e2eaa` | `0f1dfe17d6c3478ee957e802c75c9c30faf5c924` | `ea69e17860ce9e917d18920a1455046fecef5f55` (PR 20013 on master, parent 47e36ce1d5) | PR 20013 on master plus PR 20236's test file |

- `git diff --name-only ea69e17860 R` must list only `block_cloning_clone_trunc_write.ksh`. `git diff --name-only 47e36ce1d5 ea69e17860` must list `module/zfs/dbuf.c`, `tests/runfiles/common.run`, `tests/zfs-tests/tests/Makefile.am` and `block_cloning_free_while_syncing.ksh`.
- The cherry-pick must not have changed the code: `git diff 41479a87f6^ 41479a87f6 -- module/zfs/dbuf.c` and `git diff 47e36ce1d5 ea69e17860 -- module/zfs/dbuf.c` must show the same added lines (compare the `+` lines, quote any difference), and `git diff 41479a87f6 ea69e17860 -- tests/zfs-tests/tests/functional/block_cloning/block_cloning_free_while_syncing.ksh` must be empty. Show `git diff 47e36ce1d5 ea69e17860 -- tests/runfiles/common.run tests/zfs-tests/tests/Makefile.am`.
- In R, under `tests/zfs-tests/tests/functional/block_cloning/`: `block_cloning_clone_trunc_write.ksh` (TE, from PR 20236) mode 100755, sha256 `5259141b5c352cee6ef3dc262d32d1c83f019ed3eb3fe6934b8c09411eee520d`; `block_cloning_free_while_syncing.ksh` (TR, from PR 20013) mode 100755, sha256 `667ea0c6335e50d05d30564c95c605a88145d1bf42f8f26eb6fb53cb5a8ab4bf`.
- `git worktree add -q /var/tmp/task-1213-rvc2/R <R>`.

## Build

`./autogen.sh && ./configure --enable-debug && make -j$(nproc)`; rc 0; quote any `warning:` line outside objtool notes.

## Runs

Load with the tree's `scripts/zfs.sh`; the loaded srcversion must equal `modinfo -F srcversion` of `module/zfs.ko`, and the load line must say "(DEBUG mode)". As zts (`env -u DISKS`, the tree writable by zts), with the tree's `scripts/zfs-tests.sh`, at least 2 seconds between runs:
- `-t .../block_cloning/block_cloning_free_while_syncing` 3 times;
- `-t .../block_cloning/block_cloning_clone_trunc_write` 3 times;
- then once each `-T block_cloning`, `-T truncate`, `-T direct`.

Unload with `scripts/zfs.sh -u`.

For each run: PASS/FAIL/SKIP/KILLED counts and the name of every test not PASS, and its duration. For TE, quote every `log_note` line of each run (they say which variants ran and which runs were repeated because their txgs did not line up). For TR, quote its "iteration" notes and whether `exercised` passed. For each FAIL or KILLED: the `log_fail` or ERROR line, stderr, the last 40 lines of the test log, and which variant or iteration it was in; say whether the same test failed in another run.

## Rules

- One module load, unloaded with the tree's `scripts/zfs.sh -u`.
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave any other pool alone.
- Kernel log (`journalctl -k`) from the load to the unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace, hung task, "blocked for more than", usercopy (quote any, with the 30 lines before). If a test hangs past its timeout, capture `tail -n 200 /proc/spl/kstat/zfs/dbgmsg` and the stacks of its processes (`cat /proc/<pid>/stack`) into the log directory before it is killed. A panic or a module that will not unload: report and stop. No reboot.

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 15 GiB free, else stop and report), `id zts`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool or zdb process, no leftover test files; say whether `/etc/zfs/zpool.cache` exists and its size; /var/tmp/task-1213-rvc2 and /var/log/task-1213-rvc2 absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; the source checks (fetches, bundle sha256 and verify, SHAs, trees, parents, file lists, the dbuf.c comparison, the test-list diff, test hashes and modes); rc, warnings, srcversion, "(DEBUG mode)"; one table (test or group, run, PASS, FAIL, SKIP, KILLED, time); the notes and failure details asked for; the kernel log check; then one line each: does TR pass 3/3 on R; does TE pass 3/3 on R (if not, which variant fails and how); do the groups block_cloning, truncate and direct pass on R (name any test that does not, with its counts); what was not run.

## Cleanup

Unload the module; no pool, file or loop device left; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries, and point `current` back where it was); remove the work directory (/var/tmp/task-1213-rvc2); keep the logs (/var/log/task-1213-rvc2); `fstrim -av`. Leave the VM idle.
