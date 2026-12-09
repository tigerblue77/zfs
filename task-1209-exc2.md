TASK-1209-EXC2 (from the coordinator session "main"): functional, VM 105, about 45 minutes with its two builds. It follows TASK-1208-EXC1, with another test. `zpool_resilver_write_errors` (functional/cli_root/zpool_resilver) is the test of upstream PR #19906, by its author, unchanged: it attaches a new device to the only data device of a pool whose metadata is on a special device, fails every write to it during the resilver, checks that the data device can't be detached, clears the errors, resilvers again, then detaches the data device and scrubs. #19906 is based on a master commit from before b33038adf1. Hypothesis, as in EXC1: on today's master, the second resilver leaves the new device's DTL in place, so the final detach is refused; the same fix as EXC1's F (module/zfs/vdev.c only) makes it pass. The point: this exact test fails on master's code and passes with the fix, and the fix keeps the zpool_resilver group passing. Nothing is pushed or published. Report: /var/log/task-1209-exc2/report.md and the same text as your final message, last line `TASK-1209-EXC2 DONE`.

**Time limit:** your login expires at 03:14Z on 09/12. The report must be your final message by 02:50Z. At 02:40Z, finish the run in progress, skip the rest, and say what was skipped. No other VM runs a task now.

## Sources (verify every SHA and hash, abort on mismatch)

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` master under /var/tmp/task-1209-exc2/zfs. `94882dbc350335150bd32c8e2fdfbd724777478a` must be an ancestor of it (`git merge-base --is-ancestor`).
2. `git fetch https://github.com/tigerblue77/zfs vm-tasks-1118`. Its head carries this file and `exc2.bundle`: `git cat-file blob FETCH_HEAD:exc2.bundle > /var/tmp/task-1209-exc2/exc2.bundle`; sha256 must be `cc3c205334cdcd24b36e385d57e109df7577a3bcb3977338c5bb60cc02c068db`. `git bundle verify` must say okay, with two refs; `git fetch <bundle> 'refs/heads/*:refs/heads/*'` gives `exc2-t` and `exc2-f`.

| tag | commit | tree | parent | what |
|---|---|---|---|---|
| T2 | `exc2-t` = 1b4d2bdb454d3f8faf44d5db17bc2692d0eadf96 | 6b6f038ea9a8c3d502bc867831e24f2b41437364 | 94882dbc350335150bd32c8e2fdfbd724777478a (master) | #19906's test on master |
| F2 | `exc2-f` = cec6bb9d77c4d67436f60cf43079bc2fef324433 | 4405895085fdcc2dce62299a5df32ed0b1078175 | T2 | the test and the fix |

- `tests/zfs-tests/tests/functional/cli_root/zpool_resilver/zpool_resilver_write_errors.ksh` must be mode 100755 with sha256 `aae3cd45e55437c8e030b3bdb48ee0a93d38257179814cca8a8a22046360c646` at T2 and F2.
- `git diff --name-only <parent> <commit>` must list 3 files for T2 (tests/runfiles/common.run, tests/zfs-tests/tests/Makefile.am, the test), and only module/zfs/vdev.c for F2.

## Builds and runs

One debug tree (`./autogen.sh && ./configure --enable-debug && make -j$(nproc)`) at T2, then `git checkout -q --detach exc2-f`, `git status --porcelain --untracked-files=no` empty, `make -j$(nproc)`. Per build: rc 0, quote any `warning:` line outside objtool notes; after the load, the loaded srcversion must equal `modinfo -F srcversion` of the tree's `module/zfs.ko` and differ from the previous one, and the load line must say "(DEBUG mode)". If the incremental build fails or the srcversion does not change, do one `make clean && make -j$(nproc)` and say so.

1. T2 debug: `zpool_resilver_write_errors` 3 runs. Expected: FAIL each time, at `zpool detach` of vdev-data after the second resilver.
2. F2 debug: `zpool_resilver_write_errors` 3 runs (expected PASS); then `-T zpool_resilver` once.

All runs with zts and `env -u DISKS`, the tree writable by zts, as usual. Per single-test run: result, duration; for a FAIL or KILLED, the log_fail line and the 30 lines before it (they hold its "write errors on" note). A FAIL is not rerun beyond the runs listed. Per group run: PASS/FAIL/SKIP/KILLED counts and duration; for any non-PASS, the failing line and the 20 lines before it, and whether `tests/test-runner/bin/zts-report.py.in` lists it as a known issue. If a test acts on every pool, leave it out and say so.

## Rules

- One module and one ZTS run at a time. Before every run: no pool (`zpool list -H -o name` empty), the first line of `zinject` output is `No handlers registered.`, no `/var/tmp/testdir`, `/var/tmp/file-vdev*`, `/var/tmp/tunable-*`, `/var/tmp/vdev-data`, `/var/tmp/vdev-new`, `/var/tmp/vdev-special`, and an empty or absent `/etc/zfs/zpool.cache`.
- Builds and runs detached and polled. A single-test run still going after 10 minutes, a group after 30, or a build after 40, is a hang: capture `ps -eLo pid,tid,stat,comm,wchan:32 | grep -E ' D|txg|zfs|zpool|zinject|ksh'`, the `/proc/<pid>/stack` of each zpool, zinject and ksh process, `timeout 10 sudo -n zinject` and `dmesg | tail -n 100` into $L/hang.txt, then stop and report. No reboot: a hang, an oops, a panic or a module that will not unload is a stop.
- Kernel log (journalctl -k, since the runner clears dmesg), per build from its load to its unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, Call Trace, hung task (match case-sensitively; quote any).
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 15 GiB free, else stop and report), `id zts`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool process, none of the leftovers listed in the rules; `/var/tmp/task-1209-exc2` and `/var/log/task-1209-exc2` absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; the source checks (fetch, bundle sha256 and verify, commits, trees, parents, test hash and mode, file lists); per build: rc, warnings, srcversion, "(DEBUG mode)"; one table (build, test, run, result, duration, failing line); the 30-line quote of the first failing run of each build; the group summary and its non-PASS details; the kernel log per build; then two lines: does `zpool_resilver_write_errors` fail on T2 and pass on F2, and where does it fail on T2; does the zpool_resilver group pass on F2, and if not, which tests fail and whether they are known issues.

## Cleanup

Unload the modules; no pool, loop device, tunable or file-vdev file left; remove /var/tmp/task-1209-exc2; keep the logs under /var/log/task-1209-exc2; `fstrim -av`. Leave the VM idle.
