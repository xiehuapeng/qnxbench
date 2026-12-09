/*
 * Host-side validation stub for <sys/syspage.h>.
 *
 * ONLY used by `make host-check` / `make host-run` on a Linux host.
 * Never compiled into the QNX binary. On QNX, the real <sys/syspage.h>
 * from the SDP is used, and cycles_per_sec comes from the real syspage.
 *
 * The TSC rate is calibrated at startup (200 ms sleep, measure the TSC
 * delta) instead of being hard-coded: a wrong rate makes every jitter
 * sample drift linearly, which is exactly the bug this stub must not
 * hide. If calibration fails, it falls back to 2.5 GHz.
 */
#ifndef HOST_STUB_SYSPAGE_H
#define HOST_STUB_SYSPAGE_H

#include <stdint.h>
#include <time.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    uint64_t cycles_per_sec;
} cpuinfo_entry_t;

static cpuinfo_entry_t host_cpuinfo = {
    .cycles_per_sec = 2500000000ull,
};

static inline uint64_t host_rdtsc(void)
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

#if defined(__x86_64__) || defined(__i386__)
__attribute__((constructor)) static void host_calibrate_tsc(void)
{
    struct timespec req = {0, 200 * 1000 * 1000}; /* 200 ms */
    uint64_t t0 = host_rdtsc();
    nanosleep(&req, NULL);
    uint64_t t1 = host_rdtsc();
    if (t1 > t0) {
        uint64_t rate = (t1 - t0) * 5; /* 200 ms -> per second */
        if (rate > 100000000ull)       /* sanity: >100 MHz */
            host_cpuinfo.cycles_per_sec = rate;
    }
}
#endif

#define SYSPAGE_ENTRY(type) (&host_cpuinfo)

#ifdef __cplusplus
}
#endif

#endif /* HOST_STUB_SYSPAGE_H */
