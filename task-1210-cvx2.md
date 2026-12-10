TASK-1210-CVX2 (from the coordinator session "main"): functional, about 40 min, at most 1 h 15, no reboot expected and none approved. It runs on VM 105 (Debian 13, kernel 6.12, 8 vCPU). It follows TASK-1210-CVX1, which showed that the import scan (`zpool_read_label()` in `lib/libzutil/zutil_import.c`) takes a label copy at another device's label slot, whose checksum is bad there, for a pool member, and that `zdb -e -p /dev` and `zpool import -d /dev` then fail. A fix makes the scan verify each label's embedded checksum as the kernel does, and adds the test `import_misplaced_label`. This task checks that the test fails on master and passes with the fix, that CVX1's D1 case now imports, and records what the stricter check changes for `zpool labelclear` and `zpool create`. Nothing is published on GitHub, and no credential files are touched. Report: `/var/log/task-1210-cvx2/report.md`, with the same text as your final message.

**Your messages to main are blocked:** every note for main is the end of a turn in your own chat. End this task with your final report as your last message (the full text, nothing after it).

The transport may show greater-than, less-than and ampersand as HTML entities: read them as the characters. Shell variables do not survive from one of your commands to the next: start each command with the assignments it needs. Use bash.

## What is tested

| tag | source | expected | tree |
|---|---|---|---|
| M | https://github.com/openzfs/zfs `03a489c79c1e6c04028f59bf5397946f6db5e8a5` (master) | 03a489c79c1e6c04028f59bf5397946f6db5e8a5 | 31899842c19d54f4179e9751fe796e78a9a72797 |
| F | https://github.com/tigerblue77/zfs `rb1210-label-cksum` | 099f74bee2a065967e7b0d0933c81ee928945ab8, one commit on M | 6715a41e4908e148b40154643e922a9905cb70d2 |

- F changes only user space and tests: `lib/libzutil/Makefile.am`, `lib/libzutil/zutil_import.c`, `tests/runfiles/common.run`, `tests/zfs-tests/tests/Makefile.am`, and the new `tests/zfs-tests/tests/functional/cli_root/zpool_import/import_misplaced_label.ksh` (mode `100755`, sha256 `4b3ccdf671142f5793e4af93cf9d9fae09cc36be1de33c4449d130bb50512011`).
- So one kernel module serves both: M is built whole with `--enable-debug` and its module is loaded once; F is built in user space only (`--enable-debug --with-config=user`).

## VM rules

- Nothing is published on GitHub; fetching is fine. Never display, copy or create a credential file.
- Use only loop devices and files this task creates, under `/var/tmp/task-1210-cvx2`. Touch no other block device of the VM. Never run `zpool import -a` or `zfs-tests.sh -x`. Edit no tracked file in the trees. Leave the pool `tank`, if present, as it is: never import, export or destroy it.
- Use each tree's binaries by full path (`$W/M/zpool`, `$W/F/zdb`, ...), as root with `sudo -n`, never from PATH.
- The builds and every ZTS run run detached (`setsid nohup ... &`) and are polled, every 2 minutes at most. A build still going after 30 minutes, or a ZTS run after 15 minutes, is a hang: capture `ps -eLo pid,tid,stat,etime,comm,wchan:32 | grep -E ' D|zpool|zdb|ksh'`, `tail -n 100 /proc/spl/kstat/zfs/dbgmsg` (read it in the background: `(sudo -n cat /proc/spl/kstat/zfs/dbgmsg > $L/dbg.txt 2>&1 &); sleep 3; tail -n 100 $L/dbg.txt`) and `sudo -n dmesg | tail -n 100` into `$L/hang.txt`, change nothing, report. **Do not reboot.**
- Before every ZTS run: no pool other than `tank` (`timeout 30 sudo -n $W/M/zpool list -H -o name`), and `ls -d /var/tmp/testdir /var/tmp/dev-* 2>&1` says none exists.

## Step 0: state

Quote `date -u`, `uname -r`, `nproc`, `free -m`, `df -h /var/tmp` (at least 10 GiB free, else stop), `lsmod | grep -E '^(zfs|spl) '` (must be empty, else stop), `losetup -a` (quote it; this task will use only the loop devices it attaches), `id zts`, and `ls -d /var/tmp/task-1210-cvx2 /var/log/task-1210-cvx2 2>&1` (both absent).

## Step 1: fetch and check

```sh
W=/var/tmp/task-1210-cvx2; L=/var/log/task-1210-cvx2
sudo -n mkdir -p $W $L && sudo -n chown "$(id -un):" $W $L
mkdir $W/M && cd $W/M && git init -q . && git fetch -q --depth 2 https://github.com/openzfs/zfs 03a489c79c1e6c04028f59bf5397946f6db5e8a5 && git checkout -q FETCH_HEAD && echo "M $(git rev-parse HEAD) $(git write-tree)" | tee $L/trees.txt
mkdir $W/F && cd $W/F && git init -q . && git fetch -q --depth 2 https://github.com/tigerblue77/zfs rb1210-label-cksum && git checkout -q FETCH_HEAD && echo "F $(git rev-parse HEAD) $(git rev-parse HEAD^) $(git write-tree)" | tee -a $L/trees.txt
cd $W/F && git diff --stat HEAD^ HEAD && t=tests/zfs-tests/tests/functional/cli_root/zpool_import/import_misplaced_label.ksh && echo "$(git ls-files -s $t | cut -c1-6) $(sha256sum < $t | cut -c1-64)"
```

Expected: `M 03a489c79c1e6c04028f59bf5397946f6db5e8a5 31899842c19d54f4179e9751fe796e78a9a72797`, `F 099f74bee2a065967e7b0d0933c81ee928945ab8 03a489c79c1e6c04028f59bf5397946f6db5e8a5 6715a41e4908e148b40154643e922a9905cb70d2`, the five files above, and `100755 4b3ccdf6...`. If a fetch fails, wait 1 minute and try once more. Any difference is a stop: report the outputs as they are.

## Step 2: builds (about 10 minutes)

```sh
W=/var/tmp/task-1210-cvx2; L=/var/log/task-1210-cvx2
setsid nohup sh -c "date -u +%T; cd $W/M && ./autogen.sh && ./configure --enable-debug && nice make -j$(nproc); echo build-M-rc=\$?; date -u +%T; cd $W/F && ./autogen.sh && ./configure --enable-debug --with-config=user && nice make -j$(nproc); echo build-F-rc=\$?; date -u +%T" > $L/build.log 2>&1 < /dev/null &
```

Poll `grep -H 'build-.-rc=' $L/build.log` until both are `0`. Quote the durations and every `warning:` line outside objtool notes.

Load M's module once: `cd $W/M && sudo -n ./scripts/zfs.sh`. Quote `cat /sys/module/zfs/srcversion`, which must equal `modinfo -F srcversion $W/M/module/zfs.ko`, and the last `ZFS: Loaded module` line, which must say "(DEBUG mode)". Mark the kernel log: `echo "task-1210-cvx2: start" | sudo -n tee /dev/kmsg > /dev/null`.

## Step 3: the new test, on F and on M

The test needs to be readable by zts in both trees. On M it does not exist: copy F's file into M at the same path, uncommitted (`cp -p`), and quote `git -C $W/M status --short` (one untracked file).

Run it as zts, 3 times per tree, alternating F then M, at least 2 s apart, each run detached and polled:

```sh
W=/var/tmp/task-1210-cvx2; L=/var/log/task-1210-cvx2; x=F; i=1
t=tests/zfs-tests/tests/functional/cli_root/zpool_import/import_misplaced_label.ksh
cd $W/$x && setsid nohup sudo -n -u zts env -u DISKS ./scripts/zfs-tests.sh -vK -t $W/$x/$t > $L/zts-$x-$i.log 2>&1 < /dev/null &
```

(Give zts read access to the trees if it lacks it, for example with `setfacl -R -m u:zts:rX $W`; say what you did.)

- Expected: F passes 3 of 3; M fails 3 of 3, at `zpool import -d ... testpool1` with "one or more devices is currently unavailable" (or a close message: quote it).
- For every run, quote its result line. For each M failure, quote the `ERROR` line and the 10 lines before it, and the import's error output from the run's merged log. For each F run, quote the `SUCCESS` lines of the `zdb -l ... | grep -q 'Bad label cksum'` check and of `zpool import -d`.
- If F fails, quote its ERROR line and the 20 lines before it, and stop step 3 there (go on to step 4).

## Step 4: CVX1's D1 case with each tree's tools

As in CVX1 part A, by hand, with loop devices over files in `$W/d` (create them with `truncate -s 1G`): L0, L1, L2 for the pool, LD for the decoy. Use M's `zpool` to create, write and remove, then:

1. `zpool create -f cvxpool L0 L1 L2`, `dd if=/dev/urandom of=/cvxpool/f bs=1M count=64`, `zpool sync cvxpool`; save `dd if=L0 of=$W/l0.bin bs=256K count=1 iflag=direct`.
2. `zpool remove -w cvxpool L0`, `zpool export cvxpool`.
3. LD zeroed (`dd if=/dev/zero of=LD bs=1M count=2 oflag=direct`), then `dd if=$W/l0.bin of=LD bs=256K seek=1 count=1 oflag=direct`. Quote `$W/M/zdb -l LD | head -5` (expect `LABEL 1 (Bad label cksum)`).
4. With M's tools: `zdb -e -p /dev cvxpool` and `zpool import -d /dev cvxpool`: quote the rc and the last 5 lines of each (expected: both fail, as in CVX1). If the import succeeds anyway, export it and say so.
5. With F's tools: `$W/F/zdb -e -p /dev cvxpool` and `$W/F/zpool import -d /dev cvxpool`: quote the rc and the last 5 lines of each (expected: both succeed); then `zpool status cvxpool` (it must not list LD), and `zpool export cvxpool`.
6. **What the stricter check changes elsewhere,** on LD, which now holds only the misplaced label (the pool stays exported):
   - `zpool create -n x LD` with M, then with F: quote rc and output (this only checks; `-n` creates nothing). M is expected to refuse the device as in use by `cvxpool`; F to accept it.
   - `zpool labelclear LD` with F, then, if it refused, `zpool labelclear -f LD` with F: quote rc and output, then `$W/M/zdb -l LD | head -5`.
   - Then restore LD's misplaced label (step 3's two `dd` commands) and run `zpool labelclear LD` with M: quote rc and output and `zdb -l LD | head -5`.
7. Clean up: `$W/F/zpool import -d /dev cvxpool`, `zpool destroy cvxpool`, detach L0, L1, L2 and LD (`losetup -d`), remove `$W/d` and `$W/l0.bin`.

Never pass `-a` to import. If any name other than `cvxpool` would be imported, stop and report.

## After the runs

- Unload: `cd $W/M && sudo -n ./scripts/zfs.sh -u`; `lsmod | grep -E '^(zfs|spl) '` empty.
- Kernel log: `sudo -n journalctl -k -b --no-pager -o short-iso | sed -n '/task-1210-cvx2: start/,$p' > $L/kern.txt`; check it for `VERIFY|ASSERT|PANIC|BUG:|Oops|Call Trace|blocked for more than|WARNING`: none expected; quote any match.
- Cleanup: remove the M tree's copied test, then `/var/tmp/task-1210-cvx2`, this task's `/var/tmp/test_results` runs (move them under `$L` first), and any `/var/tmp/testdir`; quote `losetup -a` (only what step 0 showed); `sudo -n fstrim -av`.

## Report

Write `/var/log/task-1210-cvx2/report.md` and give the same text as your final message:

1. **Answers:** does the new test fail on M (3/3) and pass on F (3/3)? Does D1 import with F's tools and fail with M's? What do `zpool create -n` and `zpool labelclear` do on a device holding only a misplaced label, with M and with F?
2. **Environment:** kernel, nproc, RAM, free space, `trees.txt`, the diffstat and test mode/sum, build rc, durations and warnings, srcversion and "(DEBUG mode)".
3. **Quotes** as asked in steps 3 and 4, the kernel-log check.
4. **Deviations, cleanup,** then `End`.
