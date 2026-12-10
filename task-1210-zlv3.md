TASK-1210-ZLV3 (from the coordinator session "main"): functional, about 45 minutes; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1210-zlv3/report.md and the same text as your final message, last line `TASK-1210-ZLV3 DONE`.

Question: TASK-1210-ZLV2 found that the last line of the test `zpool_list_vdev_props`, `zpool list -v -o all`, makes `zpool` abort (debug) or crash (release) unless the `zpool list -v` fix of rb1210-zlu2 is merged, since `-o all` lists every feature. Two new commits, both with parent `03a489c79c`:
- `1c65e4adb6d2b20f84fb4ead27febf9f779a47b8` (fork branch rb1210-19913n) replaces `0e8e259590`: the same change, with that line changed to `zpool list -o all` (no `-v`).
- `bc52cea7cefbae6512fb578aa5a9e65948eef683` (fork branch rb1210-zlu3) replaces `fb009aa6a8`: the same fix, with `zpool list -v -o all` added to its test `zpool_list_003_pos`.
We want to know whether each test passes on its own commit, and whether `zpool list -v -o all` fails on master as expected.

**Time limit:** the report must be your final message within 60 minutes of the start of step 0, whatever happened; say what was not run.

## Sources and builds

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` under /var/tmp/task-1210-zlv3/zfs; `origin/master` must contain `03a489c79c`. Then `git fetch https://github.com/tigerblue77/zfs rb1210-19913n rb1210-19913m rb1210-zlu3 rb1210-zlu2`. Check, and stop and report if a check fails:
   - rb1210-19913n = `1c65e4adb6d2b20f84fb4ead27febf9f779a47b8` and rb1210-zlu3 = `bc52cea7cefbae6512fb578aa5a9e65948eef683`, both with parent `03a489c79c`;
   - `git diff 0e8e259590c9bba3e3eea9fa71fb43caa15c0278 1c65e4adb6` (rb1210-19913m) is the one line `-log_must zpool list -v -o all $TESTPOOL2` / `+log_must zpool list -o all $TESTPOOL2` of `zpool_list_vdev_props.ksh`;
   - `git diff fb009aa6a89f84c364a61c200ee18166347749d4 bc52cea7ce` (rb1210-zlu2) changes only `.../cli_user/zpool_list/zpool_list_003_pos.ksh` (a strategy line and the `zpool list -v -o all` check). Show both diffs.
2. Six trees (git worktrees beside the clone), each detached:
   - M = `03a489c79c`: `./autogen.sh && ./configure --enable-debug && make -j$(nproc)`, modules and userspace.
   - MR = `03a489c79c`: `./autogen.sh && ./configure --with-config=user && make -j4`.
   - N = `1c65e4adb6`: `./autogen.sh && ./configure --enable-debug --with-config=user && make -j4`.
   - NR = `1c65e4adb6`: `./autogen.sh && ./configure --with-config=user && make -j4`.
   - U = `bc52cea7ce`: `./autogen.sh && ./configure --enable-debug --with-config=user && make -j4`.
   - UR = `bc52cea7ce`: `./autogen.sh && ./configure --with-config=user && make -j4`.
   Build M first, then the others two at a time. rc 0 each; report warnings outside objtool notes. Load M's module with M's `scripts/zfs.sh`, once, and report the srcversion of the built and loaded zfs.ko and the load line.

## A. `zpool list -v -o all` on master and on U

As root, create a pool `zlv3` on one 1 GiB file under /var/tmp/task-1210-zlv3 (`-o cachefile=none`). Run `zpool list -v -o all zlv3` with the `zpool` of M, MR, U and UR in turn. For each: the rc (and the signal, if any), stderr verbatim, the number of stdout lines, and the kernel `segfault` line if one was logged. Then destroy `zlv3` and remove the file.

## B. Tests

As zts (`env -u DISKS`, the tree writable by zts), with each tree's own copy of the test (full path), at least 2 seconds between runs:
- in U: `cli_user/zpool_list/zpool_list_003_pos` 3 times; in UR once;
- in N: `cli_root/zpool_get/zpool_list_vdev_props` 3 times; in NR once; then `-T zpool_get` once in N and report every test it selects.
For each FAIL or KILLED: the `log_fail` or ERROR line, stderr, and the full test log in the log directory. For the first N run of `zpool_list_vdev_props`, report the count of `zpool list -j` notes and of `SUCCESS: diff` lines, and its last 5 `SUCCESS` lines verbatim.

## Rules

- One module load for the whole task (M's); unload with M's `scripts/zfs.sh -u` at the end.
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from the load to the unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace (quote any, with the 30 lines before). Report every userspace `segfault` line and which command it came from.

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 25 GiB free, else stop and report), `id zts`, `which jq`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool or zdb process, no leftover test files or `zpool.cache`; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source checks, full SHAs and the two diffs; per build the configure line, rc and warnings; srcversion and load line; A per `zpool`; B results per run with the counts and lines asked for; the kernel log check; one line each answering: does `zpool list -v -o all` fail on M and MR, and how; does it work on U and UR; does `zpool_list_003_pos` pass on U and UR; does `zpool_list_vdev_props` pass on N and NR; does the rest of `-T zpool_get` pass on N; what was not run.

## Cleanup

Unload the modules; no pool, file or loop device left; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries, and point `current` back where it was); remove the work directory (/var/tmp/task-1210-zlv3); keep the logs (/var/log/task-1210-zlv3); `fstrim -av`. Leave the VM idle.
