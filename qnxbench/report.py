"""Render qnxbench results as human-readable text and JSON."""

from __future__ import annotations

import json

from .probe import ProbeResult


def render_text(result: ProbeResult, passed: bool, reasons: list,
                target: str = "QNX 8.0 (QEMU x86_64)") -> str:
    lines = []
    lines.append("qnxbench — real-time smoke test")
    lines.append(f"target: {target}")
    if result.sys:
        lines.append(
            "guest: {sysname} {release} {machine} "
            "cycles_per_sec={cycles_per_sec}".format(**result.sys)
        )
    if result.start:
        lines.append(
            "probe: {period_ms} ms period, {duration_s} s, "
            "rt_prio={rt_prio} vs load_prio={load_prio}, "
            "load={load}".format(**result.start)
        )
    lines.append("")
    if result.summary is None:
        lines.append("VERDICT: FAIL — no probe summary captured")
        for e in result.errors:
            lines.append(f"  - {e}")
        return "\n".join(lines) + "\n"
    s = result.summary
    lines.append("jitter (us, wake-up lateness of the RT thread):")
    lines.append(f"  min  {s.jitter_us_min:10.1f}")
    lines.append(f"  mean {s.jitter_us_mean:10.1f}")
    lines.append(f"  p50  {s.jitter_us_p50:10.1f}")
    lines.append(f"  p95  {s.jitter_us_p95:10.1f}")
    lines.append(f"  p99  {s.jitter_us_p99:10.1f}")
    lines.append(f"  max  {s.jitter_us_max:10.1f}")
    lines.append(f"deadlines: {s.missed}/{s.samples} missed "
                 f"({s.missed_pct:.2f}%), load iterations {s.load_iter}")
    lines.append("")
    lines.append(f"VERDICT: {'PASS' if passed else 'FAIL'}")
    for r in reasons:
        lines.append(f"  - {r}")
    lines.append("")
    lines.append("Note: under QEMU/TCG the absolute jitter numbers are not")
    lines.append("real-time measurements. The verdict checks that the run")
    lines.append("completed and the RT thread met its deadlines; on real")
    lines.append("hardware the same binary gives true RT numbers.")
    return "\n".join(lines) + "\n"


def render_json(result: ProbeResult, passed: bool, reasons: list,
                target: str = "QNX 8.0 (QEMU x86_64)") -> str:
    data = {
        "tool": "qnxbench",
        "target": target,
        "verdict": "PASS" if passed else "FAIL",
        "reasons": reasons,
        "start": result.start,
        "sys": result.sys,
        "ticks": result.ticks,
        "summary": (
            None
            if result.summary is None
            else {
                "samples": result.summary.samples,
                "jitter_us_min": result.summary.jitter_us_min,
                "jitter_us_max": result.summary.jitter_us_max,
                "jitter_us_mean": result.summary.jitter_us_mean,
                "jitter_us_p50": result.summary.jitter_us_p50,
                "jitter_us_p95": result.summary.jitter_us_p95,
                "jitter_us_p99": result.summary.jitter_us_p99,
                "missed": result.summary.missed,
                "missed_pct": result.summary.missed_pct,
                "load_iter": result.summary.load_iter,
            }
        ),
        "done": result.done,
        "errors": result.errors,
    }
    return json.dumps(data, indent=2) + "\n"
