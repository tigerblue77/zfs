#!/bin/bash
# exp1-run.sh MODE COUNT: time `zpool export -a` of four file pools, each
# with a one-shot 8 s export delay (zinject -P export -s 8), as
# zpool_export_parallel_pos does, and record where its threads wait.
#
# MODE: time    kernel stacks of every zpool thread at 3 s and 11 s
#       gdb     the same, plus `gdb -batch ... thread apply all bt`
#       strace  the same kernel stacks, run under strace -f -tt -T
# Needs BIN (a built tree with its top-level zpool and zinject wrappers)
# and LOG (an output directory).  Makes and exports pools exp1-0..3 on
# files in /var/tmp/exp1; stops if any other pool is imported.
set -u
mode=$1
count=$2
D=/var/tmp/exp1
ZP=$BIN/zpool
ZI=$BIN/zinject
[ -x "$ZI" ] || ZI=$BIN/cmd/zinject/zinject
mkdir -p "$D" "$LOG"
echo 1 > /sys/module/zfs/parameters/zfs_dbgmsg_enable

now_ms() { echo $(( $(date +%s%N) / 1000000 )); }

sample() {
	for p in $(pgrep -x 'zpool|lt-zpool'); do
		for t in /proc/$p/task/*; do
			echo "== pid $p tid ${t##*/} comm=$(cat $t/comm)" \
			    "state=$(awk '/^State/{print $2}' $t/status)" \
			    "wchan=$(cat $t/wchan 2>/dev/null)"
			cat $t/stack 2>/dev/null
		done
		if [ "$mode" = gdb ]; then
			gdb -batch -p $p -ex 'thread apply all bt' 2>&1 |
			    grep -v -e '^\[New LWP' -e '^warning:'
		fi
	done
}

for it in $(seq 1 "$count"); do
	out=$LOG/$mode-$it
	mkdir -p "$out"
	for i in 0 1 2 3; do
		truncate -s 256M $D/d$i
		$ZP create -f exp1-$i $D/d$i || { echo "create failed"; exit 1; }
		$ZI -P export -s 8 exp1-$i > /dev/null ||
		    { echo "zinject failed"; exit 1; }
	done
	pools=$($ZP list -H -o name | sort | tr '\n' ' ')
	if [ "$pools" != "exp1-0 exp1-1 exp1-2 exp1-3 " ]; then
		echo "unexpected pools: $pools"
		exit 1
	fi
	echo 0 > /proc/spl/kstat/zfs/dbgmsg

	t0=$(now_ms)
	(
		while :; do
			p=""
			for f in /proc/spl/kstat/zfs/exp1-*; do
				[ -e "$f" ] && p="$p ${f##*/}"
			done
			echo "$(( $(now_ms) - t0 )) ms:$p"
			sleep 0.25
		done
	) > "$out/kstat-timeline.txt" &
	tl=$!

	if [ "$mode" = strace ]; then
		strace -f -tt -T -e trace=ioctl,openat \
		    -o "$out/strace.txt" $ZP export -a &
	else
		$ZP export -a &
	fi
	pid=$!
	( sleep 3; sample > "$out/sample-3s.txt" 2>&1 ) &
	s1=$!
	( sleep 11; sample > "$out/sample-11s.txt" 2>&1 ) &
	s2=$!
	wait $pid
	rc=$?
	t1=$(now_ms)
	kill $tl 2> /dev/null
	wait $s1 $s2 2> /dev/null
	cp /proc/spl/kstat/zfs/dbgmsg "$out/dbgmsg.txt"
	echo "$mode $it rc=$rc elapsed_ms=$(( t1 - t0 ))" | tee -a "$LOG/summary.txt"

	left=$($ZP list -H -o name 2> /dev/null | grep '^exp1-')
	if [ -n "$left" ]; then
		echo "pools left after export -a: $left"
		exit 1
	fi
	rm -f $D/d0 $D/d1 $D/d2 $D/d3
	sleep 2
done
rmdir "$D" 2> /dev/null
exit 0
