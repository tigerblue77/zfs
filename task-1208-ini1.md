TASK-1208-INI1 (from the coordinator session "main"): functional, VM 107, about 50 minutes. PR #20097 fixes the last offset that `zpool initialize` and manual TRIM record (it included the 4 MiB of front labels). Its head is now a rework that converts the offset in one place, `vdev_initialize_zap_update_sync()` / `vdev_trim_zap_update_sync()`, and counts a range as done at `>=`. The point: the PR's two tests fail without the fix and pass with it, debug and release, and the zpool_initialize, zpool_trim and zpool_wait groups pass with it on a debug build (the new ASSERT3U(last_offset, >=, VDEV_LABEL_START_SIZE) must never fire). Nothing is pushed or published. Report: /var/log/task-1208-ini1/report.md and the same text as your final message, last line `TASK-1208-INI1 DONE`.

**Time limit:** the report must be your final message by 21:55Z. At 21:40Z, finish the run in progress, skip the rest, and say what was skipped. VM 105 runs another functional task at the same time.

## Sources (verify every SHA and hash, abort on mismatch)

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` master under /var/tmp/task-1208-ini1/zfs. `a1f4465b17fad34fdad9bb125ab186cb25f76501` must be an ancestor of it (`git merge-base --is-ancestor`).
2. `git fetch https://github.com/tigerblue77/zfs rb1208-20097`: FETCH_HEAD must be F below. `git branch ini1-f FETCH_HEAD`.
3. `git fetch https://github.com/tigerblue77/zfs vm-tasks-1118`. Its head carries this file and `ini1.bundle`: `git cat-file blob FETCH_HEAD:ini1.bundle > /var/tmp/task-1208-ini1/ini1.bundle`; sha256 must be `68dc3eef4bf0a59a2b4ff00cc00cd04beab37ce962bdb71abae014a719c02d1d`. `git bundle verify` must say okay, with one ref; `git fetch <bundle> 'refs/heads/*:refs/heads/*'` gives `ini1-n`.

| tag | commit | tree | parent | what |
|---|---|---|---|---|
| N | `ini1-n` = 60ea053eb542dd076c35af4ea54423fd75da7e2a | 7fe7b6814152f39f4c2401637394e1a2a9638617 | a1f4465b17fad34fdad9bb125ab186cb25f76501 (master) | the PR's tests without its fix |
| F | `ini1-f` = 4b3dbddd66aeb5a44549695bc45614ba602e4dd3 | 83910a707f4028eb44be5a4715cfdeac33aa65f0 | 5710c9dbdf16aac4c1bd9059b779a2f44dd9f257, whose parent is master | the PR head |

- `zpool_initialize_resume_offset.ksh` (functional/cli_root/zpool_initialize) must be mode 100755 with sha256 `3622458ab12e43ad8af86f51ff305056e6ce70073472dcc2e9c2ce0d4ea792f4`, and `zpool_trim_last_offset.ksh` (functional/cli_root/zpool_trim) mode 100755 with sha256 `6f8f595ea58c9ba63713073cc3176aaa5211798c7aba73f2b5c69c6fadd92e5c`, at N and at F.
- `git diff --name-only N F` must list only module/zfs/vdev_initialize.c and module/zfs/vdev_trim.c.

## Builds and runs

Two trees. For each later commit in a tree: `git checkout -q --detach <commit>`, `git status --porcelain --untracked-files=no` empty, `make -j$(nproc)`. Per build: rc 0, quote any `warning:` line outside objtool notes; after the load, the loaded srcversion must equal `modinfo -F srcversion` of the tree's `module/zfs.ko` and differ from the previous one, and the load line must say "(DEBUG mode)" for a debug build and must not for a release build. If an incremental build fails or the srcversion does not change, do one `make clean && make -j$(nproc)` and say so.

**Debug tree** (`./autogen.sh && ./configure --enable-debug && make -j$(nproc)`):
1. N debug: `zpool_initialize_resume_offset` once and `zpool_trim_last_offset` once. Expected: FAIL each.
2. F debug: each of the two tests 2 runs (expected PASS); then `-T zpool_initialize` once, `-T zpool_trim` once, `-T zpool_wait` once.

**Release tree** (`./autogen.sh && ./configure && make -j$(nproc)`):
3. F release: each of the two tests once (expected PASS).

All runs with zts and `env -u DISKS`, the tree writable by zts, as usual. Per single-test run: result, duration; for a FAIL or KILLED, the log_fail line and the 30 lines before it. A FAIL is not rerun beyond the runs listed. Per group run: PASS/FAIL/SKIP/KILLED counts and duration; for any non-PASS, the failing line and the 20 lines before it, and whether `tests/test-runner/bin/zts-report.py.in` lists it as a known issue. If a test acts on every pool, leave it out and say so.

## Rules

- One module and one ZTS run at a time. Before every run: no pool (`zpool list -H -o name` empty), the first line of `zinject` output is `No handlers registered.`, no `/var/tmp/testdir`, `/var/tmp/file-vdev*`, `/var/tmp/tunable-*`, and an empty or absent `/etc/zfs/zpool.cache`.
- Builds and runs detached and polled. A single-test run still going after 10 minutes, a group after 45, or a build after 30, is a hang: capture `ps -eLo pid,tid,stat,comm,wchan:32 | grep -E ' D|txg|zfs|zpool|zinject|ksh'`, the `/proc/<pid>/stack` of each zpool, zinject and ksh process, `timeout 10 zinject` and `dmesg | tail -n 100` into $L/hang.txt, then stop and report. No reboot: a hang, an oops, a panic or a module that will not unload is a stop.
- Kernel log (journalctl -k, since the runner clears dmesg), per build from its load to its unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, Call Trace, hung task (match case-sensitively; quote any).
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`.

## Step 0: preflight

`date -u`, `uname -r`, PRETTY_NAME, nproc, `free -m`, `df -h /var/tmp` (at least 15 GiB free, else stop and report), `id zts`, `command -v ksh xxh128sum`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool process, none of the leftovers listed in the rules; `/var/tmp/task-1208-ini1` and `/var/log/task-1208-ini1` absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; the source checks; per build: configure line, rc, warnings, srcversion, "(DEBUG mode)" or not; one table (build, test or group, run, result, duration, failing line); the 30-line quote of each failing single-test run; the group summaries and their non-PASS details; the kernel log per build; then three lines: do both tests fail on N; do both pass on F, debug and release; do the three groups pass on F debug, and if not, which tests fail and whether they are known issues.

## Cleanup

Unload the modules; no pool, loop device, tunable or file-vdev file left; remove /var/tmp/task-1208-ini1; keep the logs under /var/log/task-1208-ini1; `fstrim -av`. Leave the VM idle.
