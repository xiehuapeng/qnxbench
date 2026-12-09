"""Boot a QNX image in QEMU (headless) and capture the serial console.

The launch line follows the QNX SDP 8.0 Quick Start Guide and the
community-tested flow for QEMU without KVM: the IFS kernel is loaded
directly (-kernel) and the disk image supplies /data. Networking is
left out on purpose — qnxbench only needs the serial console, so there
is no bridge or port-forwarding setup to get wrong.

QEMU runs without KVM here (software emulation, TCG), so absolute
timings are not real-time measurements; see the note in report.py.
"""

from __future__ import annotations

import os
import signal
import subprocess
import time
from pathlib import Path

DEFAULT_RAM_MB = 512
DEFAULT_TIMEOUT_S = 240


def qemu_cmd(image_dir: Path, serial_log: Path, ram_mb: int = DEFAULT_RAM_MB,
             smp: int = 1, extra_args: list | None = None) -> list:
    """Build the qemu-system-x86_64 command line for a QNX image."""
    output = image_dir / "output"
    cmd = [
        "qemu-system-x86_64",
        "-smp", str(smp),
        "--cpu", "max",
        "-m", f"{ram_mb}M",
        "-drive", f"file={output / 'disk-qemu.vmdk'},if=ide,id=drv0",
        "-pidfile", str(output / "qemu.pid"),
        "-nographic",
        "-kernel", str(output / "ifs.bin"),
        "-serial", f"file:{serial_log}",
        "-monitor", "none",
        "-display", "none",
        "-object", "rng-random,filename=/dev/urandom,id=rng0",
        "-device", "virtio-rng-pci,rng=rng0",
    ]
    if extra_args:
        cmd.extend(extra_args)
    return cmd


def run_qemu(image_dir: Path, serial_log: Path, marker: str,
             ram_mb: int = DEFAULT_RAM_MB, smp: int = 1,
             timeout_s: int = DEFAULT_TIMEOUT_S,
             qemu_log: Path | None = None) -> tuple[str, bool]:
    """Boot the image, wait for `marker` in the serial log, stop QEMU.

    Returns (console_text, timed_out). The console text is whatever the
    guest printed to the serial port. QEMU is always stopped before
    returning.
    """
    serial_log.parent.mkdir(parents=True, exist_ok=True)
    if serial_log.exists():
        serial_log.unlink()
    cmd = qemu_cmd(image_dir, serial_log, ram_mb=ram_mb, smp=smp)
    err = open(qemu_log, "wb") if qemu_log else subprocess.DEVNULL
    proc = subprocess.Popen(cmd, stdout=err, stderr=err)
    timed_out = False
    try:
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            if proc.poll() is not None:
                break
            if serial_log.exists():
                text = serial_log.read_text(errors="replace")
                if marker in text:
                    break
            time.sleep(0.5)
        else:
            timed_out = True
    finally:
        if proc.poll() is None:
            proc.send_signal(signal.SIGTERM)
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
        if isinstance(err, object) and err is not subprocess.DEVNULL:
            err.close()
    text = serial_log.read_text(errors="replace") if serial_log.exists() else ""
    return text, timed_out


def free_ram_mb() -> int:
    """Available host RAM in MB (from /proc/meminfo)."""
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) // 1024
    except OSError:
        pass
    return 0


def has_kvm() -> bool:
    return os.path.exists("/dev/kvm")
