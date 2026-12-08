TASK-1208-RL4 (from the coordinator session "main"): functional, VM 107 at 40 vCPU, about 45 minutes with its build. In TASK-1208-RL3 on this VM, `raidz_expand_state_lock` failed at run 1: the read of the 96 MiB file waited for none of the 10 chunks the test held. The likely cause: at 40 vCPU the pool has 4 allocators (`spa_num_allocators` 4, one per 4 CPUs), all the file's blocks go through one of them, and they can lie past the first chunks the expansion copies, which then hold only metadata. On VM 105 (8 vCPU, 2 allocators) the read always waited for chunk 1. The test now sets `spa_num_allocators` to 1 before it creates the pool. The point: (1) check where the file's blocks lie with 4 allocators and with 1; (2) does the test now pass every run on this VM, and which chunk does the read wait for. Nothing is pushed or published. Report: /var/log/task-1208-rl4/report.md and the same text as your final message, last line `TASK-1208-RL4 DONE`.

**Time limit:** the report must be your final message within 75 minutes of the start of step 0, whatever happened. If the runs are not done 60 minutes after that start, finish the run in progress, skip the rest, and say what was skipped. Start only if `nproc` is 40 (else stop and report). VMs 105 and 106 may run functional tasks at the same time.

## Sources (verify every SHA and hash, abort on mismatch)

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` master under /var/tmp/task-1208-rl4/zfs. `6847a04cb96fa007494085febecb2dee06a6d581` must be an ancestor of it (`git merge-base --is-ancestor`).
2. `git fetch https://github.com/tigerblue77/zfs vm-tasks-1118`. Its head carries this file and `rl4.bundle`: `git cat-file blob FETCH_HEAD:rl4.bundle > /var/tmp/task-1208-rl4/rl4.bundle`; sha256 must be `5bd3e7dd1d25e3d9e90e6dd11c4b63679742df41e527dc28d79ffd2d5eb53330`.
3. `git bundle verify` must say okay, with one ref. `git fetch <bundle> 'refs/heads/*:refs/heads/*'`. Then:
   - `raidz-reflow-state-lock-order-v2-wr-r20168b` = `10c9db27715039876e529c3346926f7b566b1444`, tree `393d9296fc46320916e3255eb9f6df684820bfcd`;
   - `git rev-list --count 25e333696ce8124d98dd4180bdfecd96cdc43c12..<ref>` = 3;
   - `tests/zfs-tests/tests/functional/raidz/raidz_expand_state_lock.ksh` at the ref: mode 100755, sha256 `8864bbf46c5ab4089e0487663c6ea48a5a4cfe93732d0e5e8eec0d92f2c55e72`.

## Build

`git checkout -q --detach <ref>`, `./autogen.sh && ./configure --enable-debug && make -j$(nproc)`: rc 0, and quote any `warning:` line outside objtool notes. After the load (`scripts/zfs.sh`), the loaded srcversion must equal `modinfo -F srcversion` of the tree's `module/zfs.ko`, and the load line must say "(DEBUG mode)".

## Step 1: where the file's blocks lie (not a ZTS run)

With the modules loaded, as root, record `cat /sys/module/zfs/parameters/spa_num_allocators` (call it D), then for A in 4, then 1:

1. `echo A > /sys/module/zfs/parameters/spa_num_allocators`.
2. `truncate -s 256M /var/tmp/task-1208-rl4/d-1 /var/tmp/task-1208-rl4/d-2 /var/tmp/task-1208-rl4/d-3`.
3. `zpool create -f -o cachefile=none -O primarycache=metadata -O atime=off rl4diag raidz1 /var/tmp/task-1208-rl4/d-1 /var/tmp/task-1208-rl4/d-2 /var/tmp/task-1208-rl4/d-3` (the test's layout and properties).
4. `dd if=/dev/urandom of=/rl4diag/data bs=1M count=96`, `zpool sync rl4diag`.
5. `zdb -C rl4diag | grep -E 'metaslab_shift|asize'` and `zdb -dddddd rl4diag/ $(stat -c %i /rl4diag/data) > $L/zdb-A.txt` (L = /var/log/task-1208-rl4).
6. From the L0 lines of zdb-A.txt (`<offset> L0 0:<hex dva offset>:<hex asize> ...`): the number of L0 blocks; the lowest and the highest DVA offset, in MiB; the DVA offset of the L0 at file offset 0, in MiB; and how many L0 blocks lie below 48 MiB.
7. `zpool destroy rl4diag`, `rm -f /var/tmp/task-1208-rl4/d-?`.

Then `echo D > /sys/module/zfs/parameters/spa_num_allocators` and check it reads D. No zinject and no expansion in this step.

## Step 2: runs

`raidz_expand_state_lock` alone with `-t`, 30 runs, debug, zts with `env -u DISKS`, tree writable by zts, as usual. Per run: result, duration, and from its log the note `the read waits for locked chunk N` (N, or "none"). After each run, `cat /sys/module/zfs/parameters/spa_num_allocators` must read D (the test restores it). For a non-PASS: the log_fail line and the 30 lines before it, and stop the runs there (a FAIL is a finding: quote it, do not rerun).

## Rules

- One module and one ZTS run at a time. Before every run, and before step 1: no pool (`zpool list -H -o name` empty), the first line of `zinject` output is `No handlers registered.`, no `/var/tmp/testdir`, `/var/tmp/file-vdev*`, `/var/tmp/tunable-*`, an empty or absent `/etc/zfs/zpool.cache`, and no thread held at a point: `sudo -n grep -l -E 'zio_inject_pause|zio_handle_point_injection|zio_handle_func_injection' /proc/[0-9]*/task/[0-9]*/stack 2>/dev/null` prints nothing.
- Build and runs detached and polled. A run still going after 10 minutes, or a build after 60, is a hang: capture `ps -eLo pid,tid,stat,comm,wchan:32 | grep -E ' D|txg|zfs|zpool|zinject|ksh|dd'`, the `/proc/<pid>/stack` of each zpool, zinject, dd and ksh process, `timeout 10 sudo -n zinject` and `dmesg | tail -n 100` into $L/hang.txt, then stop and report. No reboot in this task: a hang, an oops, a panic or a module that will not unload is a stop.
- Kernel log (journalctl -k, since the runner clears dmesg) from the load to the unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace, blocked for more than, possible circular, deadlock (match case-sensitively; quote any).
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; no null_blk or brd module.

## Step 0: preflight

`date -u`, `uname -r`, PRETTY_NAME, nproc (must be 40), `free -m`, `df -h /var/tmp` (at least 10 GiB free, else stop and report), `id zts`, `command -v ksh xxh128sum`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool process, none of the leftovers listed in the rules; `/var/tmp/task-1208-rl4` and `/var/log/task-1208-rl4` absent (you may create them only after this check). Report and stop otherwise.

## Report

Preflight; the source checks (fetches, bundle sha256 and verify, head, tree, count, test hash and mode); configure line, rc, warnings, srcversion, "(DEBUG mode)"; step 1: D, then for A = 4 and A = 1 the metaslab_shift and asize lines and the five values of item 6, as one table; step 2: one table (run, result, duration, N) and the count of runs per N; the kernel log; then three lines: with 4 allocators, does the file start past 48 MiB; with 1, does it start below; do all 30 runs pass.

## Cleanup

Unload the modules; no pool, loop device, tunable, file-vdev or d-? file left; remove /var/tmp/task-1208-rl4; keep the logs under /var/log/task-1208-rl4; `fstrim -av`. Leave the VM idle, with its 40 vCPU.
