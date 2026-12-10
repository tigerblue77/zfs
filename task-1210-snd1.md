TASK-1210-SND1 (from the coordinator session "main"): functional, about 75 minutes; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1210-snd1/report.md and the same text as your final message, last line `TASK-1210-SND1 DONE`.

Two independent questions, one VM.

S. openzfs/zfs PR #19574 (commit `3d1883ed92cab49caa9cd0edece4d292e4f5ed9c`, libzfs_core only) makes `lzc_send_wrapper()` call the send directly when stdout is a regular file, instead of relaying it through a pipe with splice(). PR #20204 (head `1fd0f6eddd103ed869c478341d5b0ae1ffd5dd73`, libzfs and libzfs_core) skips the relay for dry runs only, and says a real send to a file opened with `>>` still dies of SIGPIPE (exit 141) with it. We want, on master, on master + #19574, and on master + #20204 + #19574: dry runs redirected to a file versus piped, and real sends to a file opened with `>` and `>>`, to a pipe and to /dev/null; plus #20204's new test and the rsend group on the combination.

F. openzfs/zfs PR #19202 (head `9f96e204d386516945182f662a66f8f2f90ac645`) makes the ZTS failsafe callback (run after a test is killed) restore what the killed test saved with `save_tunable` and `save_arc_limits`, while leaving alone what a group's setup saved with the new `save_group_tunable`. We want to see that on a killed test in the gang_blocks group, against master as the control.

**Time limit:** the report must be your final message within 120 minutes of the start of step 0, whatever happened; say what was not run.

## Sources and builds

1. A fresh full clone of `https://github.com/openzfs/zfs` under /var/tmp/task-1210-snd1/zfs; `git fetch origin pull/19574/head pull/20204/head pull/19202/head`; report the three fetched SHAs (they must be `3d1883ed92cab49caa9cd0edece4d292e4f5ed9c`, `1fd0f6eddd103ed869c478341d5b0ae1ffd5dd73`, `9f96e204d386516945182f662a66f8f2f90ac645`; stop and report if not) and `git rev-parse origin/master` (expected `03945d057a31adca96646842dbe60c02bb9da25f`; use that commit anyway).
2. Four git worktrees, detached:
   - M = `03945d057a31adca96646842dbe60c02bb9da25f` (tree `84be3f7fd175df311372d01948399963df59312c`).
   - A = M, then `git cherry-pick 3d1883ed92cab49caa9cd0edece4d292e4f5ed9c`; `git rev-parse HEAD^{tree}` must be `9a8ba23e8ba7d3ae9f39516608071bff6ec48a1e`.
   - AW = M, then `git merge --no-edit 1fd0f6eddd103ed869c478341d5b0ae1ffd5dd73`, then `git cherry-pick 3d1883ed92cab49caa9cd0edece4d292e4f5ed9c`; tree must be `45d5e62793cfb67adce0d5872e49d42ac1b8065c`.
   - F = `9f96e204d386516945182f662a66f8f2f90ac645`.
   (Any git identity for the merge and cherry-picks; stop and report on a conflict or a tree mismatch.)
   For A, AW and F, report `git diff --stat M <tree> -- module include` (expected empty: none of them changes the kernel module, so the module built from M serves all four trees).
3. M: `./autogen.sh && ./configure --enable-debug && make -j8`. A, AW, F: `./autogen.sh && ./configure --enable-debug --with-config=user && make -j8`. rc 0 each; report warnings outside objtool notes.
4. Load M's module with M's `scripts/zfs.sh` once for the whole task; report srcversion of built and loaded zfs.ko. In each tree, check that the top-level `./zfs` is a libtool wrapper script (report its first two lines); use each tree's own `./zfs`, `./zpool` and `scripts/zfs-tests.sh` for that tree's runs.

## S. Sends (trees M, A, AW; the same steps in each, fresh pool each time)

Pool: `truncate -s 2G /var/tmp/task-1210-snd1/vdev` (new file each tree), `zpool create -O compression=off sndpool /var/tmp/task-1210-snd1/vdev`. `zfs create -o recordsize=4k sndpool/out` (outputs go to /sndpool/out; its 4 KiB recordsize makes stdio's buffer 4 KiB). `zfs create sndpool/src`; a 128 KiB file and a 64 MiB file from /dev/urandom in it; 64 snapshots `sndpool/src@<pad>NN`, where pad is 200 zeros and NN is 01..64, writing 4 KiB more to the small file before each snapshot. FIRST and LAST are the snapshots 01 and 64.

S1, dry runs. For each of: `-nP src@LAST`, `-nvP src@LAST`, `-nvP -I @FIRST src@LAST`, `-nv -I @FIRST src@LAST`, `-nvP -R src@LAST` (with the full dataset names): rc of `zfs send ARGS > /sndpool/out/f` and of `zfs send ARGS | cat > /sndpool/out/p`; whether `cmp` finds them equal; `wc -lc` of both. Then `echo first > /sndpool/out/f; zfs send -nvP -I @FIRST src@LAST >> /sndpool/out/f`: rc, and whether f equals `first` followed by the piped output.

S2, real sends of the full stream of src@LAST (`zfs send sndpool/src@LAST`):
- `> /sndpool/out/r1`: rc, size.
- `>> /sndpool/out/r2`, r2 being an existing empty file: rc, size.
- `>> /sndpool/out/r3`, r3 holding exactly the 7 bytes `HEADER\n` beforehand: rc, size, whether its first 7 bytes are still `HEADER\n` and the rest equals r1.
- `| cat > /sndpool/out/rp`: rc, size.
- `> /dev/null`: rc. `| cat > /dev/null`: rc.
- `cmp` r1, r2 and rp (report equal or the first difference). Then `zfs receive sndpool/dst1 < /sndpool/out/r1` and `zfs receive sndpool/dst2 < /sndpool/out/r2`: rc each, and whether /sndpool/dst1 and /sndpool/dst2 hold the same two files as src@LAST (cmp each).
- `zfs send -vP sndpool/src@LAST > /sndpool/out/r4 2> /sndpool/out/r4.err`: rc, whether r4 equals r1, the line count of r4.err and its first two lines.
- An exit status of 141 means SIGPIPE: report it as such.

Then `zpool destroy sndpool` and remove the vdev.

S3, ZTS (as zts, `env -u DISKS`, trees writable by zts):
- AW: `-t <AW>/tests/zfs-tests/tests/functional/rsend/send_dryrun_redirect.ksh` 3 times; `-t <AW>/tests/zfs-tests/tests/functional/rsend/send-c_stream_size_estimate.ksh` 3 times; `-T rsend` once.
- A and M: copy AW's `send_dryrun_redirect.ksh` into the same directory of A and of M (scratch only, executable), then on A `-t` it 3 times, on M once.
Report PASS/FAIL/SKIP/KILLED counts per run; quote the failing line and keep the log of any FAIL.

## F. Failsafe after a killed test (trees F and M; F first)

In the tree under test only (scratch files, removed at the end), add two tests to tests/zfs-tests/tests/functional/gang_blocks/, executable:
- `zz_failsafe_probe.ksh`: sources libtest.shlib, `verify_runnable "global"`, then `log_must save_tunable TXG_TIMEOUT`, `log_must set_tunable64 TXG_TIMEOUT 17`, `log_must save_arc_limits`, then `log_must set_arc_limits <cmin> <cmax2>` where cmin = `kstat arcstats.c_min` and cmax2 = half of `kstat arcstats.c_max` (if cmax2 <= cmin, use cmin + 64 MiB), `log_note` of both values, then `sleep 600`.
- `zz_failsafe_check.ksh`: sources libtest.shlib, logs with `log_note`: `get_tunable TXG_TIMEOUT`, `kstat arcstats.c_max`, `kstat arcstats.c_min`, `get_tunable METASLAB_FORCE_GANGING`, `get_tunable METASLAB_FORCE_GANGING_PCT`, and `ls -la $TEST_BASE_DIR | grep tunable`; then `log_pass`.

A runfile with the [DEFAULT] section of the tree's tests/runfiles/common.run (keep its failsafe lines) and one section `[tests/functional/gang_blocks]` with `tests = ['zz_failsafe_probe', 'zz_failsafe_check', 'gang_blocks_001_pos']`, the group's own pre/post as in common.run, and `timeout = 60` in that section. If `zfs-tests.sh -r` does not take a path, put the runfile in the tree's tests/runfiles/ (scratch). If gang_blocks_001_pos or the setup takes longer than 60 s, raise the timeout just enough for them, while the probe still gets killed; report the value used.

Before the run, report TXG_TIMEOUT, METASLAB_FORCE_GANGING, METASLAB_FORCE_GANGING_PCT, arcstats c_max and c_min. Run it once on F, then once on M. For each run, report:
- the result line of every test, setup and cleanup (the probe must be KILLED);
- everything zz_failsafe_check logged;
- the same five values after the run, and what `ls $TEST_BASE_DIR | grep tunable` lists after the run.

Expected on F: in zz_failsafe_check, TXG_TIMEOUT and c_max/c_min are back to their values from before the run, no `tunable-*` file remains, the `group-tunable-*` files of METASLAB_FORCE_GANGING and METASLAB_FORCE_GANGING_PCT are there and both tunables still hold the group's values; gang_blocks_001_pos and the cleanup pass; after the run every value is back and no tunable file remains. On M we expect the killed test's values to stay changed. After the M run, put back by hand whatever is still changed (TXG_TIMEOUT, ARC limits, the gang tunables), and say what you had to put back.

## Rules

- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from the load to the unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace, hung task (quote any, with the 30 lines before). If a panic or hang happens, report it and stop.

## Step 0: preflight

`date -u`, `uname -r`, `ldd --version | head -1`, nproc, `free -m`, `df -h /var/tmp` (at least 25 GiB free, else stop and report), `id zts`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool or zdb process, no leftover test files or `zpool.cache`; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source and tree checks; per build the configure line, rc and warnings; the srcversion; the wrapper check; S1 as one table per tree (rc and equal/differ per command); S2 as one table per tree; S3 counts; F per run; the kernel log check; then one line each: on which trees do the dry runs to a file match the piped ones; on which trees does a real send with `>>` succeed and give a receivable stream; does the rsend group pass on AW; on F, did the failsafe restore the probe's tunable and ARC limits and leave the group's tunables to the cleanup; on M, what stayed changed; what was not run.

## Cleanup

Unload the module; no pool, file or loop device left; restore every parameter changed; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries, and point `current` back where it was); remove the work directory (/var/tmp/task-1210-snd1); keep the logs (/var/log/task-1210-snd1); `fstrim -av`. Leave the VM idle.
