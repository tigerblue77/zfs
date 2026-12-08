TASK-1208-RL3 (from the coordinator session "main"): functional, VM 107 while it still has 40 vCPU, about 35 minutes with its build. In TASK-1208-P168 on this VM (40 vCPU), the test `raidz_expand_state_lock` failed once in 3 runs with "the read did not wait for the locked chunk" (run 1, 00:11). The test now holds the next chunk and reads again when the read returns, up to 10 chunks, and notes which chunk the read waited for. In TASK-1208-RL2 on VM 105 (8 vCPU), 20 runs all passed and the read always waited for chunk 1, so the case the loop handles never occurred there. The point: on this VM, with 40 vCPU, does the test pass every run, and does the read ever not wait for the first chunk. Nothing is pushed or published. Report: /var/log/task-1208-rl3/report.md and the same text as your final message, last line `TASK-1208-RL3 DONE`.

**Time limit:** the report must be your final message by 21:30Z, whatever happened. If the runs are not done at 21:15Z, finish the run in progress, skip the rest, and say what was skipped. Start only if `nproc` is 40 (else stop and report). VMs 105 and 106 may run functional tasks at the same time.

## Sources (verify every SHA and hash, abort on mismatch)

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` master under /var/tmp/task-1208-rl3/zfs. `6847a04cb96fa007494085febecb2dee06a6d581` must be an ancestor of it (`git merge-base --is-ancestor`).
2. `git fetch https://github.com/tigerblue77/zfs vm-tasks-1118`. Its head carries this file and `rl2.bundle`: `git cat-file blob FETCH_HEAD:rl2.bundle > /var/tmp/task-1208-rl3/rl2.bundle`; sha256 must be `fa4a05fc82d370e6565095747b8fb4195d0238d0e1ef0482114503d68e313c98`.
3. `git bundle verify` must say okay, with one ref. `git fetch <bundle> 'refs/heads/*:refs/heads/*'`. Then:
   - `raidz-reflow-state-lock-order-v2-wr-r20168b` = `dda01b66992fbf80698bbb159fbeaff33c4ff858`, tree `dd4e5fd2c64edc483ee0563a9be460b389fdd30a`;
   - `git rev-list --count 25e333696ce8124d98dd4180bdfecd96cdc43c12..<ref>` = 3;
   - `tests/zfs-tests/tests/functional/raidz/raidz_expand_state_lock.ksh` at the ref: mode 100755, sha256 `f78d7c2b48cbad3833880bafbeed6d84f2fe5d7a5740bedee8417e3f912f031f`.

## Build

`git checkout -q --detach <ref>`, `./autogen.sh && ./configure --enable-debug && make -j$(nproc)`: rc 0, and quote any `warning:` line outside objtool notes. After the load, the loaded srcversion must equal `modinfo -F srcversion` of the tree's `module/zfs.ko`, and the load line must say "(DEBUG mode)".

## Runs

`raidz_expand_state_lock` alone with `-t`, 30 runs, debug, zts with `env -u DISKS`, tree writable by zts, as usual. Per run: result, duration, and from its log the note `the read waits for locked chunk N` (N, or "none"). For a non-PASS: the log_fail line and the 30 lines before it, and stop the runs there (a FAIL is a finding: quote it, do not rerun).

## Rules

- One module and one ZTS run at a time. Before every run: no pool (`zpool list -H -o name` empty), the first line of `zinject` output is `No handlers registered.`, no `/var/tmp/testdir`, `/var/tmp/file-vdev*`, `/var/tmp/tunable-*`, an empty or absent `/etc/zfs/zpool.cache`, and no thread held at a point: `sudo -n grep -l -E 'zio_inject_pause|zio_handle_point_injection|zio_handle_func_injection' /proc/[0-9]*/task/[0-9]*/stack 2>/dev/null` prints nothing.
- Build and runs detached and polled. A run still going after 10 minutes, or a build after 60, is a hang: capture `ps -eLo pid,tid,stat,comm,wchan:32 | grep -E ' D|txg|zfs|zpool|zinject|ksh|dd'`, the `/proc/<pid>/stack` of each zpool, zinject, dd and ksh process, `timeout 10 sudo -n zinject` and `dmesg | tail -n 100` into $L/hang.txt, then stop and report. No reboot in this task: a hang, an oops, a panic or a module that will not unload is a stop.
- Kernel log (journalctl -k, since the runner clears dmesg) from the load to the unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace, blocked for more than, possible circular, deadlock (match case-sensitively; quote any).
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; no null_blk or brd module.

## Step 0: preflight

`date -u`, `uname -r`, PRETTY_NAME, nproc (must be 40), `free -m`, `df -h /var/tmp` (at least 10 GiB free, else stop and report), `id zts`, `command -v ksh xxh128sum`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool process, none of the leftovers listed in the rules; `/var/tmp/task-1208-rl3` and `/var/log/task-1208-rl3` absent (you may create them only after this check). Report and stop otherwise.

## Report

Preflight; the source checks (fetches, bundle sha256 and verify, head, tree, count, test hash and mode); configure line, rc, warnings, srcversion, "(DEBUG mode)"; one table (run, result, duration, N); the count of runs per N; the kernel log; then two lines: do all runs pass; in how many runs did the read not wait for the first chunk.

## Cleanup

Unload the modules; no pool, loop device, tunable or file-vdev file left; remove /var/tmp/task-1208-rl3; keep the logs under /var/log/task-1208-rl3; `fstrim -av`. Leave the VM idle, with its 40 vCPU.
