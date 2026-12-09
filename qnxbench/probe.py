"""Parse rtprobe console output (RTPROBE_* lines) into structured results.

The probe prints one RTPROBE_START line, one RTPROBE_SYS line, one
RTPROBE_TICK line per second, one RTPROBE_SUMMARY line and one
RTPROBE_DONE line. Anything else on the console (boot messages, shell
prompts) is ignored. A log is only trusted if it ends with
RTPROBE_DONE ok=1.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

START_RE = re.compile(
    r"^RTPROBE_START version=(?P<version>\d+) period_ms=(?P<period_ms>\d+)"
    r" duration_s=(?P<duration_s>\d+) rt_prio=(?P<rt_prio>\d+)"
    r" load_prio=(?P<load_prio>\d+) load=(?P<load>[01])$"
)
SYS_RE = re.compile(
    r"^RTPROBE_SYS sysname=(?P<sysname>\S+) release=(?P<release>\S+)"
    r" machine=(?P<machine>\S+) cycles_per_sec=(?P<cycles_per_sec>\d+)$"
)
TICK_RE = re.compile(
    r"^RTPROBE_TICK t=(?P<t>\d+) elapsed_s=(?P<elapsed_s>\d+)"
    r" samples=(?P<samples>\d+) jitter_us_min=(?P<jitter_us_min>-?[\d.]+)"
    r" jitter_us_max=(?P<jitter_us_max>-?[\d.]+)"
    r" jitter_us_mean=(?P<jitter_us_mean>-?[\d.]+)"
    r" missed=(?P<missed>\d+) load_iter=(?P<load_iter>\d+)$"
)
SUMMARY_RE = re.compile(
    r"^RTPROBE_SUMMARY samples=(?P<samples>\d+)"
    r" jitter_us_min=(?P<jitter_us_min>-?[\d.]+)"
    r" jitter_us_max=(?P<jitter_us_max>-?[\d.]+)"
    r" jitter_us_mean=(?P<jitter_us_mean>-?[\d.]+)"
    r" jitter_us_p50=(?P<jitter_us_p50>-?[\d.]+)"
    r" jitter_us_p95=(?P<jitter_us_p95>-?[\d.]+)"
    r" jitter_us_p99=(?P<jitter_us_p99>-?[\d.]+)"
    r" missed=(?P<missed>\d+) missed_pct=(?P<missed_pct>[\d.]+)"
    r" load_iter=(?P<load_iter>\d+)$"
)
DONE_RE = re.compile(r"^RTPROBE_DONE ok=(?P<ok>[01])$")


@dataclass
class ProbeSummary:
    samples: int
    jitter_us_min: float
    jitter_us_max: float
    jitter_us_mean: float
    jitter_us_p50: float
    jitter_us_p95: float
    jitter_us_p99: float
    missed: int
    missed_pct: float
    load_iter: int


@dataclass
class ProbeResult:
    start: dict = field(default_factory=dict)
    sys: dict = field(default_factory=dict)
    ticks: list = field(default_factory=list)
    summary: ProbeSummary | None = None
    done: bool = False
    errors: list = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return self.done and self.summary is not None


def _num(value: str):
    """Convert a field to int/float when it looks numeric, else keep it."""
    try:
        return int(value)
    except ValueError:
        try:
            return float(value)
        except ValueError:
            return value


def parse_log(text: str) -> ProbeResult:
    """Parse console text and return the structured probe result."""
    result = ProbeResult()
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = START_RE.match(line)
        if m:
            result.start = {k: _num(v) for k, v in m.groupdict().items()}
            continue
        m = SYS_RE.match(line)
        if m:
            result.sys = {k: _num(v) for k, v in m.groupdict().items()}
            continue
        m = TICK_RE.match(line)
        if m:
            result.ticks.append({k: _num(v) for k, v in m.groupdict().items()})
            continue
        m = SUMMARY_RE.match(line)
        if m:
            d = {k: _num(v) for k, v in m.groupdict().items()}
            result.summary = ProbeSummary(**d)
            continue
        m = DONE_RE.match(line)
        if m:
            result.done = m.group("ok") == "1"
            continue
        # Anything else is console noise (boot messages, prompts, ...).
    if not result.start:
        result.errors.append("no RTPROBE_START line found")
    if result.summary is None:
        result.errors.append("no RTPROBE_SUMMARY line found")
    if not result.done:
        result.errors.append("no RTPROBE_DONE ok=1 line found")
    return result


def verdict(result: ProbeResult, max_missed_pct: float = 5.0) -> tuple[bool, list]:
    """Decide PASS/FAIL for a smoke test.

    PASS needs: a complete run (DONE ok=1 + summary), at least one
    sample, and missed deadlines at or under `max_missed_pct` percent.
    Under QEMU/TCG the absolute jitter numbers are not real-time
    measurements, so the verdict is about the run completing and the
    RT thread meeting its deadlines — not about a specific microsecond
    budget.
    """
    reasons = []
    if not result.complete:
        reasons.append("probe run did not complete: " + "; ".join(result.errors))
        return False, reasons
    summary = result.summary
    if summary.samples <= 0:
        reasons.append("probe produced no samples")
        return False, reasons
    if summary.missed_pct > max_missed_pct:
        reasons.append(
            f"missed deadlines {summary.missed_pct:.2f}% "
            f"exceeds {max_missed_pct:.1f}% budget"
        )
        return False, reasons
    reasons.append(
        f"{summary.samples} samples, p95 jitter "
        f"{summary.jitter_us_p95:.1f} us, missed {summary.missed_pct:.2f}%"
    )
    return True, reasons
