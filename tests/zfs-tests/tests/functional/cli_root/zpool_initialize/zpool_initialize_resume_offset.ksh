#!/bin/ksh -p
# SPDX-License-Identifier: CDDL-1.0
#
# This file and its contents are supplied under the terms of the
# Common Development and Distribution License ("CDDL"), version 1.0.
# You may only use this file in accordance with the terms of version
# 1.0 of the CDDL.
#
# A full copy of the text of the CDDL should have accompanied this
# source.  A copy of the CDDL is also available via the Internet at
# https://opensource.org/license/CDDL-1.0.
#

. $STF_SUITE/include/libtest.shlib

#
# DESCRIPTION:
# A resumed initialize must not skip allocatable space that was never
# written.
#
# STRATEGY:
# 1. Create a pool on a sparse file vdev, so unwritten space reads as zeros.
# 2. Start initializing with a known pattern, a tiny chunk size and a write
#    delay, so that only a few KiB are written before suspending.
# 3. Suspend, export and import the pool, then resume to completion.
# 4. Verify that the first 8 MiB of allocatable space, which lies well
#    beyond the resume point, is not left mostly zero.  A resume offset
#    which wrongly includes the 4 MiB front labels skips 4 MiB of it.
#

function cleanup
{
	zinject -c all
	# Destroy the pool (stopping the initialize thread) before restoring
	# the chunk size, so the running thread never issues a write larger
	# than the buffer it allocated at the smaller size.
	poolexists $TESTPOOL && destroy_pool $TESTPOOL
	[[ -n "$default_chunk_sz" ]] && \
	    set_tunable64 INITIALIZE_CHUNK_SIZE $default_chunk_sz
	[[ -n "$ORIG_PATTERN" ]] && \
	    set_tunable64 INITIALIZE_VALUE $ORIG_PATTERN
	rm -rf "$TESTDIR"
}
log_onexit cleanup

function initialized_bytes
{
	zpool status -i -jp --json-int --json-flat-vdevs $TESTPOOL | \
	    jq -r '[.pools[].vdevs[].initialized // empty] | first // 0'
}

PATTERN="deadbeefdeadbeef"
VDEV="$TESTDIR/vdev"
LABEL_MB=4
WINDOW_MB=8

ORIG_PATTERN=$(get_tunable INITIALIZE_VALUE)
default_chunk_sz=$(get_tunable INITIALIZE_CHUNK_SIZE)
log_must set_tunable64 INITIALIZE_VALUE $(printf %llu 0x$PATTERN)

log_must mkdir -p "$TESTDIR"
log_must truncate -s $MINVDEVSIZE "$VDEV"
log_must zpool create $TESTPOOL "$VDEV"

# Slow, serialized writes bound the progress made before the suspend.
log_must set_tunable64 INITIALIZE_CHUNK_SIZE 512
log_must zinject -d "$VDEV" -D 100:1 -T write $TESTPOOL
log_must zpool initialize $TESTPOOL

# Suspend only once a write has completed, so that an offset was recorded.
typeset -i i=0
while [[ $(initialized_bytes) -eq 0 ]]; do
	((i++ > 60)) && log_fail "Initializing made no progress"
	sleep 0.5
done
log_must zpool initialize -s $TESTPOOL
log_must zinject -c all
log_must eval "zpool status -i $TESTPOOL | grep suspended"

log_must zpool export $TESTPOOL
log_must zpool import -d "$TESTDIR" $TESTPOOL

# Resume with the default chunk size (the thread is stopped) and finish.
log_must set_tunable64 INITIALIZE_CHUNK_SIZE $default_chunk_sz
log_must zpool initialize -w $TESTPOOL
log_must zpool export $TESTPOOL

nonzero=$(dd if="$VDEV" bs=1048576 skip=$LABEL_MB count=$WINDOW_MB \
    2>/dev/null | tr -d '\000' | wc -c)
zero=$((WINDOW_MB * 1048576 - nonzero))
log_note "zero bytes in the first $WINDOW_MB MiB of allocatable space: $zero"

# Allocated blocks are never initialized and may legitimately contain zeros.
# A freshly created pool holds only its MOS and a few metaslab and space map
# blocks there, a few hundred KiB, so 2 MiB leaves ample margin while still
# being half of the 4 MiB which the defect leaves unwritten.
if [[ $zero -gt $((2 * 1048576)) ]]; then
	log_fail "Resumed initialize skipped allocatable space ($zero bytes)"
fi

log_pass "Resumed initialize covers the allocatable space after resume"
