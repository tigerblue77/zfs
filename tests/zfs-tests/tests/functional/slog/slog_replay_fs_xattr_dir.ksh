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
#	Verify that the xattrs of a file survive replay when only the file
#	itself was fsync(2)ed, with xattr=dir.
#
# STRATEGY:
#	1. Create a pool with a slog and a file system with xattr=dir and
#	   POSIX ACLs, and freeze the pool.
#	2. Create a file, give it a user xattr and a POSIX ACL entry, then
#	   fsync(2) that file alone.  The xattrs are files of the hidden
#	   xattr directory, and fsync(2) of the owner must carry their data.
#	3. Export and import to replay the log.
#	4. The user xattr must hold its value and the ACL entry must be
#	   readable.  The file mode is not checked: it is not logged.
#

verify_runnable "global"

log_assert "Replay keeps xattr=dir xattrs of a file that was fsynced."
log_onexit cleanup
log_must setup

typeset file=/$TESTPOOL/$TESTFS/file
typeset name=replay_test
typeset value=HelloWorld
typeset acl_uid=12345

log_must zpool create $TESTPOOL $VDEV log mirror $LDEV
log_must zfs create -o xattr=dir -o acltype=posix -o compression=off \
    $TESTPOOL/$TESTFS

# Make sure the dataset has a ZIL header before freezing.
log_must dd if=/dev/zero of=/$TESTPOOL/$TESTFS/sync \
    conv=fdatasync,fsync bs=1 count=1
log_must zpool freeze $TESTPOOL

log_must dd if=/dev/urandom of=$file bs=4k count=1
log_must set_xattr $name $value $file
log_must setfacl -m u:$acl_uid:r-- $file

# fsync(2) this file only: no sync(1), syncfs(2) or unmount.
log_must dd if=/dev/zero of=$file bs=1 count=1 conv=notrunc,fsync

log_must zfs unmount $TESTPOOL/$TESTFS
log_must zpool export $TESTPOOL
log_must zpool import -f -d $VDIR $TESTPOOL

log_must test -f $file
typeset actual
actual=$(get_xattr $name $file) || log_fail "reading xattr $name failed"
[[ "$actual" == "$value" ]] || \
    log_fail "xattr $name is '$actual' after replay, expected '$value'"

typeset acl
acl=$(getfacl -p $file) || log_fail "getfacl failed after replay"
echo "$acl" | grep -q "^user:$acl_uid:r--\$" || \
    log_fail "ACL entry for uid $acl_uid is lost after replay: $acl"

log_pass "Replay keeps xattr=dir xattrs of a file that was fsynced."
