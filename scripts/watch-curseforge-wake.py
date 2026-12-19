#!/usr/bin/env python3
"""Start the CurseForge addon update after sleep or a long suspend.

These couch boxes are usually asleep or off. CLOCK_BOOTTIME keeps counting
through suspend; CLOCK_MONOTONIC does not. A jump in that gap means the
machine just woke, which is the usual time to refresh addons.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

POLL_SEC = 15
SLEEP_GAP_SEC = 60
DEBOUNCE_SEC = 5 * 60
SERVICE = "wow-curseforge-addons.service"


def sleep_gap() -> float:
    boot = time.clock_gettime(time.CLOCK_BOOTTIME)
    return boot - time.monotonic()


def stamp_path() -> Path:
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp")
    return runtime / "wow-curseforge-wake.stamp"


def recently_started() -> bool:
    path = stamp_path()
    try:
        age = time.time() - path.stat().st_mtime
    except OSError:
        return False
    return age < DEBOUNCE_SEC


def mark_started() -> None:
    path = stamp_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{time.time():.0f}\n", encoding="utf-8")


def start_update() -> None:
    if recently_started():
        print("wake update already started recently — skip", flush=True)
        return
    mark_started()
    print("machine woke — starting CurseForge addon update", flush=True)
    subprocess.run(
        ["systemctl", "--user", "start", SERVICE],
        check=False,
    )


def main() -> int:
    if not hasattr(time, "CLOCK_BOOTTIME"):
        print("CLOCK_BOOTTIME unavailable — wake watch disabled", file=sys.stderr)
        return 1
    last = sleep_gap()
    print("watching for sleep/wake", flush=True)
    while True:
        time.sleep(POLL_SEC)
        now = sleep_gap()
        jumped = now - last
        last = now
        if jumped >= SLEEP_GAP_SEC:
            print(f"suspend gap {jumped:.0f}s", flush=True)
            start_update()


if __name__ == "__main__":
    raise SystemExit(main())
