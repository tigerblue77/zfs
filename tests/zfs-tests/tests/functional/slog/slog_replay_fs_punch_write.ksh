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

. $STF_SUITE/tests/functional/slog/slog.kshlib

#
# DESCRIPTION:
#	Verify that replay keeps data written into a range while a hole is
#	punched in it, once the write has returned.  The punch must log
#	TX_TRUNCATE before a write into the range can log its TX_WRITE,
#	or replay applies the write first and then zeroes it.
#
# STRATEGY:
#	1. Create a pool with a slog, write a file of three records and
#	   freeze the pool.
#	2. Punch a hole over the second record, and hold the punch at the
#	   zfs_freesp:changed point, after the space is freed and before
#	   TX_TRUNCATE is logged.
#	3. Meanwhile, write 4K into the hole with write(2).  VOP_DEALLOCATE
#	   holds the vnode lock shared, and with debug.vn_io_fault_enable=0
#	   write(2) takes neither the VFS range lock nor the vnode lock
#	   exclusively, so only the range lock of ZFS can hold it back.
#	   The descriptor is opened beforehand: an open for writing takes
#	   the vnode lock exclusively.
#	4. Release the punch, fsync the file to write the log, then export
#	   and import to replay it.  The file must hold the write.
#
#	Without the fix, the write returns while the punch is held, its
#	TX_WRITE precedes TX_TRUNCATE in the log, and the replayed file
#	has zeros where the write was.
#

verify_runnable "global"

is_freebsd || log_unsupported "zfs_freesp:changed is a point of FreeBSD code"
(($(uname -K) >= 1400032)) || log_unsupported "Requires fspacectl(2)"
verify_inject_points

typeset orig=$TESTDIR/orig
typeset chunk=$TESTDIR/chunk
typeset expect=$TESTDIR/expect
typeset io_fault=""

function cleanup_punch_write
{
	exec 3>&-
	zinject -c all
	if [[ -n $io_fault ]]; then
		log_must sysctl debug.vn_io_fault_enable=$io_fault
	fi
	cleanup
}

function running # pid
{
	kill -0 $1 2>/dev/null
}

log_assert "Replay keeps a write made into a hole while it is punched."
log_onexit cleanup_punch_write
log_must setup

# 1. Records [0, 128K), [128K, 256K) and [256K, 384K).
log_must zpool create $TESTPOOL $VDEV log mirror $LDEV
log_must zfs create -o compression=off -o recordsize=128k \
    $TESTPOOL/$TESTFS
typeset mntpnt=$(get_prop mountpoint $TESTPOOL/$TESTFS)
typeset file=$mntpnt/file
log_must mkdir -p $TESTDIR
log_must dd if=/dev/urandom of=$orig bs=128k count=3
log_must dd if=/dev/urandom of=$chunk bs=4k count=1
log_must cp $orig $expect
log_must dd if=/dev/zero of=$expect bs=128k seek=1 count=1 conv=notrunc
log_must dd if=$chunk of=$expect bs=4k seek=40 count=1 conv=notrunc
log_must cp $orig $file

# Make sure the dataset has a ZIL header before freezing.
log_must dd if=/dev/zero of=$mntpnt/sync conv=fdatasync,fsync bs=1 count=1
log_must sync_pool $TESTPOOL
log_must zpool freeze $TESTPOOL

# 2. Punch the second record.
exec 3<> $file || log_fail "cannot open $file"
io_fault=$(sysctl -n debug.vn_io_fault_enable) || \
    log_fail "cannot read debug.vn_io_fault_enable"
log_must sysctl debug.vn_io_fault_enable=0
typeset id=$(zinject -q -n zfs_freesp:changed -A pause $TESTPOOL)
[[ $id == +([0-9]) ]] || log_fail "zinject -n: '$id'"
punch_hole $((128 * 1024)) $((128 * 1024)) $file &
typeset -i punchpid=$!
wait_inject_point $id 1 60 || \
    log_fail "the punch did not reach zfs_freesp:changed in 60 seconds"

#
# 3. Write 4K at 160K, 40 blocks of 4K in.  dd seeks from the offset of
# the descriptor, which is 0.  Without the fix, the write returns at once;
# with it, it waits for the range lock of the punch until the punch is
# released.
#
dd if=$chunk bs=4k seek=40 count=1 conv=notrunc >&3 2>/dev/null &
typeset -i writepid=$!
typeset -i i=0
while running $writepid && ((i++ < 100)); do
	sleep 0.1
done
if running $writepid; then
	log_note "the write waits for the punch"
else
	log_note "the write returned while the punch was held"
fi

# 4. Release the punch, and write the log.
log_must zinject -c $id
typeset -i t0=$SECONDS
while running $punchpid || running $writepid; do
	((SECONDS - t0 < 60)) || log_fail "the punch or the write did not" \
	    "return in 60 seconds once the punch was released"
	sleep 1
done
log_must wait $punchpid
log_must wait $writepid
exec 3>&-
log_must sysctl debug.vn_io_fault_enable=$io_fault
io_fault=""
log_must cmp $expect $file
log_must dd if=/dev/null of=$file bs=1 count=0 conv=notrunc,fsync

log_must zpool export $TESTPOOL
log_note "$(zdb -e -p $VDIR -ivv $TESTPOOL/$TESTFS 2>&1 | \
    grep -A1 -E 'TX_(WRITE|TRUNCATE) ')"
log_must zpool import -f -d $VDIR $TESTPOOL
cmp -s $expect $file || \
    log_fail "replay lost the write made while the hole was punched"

log_pass "Replay keeps a write made into a hole while it is punched."
