# Demo video script — qnxbench (< 3 minutes)

**Status: FILMED 2026-12-09 — `video/qnxbench-demo.mp4`, 1 min 28 s,
1920x1080, H.264 + AAC, English narration. Rendered from the real run
below with `video/render.py`; frames spot-checked (title, command,
TICK lines, report, VERDICT: PASS). Remaining: upload to public
YouTube from the user's account, then paste the link into
`docs/devpost-draft.md`.**

**Format:** screen recording, no face cam. Narration in English.
Terminal font large enough to read at 1080p. Total target: 2:30.

## Shot list

### 0:00–0:15 — The problem (terminal + voiceover)
Show a plain terminal. Narration:
> "You just wrote a QNX application. Does it actually boot — and do
> your real-time threads still meet their deadlines when the system
> is busy? Today that takes about ninety minutes of manual setup."

On screen: type nothing; show the README's "How it works" diagram
in a text editor, or just the terminal prompt.

### 0:15–0:45 — One command (live)
Run, in one terminal:
```sh
./qnxbench.py run --sdp ~/qnx800 --out ./report
```
Narration:
> "qnxbench turns it into one command. It cross-compiles a small
> real-time probe with qcc, builds a bootable QEMU image with
> mkqnximage, boots it headless, and runs the probe."

On screen: the build lines scroll by (`built rtprobe`, `built QEMU
image`, `booting QEMU`). Cut the waiting: jump-cut from "booting"
to the first TICK lines.

### 0:45–1:30 — The probe, live (console log)
Show the console log / report as it appears (real run, 2026-12-09 —
the filming run, video-run/report.json):
```
RTPROBE_TICK t=1 ... jitter_us_mean=596.9 missed=3 load_iter=154101
...
RTPROBE_TICK t=10 ... jitter_us_mean=592.4 missed=33 load_iter=1529391
RTPROBE_SUMMARY samples=1000 ... missed=33 missed_pct=3.30
RTPROBE_DONE ok=1
```
Narration:
> "Inside the guest, a high-priority thread wakes every ten
> milliseconds and measures how late it was, using the QNX cycle
> counter — while a lower-priority thread burns CPU on the same core.
> Both threads are pinned to CPU zero, so the load genuinely contends
> with the real-time thread."

### 1:30–2:00 — The report (report.txt)
Show the rendered report (real run, 2026-12-09 — QNX SDP 8.0 Build 141,
guest QNX 8.0.0 x86pc, 10 ms period, 10 s, RT prio 20 vs load prio 10):
```
jitter (us): min 437.8, p50 539.1, p95 788.0, p99 1586.2, max 5076.0
deadlines: 33/1000 missed (3.30%), load iterations 1529392
VERDICT: PASS
```
Narration:
> "The verdict is PASS when the run completes and missed deadlines
> stay under five percent — this run missed 3.30 percent, with p95
> jitter of 788 microseconds, while the load thread ran 1.53 million
> iterations on the same core. And one honest note: this is a real
> run inside QEMU, but QEMU emulates the CPU, so the absolute jitter
> numbers are not hardware real-time measurements. On real hardware
> the same binary gives true real-time numbers."

### 2:00–2:25 — The trace (DROPPED)
The trace shot was in the plan as optional. It was dropped in the
filmed cut: the `qnxbench trace` capture parsed 0 events on real QEMU
output (see PROGRESS.md, 2026-12-09), so there is no honest trace
footage to show. Do not re-add until the capture is fixed and
re-verified.

### 2:25–2:35 — Close
Show the repo URL on screen. Narration:
> "qnxbench. One command from source code to a tested QNX image.
> Links are in the description."

## Filming notes
* Record the terminal at 1080p; use `script` or your terminal's
  recording, then cut the waits (boot + 10 s probe run) in editing.
  The real run takes ~45 s end to end — no need to record the
  `simulate` run for timing any more; film the real run.
* No music, no third-party trademarks in frame. Keep the repo URL
  and the Devpost project URL in the video description.
* The user will narrate/film the final cut if needed — this script
  is the shot plan, not the finished video.
* Numbers updated 2026-12-09 to the filming run (was: Dec 8 run,
  0/1000 missed placeholder, then p95 651.7 us / 2.90%). Trace shot
  dropped — capture unverified on real QEMU output.

## Demo video — FILMED 2026-12-09 (~08:40 Beijing)

- `video/qnxbench-demo.mp4`: 1 min 28 s, 1920x1080, H.264 + AAC,
  English narration, 2.4 MB. Built by `video/render.py` from the
  filming run's real outputs (run.typescript, video-run/report.json
  TICK lines, video-run/report.txt); frames spot-checked at 6
  timestamps incl. VERDICT: PASS in green.
- Narration segments in `video/narration-s1..s5.mp3`; the trace shot
  was dropped (see trace note above).
- Devpost draft ready: `docs/devpost-draft.md` (paste-ready except
  the repo + YouTube links).
- Still needs the user's accounts: (1) create an empty public repo,
  send the link, Muse pushes; (2) upload the mp4 to public YouTube;
  (3) Devpost submission with the draft. Deadline Dec 16, 03:00
  Beijing.
