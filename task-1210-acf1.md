TASK-1210-ACF1 (from the coordinator session "main"): diagnostic, about 60 minutes; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1210-acf1/report.md and the same text as your final message, last line `TASK-1210-ACF1 DONE`.

Question: the master test `functional/anyraid/anyraid_create_child_fails` fails now and then in CI at `log_must umount $MNT` with "target is busy". The `zpool create` before it fails as expected ("one or more devices could not be opened"), and `umount` runs about 10 ms after `zpool` exits. Something still holds the 16 MiB tmpfs mount, which holds the vdev file `vdev.0`. We want to know what holds it (a process, a file the kernel has not released yet, or something else), and for how long. Reading the code found every close of the vdev file in the `zpool create` ioctl thread, which would release it before `zpool` returns, so a measurement is needed.

**Time limit:** the report must be your final message within 90 minutes of the start of step 0, whatever happened; say what was not run. No other VM runs a task meanwhile.

## Sources and build

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` under /var/tmp/task-1210-acf1/zfs, detached at `03a489c79c1e6c04028f59bf5397946f6db5e8a5` (stop and report if it is missing). Read `tests/zfs-tests/tests/functional/anyraid/anyraid_create_child_fails.ksh` and quote its body in the report.
2. `./autogen.sh && ./configure --enable-debug && make -j$(nproc)`, modules and userspace; rc 0, report warnings outside objtool notes. Load the module once with the tree's `scripts/zfs.sh`; report the srcversion of the built and the loaded zfs.ko and the load line.
3. Tools: report whether `fuser` (psmisc), `lsof` and `perf` are installed. Install `psmisc` and `lsof` from the distribution if missing (nothing else), and say so.

## A. The ZTS test, without and with ZED

- **A1, no ZED:** confirm no `zed` process runs. As zts, `env -u DISKS`, `scripts/zfs-tests.sh -t <full path of anyraid_create_child_fails.ksh>`, 30 runs. Count PASS and FAIL; for each FAIL quote the ERROR line.
- **A2, with ZED:** start the tree's ZED as ZTS's `zed_start` does (libtest.shlib: `zed -vF -d $ZEDLET_DIR ...`, with the tree's zedlets and its own pid and state files under /var/tmp/task-1210-acf1), in the background, and confirm it runs. Then 30 runs as in A1. Stop that ZED afterwards and confirm no `zed` remains.

## B. Instrumented loop (as root, the tree's own `zpool`)

Write a script /var/log/task-1210-acf1/loop.sh that repeats what the test does, with the pool name `acf1pool` and the directories /var/tmp/task-1210-acf1/d and /var/tmp/task-1210-acf1/mnt, and on each iteration:

1. Set `vdev_anyraid_min_tile_size` (/sys/module/zfs/parameters) to 67108864; mkdir; `mount -t tmpfs -o size=16m tmpfs <mnt>`; `truncate -s 768M <mnt>/vdev.0 <d>/vdev.1 <d>/vdev.2`; `dd if=/dev/zero of=<mnt>/fill bs=1M count=32` (it fails when the tmpfs is full, as in the test).
2. `timeout 120 <tree>/zpool create -f acf1pool anymirror1 <mnt>/vdev.0 <d>/vdev.1 <d>/vdev.2`: it must fail; record its rc and message, and stop the loop if it succeeds (then destroy acf1pool).
3. Right after `zpool` exits, `umount <mnt>`. If it fails with "target is busy", at once and in this order:
   - `fuser -vm <mnt>`; `lsof -n +f -- <mnt>` (or `lsof -n | grep <mnt>`);
   - every `/proc/[0-9]*/fd/*`, `/proc/[0-9]*/cwd` and `/proc/[0-9]*/maps` entry that points into <mnt>, with the pid's comm;
   - `grep <mnt> /proc/self/mountinfo`;
   - the last 60 lines of /proc/spl/kstat/zfs/dbgmsg;
   - then retry `umount <mnt>` every 10 ms, up to 10 s, and record how long it took to succeed (or that it did not).
   If `umount` succeeds at once, record only that.
4. Clean up: `umount` if still mounted, `rm -rf <d> <mnt>`, set the tunable back to 1073741824.

Run it 200 iterations without ZED (B1) and, if A2 or B1 gave at least one busy umount, 200 iterations with ZED started as in A2 (B2). Report per run: iterations, busy count, and for each busy iteration the holder found (or "none found") and the time until umount succeeded. Keep the raw captures.

If no busy umount happens in A1, A2 or B1, run B1 once more with the module loaded and `taskset -c 0` on the whole script (one CPU), 200 iterations, and report the same.

## Rules

- One module load for the whole task; unload (`scripts/zfs.sh -u`) at the end.
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from the load to the unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace (quote any, with the 30 lines before).

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 10 GiB free, else stop and report), `id zts`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool or zdb process, no tmpfs mounted under /var/tmp, no leftover test files or `zpool.cache`; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source check and the test's body; build rc, warnings, srcversion and load line; which tools were installed; A1 and A2 counts with the failing lines; B1 (and B2, and the one-CPU run if done) per the list above; the kernel log check; one line answering each: does the busy umount reproduce here, with or without ZED; what holds the mount when it does; how long until umount succeeds; what was not run.

## Cleanup

Stop any ZED this task started; unload the modules; no pool, file, tmpfs mount or loop device left; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries); remove the work directory (/var/tmp/task-1210-acf1); keep the logs (/var/log/task-1210-acf1); `fstrim -av`. Leave the VM idle.
