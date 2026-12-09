# Codelab: from zero to a tested QNX 8.0 image in one command

**Goal:** install QNX SDP 8.0, boot it in QEMU, and prove a real-time
thread meets its deadlines — with `qnxbench`, in about 90 minutes,
most of it download time. No target hardware needed.

**You need:** a Linux machine (Ubuntu 24.04 shown here), ~7 GB free
disk, a free myQNX account, and this repository.

> Status note: steps 1–3 follow the QNX docs and a community tutorial
> that replayed steps 4–7 on fresh images on 2026-11-09; the `qnxbench`
> commands in steps 4–8 are this project's own design, validated on
> Linux up to the point where the SDP is required (see PROGRESS.md).
> Steps that need the SDP are marked **[needs SDP]**.

---

## Step 1 — Get a free QNX license (10 min) **[needs myQNX account]**

1. Go to <https://www.qnx.com/getqnx> and request the free
   non-commercial license (QNX Everywhere). You need a myQNX account.
2. In myQNX, **accept** the license **and deploy** it to your account.
   Accepting alone is not enough — the installer in step 2 will not
   see the license until it is deployed.

**You should see:** the license listed in myQNX as deployed.

## Step 2 — Install QNX SDP 8.0 (30 min, mostly download)

1. Sign in at qnx.com and download the **QNX Software Center**
   installer for **Linux Hosts** (`qnx-setup-*-linux.run`, ~104 MB).
2. Run it as your normal user (no `sudo`):
   ```sh
   chmod +x qnx-setup-*-linux.run
   ./qnx-setup-*-linux.run
   ```
3. In the Software Center, install **QNX SDP 8.0** into `~/qnx800`.
   The installer lists it at about 6.4 GB; it takes ~3.5 GB on disk.
   **Skip the 20 GB Quick Start QEMU image package** — step 4 builds
   a ~170 MB image locally instead.

Check the install — you will run this `source` line in every terminal
that uses the QNX tools:

```sh
source ~/qnx800/qnxsdp-env.sh
which qcc mkqnximage traceprinter
```

**You should see** three paths under `~/qnx800/host/...`.

## Step 3 — Install QEMU (5 min)

```sh
sudo apt install -y qemu-system-x86
qemu-system-x86_64 --version
```

No KVM is needed. Without it QEMU emulates the CPU in software
(TCG) — slower, and timings are practice numbers, not measurements
(see step 7).

## Step 4 — Check the environment

```sh
./qnxbench.py check
```

**You should see:**

```
SDP:        /home/<you>/qnx800
qcc:        .../host/linux/x86_64/usr/bin/qcc
mkqnximage: .../host/common/bin/mkqnximage
traceprinter: .../host/linux/x86_64/usr/bin/traceprinter
qemu:       /usr/bin/qemu-system-x86_64
KVM:        no (TCG emulation)
host RAM available: ... MB
ready.
```

If anything says NOT FOUND, the message tells you how to fix it.

## Step 5 — Understand what will run on the target

Open `target/rtprobe.c`. Two threads, both pinned to CPU 0:

* **RT thread** (`SCHED_FIFO`, priority 20): wakes every 10 ms and
  measures how late it was, using the QNX cycle counter
  (`ClockCycles()`). The cycle rate comes from the syspage
  (`SYSPAGE_ENTRY(cpuinfo)->cycles_per_sec`), so the measurement is
  exact on the target.
* **Load thread** (`SCHED_FIFO`, priority 10): burns CPU with integer
  math, so the RT thread has to pre-empt it to meet its deadlines.

Pinning both to CPU 0 (`ThreadCtl(_NTO_TCTL_RUNMASK)`) is deliberate:
on a multi-core guest the load thread could otherwise run on another
core and never contend with the RT thread — and then the test would
prove nothing.

## Step 6 — Run the smoke test (5 min)

```sh
./qnxbench.py run --sdp ~/qnx800 --out ./report
```

What happens, in order:

1. `qcc -Vgcc_ntox86_64 -O2 -Wall -Wextra` cross-compiles
   `target/rtprobe.c` for QNX 8.0 x86_64.
2. `mkqnximage --type=qemu --arch=x86_64 --build` builds a bootable
   QEMU image in a fresh work dir. Two snippets are added
   (`qemu/snippets/`): `system_files.custom` copies the rtprobe
   binary into the image, `post_start.custom` runs it at boot.
   The image is rebuilt with the snippets in.
3. QEMU boots the image headless (`-nographic`, serial console to a
   file, 512 MB RAM, 1 CPU — pass `--ram 256` on small VMs).
   Boot takes under a minute.
4. `rtprobe` runs for 10 s at boot, printing one `RTPROBE_TICK`
   line per second and a final `RTPROBE_SUMMARY` line.
5. `qnxbench` parses the console log and prints the report.

**You should see** something like:

```
jitter (us, wake-up lateness of the RT thread):
  min     -12.4
  mean      8.3
  p50       6.1
  p95      42.0
  p99     210.5
  max     890.2
deadlines: 0/1000 missed (0.00%), load iterations 5120031

VERDICT: PASS
```

(The exact numbers depend on your machine. Under TCG they are
practice numbers — see step 7.)

The full text report is in `./report/report.txt`, the machine-readable
one in `./report/report.json`.

## Step 7 — Read the numbers honestly

The verdict is **PASS** when the run completes and missed deadlines
stay under 5% (`--max-missed-pct` changes this). It checks that the
system works, not that your code hits a microsecond budget.

Why the caution: QEMU without KVM emulates the CPU in software, so
wake-up latencies include emulation overhead. Use the QEMU numbers to
check that the run works and the RT thread behaves. On real hardware
the same binary gives true real-time numbers — that is the point of
measuring with `ClockCycles()` instead of `gettimeofday()`.

Try it both ways to see the difference:

```sh
./qnxbench.py run --sdp ~/qnx800 --out ./report-no-load
# then edit qemu/snippets/post_start.custom to add --no-load,
# rebuild, and compare: the load thread is what makes the test hard.
```

## Step 8 — Capture a kernel trace (10 min, optional)

```sh
./qnxbench.py trace --sdp ~/qnx800
```

This boots the same image, but the boot script also runs
`tracelogger -w -s 8 -f /tmp/trace.kev` while rtprobe runs, then
prints the decoded trace (`traceprinter`) to the console. `qnxbench`
parses it and prints a per-thread summary: state counts, time in
`THRUNNING`, and the longest `THREADY` wait (how long a thread sat
ready before it got a CPU).

Trace lines look like this (timestamps are CPU cycles; divide by
`TRACE_CYCLES_PER_SEC` to get time):

```
t:0x128a4c0787 CPU:01 THREAD          :THSEM     pid:725013 tid:4 priority:10 policy:2
t:0x128a920384 CPU:00 THREAD          :THREADY   pid:725013 tid:4 priority:10 policy:2
t:0x128acf8778 CPU:01 THREAD          :THRUNNING pid:725013 tid:4 priority:10 policy:2
```

`policy:1` is `SCHED_FIFO`, `policy:2` is `SCHED_RR`. The thread
above blocked on a semaphore, became ready, then got a CPU — the gap
between the last two lines is how long it waited for a CPU.

## Step 9 — Make it yours

* Change the period or duration: edit `qemu/snippets/post_start.custom`
  (`rtprobe -p 5 -d 30` for a 5 ms period, 30 s run) and re-run.
* Add your own binary: copy it into the image with another line in
  `system_files.custom` and call it from `post_start.custom`.
* Put `qnxbench run` in CI: it exits 0 on PASS and 1 on FAIL, and
  `--out` writes `report.json` for your pipeline to consume.

## Troubleshooting

* **`QNX SDP 8.0 not found`** — run `source ~/qnx800/qnxsdp-env.sh`
  first, or pass `--sdp ~/qnx800`. The SDP must be the 8.0 one;
  7.x toolchains use different target names.
* **`qemu-system-x86_64: command not found`** — step 3 didn't
  complete; `sudo apt install -y qemu-system-x86`.
* **Timed out waiting for RTPROBE_DONE** — the console log is in the
  work dir (`console.log`). Check whether the image booted at all
  (look for the `#` prompt) and whether rtprobe printed anything.
  On a slow machine, raise `--timeout`.
* **`mkqnximage needs an empty directory`** — the work dir already
  has files; pass `--force` to wipe it, or use a fresh `--work` dir.
* **The license doesn't show up in the installer** — go back to
  step 1 and check you both accepted **and deployed** it.
* **Host has little free RAM** — pass `--ram 256`. The QNX guest
  boots fine in 256 MB for this image.

## References

* QNX SDP 8.0 Quick Start Guide (QNX docs): getting the QSTI
  running on QEMU, `mkqnximage --run`.
* "Run QNX 8.0 on Windows with WSL2 and capture your first kernel
  trace" (dev.to, 2026-11-11): the flow this codelab's steps 1–3
  and the SSH/trace setup are adapted from; steps 4–7 of that
  tutorial were replayed on fresh images on 2026-11-09.
* QNX Global Hackathon rules: <https://qnx.devpost.com/rules>
