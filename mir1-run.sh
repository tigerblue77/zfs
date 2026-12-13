#!/bin/bash
# mir1-run.sh SECONDS OUT: the reproducer of upstream issue 8688 on the
# loaded module.  A mirror of /dev/ram0 and /dev/ram1 (brd, 200 MB each)
# is rewritten by dd, scrubbed in a loop, and has ram1 detached and
# re-attached every 10 s, for SECONDS.  zpool status is polled every
# second.  Then the loops stop, the pool settles, its errors are cleared
# and one more scrub runs.  Writes its records and a SUMMARY line to OUT.
# Needs BIN (a built tree with its top-level zpool wrapper).  Makes and
# destroys pool mir1; stops if any other pool is imported.
set -u
secs=$1
out=$2
ZP=$BIN/zpool
P=mir1
mkdir -p "$out"
rm -f "$out/stop"

for d in /dev/ram0 /dev/ram1; do
	[ -b $d ] || { echo "no $d"; exit 1; }
done
[ -z "$($ZP list -H -o name)" ] || { echo "a pool is imported"; exit 1; }
$ZP create -f -o cachefile=none $P mirror /dev/ram0 /dev/ram1 || exit 1
$ZP events -c > /dev/null

# CKSUM of ram0 and ram1 ("-" for a disk not in the pool)
ck() {
	$ZP status -p $P 2>/dev/null | awk '
	    $1 == "ram0" { a = $5 } $1 == "ram1" { b = $5 }
	    END { printf "%s %s\n", (a == "" ? "-" : a), (b == "" ? "-" : b) }'
}

(
	while [ ! -e "$out/stop" ]; do
		dd if=/dev/urandom of=/$P/f bs=1M count=90 2> /dev/null
	done
) &
w=$!
(
	while [ ! -e "$out/stop" ]; do
		$ZP scrub $P > /dev/null 2>&1
	done
) &
s=$!
(
	c=0
	while [ ! -e "$out/stop" ]; do
		c=$((c + 1))
		echo "$c $(date +%s) $(ck)" >> "$out/cycles"
		$ZP detach $P ram1 || echo "$c detach failed" >> "$out/fail"
		$ZP attach -f $P ram0 /dev/ram1 ||
		    echo "$c attach failed" >> "$out/fail"
		sleep 10
	done
) &
a=$!

end=$(( $(date +%s) + secs ))
while [ "$(date +%s)" -lt "$end" ]; do
	echo "$(date +%s) $(ck)" >> "$out/polls"
	sleep 1
done
touch "$out/stop"
wait $w $s $a

$ZP events > "$out/events"
$ZP wait -t resilver,scrub $P
$ZP status -p $P > "$out/status-loops"
$ZP history -i $P > "$out/history"
$ZP clear $P
$ZP scrub -w $P
$ZP status -p $P > "$out/status-final"
$ZP destroy $P

polls=$(wc -l < "$out/polls")
pbad=$(awk '($2 != "-" && $2 > 0) || ($3 != "-" && $3 > 0)' "$out/polls" |
    wc -l)
pmax=$(awk '{ for (i = 2; i <= 3; i++) if ($i != "-" && $i > m) m = $i }
    END { print m + 0 }' "$out/polls")
# a cycle's line is read before its detach: CKSUM of the ram1 attached
# by the cycle before, so the first line is left out
cyc=$(awk 'NR > 1' "$out/cycles" | wc -l)
cbad=$(awk 'NR > 1 && $4 != "-" && $4 > 0' "$out/cycles" | wc -l)
fails=$(cat "$out/fail" 2> /dev/null | wc -l)
ereports=$(grep -c 'ereport.fs.zfs.checksum' "$out/events")
ranged=$(grep -c 'scan setup func=1 mintxg=[1-9]' "$out/history")
final=$(awk '$1 == "ram0" || $1 == "ram1" { printf "%s=%s ", $1, $5 }' \
    "$out/status-final")
repaired=$(grep -m1 'scan:' "$out/status-final")
echo "SUMMARY polls=$polls polls_cksum=$pbad max=$pmax" \
    "cycles=$cyc cycles_cksum=$cbad failures=$fails" \
    "checksum_ereports=$ereports ranged_scrubs=$ranged" \
    "final: $final| $repaired" | tee "$out/summary"
