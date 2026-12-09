"""Detect the QNX SDP 8.0 installation and the tools qnxbench needs.

The SDP is found in this order:
  1. --sdp PATH on the command line / QNXBENCH_SDP env var
  2. QNX_HOST / QNX_TARGET already in the environment (sourced env)
  3. ~/qnx800 (the default install location from the QNX docs)
  4. /opt/qnx800

qcc, mkqnximage and traceprinter live under $SDP/host/linux/x86_64/usr/bin
and $SDP/host/common/bin. The env script is $SDP/qnxsdp-env.sh.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Env:
    sdp_dir: Path | None = None
    qcc: Path | None = None
    mkqnximage: Path | None = None
    traceprinter: Path | None = None
    qemu: Path | None = None
    problems: list = field(default_factory=list)

    @property
    def ready(self) -> bool:
        return (
            self.sdp_dir is not None
            and self.qcc is not None
            and self.mkqnximage is not None
            and self.qemu is not None
        )

    def source_line(self) -> str:
        """Shell fragment that puts the QNX tools on PATH."""
        if self.sdp_dir is None:
            return ""
        return f"source '{self.sdp_dir}/qnxsdp-env.sh'"


def _find_tool(sdp_dir: Path, name: str) -> Path | None:
    candidates = [
        sdp_dir / "host" / "linux" / "x86_64" / "usr" / "bin" / name,
        sdp_dir / "host" / "common" / "bin" / name,
        sdp_dir / "host" / "linux" / "x86_64" / "bin" / name,
    ]
    for c in candidates:
        if c.is_file() and os.access(c, os.X_OK):
            return c
    found = shutil.which(name)
    return Path(found) if found else None


def detect_sdp(explicit: str | None = None) -> Path | None:
    if explicit:
        # An explicit --sdp is authoritative: if it is not a usable SDP
        # dir, do not silently fall back to a different installation.
        p = Path(explicit).expanduser()
        if (p / "qnxsdp-env.sh").is_file():
            return p
        return None
    candidates = []
    env_sdp = os.environ.get("QNXBENCH_SDP")
    if env_sdp:
        candidates.append(Path(env_sdp).expanduser())
    qnx_target = os.environ.get("QNX_TARGET")
    if qnx_target:
        # QNX_TARGET is $SDP/target/qnx8 — the SDP dir is two up.
        candidates.append(Path(qnx_target).parent.parent)
    candidates.append(Path.home() / "qnx800")
    candidates.append(Path("/opt/qnx800"))
    for c in candidates:
        if (c / "qnxsdp-env.sh").is_file():
            return c
    return None


def detect(explicit_sdp: str | None = None) -> Env:
    env = Env()
    env.sdp_dir = detect_sdp(explicit_sdp)
    if env.sdp_dir is None:
        if explicit_sdp:
            env.problems.append(
                f"QNX SDP 8.0 not found at --sdp {explicit_sdp}. Install it "
                "with the QNX Software Center (free QNX Everywhere "
                "license, needs a myQNX account) into ~/qnx800, or pass "
                "a valid --sdp PATH. See docs/codelab.md step 1."
            )
        else:
            env.problems.append(
                "QNX SDP 8.0 not found. Install it with the QNX Software "
                "Center (free QNX Everywhere license, needs a myQNX account) "
                "into ~/qnx800, or pass --sdp PATH. "
                "See docs/codelab.md step 1."
            )
    else:
        env.qcc = _find_tool(env.sdp_dir, "qcc")
        env.mkqnximage = _find_tool(env.sdp_dir, "mkqnximage")
        env.traceprinter = _find_tool(env.sdp_dir, "traceprinter")
        if env.qcc is None:
            env.problems.append(f"qcc not found under {env.sdp_dir}")
        if env.mkqnximage is None:
            env.problems.append(f"mkqnximage not found under {env.sdp_dir}")
        if env.traceprinter is None:
            env.problems.append(
                f"traceprinter not found under {env.sdp_dir} "
                "(needed for `qnxbench trace` only)"
            )
    env.qemu = shutil.which("qemu-system-x86_64")
    if env.qemu is None:
        env.problems.append(
            "qemu-system-x86_64 not found. Install it, e.g. "
            "`sudo apt install -y qemu-system-x86`."
        )
    return env
