# TASK-1210-IWSAB2 (VM 107): re-test the fixed host A/B script

## Goal

TASK-1210-IWSAB found seven small defects in `zfs-iws-ab.sh`. They are
fixed in a new commit. Check the fixes and that nothing else changed
behaviour, on the same throwaway setup. Report; change nothing in the
scripts. Do not run anything on any other machine; publish nothing.

## 0. Inputs (pinned)

- Scripts: fork commit `f0aa5b86d5496778e71218ed775262b574e10052`
  (branch `tool-host-iws-ab`):
  - `zfs-iowait.sh` sha256 `a41c85a00820a422c5e12658b16e2811d3ee4519a545899a309560d5975dfb88` (unchanged)
  - `zfs-iws-ab.sh` sha256 `86223cd4a9996e284ebc088eea66d090492a06e4ec5a8ad1a979d7aeb2435b12`
- Same `W=/var/tmp/task-1210-iwsab` (keep using `$W/zfs`, built from
  zfs-2.4.4 by the last task; do not rebuild). Logs
  `L=/var/log/task-1210-iwsab2`.

## 1. Setup

Exactly as TASK-1210-IWSAB steps 1 to 3 (its file is
`rv1210/task-1210-iwsab.md` on vm-tasks-1118): record the before-state
(stop and report if a zfs module is loaded or a pool exists), load the
modules from `$W/zfs` with `sudo -n ./scripts/zfs.sh`, check the
srcversion and that the parameter reads 32768, `$W/bin` first in PATH,
the three pools, the fake guest fio in `qemu.slice/100.scope` and the
small fio on `iwsabl`. Let the load run 60 s.

## 2. Tests

`CMD` is now this line (the owner's command, new pins):

```sh
mkdir -p /tmp/zfs-iws-ab && cd /tmp/zfs-iws-ab && for f in zfs-iowait.sh zfs-iws-ab.sh; do curl -fsSLo "$f" "https://raw.githubusercontent.com/tigerblue77/zfs/f0aa5b86d5496778e71218ed775262b574e10052/$f" || break; done && printf '%s  %s\n' a41c85a00820a422c5e12658b16e2811d3ee4519a545899a309560d5975dfb88 zfs-iowait.sh 86223cd4a9996e284ebc088eea66d090492a06e4ec5a8ad1a979d7aeb2435b12 zfs-iws-ab.sh | sha256sum -c --quiet - && bash zfs-iws-ab.sh start
```

Run it as in the last task, with `PHASE=60 SETTLE=10`. `ST` is the
status command as before. After each test record the parameter and
`ls -la /tmp/zfs-iws-ab /tmp/zfs-iws-ab/lock /tmp/zfs-iws-ab/run-*/*/ 2>&1`.

**U1, full run.** CMD; record its output (expect "ends about HH:MM UTC",
with a zone). ST until the table, record it verbatim. Check and say for
each whether it holds:
- the ZIL rows sit under "ZIL, all pools together:";
- no B/A cell shows a number above 99.99 (it shows `>100` instead);
- the pool block has "sync leaf writes/s" and "async leaf writes/s";
  check one phase's values against that phase's own
  `summary-detail.txt` (`leaf_sync_w`/`async_w` divided by 60);
- every other number in one phase's column matches that phase's
  `summary.txt`/`summary-detail.txt` (pick B1);
- parameter back at 32768, no `lock`, only `.tar.gz` under each phase.

**U2, stop.** CMD; when `state` shows phase 2 (B1) measuring, `stop`.
Expect: parameter 32768; A1 keeps only its `.tar.gz` (directory
removed); B1 keeps its partial `zfs-iowait-*` directory (no tarball);
no process left (`pgrep -af 'zfs-iws-ab|zfs-iowait|zpool iostat'`).

**U3, kill -9.** CMD; during B1, `sudo -n kill -9 -- -<pid in lock/pid>`.
Then: parameter (expect 2097152), ST (expect "died without cleaning
up" + restore line), CMD again: **expect the refusal "an earlier run
(...) died without cleaning up; run first: bash ... restore"** (the
defect fixed). Then `restore` (expect 32768); A1 keeps only its
tarball afterwards; B1's directory stays. `pgrep` as in U2; kill
leftovers by pid if any and say which.

**U4, scrub message.** `zpool scrub iwsabp`, CMD at once; record the
message verbatim (expect "...is running on iwsabp; it would swamp the
measurement, start again once it ends"). If the scrub ended first, say
"not exercised" and how long it took. No lock left.

## 3. Cleanup

As TASK-1210-IWSAB step 5 (fio jobs by pid, pools, loops, `$W/vdev`,
`zfs.sh -u`, `/tmp/zfs-iws-ab` and anything else created in /tmp).
Keep `$W/zfs` and `$L`. fstrim.

## 4. Report (final turn text)

Before-state, U1 to U4 with outputs and pass/fail per expected point,
the U1 table verbatim, anything odd or that reads badly, cleanup done.
