"""Parse traceprinter text output (QNX kernel trace, wide mode).

Real format (from a QNX 8.0 trace, see docs/codelab.md step 7):
  TRACE_CYCLES_PER_SEC:: 2648529944
  TRACE_TRACELOGGER_ARGS:: tracelogger -w -s 3 -f /tmp/test.kev
  t:0x128a4c0787 CPU:01 THREAD          :THSEM     pid:725013 tid:4 priority:10 policy:2
  t:0x128a920384 CPU:00 THREAD          :THREADY   pid:725013 tid:4 priority:10 policy:2
  t:0x128acf8778 CPU:01 THREAD          :THRUNNING pid:725013 tid:4 priority:10 policy:2

Thread names come from multi-line PROCCREATE_NAME / PROCTHREAD_NAME
events. The parser is deliberately lenient: it counts what it can
recognise (per-thread state counts, time in THRUNNING, longest
THREADY wait) and reports how many lines it could not parse.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

CYCLES_RE = re.compile(r"^\s*TRACE_CYCLES_PER_SEC::\s*(\d+)\s*$")
EVENT_RE = re.compile(
    r"^t:0x(?P<t>[0-9a-fA-F]+)\s+CPU:(?P<cpu>\d+)\s+"
    r"(?P<class>\S+)\s+:(?P<event>[A-Z_]+)\s+"
    r"pid:(?P<pid>\d+)\s+tid:(?P<tid>\d+)"
    r"(?:\s+priority:(?P<priority>\d+))?"
    r"(?:\s+policy:(?P<policy>\d+))?"
)
NAME_RE = re.compile(r"^\s*name:\s*(?P<name>\S+)\s*$")
PID_RE = re.compile(r"^\s*pid:(?P<pid>\d+)\s*$")


@dataclass
class ThreadStats:
    pid: int
    tid: int
    name: str = ""
    priority: int | None = None
    policy: int | None = None
    states: dict = field(default_factory=dict)
    running_us: float = 0.0
    ready_wait_us_max: float = 0.0
    events: int = 0


@dataclass
class TraceResult:
    cycles_per_sec: int | None = None
    threads: dict = field(default_factory=dict)  # (pid, tid) -> ThreadStats
    total_events: int = 0
    unparsed_lines: int = 0
    errors: list = field(default_factory=list)


def parse_trace(text: str) -> TraceResult:
    result = TraceResult()
    # First pass: header + events. Names are resolved in a second pass
    # because a PROCTHREAD_NAME block can appear after the events.
    last_pid: int | None = None
    pending_name: str | None = None
    # Track per-thread last THREADY timestamp to measure ready waits.
    last_ready: dict = {}
    last_running_start: dict = {}

    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        m = CYCLES_RE.match(line)
        if m:
            result.cycles_per_sec = int(m.group(1))
            continue
        m = EVENT_RE.match(line)
        if m:
            d = m.groupdict()
            key = (int(d["pid"]), int(d["tid"]))
            ts = int(d["t"], 16)
            st = result.threads.get(key)
            if st is None:
                st = ThreadStats(pid=key[0], tid=key[1])
                result.threads[key] = st
            st.events += 1
            result.total_events += 1
            event = d["event"]
            st.states[event] = st.states.get(event, 0) + 1
            if d["priority"] is not None:
                st.priority = int(d["priority"])
            if d["policy"] is not None:
                st.policy = int(d["policy"])
            if result.cycles_per_sec:
                cps = result.cycles_per_sec
                if event == "THREADY":
                    last_ready[key] = ts
                elif event == "THRUNNING":
                    if key in last_ready:
                        wait_us = (ts - last_ready[key]) * 1.0e6 / cps
                        if wait_us > st.ready_wait_us_max:
                            st.ready_wait_us_max = wait_us
                        del last_ready[key]
                    last_running_start[key] = ts
                else:
                    if key in last_running_start:
                        run_us = (ts - last_running_start[key]) * 1.0e6 / cps
                        if run_us > 0:
                            st.running_us += run_us
                        del last_running_start[key]
            continue
        m = PID_RE.match(line)
        if m:
            last_pid = int(m.group(1))
            continue
        m = NAME_RE.match(line)
        if m and last_pid is not None:
            pending_name = m.group("name")
            for (pid, _tid), st in result.threads.items():
                if pid == last_pid and not st.name:
                    st.name = pending_name
            continue
        result.unparsed_lines += 1

    if result.cycles_per_sec is None:
        result.errors.append("no TRACE_CYCLES_PER_SEC header found")
    if result.total_events == 0:
        result.errors.append("no trace events parsed")
    return result


def render_text(result: TraceResult) -> str:
    lines = ["qnxbench — kernel trace summary"]
    if result.cycles_per_sec:
        lines.append(f"cycles_per_sec: {result.cycles_per_sec}")
    lines.append(f"events parsed: {result.total_events} "
                 f"({result.unparsed_lines} lines unparsed)")
    lines.append("")
    if not result.threads:
        lines.append("no threads found in trace")
        for e in result.errors:
            lines.append(f"  - {e}")
        return "\n".join(lines) + "\n"
    lines.append("per-thread (top 10 by event count):")
    ordered = sorted(result.threads.values(),
                     key=lambda s: -s.events)[:10]
    for st in ordered:
        name = st.name or f"pid {st.pid} tid {st.tid}"
        states = ", ".join(f"{k}={v}" for k, v in
                           sorted(st.states.items(), key=lambda kv: -kv[1])[:4])
        lines.append(
            f"  {name} (prio {st.priority}, policy {st.policy}): "
            f"{st.events} events, running {st.running_us:.1f} us, "
            f"max ready-wait {st.ready_wait_us_max:.1f} us [{states}]"
        )
    lines.append("")
    lines.append("Note: under QEMU/TCG these timings are practice numbers,")
    lines.append("not measurements. On real hardware they are real.")
    return "\n".join(lines) + "\n"
