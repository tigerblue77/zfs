TASK-1213-RVC1 (from the coordinator session "main"): functional, about 2 h 30 with two builds; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1213-rvc1/report.md and the same text as your final message, last line `TASK-1213-RVC1 DONE`.

Question: two open upstream PRs fix the same bug in `dbuf_free_range()`: a block cloned and then freed in the same txg, while an older dirty record of the block is still syncing, leaves the dbuf `DB_NOFILL` without its clone record, and reads or partial writes of the block fail with EIO. PR 20236 (`1cb76d9d6f`, test `block_cloning_clone_trunc_write`, six variants) and PR 20013 (test `block_cloning_free_while_syncing`) make the dbuf `DB_UNCACHED` under slightly different conditions. This task runs both tests on master (expected to fail) and on PR 20236 (expected to pass), and checks the neighbouring groups on PR 20236. Another VM runs PR 20013 at the same time; do not wait for it.

**Time limit:** the report must be your final message within 3 h 30 of the start of step 0, whatever happened; say what was not run.

The trees belong to tigerblue77. If you run as root, pass `-c safe.directory='*'` to every git command. The transport may show greater-than, less-than and ampersand as HTML entities: read them as the characters.

## Sources (verify every SHA and hash, stop and report on a mismatch)

1. Under /var/tmp/task-1213-rvc1: `git init -q zfs && cd zfs && git fetch -q https://github.com/openzfs/zfs refs/heads/master:refs/remotes/up/master refs/pull/20236/head:refs/remotes/up/pr20236`. `47e36ce1d587e8048b2a0596c4c95e95a932c99d` must be an ancestor of `up/master`. Show `git rev-parse up/pr20236`: if it is not `1cb76d9d6f5a8afd2682faec984b560d97555c0b`, the author pushed a new head; say so in the report, and go on with the commits below.
2. `git fetch -q https://github.com/tigerblue77/zfs vm-tasks-1118`. Its head carries this file and `rv1213.bundle`: `git cat-file blob FETCH_HEAD:rv1213.bundle > /var/tmp/task-1213-rvc1/rv1213.bundle`; sha256 must be `afad2c016e84dc125c2e3b3373fe0cd404df76799f7a1a4df3d65268928fef37`. `git bundle verify` must say okay, with four refs; `git fetch -q <bundle> 'refs/heads/*:refs/heads/*'`.

| tag | commit | tree | parent | what |
|---|---|---|---|---|
| M | `rvc-m` = `23d5409760303d81ba596a5e5c87eb34d0d454b4` | `a40cd72d9e949208410f39b8696987a43c76c9b4` | `47e36ce1d587e8048b2a0596c4c95e95a932c99d` (master) | master plus the two test files only |
| E | `rvc-e` = `17eb66ef978c61bca8a69b4d34a61209b1b8c984` | `64144464fc600e596eb423da1f4d2eaa3f1b3793` | `1cb76d9d6f5a8afd2682faec984b560d97555c0b` (PR 20236, parent 47e36ce1d5) | PR 20236 plus PR 20013's test file |

- `git diff --name-only 47e36ce1d5 M` must list exactly the two test files below; `git diff --name-only 1cb76d9d6f E` only `block_cloning_free_while_syncing.ksh`; `git diff --name-only 47e36ce1d5 1cb76d9d6f` must list `module/zfs/dbuf.c`, `tests/runfiles/linux.run`, `tests/zfs-tests/tests/Makefile.am` and `block_cloning_clone_trunc_write.ksh`.
- In M and E, under `tests/zfs-tests/tests/functional/block_cloning/`: `block_cloning_clone_trunc_write.ksh` (TE, from PR 20236) mode 100755, sha256 `5259141b5c352cee6ef3dc262d32d1c83f019ed3eb3fe6934b8c09411eee520d`; `block_cloning_free_while_syncing.ksh` (TR, from PR 20013) mode 100755, sha256 `667ea0c6335e50d05d30564c95c605a88145d1bf42f8f26eb6fb53cb5a8ab4bf`.
- One worktree per tag: `git worktree add -q /var/tmp/task-1213-rvc1/E <E>` and `.../M <M>`.

## Builds

In each worktree: `./autogen.sh && ./configure --enable-debug && make -j$(nproc)`; rc 0; quote any `warning:` line outside objtool notes. Both builds may run before any load.

## Runs

As zts (`env -u DISKS`, the trees writable by zts), with the loaded tree's own `scripts/zfs-tests.sh`, at least 2 seconds between runs. One tree loaded at a time: load with that tree's `scripts/zfs.sh` and check that the loaded srcversion equals `modinfo -F srcversion` of that tree's `module/zfs.ko` and that the load line says "(DEBUG mode)"; unload with that tree's `scripts/zfs.sh -u` before loading the other.

**E first.** `-t .../block_cloning/block_cloning_clone_trunc_write` 3 times; `-t .../block_cloning/block_cloning_free_while_syncing` 3 times; then once each `-T block_cloning`, `-T truncate`, `-T direct`. Unload E.

**M last.** TE 3 times, then TR 3 times. Both are expected to fail here. If a run panics or hangs past its timeout, do the captures below, report and stop. Unload M.

For each run: PASS/FAIL/SKIP/KILLED counts and the name of every test not PASS, and its duration. For TE, quote every `log_note` line of each run (they say which variants ran and which runs were repeated because their txgs did not line up). For TR, quote its "iteration" notes and whether `exercised` passed. For each FAIL or KILLED: the `log_fail` or ERROR line, stderr, the last 40 lines of the test log, and which variant or iteration it was in; say whether the same test failed in another run.

## Rules

- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave any other pool alone.
- Kernel log (`journalctl -k`) from each load to its unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace, hung task, "blocked for more than", usercopy (quote any, with the 30 lines before). If a test hangs past its timeout, capture `tail -n 200 /proc/spl/kstat/zfs/dbgmsg` and the stacks of its processes (`cat /proc/<pid>/stack`) into the log directory before it is killed. A panic or a module that will not unload: report and stop. No reboot.

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 20 GiB free, else stop and report), `id zts`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool or zdb process, no leftover test files; say whether `/etc/zfs/zpool.cache` exists and its size; /var/tmp/task-1213-rvc1 and /var/log/task-1213-rvc1 absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; the source checks (fetches, bundle sha256 and verify, SHAs, trees, parents, file lists, test hashes and modes); per build: rc, warnings, srcversion, "(DEBUG mode)"; one table (tree, test or group, run, PASS, FAIL, SKIP, KILLED, time); the notes and failure details asked for; the kernel log per load; then one line each: does TE fail on M (in which variant, with which error), and pass 3/3 on E; does TR fail on M and pass 3/3 on E; do the groups block_cloning, truncate and direct pass on E (name any test that does not, with its counts); what was not run.

## Cleanup

Unload the module; no pool, file or loop device left; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries, and point `current` back where it was); remove the work directory (/var/tmp/task-1213-rvc1); keep the logs (/var/log/task-1213-rvc1); `fstrim -av`. Leave the VM idle.
