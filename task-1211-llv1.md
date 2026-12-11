TASK-1211-LLV1 (from the coordinator session "main"): functional, about 1 h 30; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1211-llv1/report.md and the same text as your final message, last line `TASK-1211-LLV1 DONE`.

Question: a CI run panicked in the livelist zthr with `VERIFY0(dsl_get_next_livelist_obj(mos, zap_obj, &ll_obj)) failed (2)` in `spa_livelist_delete_cb()`. Our reading: `dsl_async_clone_destroy()` sets `spa->spa_livelists_to_delete` to a newly created deleted-clones zap before it adds the clone's livelist to it, and the zthr, running in open context, can read the zap in between and find it empty (ENOENT). The fix F sets `spa_livelists_to_delete` only after the entry is added. Two test-only trees widen that window: they wake the zthr and wait one second right after the zap is created, and turn the zthr's VERIFY0 into a kernel warning `livelist zthr: zap N has no entry (E)` (no panic). We want the warning count on master with the window (MI) and on F with the same window (FI), and ZTS `-T zfs_destroy` on F and on master.

**Time limit:** the report must be your final message within 2 h of the start of step 0, whatever happened; say what was not run.

## Sources and builds

1. A fresh full clone of `https://github.com/openzfs/zfs` under /var/tmp/task-1211-llv1/zfs. Report `git rev-parse origin/master`; use `bab43fb11144d3fd0085bcf758ee7444e7a9ad79` (tree `e9a4f5de131bfc94d3582fd72fa5d2c995caf130`) whatever it is.
2. Download the four files next to this task file, check their sha256, stop and report on a mismatch:
   - `llv-F.patch`: `71719ea62bd6eae4ca30fcae8ca6b4064efba9cef8f42d9fa0f223c34f67b724`
   - `llv-MI.patch`: `bcdd232a80348380ff3d97d5b069a7a5967acb979137a7f1575166a6b1fcf87d`
   - `llv-FI.patch`: `19f7e09d66c71c00c10c5a12dc742f4d7cf37c2779ef9b6830f3dd660faca184`
   - `llv1-window.sh`: `816d589f62a50741c96b70e01edc5d89338a954e62b821587df0978a8ae92741`
   Read the script before running it; it makes and destroys a pool named `llv` on a file in /dev/shm.
3. Four git worktrees, detached at the commit of step 1 (any git identity); each: `git apply <patch> && git add -A && git write-tree` must print the tree given, stop and report on a conflict or a mismatch:
   - M: nothing applied (tree of step 1).
   - F: `llv-F.patch`, `0ca7574e2ece3ee83b9fb1a452bb0307e3df9cee`.
   - MI: `llv-MI.patch`, `80188338eb88c051f127b61d19c75dd191e73534`.
   - FI: `llv-FI.patch`, `36fd9cb5afbaead2698b3266d056555e77808bec`.
4. Each tree: `./autogen.sh && ./configure --enable-debug && make -j8`; rc 0 each; report warnings outside objtool notes.
5. One tree's module at a time, loaded with that tree's `scripts/zfs.sh` (`-u` to unload before loading the next); report the srcversion of built and loaded zfs.ko each time. Use each tree's own utilities: `BIN=<tree>` for the script (the top-level libtool wrappers `zpool` and `zfs` must be there; report if not and use `<tree>/cmd/...` wrappers instead), `<tree>/scripts/zfs-tests.sh` for ZTS.

## A. The window (MI, then FI)

`BIN=<tree> bash llv1-window.sh 5` on each. Report every line it prints. Expected on MI: warnings in every round, and the livelist still freed in the end; on FI: no warning. Also quote the first two warning lines of MI from the kernel log, and say whether any warning shows an error other than 2.

## B. ZTS (as zts, `env -u DISKS`, trees writable by zts)

`-T zfs_destroy` once on F, then once on M (reference). Report PASS/FAIL/SKIP/KILLED counts per run and every non-PASS test with its failing line; keep the log of any FAIL; say for each FAIL on F whether it also fails on M. Leave out any test that runs `zpool import -a`, `zfs mount -a` or acts on every pool (standing rule; list what you left out).

## Rules

- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from each load to its unload: apart from the expected `livelist zthr: zap` warnings on MI, no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace, hung task (quote any, with the 30 lines before). If a panic or hang happens, report it and stop.

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m` (at least 4 GiB available, else stop and report), `df -h /var/tmp /dev/shm` (at least 20 GiB free in /var/tmp and 1 GiB in /dev/shm, else stop and report), `id zts`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool or zdb process, no leftover test files or `tunable-*` files; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source and tree checks; per build the configure line, rc and warnings; the srcversions; A as one table (rows: MI and FI, rounds 1 to 5; columns: livelist before and after, warnings) plus the final lines; B counts and non-PASS tests; the kernel log check; then one line each: does MI show the empty zap; does FI remove it; does F pass `-T zfs_destroy` as M does; what was not run.

## Cleanup

No pool `llv` left; the module unloaded; no file left in /dev/shm by this task; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries, and point `current` back where it was); remove the work directory (/var/tmp/task-1211-llv1); keep the logs (/var/log/task-1211-llv1); `fstrim -av`. Leave the VM idle.
