TASK-1208-EXC1 (from the coordinator session "main"): functional, VM 105, about 2 hours 30 with its five builds. A new test, `attach_write_errors` (functional/replacement), attaches c to the only data device a of a pool whose metadata is on a special device, fails every write to c during the resilver, then checks that a can't be detached; it clears the errors, resilvers, and checks that a can now be detached, the files are intact and a scrub is clean. Hypothesis, from the code: since master's b33038adf1 ("dsl_scan: cap every scan at its setup txg; resilver the rest when it ends"), the second resilver leaves c's DTL in place, so the detach is refused; the fix (module/zfs/vdev.c only, `vdev_dtl_should_excise()`) excises a DTL that lies wholly below scn_max_txg again. The point: the test fails without the fix (on master's code), passes with it, passed before b33038adf1 on a release build, and the fix keeps the replacement and zpool_resilver groups passing. Nothing is pushed or published. Report: /var/log/task-1208-exc1/report.md and the same text as your final message, last line `TASK-1208-EXC1 DONE`.

**Time limit:** your login expires at 03:14Z on 09/12. The report must be your final message by 02:30Z. At 02:00Z, finish the run in progress, skip the rest, and say what was skipped. VM 107 runs a functional task at the same time.

## Sources (verify every SHA and hash, abort on mismatch)

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` master under /var/tmp/task-1208-exc1/zfs. `a1f4465b17fad34fdad9bb125ab186cb25f76501` must be an ancestor of it (`git merge-base --is-ancestor`).
2. `git fetch https://github.com/tigerblue77/zfs resilver-excise-below-cap`: FETCH_HEAD must be F below. `git branch exc-f FETCH_HEAD`.
3. `git fetch https://github.com/tigerblue77/zfs vm-tasks-1118`. Its head carries this file and `exc.bundle`: `git cat-file blob FETCH_HEAD:exc.bundle > /var/tmp/task-1208-exc1/exc.bundle`; sha256 must be `7dc616646342dc223829af10884ec59ed9e9fa2b897abba62d52ff7ec34093cc`. `git bundle verify` must say okay, with one ref; `git fetch <bundle> 'refs/heads/*:refs/heads/*'` gives `exc-p`.

| tag | commit | tree | parent | what |
|---|---|---|---|---|
| P | `exc-p` = 47f285a143e1d808c60a33bbb71a508beb364863 | 959659af4121589d7276ce6edf3bf609ebfe694a | ec2650a82ed2d0a601f6f5f225d617437f99aecb (b33038adf1's parent) | the test on the master commit before b33038adf1 |
| T | da81d27543d4ac6f7c1c3ecfe861621827387e11 | 100da89cb75a0656b2b72e8792b34c9ba944a65b | a1f4465b17fad34fdad9bb125ab186cb25f76501 (master) | the test on master |
| F | `exc-f` = e88fb3fe0a0c64771c942276b73cc76f9eb518b2 | 7fcd9e7bf89bbbad8948c20798a1ccc84b562b0b | T | the test and the fix |

- `tests/zfs-tests/tests/functional/replacement/attach_write_errors.ksh` must be mode 100755 with sha256 `19897bfbe8c15abe7e50f06634f7ad50647448a4b50faa7d1da4bf3c90275cbe` at P, T and F.
- `git diff --name-only <parent> <commit>` must list 3 files for P and T (tests/runfiles/common.run, tests/zfs-tests/tests/Makefile.am, the test), and only module/zfs/vdev.c for F.

## Builds and runs

Two trees, each built in the order given; for each later commit in a tree: `git checkout -q --detach <commit>`, `git status --porcelain --untracked-files=no` empty, `make -j$(nproc)`. Per build: rc 0, quote any `warning:` line outside objtool notes; after the load, the loaded srcversion must equal `modinfo -F srcversion` of the tree's `module/zfs.ko` and differ from the previous one, and the load line must say "(DEBUG mode)" for a debug build and must not for a release build. If an incremental build fails or the srcversion does not change, do one `make clean && make -j$(nproc)` and say so.

**Debug tree** (`./autogen.sh && ./configure --enable-debug && make -j$(nproc)`), in this order. Never build P with `--enable-debug`: P has an assertion that this test is expected to trip, and a panic would stop the task.
1. T debug: `attach_write_errors` 3 runs. Expected: FAIL each time, at `zpool detach` of a after the second resilver.
2. F debug: `attach_write_errors` 3 runs (expected PASS); then once each `zpool_resilver_failing_writes` and `zpool_scrub_resilver_defer_disabled` (expected PASS); then `-T replacement` once, then `-T zpool_resilver` once.

**Release tree** (`./autogen.sh && ./configure && make -j$(nproc)`), in this order:
3. P release: `attach_write_errors` 2 runs (expected PASS).
4. T release: `attach_write_errors` 2 runs (expected FAIL).
5. F release: `attach_write_errors` 2 runs (expected PASS).

All runs with zts and `env -u DISKS`, the tree writable by zts, as usual. Per single-test run: result, duration; for a FAIL or KILLED, the log_fail line and the 30 lines before it (they hold the test's `zpool status`). A FAIL is not rerun beyond the runs listed. Per group run: PASS/FAIL/SKIP/KILLED counts and duration; for any non-PASS, the failing line and the 20 lines before it, and whether `tests/test-runner/bin/zts-report.py.in` lists it as a known issue. If a test acts on every pool, leave it out and say so.

## Rules

- One module and one ZTS run at a time. Before every run: no pool (`zpool list -H -o name` empty), the first line of `zinject` output is `No handlers registered.`, no `/var/tmp/testdir`, `/var/tmp/file-vdev*`, `/var/tmp/tunable-*`, and an empty or absent `/etc/zfs/zpool.cache`.
- Builds and runs detached and polled. A single-test run still going after 10 minutes, a group after 90, or a build after 60, is a hang: capture `ps -eLo pid,tid,stat,comm,wchan:32 | grep -E ' D|txg|zfs|zpool|zinject|ksh'`, the `/proc/<pid>/stack` of each zpool, zinject and ksh process, `timeout 10 sudo -n zinject` and `dmesg | tail -n 100` into $L/hang.txt, then stop and report. No reboot: a hang, an oops, a panic or a module that will not unload is a stop.
- Kernel log (journalctl -k, since the runner clears dmesg), per build from its load to its unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, Call Trace, hung task (match case-sensitively; quote any).
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.

## Step 0: preflight

`date -u`, `uname -r`, PRETTY_NAME, nproc, `free -m`, `df -h /var/tmp` (at least 15 GiB free, else stop and report), `id zts`, `command -v ksh xxh128sum`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool process, none of the leftovers listed in the rules; `/var/tmp/task-1208-exc1` and `/var/log/task-1208-exc1` absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; the source checks (fetches, bundle sha256 and verify, commits, trees, parents, test hash and mode, file lists); per build: configure line, rc, warnings, srcversion, "(DEBUG mode)" or not; one table (build, test, run, result, duration, failing line); the 30-line quote of the first failing run of each build; the group summaries and their non-PASS details; the kernel log per build; then three lines: does `attach_write_errors` fail on T and pass on F, debug and release; does it pass on P (release); do F's other tests and groups pass, and if not, which fail and whether they are known issues.

## Cleanup

Unload the modules; no pool, loop device, tunable or file-vdev file left; remove /var/tmp/task-1208-exc1; keep the logs under /var/log/task-1208-exc1; `fstrim -av`. Leave the VM idle.
