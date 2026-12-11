#!/bin/bash
# As root on a scratch Linux VM with the ZFS module loaded.  It makes and
# destroys a pool named "xln" on a file in /dev/shm and raises
# zfs_txg_timeout while it runs.  BIN, if set, is a directory with the
# zpool and zfs utilities to use.
#
# A user xattr kept in the xattr directory (xattr=dir), replaced while
# another file is fsynced.  No frozen pool and no
# injected I/O delay.  One thread replaces a file's user xattr
# (xattr=dir) with values of changing length and content; another writes
# and fsyncs an unrelated file.  Both stop after a few tens of
# milliseconds, the vdev is copied as a crash would leave it, and the
# copy's log is replayed.  The value must be one the file had.
#
#   xattr-late-copy-natural.sh [rounds]        (default 150)
# Environment: XATTR (the xattr property, default dir); SCALE (multiplies
# the value lengths of 32 to 128 bytes: with XATTR=sa and SCALE=400 the
# values are 12.8k to 51.2k, some in the system attributes and some too
# large for them, which go to the xattr directory).
# Exit 0: none; 1: at least one value the file never had; 2: nothing tested.
set -u
PATH=${BIN:-/usr/sbin}:$PATH
rounds=${1:-150}
XATTR=${XATTR:-dir}; SCALE=${SCALE:-1}
pool=xln; v=/dev/shm/xln; d=/$pool
P=/sys/module/zfs/parameters
old=$(cat $P/zfs_txg_timeout); echo 3600 > $P/zfs_txg_timeout
cleanup() { echo "$old" > $P/zfs_txg_timeout; zpool list $pool >/dev/null 2>&1 && zpool destroy -f $pool; rm -rf $v; }
trap cleanup EXIT
zpool list $pool >/dev/null 2>&1 && zpool destroy -f $pool
rm -rf $v; mkdir -p $v
echo "xattr=$XATTR scale=$SCALE; module $(cat /sys/module/zfs/version); kernel $(uname -r)"
bad=0; tested=0; torn=0; older=0; last=0
for r in $(seq "$rounds"); do
	truncate -s 256m $v/live
	zpool create -O xattr=$XATTR $pool $v/live || exit 2
	dd if=/dev/zero of=$d/seed bs=1 count=1 conv=fsync status=none
	touch $d/file $d/other
	setfattr -n user.v -v "$(printf 'A%.0s' $(seq 64))" $d/file
	zpool sync $pool
	python3 - "$d/other" "$d/file" "$v/values" "$SCALE" <<'PY'
import os, random, sys, threading, time
other, path, out = sys.argv[1:4]
stop = threading.Event()
values = ['A' * 64]
lens = [n * int(sys.argv[4]) for n in (48, 64, 96, 128, 80, 32)]
def setter():
    i = 0
    while not stop.is_set():
        i += 1
        val = chr(66 + i % 24) * lens[i % len(lens)]
        values.append(val)          # recorded before the call returns
        os.setxattr(path, 'user.v', val.encode())
def syncer():
    fd = os.open(other, os.O_WRONLY)
    n = 0
    while not stop.is_set():
        n += 1
        os.pwrite(fd, b'%d' % n, 0)
        os.fsync(fd)
ts = [threading.Thread(target=setter), threading.Thread(target=syncer)]
for t in ts: t.start()
time.sleep(random.uniform(0.02, 0.06))
stop.set()
for t in ts: t.join()
open(out, 'w').write('\n'.join(values) + '\n')
PY
	cp $v/live $v/crash; cp $v/live $v/again
	if ! cmp -s $v/crash $v/again; then
		torn=$((torn + 1)); zpool destroy -f $pool; rm -f $v/live $v/crash $v/again; continue
	fi
	final=$(tail -1 $v/values)
	zpool export $pool
	zpool import -d $v/crash $pool || { echo "round $r: import failed"; exit 2; }
	got=$(getfattr --only-values -n user.v $d/file 2>/dev/null) || got="(unreadable or missing)"
	tested=$((tested + 1))
	if [ "$got" = "$final" ]; then
		last=$((last + 1))
	elif grep -qxF -- "$got" $v/values; then
		older=$((older + 1))
	else
		bad=$((bad + 1))
		echo "round $r: NEVER HAD: ${#got} bytes of '$(echo "$got" | cut -c1)'; values set: $(wc -l < $v/values); the last three: $(tail -3 $v/values | awk '{print length($0) "x" substr($0,1,1)}' | tr '\n' ' ')"
	fi
	zpool destroy -f $pool; rm -f $v/live $v/crash $v/again
done
echo "tested $tested (copy not still in $torn): last value $last, an earlier value $older, a value the file never had $bad"
[ $tested -gt 0 ] || exit 2
[ $bad = 0 ]
