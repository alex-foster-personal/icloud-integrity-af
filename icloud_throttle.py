#!/usr/bin/env python3
"""Put bird and fileproviderd at background priority. Meant to be run on a timer.

Exit codes: 0 done or nothing to do, 1 taskpolicy failed, 2 bad arguments, config or system.
"""
from __future__ import annotations

import argparse
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

from icloud_common import LABEL, Config, ConfigError, append_log, config_path, daemon_cpu_seconds


def set_background(pids: list[int], background: bool) -> list[int]:
    """Apply or lift background priority. Returns the pids taskpolicy refused."""
    flag = "-b" if background else "-B"
    return [
        pid for pid in pids
        if subprocess.run(["taskpolicy", flag, "-p", str(pid)], capture_output=True).returncode != 0
    ]


def throttle(pids: list[int], state_dir: Path, log_file: Path) -> int:
    if not pids:
        return 0
    failed = set_background(pids, True)
    done = " ".join(str(pid) for pid in sorted(pids) if pid not in failed)

    state_dir.mkdir(parents=True, exist_ok=True)
    state_file = state_dir / "last-pids"
    previous = state_file.read_text() if state_file.exists() else ""
    if done != previous:
        if done:
            append_log(log_file, f"[OK] background priority applied to pids: {done}")
        state_file.write_text(done)

    if failed:
        message = f"[ERROR] taskpolicy failed for pids: {' '.join(map(str, failed))}"
        append_log(log_file, message)
        print(message, file=sys.stderr)
        return 1
    return 0


def launch_agent(config: Config) -> bytes:
    """The LaunchAgent plist that runs this script, from where it is now, on a timer."""
    log_file = config.file("throttle", "log_file")
    config.file("throttle", "state_dir")
    every = max(1, int(config.number("throttle", "every_seconds")))
    log_file.parent.mkdir(parents=True, exist_ok=True)
    return plistlib.dumps({
        "Label": LABEL,
        "ProgramArguments": [sys.executable, str(Path(__file__).resolve()), "--config", str(config.path)],
        "StartInterval": every,
        "RunAtLoad": True,
        "ProcessType": "Background",
        "StandardErrorPath": str(log_file.with_suffix(".err")),
    })


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", help="config file (default ~/.config/icloud-integrity-af/config.ini)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--restore", action="store_true", help="lift background priority again")
    mode.add_argument("--print-plist", action="store_true", help="print the LaunchAgent plist and exit")
    args = ap.parse_args(argv)

    if not shutil.which("taskpolicy"):
        print("[ERROR] taskpolicy not found, this tool needs macOS", file=sys.stderr)
        return 2
    try:
        if args.restore:
            failed = set_background(sorted(daemon_cpu_seconds()), False)
            if failed:
                print(f"[ERROR] taskpolicy failed for pids: {failed}", file=sys.stderr)
            return 1 if failed else 0
        config = Config(config_path(args.config))
        if args.print_plist:
            sys.stdout.buffer.write(launch_agent(config))
            return 0
        state_dir = config.file("throttle", "state_dir")
        log_file = config.file("throttle", "log_file")
    except ConfigError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2
    return throttle(sorted(daemon_cpu_seconds()), state_dir, log_file)


if __name__ == "__main__":
    sys.exit(main())
