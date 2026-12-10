# TASK-1210-IWSAB (VM 107): test a host A/B script before the owner runs it

## Goal

The owner will run `zfs-iws-ab.sh` on a production Proxmox VE host. It
switches the ZFS module parameter `zfs_immediate_write_sz` between its
current value (A) and 2097152 (B) over four phases A1 B1 B2 A2, runs the
read-only collector `zfs-iowait.sh` in each phase, prints one comparison
table, and must always put the parameter back. Test it here, on a
throwaway setup, exactly as the owner will start it, plus the failure
paths. Report what happened; change nothing in the scripts.

Do not run anything on any other machine. Do not publish anything.

## 0. Inputs (pinned)

- Scripts: fork commit `be7cde4e5463f02dcae84b17abf0d3098c14e8ea`
  (branch `tool-host-iws-ab`, orphan, two files):
  - `zfs-iowait.sh` sha256 `a41c85a00820a422c5e12658b16e2811d3ee4519a545899a309560d5975dfb88`
  - `zfs-iws-ab.sh` sha256 `40d6521c27c09906031911a4465c336fe3c25f1c067fcfaf4bdc3fa838550305`
- ZFS: tag `zfs-2.4.4`, commit `71a9f9578616a90c3c14bb59629fb4d31bfd68d1`,
  tree `d2a62ec4527f872ce840ba60f50248e66fcc080b` (the host runs 2.4.x;
  `zfs_immediate_write_sz` is a run-time parameter there).
- Work dir `W=/var/tmp/task-1210-iwsab`; logs `L=/var/log/task-1210-iwsab`
  (`sudo -n mkdir -p $L` then give it to your user).

## 1. Before anything

Record (into `$L/before.txt`): `uname -r`, `nproc`, `free -m`,
`lsmod | grep -E '^(zfs|spl) '`, `ls /dev/zfs`, `zpool list` (if a zpool
exists), `findmnt /tmp` and `df -h /tmp` (is /tmp a tmpfs, how big),
`command -v fio curl setsid nohup sha256sum`, `ls -A /tmp | wc -l`.
Stop and report if a zfs module is already loaded or a pool exists.

If `fio` is missing: `sudo -n apt-get install -y fio` is allowed (say so
in the report; leave it installed).

## 2. Build and load zfs-2.4.4 (release build, like the host)

```sh
mkdir -p $W && cd $W && git init -q zfs && cd zfs
git fetch -q --depth 1 https://github.com/openzfs/zfs refs/tags/zfs-2.4.4
git checkout -q FETCH_HEAD
test "$(git rev-parse HEAD)" = 71a9f9578616a90c3c14bb59629fb4d31bfd68d1
test "$(git rev-parse HEAD^{tree})" = d2a62ec4527f872ce840ba60f50248e66fcc080b
./autogen.sh && ./configure && nice make -j$(nproc)   # detached, log to $L/build.log
sudo -n ./scripts/zfs.sh
```

Check the loaded srcversion equals `modinfo -F srcversion module/zfs.ko`
(or the path where the build put it), and `cat
/sys/module/zfs/parameters/zfs_immediate_write_sz` reads `32768`.

Userland: make a directory `$W/bin` with symlinks to the tree's top-level
`zpool`, `zfs` and `zdb` (libtool wrappers) and put `$W/bin` first in
PATH for every command below, root ones included (`sudo -n env
PATH=$W/bin:$PATH ...`). Check `which zpool` and `zpool version` once.

## 3. Pools and the fake guest

Loop devices on sparse files in `$W/vdev`:

- `iwsabp`: raidz2 of 5 loop devices of 3 GiB each, no log device. Mark
  the 5 loop devices rotational (`echo 1 > /sys/block/loopN/queue/rotational`)
  before creating the pool. Then
  `zfs create -V 4G -b 1M -o compression=off iwsabp/vol`.
- `iwsabl`: mirror of 2 loop devices of 1 GiB + `log` on a third of 512 MiB.
  Create a filesystem `iwsabl/fs`.
- `iwsabi`: one 1 GiB loop device; leave it idle.

Workload, as the fake guest VM 100 (Proxmox puts a VM in
`qemu.slice/<id>.scope`):

```sh
sudo -n systemd-run --scope --slice=qemu.slice --unit=100 -- \
  fio --name=w --filename=/dev/zvol/iwsabp/vol --rw=randwrite --bs=512k \
      --direct=1 --fdatasync=1 --rate=12m --time_based --runtime=7200 \
      --name=r --filename=/dev/zvol/iwsabp/vol --rw=randread --bs=64k \
      --direct=1 --rate=4m --time_based --runtime=7200 \
      --output=$L/fio.txt >/dev/null 2>&1 &
```

Also a small sync load on the pool with a log device, outside the guest:
`fio --name=l --directory=/iwsabl/fs --rw=randwrite --bs=128k --size=256m
--fdatasync=1 --rate=2m --time_based --runtime=7200 >/dev/null 2>&1 &`
(as root, path per the mountpoint).

Check `/sys/fs/cgroup/qemu.slice/100.scope/io.stat` exists and grows.
Let the load run 60 s before T1.

## 4. Tests

Everywhere below, `CMD` is this line, exactly as the owner will paste
it (one line):

```sh
mkdir -p /tmp/zfs-iws-ab && cd /tmp/zfs-iws-ab && for f in zfs-iowait.sh zfs-iws-ab.sh; do curl -fsSLo "$f" "https://raw.githubusercontent.com/tigerblue77/zfs/be7cde4e5463f02dcae84b17abf0d3098c14e8ea/$f" || break; done && printf '%s  %s\n' a41c85a00820a422c5e12658b16e2811d3ee4519a545899a309560d5975dfb88 zfs-iowait.sh 40d6521c27c09906031911a4465c336fe3c25f1c067fcfaf4bdc3fa838550305 zfs-iws-ab.sh | sha256sum -c --quiet - && bash zfs-iws-ab.sh start
```

Run it as root with short phases: `sudo -n env PATH=$W/bin:$PATH
PHASE=120 SETTLE=15 bash -c 'CMD'` (quote it so it runs as one line).
`ST` is `sudo -n env PATH=$W/bin:$PATH bash /tmp/zfs-iws-ab/zfs-iws-ab.sh status`.
After each test, record `cat /sys/module/zfs/parameters/zfs_immediate_write_sz`
and `ls -la /tmp/zfs-iws-ab /tmp/zfs-iws-ab/lock 2>&1`.

**T1, full run.** CMD. Record its output verbatim. Run ST at about 1 min,
then every 3 min (record each), until it prints the table (about 11 min).
Record the final table verbatim, `cat run-*/state`, `ls -la run-*`,
`du -sh run-*` and each tarball's size, and the collector CPU time from
one phase's notes (unpack one tarball in `$W`, `grep -A3 'cpu time'
notes.log`). Expected: A1/A2 `ZIL itx/s indirect` well above 0 and B1/B2
near 0 with `needcopy` up; `iwsabp` gets a pool block; `iwsabl` is listed
under "pools with a log device"; `iwsabi` under "idle in every phase";
the `VM100 guest MB/s written` row near 12; parameter back at 32768; no
`lock`; no `zfs-iowait-*` directory left (only `.tar.gz`). Say for each
whether it holds.

**T2, stop.** CMD again. When `state` shows phase 2 (B1) measuring, run
`sudo -n bash /tmp/zfs-iws-ab/zfs-iws-ab.sh stop`. Record its output,
the parameter (expect 32768), `state` tail, ST output, and that no
process of the run is left (`pgrep -af 'zfs-iws-ab|zfs-iowait|zpool iostat'`).

**T3, kill -9.** CMD again. During phase B1 (parameter reads 2097152),
`sudo -n kill -9 -- -<pid in /tmp/zfs-iws-ab/lock/pid>`. Record: the
parameter (expect 2097152 still), ST output (expect "died without
cleaning up" + the restore line), CMD again (expect a refusal naming
`restore`), then `sudo -n bash /tmp/zfs-iws-ab/zfs-iws-ab.sh restore`
(expect back to 32768), ST, and `pgrep` as in T2 (kill leftovers by
their pid if any and say which).

**T4, refusals.** Each must refuse with a clear message and change
nothing (record message, rc, parameter, and that no `lock` is left):
- a. Not root: `bash /tmp/zfs-iws-ab/zfs-iws-ab.sh start` as your user.
- b. Parameter already 2097152: set it by hand, run CMD, set it back to 32768.
- c. Scrub running: `zpool scrub iwsabp` then CMD at once. If the scrub
  ended before the check, say "not exercised" and how long the scrub took.
- d. Collector altered: copy `/tmp/zfs-iws-ab` to `/tmp/zfs-iws-ab-x`,
  append one byte to its `zfs-iowait.sh`, run
  `sudo -n bash /tmp/zfs-iws-ab-x/zfs-iws-ab.sh start`; remove the copy.
- e. Run going: start CMD, then CMD again while it runs (expect "already
  going"), then `stop` the first.

**T5, terminal closed.** CMD inside `setsid -w bash -c '...'` or a
session you then end (e.g. a `script`/ssh child you kill with SIGHUP):
show the run keeps going (ST after 30 s says running), then `stop` it.

## 5. Cleanup

Stop the fio jobs (by pid), destroy the three pools, detach the loop
devices, remove `$W/vdev`, `sudo -n ./scripts/zfs.sh -u` (lsmod shows no
zfs/spl), parameter file gone with the module. Remove `/tmp/zfs-iws-ab`
and anything else this task created in /tmp (compare `ls -A /tmp` with
the count from step 1). Keep `$W/zfs` (build tree) and `$L`. fstrim.

## 6. Report (as your final turn text)

1. Environment and before-state, build (rc, duration, srcversion match).
2. T1: CMD output, every ST output, the final table verbatim, state,
   sizes, collector CPU, and the expected-points checklist.
3. T2 to T5: what was run, output, parameter, leftovers, pass/fail each.
4. Anything odd: wrong numbers in the table (compare one phase's table
   line with that phase's own `summary.txt`), messages that read badly,
   anything that would worry you on a production host.
5. Cleanup done, what is left.
