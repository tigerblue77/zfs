TASK-1208-CCM3 (from the coordinator session "main"): functional, VM 107, about 50 minutes. PR #20059 keeps AES-CCM datasets to blocks the cipher can encrypt (8M at most). Its new head, F below, moves the receive check: a non-raw receive now reads the destination's limit once per stream in `dmu_recv_stream()` with `dsl_dataset_max_blksz()` and compares each DRR_OBJECT block size with it in `receive_read_record()`; `dsl_crypto_max_blksz()` is gone. The point: the PR's test still passes, debug and release, and the zfs_create, zfs_receive and rsend groups pass on a debug build. Nothing is pushed or published. Report: /var/log/task-1208-ccm3/report.md and the same text as your final message, last line `TASK-1208-CCM3 DONE`.

**Time limit:** the report must be your final message by 21:55Z. At 21:40Z, finish the run in progress, skip the rest, and say what was skipped. Do the items in the order given. VM 105 runs another functional task at the same time.

## Sources (verify every SHA and hash, abort on mismatch)

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` master under /var/tmp/task-1208-ccm3/zfs. `a1daebfec3f5ca46ac261ef339efdf0dbeae997c` must be an ancestor of it.
2. `git fetch https://github.com/tigerblue77/zfs aes-ccm-block-limit-v3`: FETCH_HEAD must be F = `8f3186aeeaa53efd2de4b6f9b10d65da73efde4b`, tree `4645e4e054f313b7256b7b85848435ae2fde40d5`, parent `a1daebfec3f5ca46ac261ef339efdf0dbeae997c`.
3. `tests/zfs-tests/tests/functional/cli_root/zfs_create/zfs_create_crypt_ccm_blksz.ksh` at F: mode 100755, sha256 `f72925be5c1f078be3a5c635040ab504a53266cbe03ac2772f2534f4318559f4`.

## Builds and runs

`git checkout -q --detach F`, `git status --porcelain --untracked-files=no` empty. Per build: rc 0, quote any `warning:` line outside objtool notes; after the load, the loaded srcversion must equal `modinfo -F srcversion` of the tree's `module/zfs.ko`, and the load line must say "(DEBUG mode)" for the debug build and must not for the release build.

1. Debug build (`./autogen.sh && ./configure --enable-debug && make -j$(nproc)`): `zfs_create_crypt_ccm_blksz` 2 runs (expected PASS); then `-T zfs_create` once, `-T zfs_receive` once, `-T rsend` once.
2. Release build, in a second tree (`./autogen.sh && ./configure && make -j$(nproc)`): `zfs_create_crypt_ccm_blksz` once (expected PASS).

All runs with zts and `env -u DISKS`, the tree writable by zts, as usual. Per single-test run: result, duration; for a FAIL or KILLED, the log_fail line and the 30 lines before it. A FAIL is not rerun. Per group run: PASS/FAIL/SKIP/KILLED counts and duration; for any non-PASS, the failing line and the 20 lines before it, and whether `tests/test-runner/bin/zts-report.py.in` lists it as a known issue. If a test acts on every pool, leave it out and say so.

## Rules

- One module and one ZTS run at a time. Before every run: no pool (`zpool list -H -o name` empty), the first line of `zinject` output is `No handlers registered.`, no `/var/tmp/testdir`, `/var/tmp/file-vdev*`, `/var/tmp/tunable-*`, and an empty or absent `/etc/zfs/zpool.cache`.
- Builds and runs detached and polled. A single-test run still going after 10 minutes, a group after 45, or a build after 30, is a hang: capture `ps -eLo pid,tid,stat,comm,wchan:32 | grep -E ' D|txg|zfs|zpool|zinject|ksh'`, the `/proc/<pid>/stack` of each zpool, zfs, zinject and ksh process, `timeout 10 zinject` and `dmesg | tail -n 100` into $L/hang.txt, then stop and report. No reboot: a hang, an oops, a panic or a module that will not unload is a stop.
- Kernel log (journalctl -k), per build from its load to its unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, Call Trace, hung task (match case-sensitively; quote any).
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`.

## Step 0: preflight

`date -u`, `uname -r`, PRETTY_NAME, nproc, `free -m`, `df -h /var/tmp` (at least 15 GiB free, else stop and report), `id zts`, `command -v ksh xxh128sum`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool process, none of the leftovers listed in the rules; `/var/tmp/task-1208-ccm3` and `/var/log/task-1208-ccm3` absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; the source checks; per build: configure line, rc, warnings, srcversion, "(DEBUG mode)" or not; one table (build, test or group, run, result, duration, failing line); the 30-line quote of each failing single-test run; the group summaries and their non-PASS details; the kernel log per build; then two lines: does the test pass on F, debug and release; do the three groups pass on F debug, and if not, which tests fail and whether they are known issues.

## Cleanup

Unload the modules; no pool, loop device, tunable or file-vdev file left; remove /var/tmp/task-1208-ccm3; keep the logs under /var/log/task-1208-ccm3; `fstrim -av`. Leave the VM idle.
