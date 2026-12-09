"""qnxbench — one-command real-time smoke test for QNX 8.0 in QEMU.

Subcommands:
  check     verify the SDP, toolchain and QEMU are present
  run       build rtprobe, build the QEMU image, boot it, report jitter
  trace     like run, but also capture + analyse a kernel trace
  simulate  end-to-end self-test with a mock target (no SDP needed)

Exit codes: 0 = PASS / ok, 1 = FAIL (test failed), 2 = environment
problem (missing SDP, QEMU, or a build step failed).
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from . import __version__
from .build import build_image, build_rtprobe
from .env import detect
from .probe import parse_log, verdict
from .qemu import free_ram_mb, has_kvm, run_qemu
from .report import render_json, render_text
from .simulate import FIXTURE_NAME, simulate_run
from .trace import parse_trace, render_text as render_trace_text

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_WORK = Path.home() / "qnxbench-work"


def _die(msg: str, code: int = 2) -> int:
    print(f"qnxbench: error: {msg}", file=sys.stderr)
    return code


def _check_env(args) -> object | None:
    env = detect(args.sdp)
    if env.problems:
        print("qnxbench: environment problems:")
        for p in env.problems:
            print(f"  - {p}")
        if not env.ready:
            return None
    return env


def cmd_check(args) -> int:
    env = detect(args.sdp)
    print(f"qnxbench {__version__}")
    print(f"SDP:        {env.sdp_dir or 'NOT FOUND'}")
    print(f"qcc:        {env.qcc or 'NOT FOUND'}")
    print(f"mkqnximage: {env.mkqnximage or 'NOT FOUND'}")
    print(f"traceprinter: {env.traceprinter or 'NOT FOUND (trace only)'}")
    print(f"qemu:       {env.qemu or 'NOT FOUND'}")
    print(f"KVM:        {'yes' if has_kvm() else 'no (TCG emulation)'}")
    print(f"host RAM available: {free_ram_mb()} MB")
    if env.problems:
        print("\nproblems:")
        for p in env.problems:
            print(f"  - {p}")
        return 2
    print("\nready.")
    return 0


def _prepare_work(args) -> Path:
    work = Path(args.work).expanduser()
    if work.exists() and any(work.iterdir()) and not args.force:
        raise RuntimeError(
            f"work dir {work} is not empty; pass --force to reuse it"
        )
    if args.force and work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True, exist_ok=True)
    return work


def _write_outputs(args, text: str, json_text: str | None):
    out_dir = Path(args.out).expanduser() if args.out else None
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "report.txt").write_text(text)
        if json_text:
            (out_dir / "report.json").write_text(json_text)
        print(f"\nreport written to {out_dir}/")


def cmd_run(args) -> int:
    env = _check_env(args)
    if env is None:
        return 2
    try:
        work = _prepare_work(args)
    except RuntimeError as e:
        return _die(str(e))
    ram = args.ram
    free = free_ram_mb()
    if free and free < ram + 256:
        print(f"qnxbench: warning: host has {free} MB free, guest wants "
              f"{ram} MB — consider --ram 256")
    try:
        binary = build_rtprobe(env, work / "build")
        print(f"built rtprobe: {binary}")
        image_dir = build_image(env, work / "image", binary)
        print(f"built QEMU image: {image_dir / 'output' / 'ifs.bin'}")
    except RuntimeError as e:
        return _die(str(e))
    serial_log = work / "console.log"
    print(f"booting QEMU (RAM {ram} MB, smp {args.smp}) ...")
    text, timed_out = run_qemu(
        image_dir, serial_log, "RTPROBE_DONE",
        ram_mb=ram, smp=args.smp, timeout_s=args.timeout,
    )
    if timed_out:
        print("qnxbench: timed out waiting for RTPROBE_DONE")
        print(f"console log: {serial_log}")
        return 1
    result = parse_log(text)
    passed, reasons = verdict(result, max_missed_pct=args.max_missed_pct)
    text_report = render_text(result, passed, reasons)
    json_report = render_json(result, passed, reasons)
    print(text_report)
    _write_outputs(args, text_report, json_report)
    return 0 if passed else 1


def cmd_trace(args) -> int:
    env = _check_env(args)
    if env is None:
        return 2
    if env.traceprinter is None:
        return _die("traceprinter not found in the SDP (needed for trace)")
    try:
        work = _prepare_work(args)
    except RuntimeError as e:
        return _die(str(e))
    try:
        binary = build_rtprobe(env, work / "build")
        image_dir = build_image(
            env, work / "image", binary,
            post_start=(
                "tracelogger -w -s 8 -f /tmp/trace.kev &\n"
                "/system/bin/rtprobe -p 10 -d 10\n"
                "wait\n"
                "traceprinter -f /tmp/trace.kev\n"
                "echo TRACE_DONE\n"
            ),
        )
    except RuntimeError as e:
        return _die(str(e))
    serial_log = work / "console.log"
    print("booting QEMU for kernel trace capture ...")
    text, timed_out = run_qemu(
        image_dir, serial_log, "TRACE_DONE",
        ram_mb=args.ram, smp=args.smp, timeout_s=args.timeout,
    )
    if timed_out:
        print("qnxbench: timed out waiting for TRACE_DONE")
        return 1
    probe = parse_log(text)
    passed, reasons = verdict(probe, max_missed_pct=args.max_missed_pct)
    print(render_text(probe, passed, reasons))
    trace = parse_trace(text)
    print(render_trace_text(trace))
    return 0 if passed else 1


def cmd_simulate(args) -> int:
    fixture = Path(args.fixture).expanduser()
    if not fixture.is_file():
        fixture = REPO_ROOT / "fixtures" / FIXTURE_NAME
    text_fixture = fixture.read_text()
    work = Path(args.work).expanduser()
    work.mkdir(parents=True, exist_ok=True)
    serial_log = work / "console.log"
    print("SIMULATED RUN — mock target, host tool self-test (not QNX)")
    text, timed_out = simulate_run(serial_log, "RTPROBE_DONE", text_fixture)
    if timed_out:
        print("qnxbench: simulated run timed out (bug in simulate)")
        return 1
    result = parse_log(text)
    passed, reasons = verdict(result)
    text_report = render_text(result, passed, reasons,
                              target="SIMULATED TARGET (not QNX)")
    json_report = render_json(result, passed, reasons,
                              target="SIMULATED TARGET (not QNX)")
    print(text_report)
    _write_outputs(args, text_report, json_report)
    return 0 if passed else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="qnxbench",
        description="One-command real-time smoke test for QNX 8.0 in QEMU.",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="verify SDP, toolchain and QEMU")
    p_check.add_argument("--sdp", default=None, help="QNX SDP install dir")
    p_check.set_defaults(func=cmd_check)

    p_run = sub.add_parser("run", help="build, boot QEMU, run rtprobe, report")
    p_run.add_argument("--sdp", default=None)
    p_run.add_argument("--work", default=str(DEFAULT_WORK))
    p_run.add_argument("--out", default=None, help="write report.txt/json here")
    p_run.add_argument("--ram", type=int, default=512, help="guest RAM in MB")
    p_run.add_argument("--smp", type=int, default=1,
                       help="guest CPUs (1 keeps load/RT contention)")
    p_run.add_argument("--timeout", type=int, default=240)
    p_run.add_argument("--max-missed-pct", type=float, default=5.0)
    p_run.add_argument("--force", action="store_true", help="wipe work dir")
    p_run.set_defaults(func=cmd_run)

    p_trace = sub.add_parser("trace", help="run + kernel trace analysis")
    p_trace.add_argument("--sdp", default=None)
    p_trace.add_argument("--work", default=str(DEFAULT_WORK))
    p_trace.add_argument("--ram", type=int, default=512)
    p_trace.add_argument("--smp", type=int, default=1)
    p_trace.add_argument("--timeout", type=int, default=300)
    p_trace.add_argument("--max-missed-pct", type=float, default=5.0)
    p_trace.add_argument("--force", action="store_true")
    p_trace.set_defaults(func=cmd_trace)

    p_sim = sub.add_parser("simulate", help="self-test with a mock target")
    p_sim.add_argument("--fixture", default=str(REPO_ROOT / "fixtures" / FIXTURE_NAME))
    p_sim.add_argument("--work", default=str(DEFAULT_WORK / "simulate"))
    p_sim.add_argument("--out", default=None)
    p_sim.set_defaults(func=cmd_simulate)

    return p


def main(argv: list | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
