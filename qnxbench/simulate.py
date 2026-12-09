"""Simulated QNX target for end-to-end self-tests (no SDP needed).

`simulate_run` pretends to be a QNX guest: it writes boot lines plus
realistic rtprobe output into the serial log over a few seconds, so the
same polling/parsing/reporting code used by `qnxbench run` is exercised
without QEMU or an SDP. The report is always labelled SIMULATED — it
tests the host tool, not QNX.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

BOOT_PREAMBLE = """\
QNX 8.0.0 (simulated guest — host tool self-test, not a real QNX boot)
Starting kernel...
Starting sshd
# """

FIXTURE_NAME = "rtprobe-sample.log"


def _writer(serial_log: Path, fixture_text: str, chunk_delay: float,
            stop: threading.Event):
    with open(serial_log, "a") as f:
        f.write(BOOT_PREAMBLE)
        f.flush()
        time.sleep(0.5)
        for line in fixture_text.splitlines(keepends=True):
            if stop.is_set():
                return
            f.write(line)
            f.flush()
            time.sleep(chunk_delay)


def simulate_run(serial_log: Path, marker: str, fixture_text: str,
                 timeout_s: int = 60, chunk_delay: float = 0.05) -> tuple[str, bool]:
    """Write fixture output to the serial log, wait for `marker`.

    Returns (console_text, timed_out), mirroring qemu.run_qemu.
    """
    if serial_log.exists():
        serial_log.unlink()
    serial_log.parent.mkdir(parents=True, exist_ok=True)
    stop = threading.Event()
    t = threading.Thread(target=_writer,
                         args=(serial_log, fixture_text, chunk_delay, stop),
                         daemon=True)
    t.start()
    timed_out = False
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if serial_log.exists() and marker in serial_log.read_text(errors="replace"):
            break
        time.sleep(0.2)
    else:
        timed_out = True
    stop.set()
    t.join(timeout=5)
    text = serial_log.read_text(errors="replace") if serial_log.exists() else ""
    return text, timed_out
