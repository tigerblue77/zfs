TASK-1213-RLS1 (from the coordinator session "main"): functional, about 2 h; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1213-rls1/report.md and the same text as your final message, last line `TASK-1213-RLS1 DONE`.

Question: upstream PR 19373 (ours, "zpool remove: turn any empty top-level vdev into a hole", four commits) has so far been tested only with debug builds (`--enable-debug`), here and in CI. We want its removal tests and their neighbours on a release build: `./configure` without `--enable-debug`, modules and userspace. The head to test is `432dbbd3b7`: the same tree as the head tested before, with its test-only commit moved last.

**Time limit:** the report must be your final message within 2 h 45 of the start of step 0, whatever happened; say what was not run.

The trees belong to tigerblue77. If you run as root, pass `-c safe.directory='*'` to every git command. The transport may show greater-than, less-than and ampersand as HTML entities: read them as the characters.

## Source and build

1. Under /var/tmp/task-1213-rls1: `git init -q zfs && cd zfs && git fetch -q https://github.com/tigerblue77/zfs rb1213-19373 && git checkout -q FETCH_HEAD`. `git rev-parse HEAD 'HEAD^{tree}' HEAD~4` must print `432dbbd3b77e325aa40553be73b5c1b1cc391c2b`, `567b51e3cd876993e3855af0b972b9cc812ff0a1` and a commit starting with `47e36ce1d5`. Stop and report on a mismatch. Show `git log --oneline -5`.
2. `./autogen.sh && ./configure && make -j$(nproc)` (no `--enable-debug`, no other option); rc 0; report warnings outside objtool notes. Show `grep -nE 'define ZFS_DEBUG|define DEBUG ' zfs_config.h` (we expect no such line) and the `CFLAGS`/`DEBUG_CFLAGS` lines of `module/Kbuild` or `Makefile` that carry `-DNDEBUG` or `-DDEBUG` (`grep -rnE -- '-D(N)?DEBUG' module/Kbuild Makefile | head`).

## Runs

Load the module with `scripts/zfs.sh`; report the srcversion of the built and loaded zfs.ko and the load line. As zts (`env -u DISKS`, the tree writable by zts), with this tree's `scripts/zfs-tests.sh`, at least 2 seconds between runs:
- `-t .../removal/remove_empty_vdev` 3 times;
- `-t .../removal/remove_labels_after_hole` 3 times;
- then once each: `-T removal`, `-T alloc_class`, `-T zpool_remove`, `-T zpool_add`, `-T anyraid`.

For each run: PASS/FAIL/SKIP/KILLED counts and the name of every test not PASS. For each FAIL or KILLED: the `log_fail` or ERROR line, stderr, and the full test log in the log directory. For the first `remove_empty_vdev` run, quote its `feature@allocation_classes` lines (`grep -n allocation_classes` on its log). Unload with `scripts/zfs.sh -u`.

## Rules

- One module load, unloaded with the tree's `scripts/zfs.sh -u`.
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave any other pool alone.
- Kernel log (`journalctl -k`) from the load to the unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace, hung task, "blocked for more than" (quote any, with the 30 lines before). If a test hangs past its timeout, capture `cat /proc/spl/kstat/zfs/dbgmsg | tail -n 200` and the stacks of its processes (`cat /proc/<pid>/stack`) into the log directory before it is killed. A panic or a module that will not unload: report and stop. No reboot.

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 15 GiB free, else stop and report), `id zts`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool or zdb process, no leftover test files or `zpool.cache`; /var/tmp/task-1213-rls1 and /var/log/task-1213-rls1 absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; the source check and full SHAs; the configure line, rc, warnings and the debug-flag lines; srcversion and load line; results per run with the lines asked for; the kernel log check; one line each answering: do `remove_empty_vdev` and `remove_labels_after_hole` pass 3/3 on this release build; do the groups removal, alloc_class, zpool_remove, zpool_add and anyraid pass (name any test that does not, and its counts); what was not run.

## Cleanup

Unload the module; no pool, file or loop device left; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries, and point `current` back where it was); remove the work directory (/var/tmp/task-1213-rls1); keep the logs (/var/log/task-1213-rls1); `fstrim -av`. Leave the VM idle.
