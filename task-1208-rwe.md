TASK-1208-RWE (from the coordinator session "main"): functional, VM 106, about 45 minutes with its builds. In TASK-1208-RSV3, the test `replace_write_errors` of PR #20078 failed on master a1f4465b17 (debug) with "the replacement didn't complete after a clean resilver". The commit that adds it says it passes without the fix on release builds. Hypothesis, from the code: since master's b33038adf1 ("dsl_scan: cap every scan at its setup txg"), a resilver whose range is set from the txgs that failed repair writes left behind (all before the attach) no longer clears the new device's DTL, so the replacement stays in place. The point: does the test pass or fail on release builds of master just before b33038adf1, at b33038adf1, and at a1f4465b17. Nothing is pushed or published. Report: /var/log/task-1208-rwe/report.md and the same text as your final message, last line `TASK-1208-RWE DONE`.

**Time limit:** your login expires at 18:27Z. The report must be your final message by 18:00Z. At 17:40Z, finish the run in progress, skip the rest, and say what was skipped.

## Sources (verify every SHA and hash, abort on mismatch)

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` master under /var/tmp/task-1208-rwe/zfs. `a1f4465b17fad34fdad9bb125ab186cb25f76501` must be an ancestor of it.
2. `git fetch https://github.com/tigerblue77/zfs vm-tasks-1118`. Its head carries this file and `rwe.bundle`: `git cat-file blob FETCH_HEAD:rwe.bundle > /var/tmp/task-1208-rwe/rwe.bundle`; sha256 must be `64015410b978e21524f2c54472b4915981634e01231c7faac9a59bae2f58a7d2`.
3. `git bundle verify` must say okay, with 3 refs. `git fetch <bundle> 'refs/heads/*:refs/heads/*'`. Each ref is one commit that adds the six tests of PR #20078 (and their Makefile.am and runfile entries) to a master commit, its parent:

| tag | ref | head | tree | parent |
|---|---|---|---|---|
| P | rwe-p | df6637ba7147e5f9c07e7bf739b7f5fa7207a074 | 6d86efc53ae18969208720d35aac7c9c184c4861 | ec2650a82ed2d0a601f6f5f225d617437f99aecb (b33038adf1's parent) |
| Q | rwe-q | c5b7e4d29475099d771556e4f2a98a061a20eddc | eeed159600bdfb1d96e1c018d459ac8b73419914 | b33038adf15f8833b883b0616ef789cb61f1c6bd |
| N | rwe-n | 6e9d1741cd5726b4070296704d16988ada5f3399 | 5802ad3d2f4dab74574e28668fa34e8e22cef313 | a1f4465b17fad34fdad9bb125ab186cb25f76501 |

`tests/zfs-tests/tests/functional/replacement/replace_write_errors.ksh` must be mode 100755 with sha256 `fbb4fa1ef952d585e0cdc16f64f3ee0a6a8d229caeef1c1b45c6fea5eb299f53` in all three, and `git diff --name-only <parent> <ref> | wc -l` must give 9 for each.

## Build and runs

One tree, release: `./autogen.sh && ./configure && make -j$(nproc)` at P (no `--enable-debug`), then for Q and N `git checkout -q --detach <ref>`, `git status --porcelain --untracked-files=no` empty, `make -j$(nproc)`. Per build: rc 0, quote any `warning:` line outside objtool notes; after the load, the loaded srcversion must equal `modinfo -F srcversion` of the tree's `module/zfs.ko`, differ from the previous one, and the load line must not say "(DEBUG mode)". If an incremental build fails or the srcversion does not change, do one `make clean && make -j$(nproc)` and say so.

At each of P, Q, N in that order: `replace_write_errors` alone with `-t`, 3 runs, zts with `env -u DISKS`, tree writable by zts, as usual. Per run: result, duration; for a FAIL or KILLED, the log_fail line and the 30 lines before it (they hold the test's `zpool status`). A FAIL is not rerun beyond the 3 runs.

## Rules

- One module and one ZTS run at a time. Before every run: no pool (`zpool list -H -o name` empty), `zinject` prints `No handlers registered.`, no `/var/tmp/testdir`, `/var/tmp/file-vdev*`, `/var/tmp/tunable-*`, and an empty or absent `/etc/zfs/zpool.cache`.
- Build and runs detached and polled. A run still going after 10 minutes, or a build after 60, is a hang: capture `ps -eLo pid,tid,stat,comm,wchan:32 | grep -E ' D|txg|zfs|zpool|ksh'`, the `/proc/<pid>/stack` of each zpool and ksh process and `dmesg | tail -n 100` into $L/hang.txt, then stop and report. No reboot: a hang, an oops, a panic or a module that will not unload is a stop.
- Kernel log (journalctl -k, since the runner clears dmesg), per build from its load to its unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, Call Trace, hung task (match case-sensitively; quote any).
- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.

## Step 0: preflight

`date -u`, `uname -r`, PRETTY_NAME, nproc, `free -m`, `df -h /var/tmp` (at least 10 GiB free, else stop and report); no zfs or spl module, no pool, no loop device, no zed, no stuck zpool process, none of the leftovers listed in the rules; `/var/tmp/task-1208-rwe` and `/var/log/task-1208-rwe` absent. Report and stop otherwise.

## Report

Preflight; the source checks (fetches, bundle sha256 and verify, heads, trees, parents, test hash and mode, file counts); per build: configure line, rc, warnings, srcversion, no "(DEBUG mode)"; one table (tag, run, result, duration, failing line); the 30-line quote of the first failing run of each tag; the kernel log per build; then one line: on which of P, Q and N does `replace_write_errors` pass on a release build.

## Cleanup

Unload the modules; no pool, loop device, tunable or file-vdev file left; remove /var/tmp/task-1208-rwe; keep the logs under /var/log/task-1208-rwe; `fstrim -av`. Leave the VM idle.
