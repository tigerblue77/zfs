TASK-1209-RV4 (from the coordinator session "main"): functional, about 100 minutes with its four builds; 8 vCPU is enough. It checks whether two open upstream pull requests depend on each other. Nothing is pushed or published. Report: /var/log/task-1209-rv4/report.md and the same text as your final message, last line `TASK-1209-RV4 DONE`.

Background: in TASK-1209-RV3, openzfs/zfs#19674 ("mount: preserve positive temporary mount overrides") made `cli_root/zfs_receive/receive-o-x_props_override` fail 3/3 on Linux: after an incremental `zfs recv -F -o atime=off` onto a mounted file system, `zfs get atime` reported `on temporary` instead of `off local`, because the mount line kept `atime`. The hypothesis to test: master itself keeps atime effectively on after that receive (`zfs_resume_fs` re-applies the mount-time atime through `zfs_register_callbacks`), #19674 only makes it visible, and openzfs/zfs#19626 ("Linux: keep the saved atime state current") fixes it. Do not assume the hypothesis; measure it.

**Time limit:** the report must be your final message within 120 minutes of the start of step 0, whatever happened; say what was not run. VMs 105 and 106 may run other functional tasks at the same time.

## Sources (verify every SHA, abort on mismatch)

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` under /var/tmp/task-1209-rv4/zfs. Fetch `pull/19626/head` and `pull/19674/head` from origin one at a time and check each FETCH_HEAD: #19626 = `4c5206510bf2d7ed7dd533391e75de06acc7a17c`, #19674 = `5b047a1a3541cb07debafc2e7595ddf2f2345d70`; each is one commit whose parent is `c913da86156eba3243cc1ef515e98d69887654a7`.
2. MASTER = `179bd25205744d24eb38186e44b90ab698be5c9d` (use this commit even if master has moved; say if it has).
3. Four trees (git worktrees beside the clone, detached), each built with `git -c user.name=rv4 -c user.email=rv4@invalid cherry-pick <sha>`; every cherry-pick must apply without conflict, else stop and report:
   - C: MASTER.
   - B: MASTER + 4c5206510b (#19626).
   - D: MASTER + 5b047a1a35 (#19674).
   - A: MASTER + 4c5206510b, then + 5b047a1a35 (both).
   Show `git log --oneline -3` and `git diff --stat MASTER` of each tree.

## Builds

Each tree: `./autogen.sh && ./configure --enable-debug && make -j$(nproc)`: rc 0, quote any `warning:` line outside objtool notes (the four may build in parallel). Load with `scripts/zfs.sh` from that tree; the loaded srcversion must equal `modinfo -F srcversion` of that tree's `module/zfs.ko`, and the load line must say "(DEBUG mode)". Order of loads: C, B, D, A.

## Per build (one load each): the manual atime check

Pool `rv4pool` on two 1 GiB sparse files under the task directory, created after the load and destroyed before the unload. For every "record" below, print `zfs get -H -o property,value,source atime,relatime <ds>`, the options of that dataset's line in /proc/self/mounts, and the effective atime test: `touch -a -d '2001-01-01 00:00:00' <file>`, `stat -c %X <file>` (expect 978307200), `cat <file> >/dev/null`, `stat -c %X <file>` again. "Effective atime on" means the second stat changed; "off" means it stayed 978307200.

1. `zfs create -o atime=on rv4pool/src`, write `/rv4pool/src/f` (1 MiB from /dev/urandom), `zfs snapshot rv4pool/src@s1`, `zfs send rv4pool/src@s1 | zfs recv rv4pool/dst`. Check rv4pool/dst is mounted (mount it if not, and say so). Record rv4pool/dst with file `/rv4pool/dst/f`.
2. Append 4 KiB to `/rv4pool/src/f`, `zfs snapshot rv4pool/src@s2`, `zfs send -i @s1 rv4pool/src@s2 | zfs recv -F -o atime=off rv4pool/dst`. Without unmounting anything, record rv4pool/dst.
3. `zfs unmount rv4pool/dst`, `zfs mount rv4pool/dst`, record rv4pool/dst.
4. Control: `zfs create -o atime=on rv4pool/ctl`, write `/rv4pool/ctl/f` (1 MiB), `zfs set atime=off rv4pool/ctl`, record rv4pool/ctl.

## ZTS (as in earlier tasks; durations per run)

- On B: `cli_root/zfs_receive/receive-o-x_props_override` once.
- On D: `cli_root/zfs_receive/receive-o-x_props_override` once.
- On A: `cli_root/zfs_receive/receive-o-x_props_override` 3 times, `cli_root/zfs_mount/zfs_mount_007_pos` 3 times, `libzfs/libzfs_mnttab_cache` once, then `-T zfs_receive` once and `-T zfs_mount` once.
- For every test that FAILs in A's two tag runs (other than SKIP), run that test once on C if C's load is still possible within the time limit (that means a fifth load: unload A, load C again, check srcversion). Say which failures also fail on C.

## Rules

- One module load per build (plus the optional fifth); unload (`scripts/zfs.sh -u`) before switching builds, and check the loaded srcversion again after each load.
- All ZTS runs as in earlier tasks: as zts, `env -u DISKS`, the tree writable by zts, `scripts/zfs-tests.sh -t <full path of the .ksh in the tree>` (or `-T <tag>`). A run that exceeds the runner timeout counts as KILLED; do not retry it.
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from each load to its unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace (quote any, with the 30 lines before).
- For every FAIL or KILLED: the log_fail line (or the last 40 lines of the test log) and the test log in full in the log directory.

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 20 GiB free, else stop and report), `id zts`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool process, no leftover test files or `zpool.cache`; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source checks; per tree its log and diff stat; configure lines, rc, warnings, srcversion and "(DEBUG mode)" per build; the manual check as one table (build, record 1-4, atime value/source, relatime value/source, mount options, stat before/after, effective atime on/off); a table test x build with each run's result and duration; the tag runs' totals (PASS/FAIL/SKIP/KILLED) and every FAIL/KILLED with its log_fail line; the C re-runs if any; the kernel log check per load; what was not run.

## Cleanup

Unload the modules; no pool or loop device left; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries); remove the work directory (/var/tmp/task-1209-rv4); keep the logs (/var/log/task-1209-rv4); `fstrim -av`. Leave the VM idle.
