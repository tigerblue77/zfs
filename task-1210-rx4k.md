TASK-1210-RX4K (from the coordinator session "main"): functional, about 30 min with its build, at most 1 h, no reboot expected and none approved. It runs on VM 107 (Debian 13, kernel 6.12, 8 vCPU), not next to a performance run. It checks that master, now that it holds openzfs/zfs#19932 (the test) and openzfs/zfs#19864 (the fix), passes `raidz_expand_scrub_repair` 20 times out of 20 with `raidz_expand_max_copy_bytes=4096`, as TASK-1123-R19882Q's merge of the two did (PASS 20/20). Since then master also changed `vdev_raidz.c` (dfd34c3daa, "raidz: don't complete an expansion whose last copy failed") and the scan code (b33038adf1, "dsl_scan: cap every scan at its setup txg; resilver the rest when it ends"), so the merged result is not the tree R19882Q tested. Nothing is published on GitHub, and no credential files are touched. Report: `/var/log/task-1210-rx4k/report.md`, with the same text as your final message.

**Your messages to main are blocked:** every note for main is the end of a turn in your own chat. End this task with your final report as your last message (the full text, nothing after it).

The transport may show greater-than, less-than and ampersand as HTML entities: read them as the characters. Shell variables do not survive from one of your commands to the next: start each command with the assignments it needs (`D`, `L`, `T`). Use bash.

## What is tested

| source | expected head | tree |
|---|---|---|
| https://github.com/openzfs/zfs `master` at 03a489c79c1e6c04028f59bf5397946f6db5e8a5 | 03a489c79c1e6c04028f59bf5397946f6db5e8a5 | 31899842c19d54f4179e9751fe796e78a9a72797 |

- In this tree, `tests/zfs-tests/tests/functional/raidz/raidz_expand_scrub_repair.ksh` has mode `100755` and sha256 `233e2c805f25c3e2fcac35c943ac776b0c839a648e78c983a09fd0c81bd58cbe` (the same test R19882Q ran), and `module/zfs/vdev_raidz.c` has sha256 `659000854bf84b0f79f725b4535986d51f18721440008eff55b90c6f30e330a0`, with 4 lines matching `vdev_raidz_psize_to_asize_width(vd,`.
- `zfs-tests.sh -t raidz_expand_scrub_repair -I 20` runs setup, the test and cleanup 20 times in one runner process (`timeout = 600` per test), so 60 `Test:` lines. Read `$R/log` only; the per-test `stdout`/`merged` files keep only the last iteration. At 4096, R19882Q's iterations took 21 to 26 s.

## VM rules

- Nothing is published on GitHub; fetching is fine. Never display, copy or create a credential file.
- ZTS uses its own file vdevs (`/var/tmp/raidz_expand_scrub_repair/dev-0` to `dev-6`). Touch no block device of the VM. Never run `zpool import -a` or `zfs-tests.sh -x`. Edit no file in the tree.
- **Before the ZTS run:**
  - `cat /sys/module/zfs/srcversion` equals `modinfo -F srcversion $D/m/module/zfs.ko`;
  - `timeout 30 sudo -n $D/m/zpool list -H -o name` shows no pool;
  - `ls -d /var/tmp/testdir /var/tmp/dev-* /var/tmp/raidz_expand_scrub_repair 2>&1` says none exists.
- **The build and the ZTS run run detached** (`setsid nohup ... &`) and are polled, every 2 minutes at most.
- **Hangs.** The build still going after 30 minutes, or the run after 40 minutes, is a hang. One iteration is bounded by the runner at 600 s (`[KILLED]`): a KILLED iteration is not a hang; quote its last 30 lines and let the run go on.
  - On a hang, capture into `$L/hang.txt`, change nothing (the tunable included), report. **Do not reboot.**
  - Capture: no `zpool`, `zfs`, `zdb` or `zinject` command. Read kernel files only in the background, `(sudo -n cat <file> > <out> 2>&1 &); sleep 3; cat <out>`.
  - Collect `ps -eLo pid,tid,stat,etime,comm,wchan:32 | grep -E ' D|txg|z_|zpool|zfs|zdb|ksh'`, `/proc/<tid>/stack` of every D-state `zpool`, `zdb` or `ksh` and of `txg_sync`, `/proc/spl/kstat/zfs/testpool/state`, `tail -n 200 /proc/spl/kstat/zfs/dbgmsg`, `sudo -n dmesg | tail -n 150`.
- **Kernel log.** The test-fail callback `zfs_dmesg.ksh` runs `dmesg -c`, so read the journal instead: after the run, `L=/var/log/task-1210-rx4k; sudo -n journalctl -k -b --no-pager -o short-iso | sed -n "/task-1210-rx4k: start/,\$p" > $L/kern.txt`. Check it for `VERIFY|ASSERT|PANIC|BUG:|Oops|Call Trace|blocked for more than|possible circular|deadlock|WARNING`: none expected. Count its `ZTS run` lines: 60 expected.

## Step 0: state

Check and quote:
- `date -u`, `uname -r`, `nproc`, `free -m`;
- `df -h /var/tmp`: at least 10 GiB free, else stop and report;
- `lsmod | grep -E '^(zfs|spl) '`: must be empty. If a module is loaded, stop and report;
- `ls -l /dev/zfs 2>&1`: must not exist;
- `id zts`, `command -v ksh git journalctl`;
- `ls -d /var/tmp/task-1210-rx4k /var/log/task-1210-rx4k /var/tmp/testdir /var/tmp/dev-* /var/tmp/raidz_expand_scrub_repair 2>&1`: all absent;
- `ls -l /etc/zfs/zpool.cache 2>&1`: absent or empty; quote which.

## Step 1: fetch and check

```sh
D=/var/tmp/task-1210-rx4k; L=/var/log/task-1210-rx4k
sudo -n mkdir -p $D $L && sudo -n chown "$(id -un):" $D $L && ls -A /var/tmp > $L/vartmp-0.txt
mkdir $D/m && cd $D/m && git init -q . && git fetch -q --depth 1 https://github.com/openzfs/zfs 03a489c79c1e6c04028f59bf5397946f6db5e8a5 && git checkout -q FETCH_HEAD &&
  echo "m $(git rev-parse HEAD) $(git write-tree) $(git status --porcelain | wc -l)" | tee $L/trees.txt
f=tests/zfs-tests/tests/functional/raidz/raidz_expand_scrub_repair.ksh; v=module/zfs/vdev_raidz.c
echo "$(git ls-files -s $f | cut -c1-6) $(sha256sum < $f | cut -c1-64) $(sha256sum < $v | cut -c1-64) $(grep -c 'vdev_raidz_psize_to_asize_width(vd,' $v)"
```

Expected:

```
m 03a489c79c1e6c04028f59bf5397946f6db5e8a5 31899842c19d54f4179e9751fe796e78a9a72797 0
100755 233e2c805f25c3e2fcac35c943ac776b0c839a648e78c983a09fd0c81bd58cbe 659000854bf84b0f79f725b4535986d51f18721440008eff55b90c6f30e330a0 4
```

If the fetch fails, wait 1 minute and try once more. Any difference is a stop: report the outputs as they are.

## Step 2: the debug build (about 8 to 15 minutes)

```sh
D=/var/tmp/task-1210-rx4k; L=/var/log/task-1210-rx4k
setsid nohup sh -c "date -u +%T; cd $D/m && ./autogen.sh && ./configure --enable-debug && nice make -j$(nproc); echo build-rc=\$?; date -u +%T" > $L/build.log 2>&1 < /dev/null &
```

Poll `grep -H 'build-rc=' $L/build.log` until it prints `build-rc=0`. Quote the duration and every `warning:` line outside objtool notes.

## Step 3: the run, 20 iterations at 4096

**Load:**
- `sudo -n $D/m/scripts/zfs.sh`;
- quote `cat /sys/module/zfs/srcversion`, which must equal `modinfo -F srcversion $D/m/module/zfs.ko`;
- quote the last `ZFS: Loaded module` line, which must say "(DEBUG mode)".

**Set the tunable, mark and run,** after the pre-run checks:

```sh
D=/var/tmp/task-1210-rx4k; L=/var/log/task-1210-rx4k; T=/sys/module/zfs/parameters/raidz_expand_max_copy_bytes
cat $T | tee $L/copy-bytes.txt && echo 4096 | sudo -n tee $T > /dev/null && cat $T
echo "task-1210-rx4k: start" | sudo -n tee /dev/kmsg > /dev/null
C=$D/m/tests/zfs-tests/callbacks
cd $D/m && setsid nohup sudo -n -u zts env TESTFAIL_CALLBACKS="$C/zfs_dbgmsg.ksh:$C/zfs_dmesg.ksh:$C/zfs_mmp.ksh" ./scripts/zfs-tests.sh -vKO -t raidz_expand_scrub_repair -I 20 > $L/zts.log 2>&1 < /dev/null &
```

- The first `cat` must print `167772160` (quote another value; it is what gets restored), the second `4096`.
- Quote the `ITERATIONS:` line of `$L/zts.log` (must say 20).
- Poll `grep -cE 'raidz_expand_scrub_repair(\.ksh)? \(run as' $L/zts.log` (20 at the end), `grep -A8 'Results Summary' $L/zts.log`, and `cat $T` (must stay `4096`).
- Expect about 8 to 10 minutes.

**When it has ended:**
- restore the tunable: `L=/var/log/task-1210-rx4k; T=/sys/module/zfs/parameters/raidz_expand_max_copy_bytes; cat $L/copy-bytes.txt | sudo -n tee $T > /dev/null && cat $T` (must print `167772160`);
- split and count (below);
- the after-run checks (below);
- unload: `sudo -n $D/m/scripts/zfs.sh -u`; `lsmod | grep -E '^(zfs|spl) '` must be empty.

## Split and count

```sh
L=/var/log/task-1210-rx4k
R=$(ls -td /var/tmp/test_results/*/ | head -1); echo "$R" | tee $L/results-dir.txt; cp "$R/log" $L/log.txt
awk -v o="$L/it" '/Test: .*\/raidz_expand_scrub_repair(\.ksh)? /{k++; f=sprintf("%s-%02d.txt", o, k)} /Test: / && !/\/raidz_expand_scrub_repair(\.ksh)? /{f=""} f{print > f}' $L/log.txt
for f in $L/it-*.txt; do printf '%s %s rounds=%s offsets=%s noreflow=%s\n' "${f##*/}" "$(head -1 $f | grep -oE '\[[0-9:]+\] \[[A-Z]+\]')" "$(grep -c 'before the scrub' $f)" "$(grep -c 'reflow offset [0-9]*, damaging' $f)" "$(grep -c 'did not run during this scrub' $f)"; done | tee $L/iterations.txt
grep -oE '\[(PASS|FAIL|SKIP|KILLED)\]' $L/iterations.txt | sort | uniq -c
grep -E 'Test: .*raidz/(setup|cleanup)(\.ksh)? ' $L/log.txt | grep -vc '\[PASS\]'
```

Quote: the Results Summary; `iterations.txt` in full (20 lines); the counts; the count of setup or cleanup lines that did not pass (0 expected); every `Test:` line that is not `[PASS]`.

**For each iteration that is not PASS,** from its `it-NN.txt`, quote:
- every `NOTE` line of the test (`reflow offset P, damaging MiB [0, lo) and [hi, end)` and `reflowed X before the scrub, Y after it`), which tell the failing round;
- the failing line (the first `ERROR` or `FAIL` line) and the 30 lines before it;
- its `zpool status -v` output if the test printed one, and the `raidz_reflow_info` lines of the dbgmsg callback.

An `invalid reflow offset in the uberblock` or `invalid damage bounds` failure is a failure of the test's own code: quote it as such. A SKIP ("the reflow did not run during any of the scrubs") is neither a pass nor a failure. A failure in the final checks (`repaired 0B`) is a finding: quote its `zpool status -v`.

## After the run

- no pool left (`timeout 30 sudo -n $D/m/zpool list -H -o name`), and `ls -d /var/tmp/dev-* /var/tmp/raidz_expand_scrub_repair 2>&1` says none;
- the kernel-line check on `$L/kern.txt` (see VM rules), with the `ZTS run` count;
- if the unload fails, capture as for a hang, report, and do not reboot.

**Expected:** PASS 20 of 20. Any FAIL is the finding of this task: quote it in full.

## Cleanup

- `ls -A /var/tmp | diff $L/vartmp-0.txt -`: quote it.
  - Remove only what this task created there: `task-1210-rx4k`, `testdir`, `dev-*`, `raidz_expand_scrub_repair`, `zfs-tests.*.run`, `constrained_path.*`, and this task's `test_results` run (in `$L/results-dir.txt`; its log is in `$L`).
  - Anything else new: quote it and leave it.
- `/etc/zfs/zpool.cache`: if step 0 found it absent or empty and it now lists `testpool`, remove it (`sudo -n rm -f /etc/zfs/zpool.cache`); otherwise quote it and leave it.
- `sudo -n fstrim -av`, `df -h /var/tmp`.

## Report

Write `/var/log/task-1210-rx4k/report.md` and give the same text as your final message:

1. **Environment:** kernel, nproc, RAM, free space, `trees.txt` and the check line, the build rc and duration with its warnings, the srcversion with "(DEBUG mode)", and the tunable's value before, during and after the run.
2. **Table:** tree | setting | iterations | PASS | FAIL | SKIP | KILLED | shortest and longest iteration | rounds where the reflow did not run during the scrub | run duration. Then one verdict line, for example: "master 03a489c79c at 4096: PASS 20/20".
3. **Failures:** per non-PASS iteration, the quotes.
4. **Quotes:** the first iteration's NOTE lines, the kernel-line check with the `ZTS run` count.
5. **Deviations, cleanup,** then `End`.
