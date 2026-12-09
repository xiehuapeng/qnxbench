/*
 * Host-side validation stub for <sys/neutrino.h>.
 *
 * This file is ONLY used by `make host-check` on a Linux host, to prove
 * that target/rtprobe.c is syntactically valid and type-correct before the
 * QNX toolchain is available. It is never compiled into the QNX binary
 * and never shipped in the QNX image. On QNX, the real <sys/neutrino.h>
 * from the SDP is used instead.
 *
 * ClockCycles() here is backed by the x86 TSC so the host build can also
 * run the probe natively on Linux for a smoke test of its logic.
 */
#ifndef HOST_STUB_NEUTRINO_H
#define HOST_STUB_NEUTRINO_H

#include <stdint.h>
#include <time.h>

#ifdef __cplusplus
extern "C" {
#endif

#define _NTO_TCTL_RUNMASK 1

static inline uint64_t ClockCycles(void)
{
#if defined(__x86_64__) || defined(__i386__)
    unsigned int lo, hi;
    __asm__ volatile("rdtsc" : "=a"(lo), "=d"(hi));
    return ((uint64_t)hi << 32) | lo;
#else
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ull + (uint64_t)ts.tv_nsec;
#endif
}

/* Best-effort no-op on the host: the Linux scheduler is not QNX. */
static inline int ThreadCtl(int cmd, void *data)
{
    (void)cmd;
    (void)data;
    return 0;
}

#ifdef __cplusplus
}
#endif

#endif /* HOST_STUB_NEUTRINO_H */
