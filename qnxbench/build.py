"""Build the rtprobe target binary and the bootable QEMU image.

Two stages, both driven through a bash shell that sources the SDP env:

  1. qcc compiles target/rtprobe.c for QNX 8.0 x86_64:
       qcc -Vgcc_ntox86_64 -O2 -Wall -Wextra -o rtprobe rtprobe.c
  2. mkqnximage builds a bootable QEMU image in a fresh work dir:
       mkqnximage --type=qemu --arch=x86_64 --build
     then the qnxbench snippets are appended (system_files.custom adds the
     rtprobe binary, post_start.custom runs it at boot) and the image is
     rebuilt. The result is output/ifs.bin + output/disk-qemu.vmdk.

Snippet format follows the QNX mkqnximage docs and the flow in the QNX
SDP 8.0 Quick Start Guide: snippet files live in local/snippets/ inside
the image project directory.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from .env import Env

REPO_ROOT = Path(__file__).resolve().parent.parent

QCC_FLAGS = ["-Vgcc_ntox86_64", "-O2", "-Wall", "-Wextra"]


def _run(cmd: list, cwd: Path | None = None, sdp: Env | None = None) -> subprocess.CompletedProcess:
    """Run a command, sourcing the SDP env first when one is given."""
    if sdp is not None and sdp.sdp_dir is not None:
        shell_cmd = f"{sdp.source_line()} && " + " ".join(
            _sh_quote(str(c)) for c in cmd
        )
        return subprocess.run(
            ["bash", "-c", shell_cmd], cwd=cwd, capture_output=True, text=True
        )
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)


def _sh_quote(s: str) -> str:
    return "'" + s.replace("'", "'\\''") + "'"


def build_rtprobe(env: Env, out_dir: Path) -> Path:
    """Cross-compile rtprobe for QNX 8.0 x86_64. Returns the binary path."""
    out_dir.mkdir(parents=True, exist_ok=True)
    binary = out_dir / "rtprobe"
    src = REPO_ROOT / "target" / "rtprobe.c"
    result = _run(
        ["qcc", *QCC_FLAGS, "-o", str(binary), str(src)], sdp=env
    )
    if result.returncode != 0:
        raise RuntimeError(
            "qcc failed to build rtprobe:\n" + result.stdout + result.stderr
        )
    return binary


def build_image(env: Env, work_dir: Path, rtprobe_bin: Path,
                extra_snippets: dict | None = None,
                post_start: str | None = None) -> Path:
    """Build the bootable QEMU image containing rtprobe.

    Returns the work dir; the image is work_dir/output/ifs.bin.
    `post_start` replaces the default boot script (run rtprobe once);
    use it for the trace variant, which starts tracelogger first.
    """
    if work_dir.exists() and any(work_dir.iterdir()):
        raise RuntimeError(
            f"mkqnximage needs an empty directory, but {work_dir} is not empty"
        )
    work_dir.mkdir(parents=True, exist_ok=True)

    result = _run(
        ["mkqnximage", "--type=qemu", "--arch=x86_64", "--build"],
        cwd=work_dir, sdp=env,
    )
    if result.returncode != 0:
        raise RuntimeError(
            "mkqnximage --build failed:\n" + result.stdout + result.stderr
        )

    snippets_dir = work_dir / "local" / "snippets"
    snippets_dir.mkdir(parents=True, exist_ok=True)

    # Snippet templates live in qemu/snippets/ in the repo; the only
    # substitution is the absolute path of the freshly built rtprobe.
    templates_dir = REPO_ROOT / "qemu" / "snippets"
    system_files = snippets_dir / "system_files.custom"
    system_files.write_text(
        (templates_dir / "system_files.custom").read_text().replace(
            "{RTPROBE}", str(rtprobe_bin)
        )
    )

    # Run rtprobe at boot, printing to the serial console.
    post_start_file = snippets_dir / "post_start.custom"
    post_start_file.write_text(
        post_start
        or (templates_dir / "post_start.custom").read_text()
    )

    for name, content in (extra_snippets or {}).items():
        if name == "post_start.custom":
            continue  # already handled via the post_start argument
        with open(snippets_dir / name, "a") as f:
            f.write(content)

    result = _run(["mkqnximage", "--build"], cwd=work_dir, sdp=env)
    if result.returncode != 0:
        raise RuntimeError(
            "mkqnximage rebuild with snippets failed:\n"
            + result.stdout + result.stderr
        )

    ifs_bin = work_dir / "output" / "ifs.bin"
    if not ifs_bin.is_file():
        raise RuntimeError(f"expected image at {ifs_bin} was not created")
    return work_dir
