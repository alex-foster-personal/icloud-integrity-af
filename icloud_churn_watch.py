#!/usr/bin/env python3
"""Measure the CPU used by bird and fileproviderd, by default after iCloud Drive is turned off.

Exit codes: 0 CLEAN, 1 ALERT, 2 bad arguments or config, 3 INCONCLUSIVE.
"""
from __future__ import annotations

import argparse
import plistlib
import subprocess
import sys
import time
from datetime import datetime

from icloud_common import Config, ConfigError, append_log, config_path, daemon_cpu_seconds

EXIT_CLEAN, EXIT_ALERT, EXIT_USAGE, EXIT_INCONCLUSIVE = 0, 1, 2, 3
GATE_POLL_SECONDS = 15


def drive_enabled() -> bool:
    """True if any signed-in account has iCloud Drive on. Raises if that cannot be told."""
    raw = subprocess.run(
        ["/usr/bin/defaults", "export", "MobileMeAccounts", "-"], capture_output=True, check=True
    ).stdout
    flags = [
        bool(service.get("Enabled", False))
        for account in plistlib.loads(raw).get("Accounts", [])
        for service in account.get("Services", [])
        if service.get("Name") == "MOBILE_DOCUMENTS"
    ]
    if not flags:
        raise RuntimeError("no iCloud Drive entry in MobileMeAccounts, try --no-gate")
    return any(flags)


def cpu_percent(prev: dict[int, float], cur: dict[int, float], wall_s: float) -> float:
    # A pid that was not in the previous sample is new, so all of its time counts.
    used = sum(max(0.0, cur[pid] - prev.get(pid, 0.0)) for pid in cur)
    return 100.0 * used / wall_s


def wait_for_drive_off(gate_minutes: float) -> bool:
    deadline = time.monotonic() + gate_minutes * 60
    while drive_enabled():
        left = deadline - time.monotonic()
        if left <= 0:
            return False
        time.sleep(min(GATE_POLL_SECONDS, left))
    return True


def measure(minutes: float, interval_s: float) -> list[float]:
    samples: list[float] = []
    prev, t_prev = daemon_cpu_seconds(), time.monotonic()
    end = t_prev + minutes * 60
    while time.monotonic() < end:
        time.sleep(interval_s)
        cur, t_cur = daemon_cpu_seconds(), time.monotonic()
        if not cur:
            raise RuntimeError("neither bird nor fileproviderd is running, so there was nothing to measure")
        samples.append(cpu_percent(prev, cur, t_cur - t_prev))
        print(f"  {datetime.now():%H:%M:%S} bird+fileproviderd {samples[-1]:5.1f}% pids={sorted(cur)}", flush=True)
        prev, t_prev = cur, t_cur
    return samples


def run(gate: bool, gate_minutes: float, minutes: float, interval_s: float, alert_pct: float) -> tuple[int, str, str]:
    if gate:
        if not wait_for_drive_off(gate_minutes):
            return EXIT_INCONCLUSIVE, "INCONCLUSIVE", f"iCloud Drive still ON after {gate_minutes:g}m"
        print("[OK] iCloud Drive is off, measuring CPU", flush=True)
    samples = measure(minutes, interval_s)
    if gate and drive_enabled():
        return EXIT_INCONCLUSIVE, "INCONCLUSIVE", "iCloud Drive was back ON at the end of the measurement"
    peak, mean = max(samples), sum(samples) / len(samples)
    detail = (
        f"drive={'off' if gate else 'not-checked'} samples={len(samples)} "
        f"peak={peak:.1f}% mean={mean:.1f}% alert>{alert_pct:g}%"
    )
    if peak > alert_pct:
        return EXIT_ALERT, "ALERT", detail
    return EXIT_CLEAN, "CLEAN", detail


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", help="config file (default ~/.config/icloud-integrity-af/config.ini)")
    ap.add_argument("--no-gate", action="store_true", help="measure now, whether or not iCloud Drive is on")
    args = ap.parse_args(argv)

    try:
        config = Config(config_path(args.config))
        settings = dict(
            gate_minutes=config.number("watch", "gate_minutes", allow_zero=True),
            minutes=config.number("watch", "minutes"),
            interval_s=config.number("watch", "interval_seconds"),
            alert_pct=config.number("watch", "alert_percent", allow_zero=True),
        )
        log_file = config.file("watch", "log_file")
    except ConfigError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return EXIT_USAGE

    try:
        code, verdict, detail = run(gate=not args.no_gate, **settings)
    except KeyboardInterrupt:
        code, verdict, detail = EXIT_INCONCLUSIVE, "INCONCLUSIVE", "interrupted"
    except Exception as exc:  # a failed probe must never look like CLEAN or ALERT
        code, verdict, detail = EXIT_INCONCLUSIVE, "INCONCLUSIVE", f"{type(exc).__name__}: {exc}"
    print(f"[{verdict}] {detail}", flush=True)
    try:
        append_log(log_file, f"{verdict} {detail}")
    except OSError as exc:  # an unwritable log must not change the exit code
        print(f"[WARN] could not write the watch log: {exc}", file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
