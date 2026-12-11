#!/bin/bash
# As root on a scratch Linux VM with the ZFS module loaded (zinject and
# "zpool freeze" are used).  It makes and destroys a pool named "xlc" on a
# file in /dev/shm.  BIN, if set, is a directory with the utilities.
#
# Does a commit for another file write the xattr value that was set, or the
# one that replaced it while the commit was being written?  The user-xattr
# form of acl/posix/posix_010_pos (xattr=dir: the value is a file in the
# xattr directory).
#
#   xattr-late-copy.sh [rounds]        (default 20)
#
# Per round and per form (second value of the same length, or longer):
#   1. file with user.v = V0, sync; freeze the pool
#   2. setxattr V1
#   3. delay the vdev's I/O, start an fsync of another file
#   4. while that commit is written, setxattr V2
#   5. copy the vdev, export, import the copy (replays its log)
#   6. the value must be V0, V1 or V2
# Exit 0: no value the file never had; 1: at least one; 2: nothing tested.
set -u
PATH=${BIN:-/usr/sbin}:$PATH
rounds=${1:-20}
pool=xlc; v=/dev/shm/xlc; d=/$pool
bad=0; tested=0; late=0
cleanup() { zinject -c all >/dev/null 2>&1; zpool list $pool >/dev/null 2>&1 && zpool destroy -f $pool; rm -rf $v; }
trap cleanup EXIT
cleanup; mkdir -p $v
echo "module $(cat /sys/module/zfs/version); kernel $(uname -r)"
for r in $(seq "$rounds"); do
	for form in same longer; do
		v0=$(printf 'A%.0s' $(seq 64)); v1=$(printf 'B%.0s' $(seq 64))
		[ $form = same ] && v2=$(printf 'C%.0s' $(seq 64)) || v2=$(printf 'C%.0s' $(seq 96))
		truncate -s 256m $v/live
		zpool create -O xattr=dir $pool $v/live || exit 2
		dd if=/dev/zero of=$d/seed bs=1 count=1 conv=fsync status=none
		touch $d/file $d/other
		setfattr -n user.v -v "$v0" $d/file
		zpool sync $pool
		zpool freeze $pool
		setfattr -n user.v -v "$v1" $d/file
		zinject -d $v/live -D 100:16 $pool >/dev/null
		python3 - "$d/other" "$d/file" "$v2" <<'PY'
import os, sys, time
other, path, v2 = sys.argv[1:4]
fd = os.open(other, os.O_WRONLY)
os.pwrite(fd, b'o', 0)
r, w = os.pipe()
pid = os.fork()
if pid == 0:
    os.write(w, b'x'); os.fsync(fd); os._exit(0)
os.read(r, 1)
time.sleep(0.05)
done, status = os.waitpid(pid, os.WNOHANG)
if done:
    sys.exit(2)
os.setxattr(path, 'user.v', v2.encode())
sys.exit(os.WEXITSTATUS(os.waitpid(pid, 0)[1]))
PY
		rc=$?
		zinject -c all >/dev/null
		if [ $rc = 2 ]; then late=$((late + 1)); zpool destroy -f $pool; rm -f $v/live; continue; fi
		cp $v/live $v/crash
		zpool export $pool
		zpool import -d $v/crash $pool || { echo "round $r $form: import failed"; exit 2; }
		got=$(getfattr --only-values -n user.v $d/file 2>/dev/null) || got="(unreadable or missing)"
		tested=$((tested + 1))
		case $got in
		"$v0") s=V0 ;; "$v1") s=V1 ;; "$v2") s=V2 ;;
		*) s="NEVER HAD: ${#got} bytes: $(echo "$got" | fold -w1 | sort | uniq -c | tr -s ' ' | tr '\n' ' ')"; bad=$((bad + 1)) ;;
		esac
		echo "round $r $form: replayed value is $s"
		zpool destroy -f $pool; rm -f $v/live $v/crash
	done
done
echo "tested $tested, fsync returned too early in $late, values the file never had: $bad"
[ $tested -gt 0 ] || exit 2
[ $bad = 0 ]
