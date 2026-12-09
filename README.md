# qnxbench — one-command real-time smoke test for QNX 8.0 in QEMU

**QNX Global Hackathon 2026 · Category: Developer Tooling & Host Tools**
· also targeting: Best use of QNX-specific Technologies · Best Codelab / Tutorial

You just wrote a QNX application. Does it actually boot, and do your
real-time threads still meet their deadlines when the system is busy?
Today that takes ~90 minutes of manual setup: install the SDP, build an
image, boot QEMU, copy the binary over, run it, and squint at the
output. `qnxbench` turns it into one command:

```sh
./qnxbench.py run --sdp ~/qnx800
```

It cross-compiles a small real-time probe with `qcc`, builds a bootable
QEMU image with `mkqnximage`, boots it headless, runs the probe, and
prints a PASS/FAIL report with jitter statistics:

```
jitter (us, wake-up lateness of the RT thread):
  min       434.1
  mean      581.7
  p50       510.7
  p95       651.7
  p99      1990.0
  max     12148.6
deadlines: 29/1000 missed (2.90%), load iterations 1571749

VERDICT: PASS
  - 1000 samples, p95 jitter 651.7 us, missed 2.90%
```

(The numbers above are from a real run: QNX SDP 8.0 Build 141,
guest QNX 8.0.0 x86pc in QEMU, 10 ms period, 10 s, RT prio 20 vs
load prio 10, 256 MB RAM, no KVM — run 2026-12-08. Under QEMU/TCG
the absolute jitter numbers are not real-time measurements; see
"What the numbers mean".)

## How it works

```
host (Linux)                          QEMU guest (QNX 8.0, x86_64)
┌─────────────────────┐               ┌──────────────────────────────┐
│ qnxbench run        │               │ mkqnximage-built IFS image   │
│  ├─ qcc rtprobe.c ──┼──────────────▶│  /system/bin/rtprobe         │
│  ├─ mkqnximage      │  (snippets)   │   ├─ SCHED_FIFO prio 20      │
│  ├─ boot QEMU ──────┼──────────────▶│   │  periodic 10 ms thread   │
│  │  (serial console)│               │   │  ClockCycles() timestamps│
│  └─ parse + report ◀┼───────────────│   └─ load thread, prio 10    │
└─────────────────────┘               └──────────────────────────────┘
```

* **Target: `target/rtprobe.c`.** A high-priority `SCHED_FIFO` thread
  wakes every 10 ms and measures how late it was, using the QNX cycle
  counter (`ClockCycles()`). A lower-priority thread burns CPU at the
  same time, and both threads are pinned to CPU 0 (`ThreadCtl`
  `_NTO_TCTL_RUNMASK`) so the load genuinely contends with the
  real-time thread. Output is `RTPROBE_*` lines on the serial console.
* **Host: `qnxbench/` (Python 3, stdlib only).** Builds the probe,
  builds the image (snippets in `qemu/snippets/` add the binary and
  auto-run it at boot), boots QEMU headless with the serial console
  going to a file, waits for `RTPROBE_DONE`, parses the output and
  renders a text + JSON report.
* **`qnxbench trace`.** Same run, but also captures a kernel trace
  (`tracelogger -w`, `traceprinter`) and prints a per-thread summary:
  state counts, time in `THRUNNING`, longest `THREADY` wait.

## Prerequisites

* **QNX SDP 8.0** — free for non-commercial use via [QNX
  Everywhere](https://qnx.software/en/developers/get-started/qnx-everywhere).
  You need a myQNX account: request the license at
  <https://www.qnx.com/getqnx>, accept **and deploy** it in myQNX,
  then install the SDP with the QNX Software Center into `~/qnx800`.
  `qnxbench` only needs `qcc`, `mkqnximage` and `traceprinter`.
  (Skip the 20 GB Quick Start QEMU image package — `qnxbench` builds
  its own ~170 MB image.)
* **QEMU** — `sudo apt install -y qemu-system-x86` (Ubuntu 24.04).
  No KVM is needed; TCG software emulation works, just slower.
* **Python 3.10+** (stdlib only) and a C compiler for the host check.
* About 7 GB free disk for the SDP, ~500 MB RAM free for the guest
  (pass `--ram 256` on small VMs).

## Quickstart

```sh
./qnxbench.py check                 # verify SDP, toolchain, QEMU
./qnxbench.py simulate              # self-test, no SDP needed
./qnxbench.py run --sdp ~/qnx800   # full pipeline (needs SDP + QEMU)
./qnxbench.py run --sdp ~/qnx800 --ram 256 --out ./report
./qnxbench.py trace --sdp ~/qnx800 # run + kernel trace analysis
```

The target probe can also be built and checked on its own:

```sh
cd target
source ~/qnx800/qnxsdp-env.sh
make -f Makefile.qnx qnx        # qcc cross-compile for QNX 8.0
make -f Makefile.qnx host-check # syntax check on Linux (stub headers)
make -f Makefile.qnx host-run   # run the probe natively on Linux
```

## What the numbers mean

The probe measures wake-up jitter: how late a periodic `SCHED_FIFO`
thread wakes, in microseconds. A deadline counts as missed if the
thread is more than 1 ms late (`-m` changes this). The verdict is
**PASS** when the run completes and missed deadlines stay under 5%
(`--max-missed-pct` changes this).

**Under QEMU/TCG the absolute jitter numbers are not real-time
measurements** — QEMU emulates the CPU in software, so use them to
check that the run works and the RT thread behaves, not as a
performance claim. On real hardware the same binary gives true
real-time numbers. `qnxbench` says this in every report so nobody
has to guess.

## Evidence of QNX use (for reviewers)

* `target/rtprobe.c` uses QNX APIs: `ClockCycles()`,
  `SYSPAGE_ENTRY(qtime)->cycles_per_sec`,
  `ThreadCtl(_NTO_TCTL_RUNMASK)`, `SCHED_FIFO` priorities.
* `qemu/snippets/` are `mkqnximage` snippets; the image is built by
  the SDP's `mkqnximage` and booted with the SDP's `qcc`-built
  binary.
* `qnxbench trace` uses `tracelogger`/`traceprinter` (QNX kernel
  trace, wide mode).
* `docs/codelab.md` walks through the whole flow step by step.

## Layout

```
qnxbench.py            entry point (no install needed)
qnxbench/              host tool (Python, stdlib only)
  cli.py               check / run / trace / simulate
  env.py               SDP + tool detection
  build.py             qcc + mkqnximage
  qemu.py              headless QEMU + serial capture
  probe.py             RTPROBE_* parser + verdict
  trace.py             traceprinter parser + summary
  report.py            text + JSON reports
  simulate.py          mock target for self-tests
target/rtprobe.c       QNX 8.0 real-time probe
target/host-stubs/     stub QNX headers, host syntax check only
qemu/snippets/         mkqnximage snippets (binary + autostart)
qemu/run-qemu.sh       interactive QEMU launch (reference)
tests/                 python3 -m unittest discover -s tests
fixtures/              sample probe + trace output
docs/codelab.md        step-by-step tutorial (codelab entry)
docs/demo-video-script.md   <3 min demo video plan
```

## License

MIT — see [LICENSE](LICENSE).
