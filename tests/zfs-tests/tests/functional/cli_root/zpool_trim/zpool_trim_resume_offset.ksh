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
. $STF_SUITE/tests/functional/cli_root/zpool_trim/zpool_trim.kshlib

#
# DESCRIPTION:
# A resumed manual TRIM must not skip free space that was never trimmed.
#
# STRATEGY:
# 1. Create a pool on a sparse file vdev and initialize it with a known
#    non-zero pattern, so that every free byte of the file is non-zero.
# 2. Start a manual TRIM with delayed TRIM I/Os and suspend it as soon as
#    some progress was made, then export and import the pool.
# 3. Resume the TRIM and wait for it to complete.  Trimming a file vdev
#    punches holes, which read back as zeros.
# 4. Verify that almost no non-zero bytes remain in the allocatable space.
#    A resume offset which wrongly includes the 4 MiB front labels leaves
#    4 MiB of free space untrimmed.
#

# On FreeBSD, manual 'zpool trim' does not reclaim space on file
# vdevs stored on a ZFS filesystem within the test framework.
if is_freebsd; then
	log_unsupported "Manual trim on file vdevs not supported on FreeBSD"
fi

function cleanup
{
	zinject -c all
	poolexists $TESTPOOL && destroy_pool $TESTPOOL
	[[ -n "$ORIG_PATTERN" ]] && \
	    set_tunable64 INITIALIZE_VALUE $ORIG_PATTERN
	[[ -n "$ORIG_EXTENT_MIN" ]] && \
	    set_tunable64 TRIM_EXTENT_BYTES_MIN $ORIG_EXTENT_MIN
	rm -rf "$TESTDIR"
}
log_onexit cleanup

function trimmed_bytes
{
	zpool status -t -jp --json-int --json-flat-vdevs $TESTPOOL | \
	    jq -r '[.pools[].vdevs[].trimmed // empty] | first // 0'
}

PATTERN="deadbeefdeadbeef"
VDEV="$TESTDIR/vdev"
MB=1048576
LABEL_MB=4

ORIG_PATTERN=$(get_tunable INITIALIZE_VALUE)
ORIG_EXTENT_MIN=$(get_tunable TRIM_EXTENT_BYTES_MIN)
log_must set_tunable64 INITIALIZE_VALUE $(printf %llu 0x$PATTERN)
# Also trim small free segments, which would otherwise keep the pattern.
log_must set_tunable64 TRIM_EXTENT_BYTES_MIN 512

log_must mkdir -p "$TESTDIR"
log_must truncate -s $MINVDEVSIZE "$VDEV"
log_must zpool create $TESTPOOL "$VDEV"
log_must zpool initialize -w $TESTPOOL

# Trimming one metaslab at a time, each taking 3 seconds to complete, leaves
# ample time to suspend after the first one and before the last.
log_must zinject -d "$VDEV" -D 3000:1 -T trim $TESTPOOL
log_must zpool trim $TESTPOOL
typeset -i i=0
while [[ $(trimmed_bytes) -eq 0 ]]; do
	((i++ > 120)) && log_fail "Trimming made no progress"
	sleep 0.5
done
log_must zpool trim -s $TESTPOOL
log_must zinject -c all
log_must eval "zpool status -t $TESTPOOL | grep suspended"

log_must zpool export $TESTPOOL
log_must zpool import -d "$TESTDIR" $TESTPOOL
log_must zpool trim -w $TESTPOOL
log_must zpool export $TESTPOOL

# Skip the back labels at the end of the file.
size=$((MINVDEVSIZE / MB - 2 * LABEL_MB))
nonzero=$(dd if="$VDEV" bs=$MB skip=$LABEL_MB count=$size 2>/dev/null | \
    tr -d '\000' | wc -c)
log_note "non-zero bytes left in allocatable space: $nonzero"

# Allocated blocks are never trimmed.  A freshly created pool holds only its
# MOS and a few metaslab and space map blocks, a few hundred KiB, so 2 MiB
# leaves ample margin while still being half of the 4 MiB which the defect
# leaves untrimmed.
if [[ $nonzero -gt $((2 * MB)) ]]; then
	log_fail "Resumed TRIM skipped free space ($nonzero bytes left)"
fi

log_pass "Resumed TRIM covers the free space after the resume point"
