#!/bin/bash
# As root on a scratch Linux VM with the module of the tree under test
# loaded.  BIN, if set, is a directory with the zpool and zfs utilities.
# It makes and destroys a pool named "llv" on a file in /dev/shm.
#
# Each round destroys the pool's first clone, so dsl_async_clone_destroy()
# creates the deleted-clones zap.  The trees under test wake the livelist
# zthr and wait one second right after that zap is created, and replace
# the zthr's VERIFY0 on the next livelist with a warning
# "livelist zthr: zap N has no entry (E)".  The script counts those
# warnings, and checks that the livelist is freed in the end.
#
#   llv1-window.sh [rounds]        (default 5)
# Prints one line per round and a final line; exit 2 if a step failed.
set -u
PATH=${BIN:-/usr/sbin}:$PATH
rounds=${1:-5}
pool=llv; v=/dev/shm/llv
cleanup() { zpool list $pool >/dev/null 2>&1 && zpool destroy -f $pool; rm -rf $v; }
trap cleanup EXIT
cleanup; mkdir -p $v
echo "module $(cat /sys/module/zfs/version); kernel $(uname -r)"
total=0; freed=0
for r in $(seq "$rounds"); do
	truncate -s 512m $v/disk
	zpool create -O compression=off $pool $v/disk || exit 2
	zfs create $pool/fs || exit 2
	dd if=/dev/urandom of=/$pool/fs/f bs=1M count=8 status=none
	zfs snapshot $pool/fs@s || exit 2
	zfs clone $pool/fs@s $pool/c || exit 2
	dd if=/dev/urandom of=/$pool/c/f bs=128k count=4 conv=notrunc status=none
	zpool sync $pool
	ll=$(zpool get -H -o value feature@livelist $pool)
	before=$(dmesg | grep -c 'livelist zthr: zap')
	zfs destroy $pool/c || exit 2
	timeout 120 zpool wait -t free $pool || { echo "round $r: zpool wait -t free failed or timed out"; exit 2; }
	sleep 1
	after=$(dmesg | grep -c 'livelist zthr: zap')
	end=$(zpool get -H -o value feature@livelist $pool)
	n=$((after - before)); total=$((total + n))
	[ "$end" = enabled ] && freed=$((freed + 1))
	echo "round $r: livelist before destroy $ll, after $end; warnings $n"
	zpool destroy $pool || exit 2
	rm -f $v/disk
done
echo "rounds $rounds: warnings $total, livelist freed in $freed"
