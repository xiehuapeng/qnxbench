/*
 * rtprobe.c — Real-time wake-up jitter probe for QNX 8.0.
 *
 * A high-priority SCHED_FIFO thread wakes up every `period_ms` and measures
 * how late it actually woke, using the QNX cycle counter (ClockCycles()).
 * A lower-priority "load" thread burns CPU at the same time, so the probe
 * shows whether the real-time thread still meets its deadlines under load.
 *
 * Both threads are pinned to CPU 0 (ThreadCtl _NTO_TCTL_RUNMASK) so the load
 * thread genuinely contends with the real-time thread even on multi-core
 * targets — that is the whole point of the measurement.
 *
 * Output is plain text on stdout (the serial console in QEMU), with one
 * RTPROBE_TICK line per second and a final RTPROBE_SUMMARY line. The
 * `qnxbench` host tool parses these lines.
 *
 * Build on QNX 8.0:
 *   qcc -Vgcc_ntox86_64 -O2 -Wall -Wextra -o rtprobe rtprobe.c
 *
 * Run on the target:
 *   ./rtprobe                 # 10 ms period, 10 s, prio 20 vs 10
 *   ./rtprobe -p 5 -d 30      # 5 ms period, 30 s
 *   ./rtprobe -p 10 -d 10 --no-load   # no load thread (baseline)
 *
 * SPDX-License-Identifier: MIT
 */

#include <errno.h>
#include <pthread.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/utsname.h>

#include <sys/neutrino.h> /* ClockCycles(), ThreadCtl(), _NTO_TCTL_RUNMASK */
#include <sys/syspage.h>  /* SYSPAGE_ENTRY(qtime)->cycles_per_sec */

#define RTPROBE_VERSION 1
#define DEFAULT_PERIOD_MS 10
#define DEFAULT_DURATION_S 10
#define DEFAULT_RT_PRIO 20
#define DEFAULT_LOAD_PRIO 10
#define MAX_SAMPLES 60000

static uint64_t g_cycles_per_sec = 0;
static volatile int g_stop = 0;
static volatile uint64_t g_load_iters = 0;

static double cycles_to_us(uint64_t cycles)
{
    return (double)cycles * 1.0e6 / (double)g_cycles_per_sec;
}

/* Signed version: preserves the sign (negative = woke early). */
static double cycles_to_us_signed(int64_t cycles)
{
    return (double)cycles * 1.0e6 / (double)g_cycles_per_sec;
}

/* Pin the calling thread to CPU 0. Best effort: warn, don't fail. */
static void pin_to_cpu0(const char *who)
{
    if (ThreadCtl(_NTO_TCTL_RUNMASK, (void *)0x1) == -1) {
        fprintf(stderr, "rtprobe: %s: ThreadCtl(RUNMASK) failed: %s\n",
                who, strerror(errno));
    }
}

/* ------------------------------------------------------------------ */
/* Thread creation: try SCHED_FIFO at the requested priority (the real   */
/* QNX path, where the console runs as root). If the host refuses it    */
/* (e.g. a Linux container without RT runtime), fall back to default    */
/* scheduling with a warning so the logic can still be smoke-tested.    */
/* ------------------------------------------------------------------ */
static int create_thread(pthread_t *tid, void *(*fn)(void *), void *arg,
                         int prio, const char *who)
{
    pthread_attr_t attr;
    pthread_attr_init(&attr);
    pthread_attr_setschedpolicy(&attr, SCHED_FIFO);
    struct sched_param param = { .sched_priority = prio };
    pthread_attr_setschedparam(&attr, &param);
    pthread_attr_setinheritsched(&attr, PTHREAD_EXPLICIT_SCHED);
    int rc = pthread_create(tid, &attr, fn, arg);
    pthread_attr_destroy(&attr);
    if (rc != 0) {
        fprintf(stderr,
                "rtprobe: %s: SCHED_FIFO prio %d refused (%s); "
                "falling back to default scheduling\n",
                who, prio, strerror(rc));
        rc = pthread_create(tid, NULL, fn, arg);
        if (rc != 0) {
            fprintf(stderr, "rtprobe: cannot start %s thread: %s\n",
                    who, strerror(rc));
            return rc;
        }
    }
    return 0;
}

/* ------------------------------------------------------------------ */
/* Load thread: burns CPU at a lower priority than the RT thread.       */
/* ------------------------------------------------------------------ */
static void *load_thread(void *arg)
{
    (void)arg;
    pin_to_cpu0("load");
    volatile uint64_t acc = 0;
    while (!g_stop) {
        /* Cheap integer work that the compiler cannot optimise away. */
        for (int i = 0; i < 1000; i++) {
            acc += (uint64_t)(i * 2654435761u) ^ (acc >> 13);
        }
        g_load_iters++;
        /* Yield so the RT thread (and the guest timer) gets a chance
           to run. Without this, a SCHED_FIFO busy loop can starve the
           timer under QEMU/TCG and the RT thread never wakes up. */
        sched_yield();
    }
    (void)acc;
    return NULL;
}

/* ------------------------------------------------------------------ */
/* RT thread: wakes every period_ms and measures how late it was.       */
/* ------------------------------------------------------------------ */
typedef struct {
    int period_ms;
    int duration_s;
    int missed_threshold_us;
    int64_t *samples; /* signed jitter, in cycles; <0 means early */
    int nsamples;
} rt_args_t;

static int cmp_int64(const void *a, const void *b)
{
    int64_t x = *(const int64_t *)a;
    int64_t y = *(const int64_t *)b;
    return (x > y) - (x < y);
}

static void *rt_thread(void *arg)
{
    rt_args_t *a = (rt_args_t *)arg;
    pin_to_cpu0("rt");

    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    uint64_t start_cycles = ClockCycles();

    /* Period in cycles, from the cycle counter frequency. */
    uint64_t period_cycles =
        g_cycles_per_sec * (uint64_t)a->period_ms / 1000u;
    int total_periods = a->duration_s * 1000 / a->period_ms;
    if (total_periods > MAX_SAMPLES)
        total_periods = MAX_SAMPLES;

    int second = 0;
    for (int k = 0; k < total_periods && !g_stop; k++) {
        /* Absolute wake-up time for period k+1. */
        struct timespec wake = now;
        long add_ns = (long)(k + 1) * a->period_ms * 1000000L;
        wake.tv_sec += add_ns / 1000000000L;
        wake.tv_nsec += add_ns % 1000000000L;
        if (wake.tv_nsec >= 1000000000L) {
            wake.tv_sec += 1;
            wake.tv_nsec -= 1000000000L;
        }
        clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &wake, NULL);

        uint64_t actual = ClockCycles();
        uint64_t expected = start_cycles + (uint64_t)(k + 1) * period_cycles;
        int64_t jitter = (int64_t)(actual - expected);
        if (a->nsamples < MAX_SAMPLES)
            a->samples[a->nsamples++] = jitter;

        /* One live line per second so the console (and the video) moves. */
        int this_second = (k + 1) * a->period_ms / 1000;
        if (this_second != second) {
            second = this_second;
            int64_t mn = a->samples[0], mx = a->samples[0];
            int64_t sum = 0;
            int missed = 0;
            for (int i = 0; i < a->nsamples; i++) {
                if (a->samples[i] < mn) mn = a->samples[i];
                if (a->samples[i] > mx) mx = a->samples[i];
                sum += a->samples[i];
                if (cycles_to_us_signed(a->samples[i]) >
                    (double)a->missed_threshold_us)
                    missed++;
            }
            printf("RTPROBE_TICK t=%d elapsed_s=%d samples=%d "
                   "jitter_us_min=%.1f jitter_us_max=%.1f "
                   "jitter_us_mean=%.1f missed=%d load_iter=%llu\n",
                   second, second, a->nsamples,
                   cycles_to_us_signed(mn),
                   cycles_to_us_signed(mx),
                   cycles_to_us_signed(sum / a->nsamples),
                   missed, (unsigned long long)g_load_iters);
            fflush(stdout);
        }
    }
    return NULL;
}

/* ------------------------------------------------------------------ */
static void usage(const char *prog)
{
    fprintf(stderr,
            "usage: %s [-p period_ms] [-d duration_s] "
            "[-r rt_prio] [-l load_prio] [-m missed_us] [--no-load]\n",
            prog);
}

int main(int argc, char **argv)
{
    int period_ms = DEFAULT_PERIOD_MS;
    int duration_s = DEFAULT_DURATION_S;
    int rt_prio = DEFAULT_RT_PRIO;
    int load_prio = DEFAULT_LOAD_PRIO;
    int missed_us = 1000; /* >1 ms late counts as a missed deadline */
    int use_load = 1;

    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "-p") == 0 && i + 1 < argc)
            period_ms = atoi(argv[++i]);
        else if (strcmp(argv[i], "-d") == 0 && i + 1 < argc)
            duration_s = atoi(argv[++i]);
        else if (strcmp(argv[i], "-r") == 0 && i + 1 < argc)
            rt_prio = atoi(argv[++i]);
        else if (strcmp(argv[i], "-l") == 0 && i + 1 < argc)
            load_prio = atoi(argv[++i]);
        else if (strcmp(argv[i], "-m") == 0 && i + 1 < argc)
            missed_us = atoi(argv[++i]);
        else if (strcmp(argv[i], "--no-load") == 0)
            use_load = 0;
        else if (strcmp(argv[i], "-h") == 0 || strcmp(argv[i], "--help") == 0) {
            usage(argv[0]);
            return 0;
        } else {
            usage(argv[0]);
            return 2;
        }
    }
    if (period_ms <= 0 || duration_s <= 0 || period_ms * 1000 > MAX_SAMPLES) {
        usage(argv[0]);
        return 2;
    }

    struct utsname un;
    uname(&un);
    g_cycles_per_sec = SYSPAGE_ENTRY(qtime)->cycles_per_sec;
    if (g_cycles_per_sec == 0) {
        fprintf(stderr, "rtprobe: cycles_per_sec is 0, cannot measure\n");
        return 1;
    }

    printf("RTPROBE_START version=%d period_ms=%d duration_s=%d "
           "rt_prio=%d load_prio=%d load=%d\n",
           RTPROBE_VERSION, period_ms, duration_s,
           rt_prio, load_prio, use_load);
    printf("RTPROBE_SYS sysname=%s release=%s machine=%s "
           "cycles_per_sec=%llu\n",
           un.sysname, un.release, un.machine,
           (unsigned long long)g_cycles_per_sec);
    fflush(stdout);

    pthread_t load_tid = 0, rt_tid = 0;
    if (use_load) {
        if (create_thread(&load_tid, load_thread, NULL, load_prio, "load") != 0)
            return 1;
    }

    static int64_t samples[MAX_SAMPLES];
    rt_args_t args = {
        .period_ms = period_ms,
        .duration_s = duration_s,
        .missed_threshold_us = missed_us,
        .samples = samples,
        .nsamples = 0,
    };
    if (create_thread(&rt_tid, rt_thread, &args, rt_prio, "rt") != 0)
        return 1;

    pthread_join(rt_tid, NULL);
    g_stop = 1;
    if (use_load)
        pthread_join(load_tid, NULL);

    /* ---- summary statistics ---- */
    int n = args.nsamples;
    int64_t mn = samples[0], mx = samples[0];
    int64_t sum = 0;
    int missed = 0;
    for (int i = 0; i < n; i++) {
        if (samples[i] < mn) mn = samples[i];
        if (samples[i] > mx) mx = samples[i];
        sum += samples[i];
        if (cycles_to_us_signed(samples[i]) > (double)missed_us)
            missed++;
    }
    qsort(samples, (size_t)n, sizeof(int64_t), cmp_int64);
    double mean_us = cycles_to_us_signed(sum / n);
    double p50_us = cycles_to_us_signed(samples[n / 2]);
    double p95_us = cycles_to_us_signed(samples[(int)(n * 0.95)]);
    double p99_us = cycles_to_us_signed(samples[(int)(n * 0.99)]);
    double min_us = cycles_to_us_signed(mn);
    double max_us = cycles_to_us_signed(mx);

    printf("RTPROBE_SUMMARY samples=%d jitter_us_min=%.1f "
           "jitter_us_max=%.1f jitter_us_mean=%.1f jitter_us_p50=%.1f "
           "jitter_us_p95=%.1f jitter_us_p99=%.1f missed=%d "
           "missed_pct=%.2f load_iter=%llu\n",
           n, min_us, max_us, mean_us, p50_us, p95_us, p99_us,
           missed, n ? 100.0 * (double)missed / (double)n : 0.0,
           (unsigned long long)g_load_iters);
    printf("RTPROBE_DONE ok=1\n");
    fflush(stdout);
    return 0;
}
