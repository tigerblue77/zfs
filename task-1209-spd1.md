TASK-1209-SPD1 (from the coordinator session "main"): functional, about 30 minutes with its two builds. The question: is our test `removal_with_spare_damage` (fork branch `indirect-spare-copies`, test commit 9d046b7b27) now passing on plain master, because master commit 94882dbc35 ("Read each copy of a split block under replacing and spare vdevs") fixed the same reads below a hot spare? Expected: PASS on 94882dbc35, FAIL on its parent 650301708d. Nothing is pushed or published. Report: /var/log/task-1209-spd1/report.md and the same text as your final message, last line `TASK-1209-SPD1 DONE`.

**Time limit:** the report must be your final message within 60 minutes of the start of step 0, whatever happened; say what was not run. VMs 106 and 107 may run other functional tasks at the same time.

## Sources (verify every SHA, abort on mismatch)

1. A fresh full clone (not shallow) of `https://github.com/openzfs/zfs` master under /var/tmp/task-1209-spd1/zfs. `94882dbc350335150bd32c8e2fdfbd724777478a` must be an ancestor of it, and its parent must be `650301708d6df711ddda27c72f882cc7359ecb80`.
2. In that clone, `git fetch https://github.com/tigerblue77/zfs indirect-spare-copies`: FETCH_HEAD must be `78d62d00eb7c5bdd9458d452540940ac8663dd1c`, and `9d046b7b271d82b379ce282a95dbcba1f48a3fee` its ancestor.
3. Save the test outside the tree: `git show 9d046b7b27:tests/zfs-tests/tests/functional/removal/removal_with_spare_damage.ksh > /var/tmp/task-1209-spd1/removal_with_spare_damage.ksh`. Its sha256 must be `af4fc319e6d553c07c801174d3798f4b3d52ab56a10ac441ebcbd83885394898` (git blob `b936000358acbbf410786a12277eb572eda61266`).

## Builds

For each of the two commits, in this order: B = `94882dbc35` first, then A = `650301708d`.

`git checkout -q --detach <commit>`, `git clean -dfxq`, `./autogen.sh && ./configure --enable-debug && make -j$(nproc)`: rc 0, quote any `warning:` line outside objtool notes. Copy the saved test to `tests/zfs-tests/tests/functional/removal/removal_with_spare_damage.ksh` with mode 0755 (it sources `removal.kshlib` from that directory). Load with `scripts/zfs.sh`; the loaded srcversion must equal `modinfo -F srcversion` of the tree's `module/zfs.ko`, and the load line must say "(DEBUG mode)". Unload with `scripts/zfs.sh -u` before the next build.

## Step 1: ZTS

All runs with zts and `env -u DISKS`, the tree writable by zts, as in TASK-1209-SZ3, with `-t` and the test's absolute path.

1. On B: `removal_with_spare_damage` 3 runs; then master's own `removal_spare_damage` once. Per run: result and duration.
2. On A: `removal_with_spare_damage` 2 runs. Per run: result, duration, and the `log_fail` line with the 30 lines before it.

For any FAIL on B, or any PASS on A: the full log of that run in the log directory, and the `zpool status -vpP` blocks it printed.

## Rules

- Touch no block device of the VM and no pool this task did not create; never `zpool import -a` or `zfs-tests.sh -x`; leave `tank` exported and untouched if present.
- Kernel log (journalctl -k) from each load to its unload: no VERIFY, ASSERT, PANIC, BUG:, Oops, general protection, Call Trace (quote any).

## Step 0: preflight

`date -u`, `uname -r`, nproc, `free -m`, `df -h /var/tmp` (at least 15 GiB free, else stop and report), `id zts`; no zfs or spl module, no pool, no loop device, no zed, no stuck zpool process, no leftover test files or `zpool.cache`; `/var/tmp/task-1209-spd1` and `/var/log/task-1209-spd1` absent (create them only after this check). Report and stop otherwise.

## Report

Preflight; source checks; per build: configure line, rc, warnings, srcversion, "(DEBUG mode)"; step 1 results as a table (commit, test, run, result, duration); quoted log_fail lines; the kernel log checks; what was not run.

## Cleanup

Unload the modules; no pool or loop device left; move the test results out of /var/tmp/test_results into the log directory; remove /var/tmp/task-1209-spd1; keep the logs under /var/log/task-1209-spd1; `fstrim -av`. Leave the VM idle.
