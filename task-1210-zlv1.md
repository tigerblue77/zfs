TASK-1210-ZLV1 (from the coordinator session "main"): functional, about 60 minutes; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1210-zlv1/report.md and the same text as your final message, last line `TASK-1210-ZLV1 DONE`.

Question: commit `5807106f8c5ef77343b70c881ececa76eb752fd8` (fork branch rb1210-19913l, "zpool list: let -o show vdev properties on vdev rows", parent `03a489c79c`) lets `zpool list -o` take vdev properties and adds the test `cli_root/zpool_get/zpool_list_vdev_props`. It has been built and style-checked but never run. A second commit, `fb009aa6a89f84c364a61c200ee18166347749d4` (fork branch rb1210-zlu2, parent `03a489c79c`), makes `zpool list -v` print `-` for user properties and features on vdev rows. We want to know whether the first passes the ZFS Test Suite, alone and merged with the second.

**Time limit:** the report must be your final message within 80 minutes of the start of step 0, whatever happened; say what was not run.

## Sources and builds

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` under /var/tmp/task-1210-zlv1/zfs; `origin/master` must contain `03a489c79c`. Then `git fetch https://github.com/tigerblue77/zfs rb1210-19913l rb1210-zlu2`. Report the full SHA of each branch: rb1210-19913l must start with `5807106f8c` and rb1210-zlu2 with `fb009aa6a8`, both with parent `03a489c79c`. `git diff --stat 03a489c79c <rb1210-19913l>` must name only `cmd/zpool/zpool_main.c`, `man/man8/zpool-list.8`, `tests/runfiles/common.run`, `tests/zfs-tests/tests/Makefile.am` and `.../cli_root/zpool_get/zpool_list_vdev_props.ksh`. Stop and report if a check fails.
2. Three trees (git worktrees beside the clone):
   - R = rb1210-19913l, detached.
   - RM = rb1210-19913l, detached, then `git merge --no-edit <rb1210-zlu2>` (with a throwaway committer identity). Report whether it merged without conflict; if not, stop RM there and report the conflict.
   - RR = rb1210-19913l, detached (release build).
3. Builds, rc 0 each; report warnings outside objtool notes:
   - R: `./autogen.sh && ./configure --enable-debug && make -j$(nproc)`, modules and userspace.
   - RM: `./autogen.sh && ./configure --enable-debug --with-config=user && make -j4`.
   - RR: `./autogen.sh && ./configure --with-config=user && make -j4`.
   RM and RR may build in parallel once R has built. Load R's module with R's `scripts/zfs.sh`, once, and report the srcversion of the built and loaded zfs.ko and the load line.

## A. Tests on R

As zts (`env -u DISKS`, the tree writable by zts), in R:
- `zpool_list_vdev_props` (full path) 3 times.
- `-T zpool_get` once and `-T zpool_list` once; report the result of every test those select, and which groups they selected.
For each FAIL or KILLED: the `log_fail` or ERROR line, and the full test log in the log directory.

## B. Tests on RM and RR

With R's module still loaded, as zts, in RM: `zpool_list_vdev_props` and `cli_user/zpool_list/zpool_list_003_pos` (full paths), once each. In RR: `zpool_list_vdev_props` once.

Then, as root, create a pool `zlv1` on a mirror of two 1 GiB files under /var/tmp/task-1210-zlv1 plus a third 1 GiB file as a single top-level vdev, and set `org.test:x=1` on it. With RM's own `zpool`, run and save the output and rc of:
1. `zpool list -v -o name,size,rotational,state,org.test:x,feature@async_destroy zlv1`
2. the same with `-H`
3. the same with `-p`
4. the same with `-j`, piped to `jq .`
5. `zpool list -o name,rotational zlv1` (no `-v`)
6. `zpool get rotational,state zlv1 all-vdevs`
Then destroy `zlv1` and remove the files. Report each output verbatim.

## Rules

- One module load for the whole task (R's); unload with R's `scripts/zfs.sh -u` at the end.
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from the load to the unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace (quote any, with the 30 lines before). Report any userspace `segfault` line.

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 20 GiB free, else stop and report), `id zts`, `which jq`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool or zdb process, no leftover test files or `zpool.cache`; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source checks and full SHAs; per build the configure line, rc and warnings; srcversion and load line; A results per test; B results and the six outputs; the kernel log check; one line each answering: does `zpool_list_vdev_props` pass on R, RM and RR; do the `zpool_get` and `zpool_list` groups pass on R; does RM merge cleanly and print `-` for the user property and the feature on vdev rows while showing `rotational` on them; what was not run.

## Cleanup

Unload the modules; no pool, file or loop device left; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries, and point `current` back where it was); remove the work directory (/var/tmp/task-1210-zlv1); keep the logs (/var/log/task-1210-zlv1); `fstrim -av`. Leave the VM idle.
