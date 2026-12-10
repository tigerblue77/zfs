TASK-1210-CVX3 (from the coordinator session "main"): functional, about 2 h, at most 3 h, no reboot expected and none approved. It runs on VM 106 (Debian 13, kernel 6.12, 8 vCPU). A fix makes the import scan (`zpool_read_label()` in `lib/libzutil/zutil_import.c`) verify each label's embedded checksum as the kernel does, so that a label copy at another slot is no longer taken for a pool member; it adds the test `import_misplaced_label`. `zpool_read_label()` is also used by `zpool labelclear`, by the in-use check of `zpool create` and `zpool add`, by `mount.zfs` and by zed. This task runs the ZTS groups those paths touch with the fix: `zpool_import`, `zpool_labelclear`, `zpool_create`, `zpool_add` and `removal`. VM 105 checks the test itself against master at the same time; this task does not depend on it. Nothing is published on GitHub, and no credential files are touched. Report: `/var/log/task-1210-cvx3/report.md`, with the same text as your final message.

**Your messages to main are blocked:** every note for main is the end of a turn in your own chat. End this task with your final report as your last message (the full text, nothing after it).

The transport may show greater-than, less-than and ampersand as HTML entities: read them as the characters. Shell variables do not survive from one of your commands to the next: start each command with the assignments it needs. Use bash.

## What is tested

| tag | source | expected | tree |
|---|---|---|---|
| F | https://github.com/tigerblue77/zfs `rb1210-label-cksum` | 099f74bee2a065967e7b0d0933c81ee928945ab8, one commit on openzfs master 03a489c79c1e6c04028f59bf5397946f6db5e8a5 | 6715a41e4908e148b40154643e922a9905cb70d2 |

## VM rules

- Nothing is published on GitHub; fetching is fine. Never display, copy or create a credential file.
- ZTS uses its own file and loop devices. Touch no other block device of the VM. Never run `zpool import -a` or `zfs-tests.sh -x`. Edit no tracked file in the tree. Leave the pool `tank`, if present, as it is.
- The build and the ZTS run run detached (`setsid nohup ... &`) and are polled, every 5 minutes at most. The build still going after 30 minutes, or the ZTS run after 3 hours, is a hang; a single test is bounded by the runner (`[KILLED]`), which is not a hang: quote its last 30 lines and let the run go on.
  - On a hang, capture `ps -eLo pid,tid,stat,etime,comm,wchan:32 | grep -E ' D|txg|z_|zpool|zfs|zdb|ksh'`, `/proc/<tid>/stack` of every D-state `zpool`, `zdb` or `ksh` (read kernel files only in the background: `(sudo -n cat <file> > <out> 2>&1 &); sleep 3; cat <out>`), `tail -n 200 /proc/spl/kstat/zfs/dbgmsg` and `sudo -n dmesg | tail -n 150` into `$L/hang.txt`, change nothing, report. **Do not reboot.**
- Before the ZTS run: `cat /sys/module/zfs/srcversion` equals `modinfo -F srcversion $W/F/module/zfs.ko`; no pool other than `tank` (`timeout 30 sudo -n $W/F/zpool list -H -o name`); `ls -d /var/tmp/testdir /var/tmp/dev-* 2>&1` says none exists.

## Step 0: state

Quote `date -u`, `uname -r`, `nproc`, `free -m`, `df -h /var/tmp` (at least 15 GiB free, else stop), `lsmod | grep -E '^(zfs|spl) '` (must be empty, else stop), `losetup -a`, `id zts`, and `ls -d /var/tmp/task-1210-cvx3 /var/log/task-1210-cvx3 2>&1` (both absent).

## Step 1: fetch, check and build (about 10 minutes)

```sh
W=/var/tmp/task-1210-cvx3; L=/var/log/task-1210-cvx3
sudo -n mkdir -p $W $L && sudo -n chown "$(id -un):" $W $L && ls -A /var/tmp > $L/vartmp-0.txt
mkdir $W/F && cd $W/F && git init -q . && git fetch -q --depth 2 https://github.com/tigerblue77/zfs rb1210-label-cksum && git checkout -q FETCH_HEAD && echo "F $(git rev-parse HEAD) $(git rev-parse HEAD^) $(git write-tree)" | tee $L/trees.txt
setsid nohup sh -c "date -u +%T; cd $W/F && ./autogen.sh && ./configure --enable-debug && nice make -j$(nproc); echo build-rc=\$?; date -u +%T" > $L/build.log 2>&1 < /dev/null &
```

Expected: `F 099f74bee2a065967e7b0d0933c81ee928945ab8 03a489c79c1e6c04028f59bf5397946f6db5e8a5 6715a41e4908e148b40154643e922a9905cb70d2`; any difference is a stop. Poll `grep -H 'build-rc=' $L/build.log` until `build-rc=0`; quote the duration and every `warning:` line outside objtool notes.

Load: `cd $W/F && sudo -n ./scripts/zfs.sh`; quote the srcversion check and the last `ZFS: Loaded module` line ("(DEBUG mode)"). Mark: `echo "task-1210-cvx3: start" | sudo -n tee /dev/kmsg > /dev/null`.

## Step 2: the ZTS run (about 1 h 30)

```sh
W=/var/tmp/task-1210-cvx3; L=/var/log/task-1210-cvx3
cd $W/F && setsid nohup sudo -n -u zts ./scripts/zfs-tests.sh -vK -T zpool_import,zpool_labelclear,zpool_create,zpool_add,removal > $L/zts.log 2>&1 < /dev/null &
```

(Give zts read access to the tree if it lacks it, for example with `setfacl -R -m u:zts:rX $W`; say what you did. Run it without `env -u DISKS` only if the default disks are the harness's own loop files; quote the `DISKS` line the runner prints.)

Poll `grep -cE '\[(PASS|FAIL|SKIP|KILLED)\]' $L/zts.log` and `grep -A12 'Results Summary' $L/zts.log`.

When it has ended:
- quote the Results Summary and the running time;
- quote `grep -E 'import_misplaced_label' $L/zts.log` (it must be `[PASS]`);
- quote every `Test:` line that is not `[PASS]` or `[SKIP]`, and, for each, the `ERROR` line and the 20 lines before it from its log (`$R/<test path>/merged`, where `R` is the run's results directory);
- quote every `[SKIP]` line with its reason if the log gives one.

**Expected:** every test passes or skips for a reason unrelated to the change. A failure is not a verdict on the fix by itself (master may fail the same test on this VM): quote it in full and say whether its log shows a `zpool import`, `zpool create`, `zpool add`, `zpool labelclear` or `zdb -l` step failing, and with which message.

## After the run

- No pool left other than `tank`; `ls -d /var/tmp/testdir /var/tmp/dev-* 2>&1` says none.
- Unload: `cd $W/F && sudo -n ./scripts/zfs.sh -u`; `lsmod | grep -E '^(zfs|spl) '` empty.
- Kernel log: `sudo -n journalctl -k -b --no-pager -o short-iso | sed -n '/task-1210-cvx3: start/,$p' > $L/kern.txt`; check it for `VERIFY|ASSERT|PANIC|BUG:|Oops|Call Trace|blocked for more than|WARNING`: none expected; quote any match.
- Cleanup: `ls -A /var/tmp | diff $L/vartmp-0.txt -` (quote it); move this task's `test_results` run under `$L`; remove `/var/tmp/task-1210-cvx3` and any `testdir` or `dev-*` left; anything else new, quote and leave; `sudo -n fstrim -av`.

## Report

Write `/var/log/task-1210-cvx3/report.md` and give the same text as your final message:

1. **Answers:** did all five groups pass, and `import_misplaced_label` with them? Which tests did not pass, and does any failure involve label reading (import, create or add in-use check, labelclear, `zdb -l`)?
2. **Environment:** kernel, nproc, RAM, free space, `trees.txt`, build rc, duration and warnings, srcversion and "(DEBUG mode)".
3. **Quotes** as asked in step 2, the kernel-log check.
4. **Deviations, cleanup,** then `End`.
