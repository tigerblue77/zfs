TASK-1210-LBC1 (from the coordinator session "main"): functional, about 60 minutes; 8 vCPU. Nothing is pushed or published. Report: /var/log/task-1210-lbc1/report.md and the same text as your final message, last line `TASK-1210-LBC1 DONE`.

Question: a change of ours to libzutil (patch L below) makes `zpool_read_label()` verify each label's SHA-256 checksum with OpenSSL's `EVP_Digest()`. The import scan calls it from libspl taskq threads, which are detached and may still be exiting (running their thread-local destructors, among them OpenSSL's per-thread cleanup) when `zpool` returns and the process exits, which runs OpenSSL's atexit cleanup. On FreeBSD 16-CURRENT CI, `zpool import -d <dir> <name>` with no such pool died of SIGBUS right after printing "cannot import '<name>': no such pool available", twice in one run. Patch F calls `OPENSSL_thread_stop()` at the end of each scan task. We want to know, on Linux with freed memory poisoned, whether L crashes at exit and whether F and master (M) do not.

**Time limit:** the report must be your final message within 90 minutes of the start of step 0, whatever happened; say what was not run.

## Sources and builds

1. A fresh full clone of `https://github.com/openzfs/zfs` under /var/tmp/task-1210-lbc1/zfs. Report `git rev-parse origin/master`; use `5f73b40872896eb6ba841ce1b6ca0a583ff40e7e` (tree `08926cd91ddd3c6e77849118a2aca0f19b810d7d`) whatever it is.
2. Download the two patches next to this task file, check their sha256, stop and report on a mismatch:
   - `lbc1-L.patch`: `3ce9586ac963913df4d692ccffd900590d501b2a47deb689611471ddca611e97`
   - `lbc1-F.patch`: `4ba79cb1b0a8a29aceea3aa0991a8ecd811f82a3e45147823afddea359b8c836`
3. Three git worktrees, detached at M (any git identity):
   - M: nothing applied.
   - L: `git am lbc1-L.patch`; `git rev-parse HEAD^{tree}` must be `1086220fd54b474bf6b7624c03194c33e9c872f5`.
   - LF: `git am lbc1-L.patch`, then `git apply lbc1-F.patch && git add -A && git write-tree` must print `dfcee1db74cf9273cc55c79a9935ec9c9980d17f` (leave it uncommitted or commit it, either way).
   Stop and report on a conflict or a tree mismatch. Report `git diff --stat M -- module include` for L and LF (expected empty).
4. M: `./autogen.sh && ./configure --enable-debug && make -j8`. L and LF: `./autogen.sh && ./configure --enable-debug --with-config=user && make -j8`. rc 0 each; report warnings outside objtool notes. Report `ldd <tree>/.libs/zpool 2>/dev/null || ldd <tree>/cmd/zpool/.libs/zpool` lines for libcrypto, and `openssl version`.
5. Load M's module with M's `scripts/zfs.sh` once for the whole task; report srcversion of built and loaded zfs.ko. Use each tree's own top-level `./zpool` (libtool wrapper) for that tree's runs.

## A. The exit at the end of a failed import (trees M, L, LF)

Setup, once: 16 sparse files of 256 MiB in /var/tmp/task-1210-lbc1/d (`truncate -s 256M`), `zpool create lbcpool <the 16 files>` with M's `./zpool`, then `zpool export lbcpool`. The files now hold valid labels, so the scan verifies their checksums in L and LF.

For each tree T, in the order M, L, LF, then again L, LF, M (so six passes in all):
- A1: 2000 times `env MALLOC_PERTURB_=165 T/zpool import -d /var/tmp/task-1210-lbc1/d nosuchpool > /dev/null 2>> <log>`; count each exit status (1 is expected); for any status above 128, the signal name and the iteration number.
- A2: 2000 times the same without `MALLOC_PERTURB_`.
- A3: 500 times `env MALLOC_PERTURB_=165 T/zpool import -d /var/tmp/task-1210-lbc1/d > /dev/null 2>> <log>` (lists lbcpool, does not import it; expect 0).
Report per pass and per tree: the status counts, the wall time, and the distinct stderr lines other than the expected "cannot import 'nosuchpool': no such pool available". After all passes, check `zpool list lbcpool` fails (not imported) with M's `./zpool`.

If any run died of a signal: report `cat /proc/sys/kernel/core_pattern` (do not change it); if systemd-coredump's `coredumpctl` exists, report `coredumpctl list --no-pager | grep zpool | tail` and, for the last zpool crash of L (and of M or LF if any), `coredumpctl info --no-pager <pid>` trimmed to the signal and the backtrace of the crashing thread (with `gdb` if it is installed: `coredumpctl debug <pid>` with `bt` and `info threads`, batch mode). Do not install anything.

## B. ZTS (as zts, `env -u DISKS`, trees writable by zts)

On L and on LF, each 3 times: `-t <tree>/tests/zfs-tests/tests/functional/cli_root/zpool_import/zpool_import_missing_003_pos.ksh`, `-t <tree>/tests/zfs-tests/tests/functional/cli_root/zpool_split/zpool_split_props.ksh`, `-t <tree>/tests/zfs-tests/tests/functional/cli_root/zpool_import/import_misplaced_label.ksh`. Then `-T zpool_import` once on LF, leaving out any test that runs `zpool import -a`, `zfs mount -a` or acts on every pool (standing rule; list what you left out). Report PASS/FAIL/SKIP/KILLED per run; quote the failing line and keep the log of any FAIL.

## Rules

- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present. `zpool import -d /var/tmp/task-1210-lbc1/d` only ever scans that directory.
- Kernel log (journalctl -k) from the load to the unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace, hung task (quote any, with the 30 lines before). If a panic or hang happens, report it and stop.

## Step 0: preflight

`date -u`, `uname -r`, `ldd --version | head -1`, nproc, `free -m`, `df -h /var/tmp` (at least 25 GiB free, else stop and report), `id zts`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool or zdb process, no leftover test files or `tunable-*` files; the task directories under /var/tmp and /var/log absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source and tree checks; per build the configure line, rc and warnings; the libcrypto lines and `openssl version`; the srcversion; A as one table (rows: pass and tree; columns: A1, A2, A3 status counts and times); any crash details; B counts; the kernel log check; then one line each: did L die of a signal in A, and how often; did M or LF; what the backtraces show; do the three ZTS tests pass on L and LF; does `-T zpool_import` pass on LF; what was not run.

## Cleanup

`zpool destroy lbcpool` if it exists (it should not), else nothing; remove the 16 files; unload the module; no pool, file or loop device left; move this task's test results out of /var/tmp/test_results into the log directory (leave earlier entries, and point `current` back where it was); remove the work directory (/var/tmp/task-1210-lbc1); keep the logs (/var/log/task-1210-lbc1); `fstrim -av`. Leave the VM idle.
