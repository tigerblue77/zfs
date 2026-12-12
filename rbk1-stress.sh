#!/bin/bash
#
# Run "zfs rewrite -b" on files that other processes read, map, overwrite
# with their own content and snapshot meanwhile.  Then check the data, the
# block sizes, the holes of a sparse file, the snapshots, and the pool's
# space accounting (scrub, then zdb -b after export).
#
# Usage: BIN=<built tree> [ENC=1] [SNAP_SLEEP=s] bash rbk1-stress.sh [rounds]
# Makes and destroys the pool "rbk" on a 4 GiB file in /var/tmp/rbk1.
# ENC=1 puts the files in an encrypted dataset (a snapshot taken during a
# copy then makes the rewrite start again, and fail with EBUSY the second
# time: counted apart, not as a failure).
#

set -u
BIN=${BIN:?set BIN to the built tree}
ENC=${ENC:-0}
SNAP_SLEEP=${SNAP_SLEEP:-0.5}
ROUNDS=${1:-10}
ZPOOL="$BIN/zpool"
ZFS="$BIN/zfs"
ZDB="$BIN/zdb"
P=rbk
W=/var/tmp/rbk1
V=$W/vdev
NF=8
MB=48
fails=0

note() { echo "$(date -u +%T) $*"; }
bad() { echo "FAIL: $*"; fails=$((fails + 1)); }

for b in "$ZPOOL" "$ZFS" "$ZDB"; do
	[[ -x $b ]] || { echo "missing $b"; exit 2; }
done
if $ZPOOL list $P >/dev/null 2>&1; then
	echo "pool $P exists; stop"
	exit 2
fi
mkdir -p $W
rm -f $V
truncate -s 4G $V
$ZPOOL create -f -O recordsize=128k -O compression=off $P $V || exit 2
if [[ $ENC == 1 ]]; then
	head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n' > $W/key
	$ZFS create -o encryption=on -o keyformat=hex \
	    -o keylocation=file://$W/key $P/fs || exit 2
else
	$ZFS create $P/fs || exit 2
fi
MNT=$($ZFS get -H -o value mountpoint $P/fs)

reader() {
	while :; do cat "$MNT"/f* > /dev/null 2>&1; done
}
mapper() {
	# $1: r (read) or w (write each page back with its own byte)
	exec python3 - "$1" "$MNT"/f1 "$MNT"/f2 "$MNT"/f3 <<'EOF'
import mmap, os, sys
mode = sys.argv[1]
while True:
    for f in sys.argv[2:]:
        try:
            fd = os.open(f, os.O_RDWR if mode == "w" else os.O_RDONLY)
            prot = mmap.PROT_READ | (mmap.PROT_WRITE if mode == "w" else 0)
            m = mmap.mmap(fd, 0, mmap.MAP_SHARED, prot)
            for i in range(0, len(m), 4096):
                if mode == "w":
                    m[i] = m[i]
                else:
                    _ = m[i]
            m.close()
            os.close(fd)
        except (OSError, ValueError):
            pass
EOF
}
selfwriter() {
	# Overwrite f4 with its own content: dirty data, unchanged bytes.
	while :; do
		dd if=$W/f4.copy of="$MNT"/f4 bs=64k conv=notrunc \
		    status=none 2>/dev/null
	done
}
snapper() {
	local i=0
	while :; do
		$ZFS snapshot $P/fs@r${1}s$i 2>/dev/null
		i=$((i + 1))
		sleep $SNAP_SLEEP
	done
}

tot_ok=0; tot_busy=0; tot_err=0
for ((r = 1; r <= ROUNDS; r++)); do
	note "round $r: writing files"
	for ((i = 1; i <= NF; i++)); do
		dd if=/dev/urandom of="$MNT"/f$i bs=1M count=$MB status=none
	done
	# f0: 64 MiB sparse, three islands of data.
	truncate -s 64M "$MNT"/f0
	for s in 3 30 61; do
		dd if=/dev/urandom of="$MNT"/f0 bs=128k count=4 \
		    seek=$((s * 8)) conv=notrunc status=none
	done
	cp "$MNT"/f4 $W/f4.copy
	sync
	declare -A sum
	for ((i = 0; i <= NF; i++)); do
		sum[$i]=$(md5sum < "$MNT"/f$i | cut -d' ' -f1)
	done

	reader & p1=$!
	mapper r & p2=$!
	mapper w & p3=$!
	selfwriter & p4=$!
	snapper $r & p5=$!
	sleep 1

	ok=0; busy=0; err=0
	declare -A rc
	for ((i = 0; i <= NF; i++)); do
		out=$($ZFS rewrite -b 1M "$MNT"/f$i 2>&1)
		rc[$i]=$?
		if [[ ${rc[$i]} -eq 0 ]]; then
			ok=$((ok + 1))
		elif [[ $out == *"busy"* ]]; then
			busy=$((busy + 1))
			note "f$i: $out"
		else
			err=$((err + 1))
			bad "round $r f$i rc ${rc[$i]}: $out"
		fi
	done
	kill $p1 $p2 $p3 $p4 $p5 2>/dev/null
	wait $p1 $p2 $p3 $p4 $p5 2>/dev/null
	# A cat or dd started by a killed loop finishes on its own.
	sleep 3
	note "round $r: rewrite ok $ok busy $busy error $err"
	tot_ok=$((tot_ok + ok)); tot_busy=$((tot_busy + busy))
	tot_err=$((tot_err + err))

	check() {
		for ((i = 0; i <= NF; i++)); do
			s=$(md5sum < "$MNT"/f$i | cut -d' ' -f1)
			[[ $s == "${sum[$i]}" ]] || bad "round $r f$i data ($1)"
			bs=$(stat -c %o "$MNT"/f$i)
			want=131072
			[[ ${rc[$i]} -eq 0 ]] && want=1048576
			[[ $bs == "$want" ]] || \
			    bad "round $r f$i block size $bs, want $want ($1)"
		done
		kb=$(du -k "$MNT"/f0 | cut -f1)
		[[ $kb -le 8192 ]] || bad "round $r f0 uses $kb KiB ($1)"
	}
	check "mounted"
	for _ in 1 2 3 4 5; do
		$ZPOOL export $P && break
		sleep 2
	done
	$ZPOOL list $P >/dev/null 2>&1 && bad "round $r export"
	$ZPOOL import -d $W $P || { bad "round $r import"; break; }
	if [[ $ENC == 1 ]]; then
		$ZFS load-key $P/fs && $ZFS mount $P/fs
	fi
	check "after export and import"

	# Every snapshot holds the same bytes.
	nsnap=0
	for s in $($ZFS list -H -o name -t snapshot -r $P/fs); do
		nsnap=$((nsnap + 1))
		[[ $((nsnap % 7)) -eq 1 ]] || continue
		d="$MNT/.zfs/snapshot/${s#*@}"
		for ((i = 0; i <= NF; i++)); do
			[[ -e $d/f$i ]] || continue
			x=$(md5sum < "$d"/f$i | cut -d' ' -f1)
			[[ $x == "${sum[$i]}" ]] || bad "round $r $s f$i data"
		done
	done
	note "round $r: $nsnap snapshots"
	for s in $($ZFS list -H -o name -t snapshot -r $P/fs); do
		$ZFS destroy $s || bad "destroy $s"
	done
	rm -f "$MNT"/f* $W/f4.copy
	unset sum rc
done

note "total: rewrite ok $tot_ok busy $tot_busy error $tot_err"
$ZPOOL scrub -w $P
$ZPOOL status -v $P
$ZPOOL status -x $P | grep -q "is healthy" || bad "pool not healthy"
$ZPOOL export $P
$ZDB -e -p $W -bc $P > $W/zdb.out 2>&1
zrc=$?
tail -25 $W/zdb.out
[[ $zrc -eq 0 ]] || bad "zdb rc $zrc"
grep -q "No leaks" $W/zdb.out || bad "zdb found leaks"
$ZPOOL import -d $W $P && $ZPOOL destroy $P
rm -f $V $W/key
echo "RESULT fails=$fails ok=$tot_ok busy=$tot_busy error=$tot_err"
[[ $fails -eq 0 ]]
