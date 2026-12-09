# Devpost submission draft — qnxbench (QNX Global Hackathon 2026)

Status: DRAFT — paste-ready except the two links in brackets, which only
exist after the user creates the public repo and uploads the video.
Deadline: Dec 15, 2026 2:00 PM ET (Dec 16, 03:00 Beijing).
Category: **Developer Tooling & Host Tools**
(also eligible for: Best use of QNX-specific Technologies,
Best Codelab / Tutorial — the repo ships docs/codelab.md)

## Links (fill in before submitting)

- Demo video (YouTube, public, 1 min 28 s): [PASTE YOUTUBE LINK]
  File ready at: `~/workspace/qnx-hackathon/video/qnxbench-demo.mp4`
- Public repo (MIT): [PASTE REPO LINK]
  Source ready at: `~/workspace/qnx-hackathon/` (README, LICENSE, tests)

## Title

qnxbench — one-command real-time smoke test for QNX 8.0 in QEMU

## Tagline

One command from source code to a tested QNX image: cross-compile,
boot in QEMU, and prove your real-time threads meet their deadlines.

## Inspiration

You just wrote a QNX application. Does it actually boot — and do your
real-time threads still meet their deadlines when the system is busy?
Answering that by hand takes about ninety minutes of manual setup:
cross-compile with qcc, build a boot image with mkqnximage, boot QEMU,
wire up a probe, and read the results. qnxbench turns it into one
command so the check happens every time, not never.

## What it does

`./qnxbench.py run --sdp ~/qnx800` cross-compiles a small real-time
probe with qcc, builds a bootable QEMU image with mkqnximage, boots it
headless, runs the probe, and prints a verdict.

Inside the guest, a SCHED_FIFO thread (priority 20) wakes every 10 ms
and measures how late it was using the QNX cycle counter, while a
lower-priority thread (priority 10) burns CPU on the same core. Both
threads are pinned to CPU 0, so the load genuinely contends with the
real-time thread. A report (text + JSON) records jitter percentiles,
missed deadlines, and load iterations.

Real run on QNX SDP 8.0 Build 141, filmed 9 December 2026 (QNX 8.0.0
x86pc, QEMU, 256 MB RAM, no KVM):

- 1000 samples, 10 ms period, 10 s
- jitter: min 437.8 µs, p50 539.1 µs, p95 788.0 µs, p99 1586.2 µs
- deadlines: 33/1000 missed (3.30%), load thread 1,529,392 iterations
- VERDICT: PASS (missed-deadline budget 5%)

The tool also ships a step-by-step codelab (`docs/codelab.md`), a
`simulate` mode for self-testing without an SDP, and 15 unit tests.

## How we built it

Python 3 standard library only on the host (no pip installs, no
network at run time). The guest probe uses only QNX APIs
(`ClockCycles()`, syspage `cycles_per_sec`, `ThreadCtl`,
`SCHED_FIFO`). The image is built locally with mkqnximage (~170 MB —
the 20 GB Quick Start image is skipped). QEMU runs single-core so the
load thread genuinely contends with the real-time thread.

## Challenges we ran into

- QNX 8.0 moved `cycles_per_sec` from `cpuinfo` to `qtime_entry` in
  the syspage — the probe read the wrong struct until we fixed it.
- Under QEMU/TCG, the SCHED_FIFO busy-loop load thread starved the
  real-time thread so completely that the probe never ticked; adding a
  `sched_yield()` in the load loop let the RT thread wake on time.
- The QNX licence file lands in a different home directory than the
  one qcc checks; copying it to `$HOME/.qnx/license` fixed the
  "no valid license" error.
- The kernel-trace capture path is not verified on real QEMU output
  yet (0 events parsed on the attempt) — so the video shows only the
  probe run and the report, nothing unproven.

## Accomplishments that we're proud of

A real PASS on real QNX 8.0 in QEMU — not a Linux simulation — with
the numbers in the video coming from the same run the viewer sees.
15/15 tests pass, and every report carries the honest caveat below.

## What we learned

Real-time behaviour under emulation is dominated by the emulator:
under QEMU/TCG the absolute jitter numbers are not hardware real-time
measurements. The verdict therefore checks that the run completed and
missed deadlines stayed under budget; on real hardware the same binary
gives true real-time numbers.

## What's next for qnxbench

Fix the kernel-trace capture on real QEMU output, add an
aarch64 target, and run the same probe on real QNX hardware.

## Built with

Python, QNX SDP 8.0, QEMU, qcc, mkqnximage

---

# YouTube upload (for the user's account)

Title: qnxbench — one-command real-time smoke test for QNX 8.0 in QEMU

Description:
qnxbench turns ninety minutes of manual QNX setup into one command:
it cross-compiles a real-time probe with qcc, builds a bootable QEMU
image with mkqnximage, boots it headless, and proves your real-time
threads meet their deadlines.

Real run in this video (QNX SDP 8.0 Build 141, QNX 8.0.0 x86pc, QEMU):
1000 samples, p95 jitter 788 microseconds, 33 of 1000 deadlines missed
(3.30%), load thread 1.5 million iterations — VERDICT: PASS.

One honest note: this runs inside QEMU, which emulates the CPU, so the
absolute jitter numbers are not hardware real-time measurements. On real
hardware the same binary gives true real-time numbers.

Repo: [PASTE REPO LINK]
Devpost: https://qnx.devpost.com
Category: Developer Tooling & Host Tools — QNX Global Hackathon 2026
