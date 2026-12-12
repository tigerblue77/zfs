TASK-1212-EXP1 (from the coordinator session "main"): investigation, about 1 h 30; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1212-exp1/report.md and the same text as your final message, last line `TASK-1212-EXP1 DONE`.

Question: the ZTS test `cli_root/zpool_export/zpool_export_parallel_pos` gives each of four pools a one-shot 8 s export delay (`zinject -P export -s 8`) and checks that they export in parallel. In our fork CI (test VMs with 2 vCPUs) it fails now and then, always on its last step: four separate `zpool export` processes take 8.0 s, but `zpool export -a` takes 15.5 to 15.7 s, about two delays, against a limit of 10.7 s. `zpool export -a` dispatches one task per pool to a userspace taskq of 5 × ncpu threads (cmd/zpool/zpool_main.c, zpool_do_export() and zpool_export_task()). We want to know, on upstream master: does it reproduce here, at 8 and at 2 online CPUs; and when `export -a` is slow, which of its threads wait, in which call, and on what.

**Time limit:** the report must be your final message within 2 h 30 of the start of step 0, whatever happened; say what was not run.

The trees belong to tigerblue77. If you run as root, pass `-c safe.directory='*'` to every git command. The transport may show greater-than, less-than and ampersand as HTML entities: read them as the characters.

## Sources and build

1. Under /var/tmp/task-1212-exp1: `git init -q zfs && cd zfs && git fetch -q https://github.com/openzfs/zfs master && git checkout -q 47e36ce1d587e8048b2a0596c4c95e95a932c99d`. `git rev-parse HEAD` must print that SHA; stop and report otherwise.
2. Download https://raw.githubusercontent.com/tigerblue77/zfs/5ceada23ee6c90e1451794ea62f3cb7b0942c97b/exp1-run.sh to /var/tmp/task-1212-exp1/ and check its sha256 `174563f0dd8d2db1378007898a1e9b3e6feaa30c440aed5f88123f7c4949ce37`; stop and report on a mismatch. Read it before running it: it makes pools exp1-0..3 on 256 MiB files in /var/tmp/exp1 with an 8 s export delay each, runs `zpool export -a` (plain, under gdb sampling, or under `strace -f -tt -T -e trace=ioctl,openat`), samples every zpool thread's state, wchan and kernel stack at 3 s and 11 s, logs which pools' /proc/spl/kstat/zfs directories exist every 0.25 s, saves the dbgmsg, and appends `MODE N rc=.. elapsed_ms=..` to `$LOG/summary.txt`. It stops if any pool other than its own is imported.
3. `./autogen.sh && ./configure --enable-debug && make -j8`; rc 0; report warnings outside objtool notes. The top-level libtool wrappers `zpool` and `zinject` must be in the tree root (report if not).
4. Load with `scripts/zfs.sh`; report the srcversion of the built and the loaded zfs.ko.
5. `which gdb strace`; if either is missing, `apt-get install -y gdb strace` and report what was installed.

## A. ZTS at 8 CPUs (as zts, `env -u DISKS`, tree writable by zts)

Before each run, `zpool list -H` must print nothing; stop and report otherwise.
- 10 times: `-t <tree>/tests/zfs-tests/tests/functional/cli_root/zpool_export/zpool_export_parallel_pos.ksh`.
For each run: PASS/FAIL and the three seconds the test notes (`sequentially exported`, `asyncronously exported`, `using '-a'`). Keep the log of every FAIL.

## B. The script at 8 CPUs (as root, `BIN=<tree>`)

- `LOG=/var/log/task-1212-exp1/b bash exp1-run.sh time 20`
- `LOG=/var/log/task-1212-exp1/b bash exp1-run.sh gdb 5`
- `LOG=/var/log/task-1212-exp1/b bash exp1-run.sh strace 5`

## C. The same at 2 online CPUs

`echo 0 > /sys/devices/system/cpu/cpuN/online` for N = 2 to 7; `nproc` must print 2 (if a CPU cannot be taken offline, report it, bring every CPU back online and skip C). Then:
- A again, 10 runs.
- `LOG=/var/log/task-1212-exp1/c bash exp1-run.sh time 10`, then `gdb 3`, then `strace 3`.
Then `echo 1 > .../cpuN/online` for N = 2 to 7; `nproc` must print 8 again; report it.

## Analysis (for B and C separately)

- From summary.txt: per mode, the count, the min, median and max elapsed_ms, and how many took more than 12 s.
- For up to 3 iterations per mode that took more than 12 s, and for one that took less than 9 s:
  - from sample-3s.txt and sample-11s.txt: every zpool thread with its state, wchan and the top 8 kernel frames; for gdb, each thread's userspace backtrace down to its zpool_main.c frame;
  - from strace.txt: per thread, every ioctl that took more than 0.5 s, plus every ZFS_IOC_POOL_EXPORT, with its start time and duration. Name each request with the enum in include/sys/fs/zfs.h of the tree (ZFS_IOC_FIRST is 'Z' << 8);
  - from kstat-timeline.txt: when each pool's directory went away;
  - from dbgmsg.txt: the lines that name an exp1 pool, with their times.
- Then say, from what you saw: when `export -a` is slow, how many exports run at once, what the others wait for (the kernel function and lock, or the userspace call and lock), and which code holds it. Quote the lines that show it. Say plainly when the samples do not settle it.

## Rules

- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; `zpool export -a` only through the test and the script, and only when no other pool is imported.
- Kernel log (`journalctl -k`) from the load to the unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace, hung task, "blocked for more than". Quote any with the 30 lines before.
- A hang (an export still running after 60 s, or a test after 10 min): capture `ps -eLo pid,tid,stat,comm,wchan:32 | grep -E ' D|txg|zfs|zpool|ksh'`, the kernel stacks of every D task and `dmesg | tail -n 150` into the log directory, then stop and report; run no zpool, zfs or zdb command once a hang is suspected. A panic or a module that will not unload: report and stop. No reboot.

## Step 0: preflight

`date -u`, `uname -r`, nproc (8), `free -m` (at least 4 GiB available, else stop and report), `df -h /var/tmp` (at least 20 GiB free, else stop and report), `id zts`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool or zdb process, no leftover test files (`/var/tmp/file-vdev*`, `/var/tmp/testdir*`, `/var/tmp/exp1`), `/etc/zfs/zpool.cache` absent or empty; every CPU online; the task directories /var/tmp/task-1212-exp1 and /var/log/task-1212-exp1 absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; the source and script checks; the configure line, rc and warnings; the srcversion; what was installed; A at 8 and at 2 CPUs as one table (CPUs, run, result, the three seconds); the elapsed tables of B and C; the analysis; the kernel log check; then one line each: does the failure reproduce at 8 CPUs, at 2; when `export -a` is slow, what the waiting threads wait on; what was not run.

## Cleanup

Every CPU online; no exp1 pool left and /var/tmp/exp1 removed; the module unloaded; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries, and point `current` back where it was); remove the work directory (/var/tmp/task-1212-exp1); keep the logs (/var/log/task-1212-exp1); `fstrim -av`. Leave the VM idle.
