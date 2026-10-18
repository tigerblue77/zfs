// SPDX-License-Identifier: CDDL-1.0
/*
 * This file and its contents are supplied under the terms of the
 * Common Development and Distribution License ("CDDL"), version 1.0.
 * You may only use this file in accordance with the terms of version
 * 1.0 of the CDDL.
 *
 * A full copy of the text of the CDDL should have accompanied this
 * source.  A copy of the CDDL is also available via the Internet at
 * https://opensource.org/license/CDDL-1.0.
 */
/*
 * Copyright (C) 2016 Gvozden Nešković. All rights reserved.
 */

#include <sys/isa_defs.h>

#if defined(__x86_64) && HAVE_SIMD(SSSE3)

#include <sys/types.h>
#include <sys/simd.h>

#ifdef __linux__
#define	__asm __asm__ __volatile__
#endif

#define	_REG_CNT(_0, _1, _2, _3, _4, _5, _6, _7, N, ...) N
#define	REG_CNT(r...) _REG_CNT(r, 8, 7, 6, 5, 4, 3, 2, 1)

#define	VR0_(REG, ...) "xmm"#REG
#define	VR1_(_1, REG, ...) "xmm"#REG
#define	VR2_(_1, _2, REG, ...) "xmm"#REG
#define	VR3_(_1, _2, _3, REG, ...) "xmm"#REG
#define	VR4_(_1, _2, _3, _4, REG, ...) "xmm"#REG
#define	VR5_(_1, _2, _3, _4, _5, REG, ...) "xmm"#REG
#define	VR6_(_1, _2, _3, _4, _5, _6, REG, ...) "xmm"#REG
#define	VR7_(_1, _2, _3, _4, _5, _6, _7, REG, ...) "xmm"#REG

#define	VR0(r...) VR0_(r)
#define	VR1(r...) VR1_(r)
#define	VR2(r...) VR2_(r, 1)
#define	VR3(r...) VR3_(r, 1, 2)
#define	VR4(r...) VR4_(r, 1, 2)
#define	VR5(r...) VR5_(r, 1, 2, 3)
#define	VR6(r...) VR6_(r, 1, 2, 3, 4)
#define	VR7(r...) VR7_(r, 1, 2, 3, 4, 5)

#define	R_01(REG1, REG2, ...) REG1, REG2
#define	_R_23(_0, _1, REG2, REG3, ...) REG2, REG3
#define	R_23(REG...) _R_23(REG, 1, 2, 3)

#define	ZFS_ASM_BUG()	ASSERT(0)

extern uint8_t gf_mul_nibble_lt[256][2][16];
extern void gf_mul_nibble_lt_init(void);

#define	ELEM_SIZE 16

typedef struct v {
	uint8_t b[ELEM_SIZE] __attribute__((aligned(ELEM_SIZE)));
} v_t;


#define	XOR_ACC(src, r...) 						\
{									\
	switch (REG_CNT(r)) {						\
	case 4:								\
		__asm(							\
		    "pxor 0x00(%[SRC]), %%" VR0(r) "\n"			\
		    "pxor 0x10(%[SRC]), %%" VR1(r) "\n"			\
		    "pxor 0x20(%[SRC]), %%" VR2(r) "\n"			\
		    "pxor 0x30(%[SRC]), %%" VR3(r) "\n"			\
		    : : [SRC] "r" (src));				\
		break;							\
	case 2:								\
		__asm(							\
		    "pxor 0x00(%[SRC]), %%" VR0(r) "\n"			\
		    "pxor 0x10(%[SRC]), %%" VR1(r) "\n"			\
		    : : [SRC] "r" (src));				\
		break;							\
	default:							\
		ZFS_ASM_BUG();						\
	}								\
}

#define	XOR(r...)							\
{									\
	switch (REG_CNT(r)) {						\
	case 8:								\
		__asm(							\
		    "pxor %" VR0(r) ", %" VR4(r) "\n"			\
		    "pxor %" VR1(r) ", %" VR5(r) "\n"			\
		    "pxor %" VR2(r) ", %" VR6(r) "\n"			\
		    "pxor %" VR3(r) ", %" VR7(r));			\
		break;							\
	case 4:								\
		__asm(							\
		    "pxor %" VR0(r) ", %" VR2(r) "\n"			\
		    "pxor %" VR1(r) ", %" VR3(r));			\
		break;							\
	default:							\
		ZFS_ASM_BUG();						\
	}								\
}

#define	ZERO(r...)	XOR(r, r)

#define	COPY(r...) 							\
{									\
	switch (REG_CNT(r)) {						\
	case 8:								\
		__asm(							\
		    "movdqa %" VR0(r) ", %" VR4(r) "\n"			\
		    "movdqa %" VR1(r) ", %" VR5(r) "\n"			\
		    "movdqa %" VR2(r) ", %" VR6(r) "\n"			\
		    "movdqa %" VR3(r) ", %" VR7(r));			\
		break;							\
	case 4:								\
		__asm(							\
		    "movdqa %" VR0(r) ", %" VR2(r) "\n"			\
		    "movdqa %" VR1(r) ", %" VR3(r));			\
		break;							\
	default:							\
		ZFS_ASM_BUG();						\
	}								\
}

#define	LOAD(src, r...) 						\
{									\
	switch (REG_CNT(r)) {						\
	case 4:								\
		__asm(							\
		    "movdqa 0x00(%[SRC]), %%" VR0(r) "\n"		\
		    "movdqa 0x10(%[SRC]), %%" VR1(r) "\n"		\
		    "movdqa 0x20(%[SRC]), %%" VR2(r) "\n"		\
		    "movdqa 0x30(%[SRC]), %%" VR3(r) "\n"		\
		    : : [SRC] "r" (src));				\
		break;							\
	case 2:								\
		__asm(							\
		    "movdqa 0x00(%[SRC]), %%" VR0(r) "\n"		\
		    "movdqa 0x10(%[SRC]), %%" VR1(r) "\n"		\
		    : : [SRC] "r" (src));				\
		break;							\
	default:							\
		ZFS_ASM_BUG();						\
	}								\
}

#define	STORE(dst, r...)						\
{									\
	switch (REG_CNT(r)) {						\
	case 4:								\
		__asm(							\
		    "movdqa %%" VR0(r)", 0x00(%[DST])\n"		\
		    "movdqa %%" VR1(r)", 0x10(%[DST])\n"		\
		    "movdqa %%" VR2(r)", 0x20(%[DST])\n"		\
		    "movdqa %%" VR3(r)", 0x30(%[DST])\n"		\
		    : : [DST] "r" (dst));				\
		break;							\
	case 2:								\
		__asm(							\
		    "movdqa %%" VR0(r)", 0x00(%[DST])\n"		\
		    "movdqa %%" VR1(r)", 0x10(%[DST])\n"		\
		    : : [DST] "r" (dst));				\
		break;							\
	default:							\
		ZFS_ASM_BUG();						\
	}								\
}

#define	MUL2_SETUP()							\
{   									\
	__asm(								\
	    "movd %[mask], %%xmm15\n"					\
	    "pshufd $0x0, %%xmm15, %%xmm15\n"				\
	    : : [mask] "r" (0x1d1d1d1d));				\
}

#define	_MUL2_x2(r...) 							\
{									\
	switch (REG_CNT(r)) {						\
	case 2:								\
		__asm(							\
		    "pxor    %xmm14,      %xmm14\n"			\
		    "pxor    %xmm13,      %xmm13\n"			\
		    "pcmpgtb %" VR0(r)",  %xmm14\n"			\
		    "pcmpgtb %" VR1(r)",  %xmm13\n"			\
		    "pand    %xmm15,      %xmm14\n"			\
		    "pand    %xmm15,      %xmm13\n"			\
		    "paddb   %" VR0(r)",  %" VR0(r) "\n"		\
		    "paddb   %" VR1(r)",  %" VR1(r) "\n"		\
		    "pxor    %xmm14,      %" VR0(r) "\n"		\
		    "pxor    %xmm13,      %" VR1(r));			\
		break;							\
	default:							\
		ZFS_ASM_BUG();						\
	}								\
}

#define	MUL2(r...)							\
{									\
	switch (REG_CNT(r)) {						\
	case 4:								\
		_MUL2_x2(R_01(r));					\
		_MUL2_x2(R_23(r));					\
		break;							\
	case 2:								\
		_MUL2_x2(r);						\
		break;							\
	default:							\
		ZFS_ASM_BUG();						\
	}								\
}

#define	MUL4(r...)							\
{									\
	MUL2(r);							\
	MUL2(r);							\
}

#define	_0f		"xmm15"
#define	_a_lo		"xmm14"
#define	_b_lo		"xmm13"
#define	_a_hi		"xmm12"
#define	_b_hi		"xmm11"

#define	_MULx2(c, r...)							\
{									\
	switch (REG_CNT(r)) {						\
	case 2:								\
		__asm(							\
		    "movd %[mask], %%" _0f "\n"				\
		    "pshufd $0x0, %%" _0f ", %%" _0f "\n"		\
		    "movdqa %%" VR0(r) ", %%" _a_lo "\n"		\
		    "movdqa %%" VR1(r) ", %%" _b_lo "\n"		\
		    "psraw $0x4, %%" VR0(r) "\n"			\
		    "psraw $0x4, %%" VR1(r) "\n"			\
		    "pand %%" _0f ", %%" _a_lo "\n"			\
		    "pand %%" _0f ", %%" _b_lo "\n"			\
		    "pand %%" _0f ", %%" VR0(r) "\n"			\
		    "pand %%" _0f ", %%" VR1(r) "\n"			\
		    /* high nibbles */					\
		    "movdqa 0x10(%[lt]), %%" _a_hi "\n"			\
		    "movdqa %%" _a_hi ", %%" _b_hi "\n"			\
		    "pshufb %%" VR0(r) ", %%" _a_hi "\n"		\
		    "pshufb %%" VR1(r) ", %%" _b_hi "\n"		\
		    /* low nibbles */					\
		    "movdqa 0x00(%[lt]), %%" VR0(r) "\n"		\
		    "movdqa %%" VR0(r) ", %%" VR1(r) "\n"		\
		    "pshufb %%" _a_lo ", %%" VR0(r) "\n"		\
		    "pshufb %%" _b_lo ", %%" VR1(r) "\n"		\
									\
		    "pxor %%" _a_hi ", %%" VR0(r) "\n"			\
		    "pxor %%" _b_hi ", %%" VR1(r) "\n"			\
		    : : [mask] "r" (0x0f0f0f0f),			\
		    [lt] "r" (gf_mul_nibble_lt[c]));			\
		break;							\
	default:							\
		ZFS_ASM_BUG();						\
	}								\
}

#define	MUL(c, r...) 							\
{									\
	switch (REG_CNT(r)) {						\
	case 4:								\
		_MULx2(c, R_23(r));					\
		_MULx2(c, R_01(r));					\
		break;							\
	case 2:								\
		_MULx2(c, R_01(r));					\
		break;							\
	default:							\
		ZFS_ASM_BUG();						\
	}								\
}

#define	raidz_math_begin(ctx)	kfpu_begin(ctx)
#define	raidz_math_end(ctx)	kfpu_end(ctx)


#define	COPY_STRIDE		4
#define	COPY_DEFINE()		{}
#define	COPY_D			0, 1, 2, 3

#define	GEN_P_STRIDE		4
#define	GEN_P_DEFINE()		{}
#define	GEN_P_P			0, 1, 2, 3

#define	GEN_PQ_STRIDE		4
#define	GEN_PQ_DEFINE() 	{}
#define	GEN_PQ_P		0, 1, 2, 3
#define	GEN_PQ_Q		4, 5, 6, 7

#define	GEN_PQR_STRIDE		4
#define	GEN_PQR_DEFINE() 	{}
#define	GEN_PQR_P		0, 1, 2, 3
#define	GEN_PQR_Q		4, 5, 6, 7
#define	GEN_PQR_R		8, 9, 10, 11

#define	REC_Q_STRIDE		4
#define	REC_Q_DEFINE()		{}
#define	REC_Q_X			0, 1, 2, 3

#define	REC_R_STRIDE		4
#define	REC_R_DEFINE()		{}
#define	REC_R_X			0, 1, 2, 3

#define	REC_PQ_STRIDE		2
#define	REC_PQ_DEFINE() 	{}
#define	REC_PQ_X		0, 1
#define	REC_PQ_Y		2, 3
#define	REC_PQ_T		4, 5

#define	REC_PR_STRIDE		2
#define	REC_PR_DEFINE() 	{}
#define	REC_PR_X		0, 1
#define	REC_PR_Y		2, 3
#define	REC_PR_T		4, 5

#define	REC_QR_STRIDE		2
#define	REC_QR_DEFINE() 	{}
#define	REC_QR_X		0, 1
#define	REC_QR_Y		2, 3
#define	REC_QR_T		4, 5

#define	REC_PQR_STRIDE		2
#define	REC_PQR_DEFINE() 	{}
#define	REC_PQR_X		0, 1
#define	REC_PQR_Y		2, 3
#define	REC_PQR_Z		4, 5
#define	REC_PQR_XS		6, 7
#define	REC_PQR_YS		8, 9


#include <sys/vdev_raidz_impl.h>
#include "vdev_raidz_math_impl.h"

DEFINE_GEN_METHODS(ssse3);
DEFINE_REC_METHODS(ssse3);

static boolean_t
raidz_will_ssse3_work(void)
{
	return (kfpu_allowed() && zfs_sse_available() &&
	    zfs_sse2_available() && zfs_ssse3_available());
}

const raidz_impl_ops_t vdev_raidz_ssse3_impl = {
	.init = gf_mul_nibble_lt_init,
	.fini = NULL,
	.gen = RAIDZ_GEN_METHODS(ssse3),
	.rec = RAIDZ_REC_METHODS(ssse3),
	.is_supported = &raidz_will_ssse3_work,
	.name = "ssse3"
};

#endif /* defined(__x86_64) && HAVE_SIMD(SSSE3) */


#if defined(__x86_64)
#if HAVE_SIMD(SSSE3) || HAVE_SIMD(AVX2) || HAVE_SIMD(AVX512BW)
#include <sys/vdev_raidz_impl.h>

/*
 * gf_mul_nibble_lt[c][0][i] is c * i and gf_mul_nibble_lt[c][1][i] is
 * c * (i << 4), for every nibble i: the MUL macros multiply each byte x of
 * a vector by c with one table lookup per nibble of x, and XOR the two.
 */
uint8_t __attribute__((aligned(256))) gf_mul_nibble_lt[256][2][16];

void
gf_mul_nibble_lt_init(void)
{
	for (int c = 0; c < 256; c++) {
		for (int i = 0; i < 16; i++) {
			gf_mul_nibble_lt[c][0][i] = gf_mul(c, i);
			gf_mul_nibble_lt[c][1][i] = gf_mul(c, i << 4);
		}
	}
}
#endif /* HAVE_SIMD(SSSE3) || HAVE_SIMD(AVX2) || HAVE_SIMD(AVX512BW) */

#if HAVE_SIMD(GFNI)
/*
 * GF2P8AFFINEQB matrices of multiplication by 0..255 in the RAID-Z field:
 * column k of the matrix of c is c * 2^k, and row i, which selects the
 * input bits summed into output bit i, is byte 7 - i.
 */
const uint64_t gf_gfni_mul_lt[256] = {
	0x0000000000000000ULL, 0x0102040810204080ULL,
	0x8001828488102040ULL, 0x8103868c983060c0ULL,
	0x408041c2c4881020ULL, 0x418245cad4a850a0ULL,
	0xc081c3464c983060ULL, 0xc183c74e5cb870e0ULL,
	0x2040a061e2c48810ULL, 0x2142a469f2e4c890ULL,
	0xa04122e56ad4a850ULL, 0xa14326ed7af4e8d0ULL,
	0x60c0e1a3264c9830ULL, 0x61c2e5ab366cd8b0ULL,
	0xe0c16327ae5cb870ULL, 0xe1c3672fbe7cf8f0ULL,
	0x102050b071e2c488ULL, 0x112254b861c28408ULL,
	0x9021d234f9f2e4c8ULL, 0x9123d63ce9d2a448ULL,
	0x50a01172b56ad4a8ULL, 0x51a2157aa54a9428ULL,
	0xd0a193f63d7af4e8ULL, 0xd1a397fe2d5ab468ULL,
	0x3060f0d193264c98ULL, 0x3162f4d983060c18ULL,
	0xb06172551b366cd8ULL, 0xb163765d0b162c58ULL,
	0x70e0b11357ae5cb8ULL, 0x71e2b51b478e1c38ULL,
	0xf0e13397dfbe7cf8ULL, 0xf1e3379fcf9e3c78ULL,
	0x8810a8d83871e2c4ULL, 0x8912acd02851a244ULL,
	0x08112a5cb061c284ULL, 0x09132e54a0418204ULL,
	0xc890e91afcf9f2e4ULL, 0xc992ed12ecd9b264ULL,
	0x48916b9e74e9d2a4ULL, 0x49936f9664c99224ULL,
	0xa85008b9dab56ad4ULL, 0xa9520cb1ca952a54ULL,
	0x28518a3d52a54a94ULL, 0x29538e3542850a14ULL,
	0xe8d0497b1e3d7af4ULL, 0xe9d24d730e1d3a74ULL,
	0x68d1cbff962d5ab4ULL, 0x69d3cff7860d1a34ULL,
	0x9830f8684993264cULL, 0x9932fc6059b366ccULL,
	0x18317aecc183060cULL, 0x19337ee4d1a3468cULL,
	0xd8b0b9aa8d1b366cULL, 0xd9b2bda29d3b76ecULL,
	0x58b13b2e050b162cULL, 0x59b33f26152b56acULL,
	0xb8705809ab57ae5cULL, 0xb9725c01bb77eedcULL,
	0x3871da8d23478e1cULL, 0x3973de853367ce9cULL,
	0xf8f019cb6fdfbe7cULL, 0xf9f21dc37ffffefcULL,
	0x78f19b4fe7cf9e3cULL, 0x79f39f47f7efdebcULL,
	0xc488d46c1c3871e2ULL, 0xc58ad0640c183162ULL,
	0x448956e8942851a2ULL, 0x458b52e084081122ULL,
	0x840895aed8b061c2ULL, 0x850a91a6c8902142ULL,
	0x0409172a50a04182ULL, 0x050b132240800102ULL,
	0xe4c8740dfefcf9f2ULL, 0xe5ca7005eedcb972ULL,
	0x64c9f68976ecd9b2ULL, 0x65cbf28166cc9932ULL,
	0xa44835cf3a74e9d2ULL, 0xa54a31c72a54a952ULL,
	0x2449b74bb264c992ULL, 0x254bb343a2448912ULL,
	0xd4a884dc6ddab56aULL, 0xd5aa80d47dfaf5eaULL,
	0x54a90658e5ca952aULL, 0x55ab0250f5ead5aaULL,
	0x9428c51ea952a54aULL, 0x952ac116b972e5caULL,
	0x1429479a2142850aULL, 0x152b43923162c58aULL,
	0xf4e824bd8f1e3d7aULL, 0xf5ea20b59f3e7dfaULL,
	0x74e9a639070e1d3aULL, 0x75eba231172e5dbaULL,
	0xb468657f4b962d5aULL, 0xb56a61775bb66ddaULL,
	0x3469e7fbc3860d1aULL, 0x356be3f3d3a64d9aULL,
	0x4c987cb424499326ULL, 0x4d9a78bc3469d3a6ULL,
	0xcc99fe30ac59b366ULL, 0xcd9bfa38bc79f3e6ULL,
	0x0c183d76e0c18306ULL, 0x0d1a397ef0e1c386ULL,
	0x8c19bff268d1a346ULL, 0x8d1bbbfa78f1e3c6ULL,
	0x6cd8dcd5c68d1b36ULL, 0x6ddad8ddd6ad5bb6ULL,
	0xecd95e514e9d3b76ULL, 0xeddb5a595ebd7bf6ULL,
	0x2c589d1702050b16ULL, 0x2d5a991f12254b96ULL,
	0xac591f938a152b56ULL, 0xad5b1b9b9a356bd6ULL,
	0x5cb82c0455ab57aeULL, 0x5dba280c458b172eULL,
	0xdcb9ae80ddbb77eeULL, 0xddbbaa88cd9b376eULL,
	0x1c386dc69123478eULL, 0x1d3a69ce8103070eULL,
	0x9c39ef42193367ceULL, 0x9d3beb4a0913274eULL,
	0x7cf88c65b76fdfbeULL, 0x7dfa886da74f9f3eULL,
	0xfcf90ee13f7ffffeULL, 0xfdfb0ae92f5fbf7eULL,
	0x3c78cda773e7cf9eULL, 0x3d7ac9af63c78f1eULL,
	0xbc794f23fbf7efdeULL, 0xbd7b4b2bebd7af5eULL,
	0xe2c46a368e1c3871ULL, 0xe3c66e3e9e3c78f1ULL,
	0x62c5e8b2060c1831ULL, 0x63c7ecba162c58b1ULL,
	0xa2442bf44a942851ULL, 0xa3462ffc5ab468d1ULL,
	0x2245a970c2840811ULL, 0x2347ad78d2a44891ULL,
	0xc284ca576cd8b061ULL, 0xc386ce5f7cf8f0e1ULL,
	0x428548d3e4c89021ULL, 0x43874cdbf4e8d0a1ULL,
	0x82048b95a850a041ULL, 0x83068f9db870e0c1ULL,
	0x0205091120408001ULL, 0x03070d193060c081ULL,
	0xf2e43a86fffefcf9ULL, 0xf3e63e8eefdebc79ULL,
	0x72e5b80277eedcb9ULL, 0x73e7bc0a67ce9c39ULL,
	0xb2647b443b76ecd9ULL, 0xb3667f4c2b56ac59ULL,
	0x3265f9c0b366cc99ULL, 0x3367fdc8a3468c19ULL,
	0xd2a49ae71d3a74e9ULL, 0xd3a69eef0d1a3469ULL,
	0x52a51863952a54a9ULL, 0x53a71c6b850a1429ULL,
	0x9224db25d9b264c9ULL, 0x9326df2dc9922449ULL,
	0x122559a151a24489ULL, 0x13275da941820409ULL,
	0x6ad4c2eeb66ddab5ULL, 0x6bd6c6e6a64d9a35ULL,
	0xead5406a3e7dfaf5ULL, 0xebd744622e5dba75ULL,
	0x2a54832c72e5ca95ULL, 0x2b56872462c58a15ULL,
	0xaa5501a8faf5ead5ULL, 0xab5705a0ead5aa55ULL,
	0x4a94628f54a952a5ULL, 0x4b96668744891225ULL,
	0xca95e00bdcb972e5ULL, 0xcb97e403cc993265ULL,
	0x0a14234d90214285ULL, 0x0b16274580010205ULL,
	0x8a15a1c9183162c5ULL, 0x8b17a5c108112245ULL,
	0x7af4925ec78f1e3dULL, 0x7bf69656d7af5ebdULL,
	0xfaf510da4f9f3e7dULL, 0xfbf714d25fbf7efdULL,
	0x3a74d39c03070e1dULL, 0x3b76d79413274e9dULL,
	0xba7551188b172e5dULL, 0xbb7755109b376eddULL,
	0x5ab4323f254b962dULL, 0x5bb63637356bd6adULL,
	0xdab5b0bbad5bb66dULL, 0xdbb7b4b3bd7bf6edULL,
	0x1a3473fde1c3860dULL, 0x1b3677f5f1e3c68dULL,
	0x9a35f17969d3a64dULL, 0x9b37f57179f3e6cdULL,
	0x264cbe5a92244993ULL, 0x274eba5282040913ULL,
	0xa64d3cde1a3469d3ULL, 0xa74f38d60a142953ULL,
	0x66ccff9856ac59b3ULL, 0x67cefb90468c1933ULL,
	0xe6cd7d1cdebc79f3ULL, 0xe7cf7914ce9c3973ULL,
	0x060c1e3b70e0c183ULL, 0x070e1a3360c08103ULL,
	0x860d9cbff8f0e1c3ULL, 0x870f98b7e8d0a143ULL,
	0x468c5ff9b468d1a3ULL, 0x478e5bf1a4489123ULL,
	0xc68ddd7d3c78f1e3ULL, 0xc78fd9752c58b163ULL,
	0x366ceeeae3c68d1bULL, 0x376eeae2f3e6cd9bULL,
	0xb66d6c6e6bd6ad5bULL, 0xb76f68667bf6eddbULL,
	0x76ecaf28274e9d3bULL, 0x77eeab20376eddbbULL,
	0xf6ed2dacaf5ebd7bULL, 0xf7ef29a4bf7efdfbULL,
	0x162c4e8b0102050bULL, 0x172e4a831122458bULL,
	0x962dcc0f8912254bULL, 0x972fc807993265cbULL,
	0x56ac0f49c58a152bULL, 0x57ae0b41d5aa55abULL,
	0xd6ad8dcd4d9a356bULL, 0xd7af89c55dba75ebULL,
	0xae5c1682aa55ab57ULL, 0xaf5e128aba75ebd7ULL,
	0x2e5d940622458b17ULL, 0x2f5f900e3265cb97ULL,
	0xeedc57406eddbb77ULL, 0xefde53487efdfbf7ULL,
	0x6eddd5c4e6cd9b37ULL, 0x6fdfd1ccf6eddbb7ULL,
	0x8e1cb6e348912347ULL, 0x8f1eb2eb58b163c7ULL,
	0x0e1d3467c0810307ULL, 0x0f1f306fd0a14387ULL,
	0xce9cf7218c193367ULL, 0xcf9ef3299c3973e7ULL,
	0x4e9d75a504091327ULL, 0x4f9f71ad142953a7ULL,
	0xbe7c4632dbb76fdfULL, 0xbf7e423acb972f5fULL,
	0x3e7dc4b653a74f9fULL, 0x3f7fc0be43870f1fULL,
	0xfefc07f01f3f7fffULL, 0xfffe03f80f1f3f7fULL,
	0x7efd8574972f5fbfULL, 0x7fff817c870f1f3fULL,
	0x9e3ce6533973e7cfULL, 0x9f3ee25b2953a74fULL,
	0x1e3d64d7b163c78fULL, 0x1f3f60dfa143870fULL,
	0xdebca791fdfbf7efULL, 0xdfbea399eddbb76fULL,
	0x5ebd251575ebd7afULL, 0x5fbf211d65cb972fULL
};
#endif /* HAVE_SIMD(GFNI) */
#endif /* defined(__x86_64) */
