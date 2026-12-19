#!/usr/bin/env python3
"""Install newer Forever (1.60.x) CurseForge files into Interface/AddOns.

Skips while Wow.exe is running. Remembers the zip name and size so an
unchanged file is not extracted again. Does not replace repo-owned addons
and does not install the staged set (BigWigs, GTFO, Talents Forever, Auctionator).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import curseforge_fetch  # noqa: E402
import curseforge_projects  # noqa: E402
import enable_addons  # noqa: E402
import unzip_addons  # noqa: E402

STATE_NAME = "curseforge-installed.json"
DNS_HOST = "www.curseforge.com"
DNS_WAIT_SEC = 90
UPDATE_ATTEMPTS = 3
ASHLEY_STEAM_ACCOUNT = "ashleyplatt412"
STEAM_LOGIN_FILES = (
    Path.home() / ".local/share/Steam/config/loginusers.vdf",
    Path.home() / ".steam/steam/config/loginusers.vdf",
    Path.home() / ".var/app/com.valvesoftware.Steam/config/loginusers.vdf",
)


# Base tocs that list 16001 after another interface. Forever then treats the
# addon as out of date and the character AddOns list turns it off again.
FOREVER_INTERFACE_FOLDERS = ("Immersion",)


def ensure_forever_interface_tocs(addons: Path) -> None:
    """Write Addon_Forever.toc and Addon_Camelot.toc with interface 16001."""
    for folder in FOREVER_INTERFACE_FOLDERS:
        src = addons / folder / f"{folder}.toc"
        if not src.is_file():
            continue
        raw = src.read_text(encoding="utf-8")
        if "16001" not in raw:
            continue
        nl = "\r\n" if "\r\n" in raw else "\n"
        lines = []
        replaced = False
        for line in raw.splitlines():
            if not replaced and line.startswith("## Interface:"):
                lines.append("## Interface: 16001")
                replaced = True
            else:
                lines.append(line)
        if not replaced:
            continue
        body = nl.join(lines) + nl
        for flavor in ("Forever", "Camelot"):
            dest = addons / folder / f"{folder}_{flavor}.toc"
            if dest.is_file() and dest.read_text(encoding="utf-8") == body:
                continue
            dest.write_text(body, encoding="utf-8")
            print(f"toc {dest.name}")


def _mirror_forever_toc(addons: Path, folder: str, source_name: str) -> None:
    src = addons / folder / source_name
    if not src.is_file():
        return
    text = src.read_text(encoding="utf-8")
    for flavor in ("Forever", "Camelot"):
        dest = addons / folder / f"{folder}_{flavor}.toc"
        if dest.is_file() and dest.read_text(encoding="utf-8") == text:
            continue
        dest.write_text(text, encoding="utf-8")
        print(f"toc {dest.name}")


def game_running() -> bool:
    if sys.platform == "win32":
        try:
            out = subprocess.check_output(
                ["tasklist"], text=True, errors="replace", timeout=20
            )
        except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
            return False
        return "Wow.exe" in out or "WowClassic.exe" in out
    proc = Path("/proc")
    if not proc.is_dir():
        return False
    for cmd in proc.glob("*/cmdline"):
        try:
            raw = cmd.read_bytes().replace(b"\x00", b" ")
        except OSError:
            continue
        if b"Wow.exe" in raw or b"WowClassic.exe" in raw or b"WowForever" in raw:
            return True
    return False


def load_state(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): str(v) for k, v in data.items()}


def save_state(path: Path, state: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def wait_for_dns(host: str = DNS_HOST, timeout: float = DNS_WAIT_SEC) -> None:
    """Block until CurseForge resolves. Persistent timers often fire as Wi-Fi comes back."""
    deadline = time.monotonic() + timeout
    last: OSError | None = None
    while True:
        try:
            socket.getaddrinfo(host, 443)
            return
        except OSError as exc:
            last = exc
            if time.monotonic() >= deadline:
                raise OSError(f"DNS not ready for {host}: {last}") from exc
            time.sleep(2)


def steam_account_names() -> set[str]:
    names: set[str] = set()
    for path in STEAM_LOGIN_FILES:
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        names.update(re.findall(r'"AccountName"\s+"([^"]+)"', text))
    return names


def is_ashley_deck() -> bool:
    return ASHLEY_STEAM_ACCOUNT in steam_account_names()


def update_message(count: int) -> str:
    message = f"{count} addons updated"
    if is_ashley_deck():
        return f"{message}. I love you, Ashley"
    return message


def _linux_session_env() -> dict[str, str]:
    env = os.environ.copy()
    uid = os.getuid()
    runtime = env.get("XDG_RUNTIME_DIR") or f"/run/user/{uid}"
    env["XDG_RUNTIME_DIR"] = runtime
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path={runtime}/bus")
    if env.get("DISPLAY") or env.get("WAYLAND_DISPLAY"):
        return env
    display = _display_from_session()
    if display:
        env["DISPLAY"] = display
    return env


def _display_from_session() -> str:
    prefer = ("steam", "gamescope", "plasmashell", "kwin_x11", "kwin_wayland")
    proc = Path("/proc")
    if not proc.is_dir():
        return ":0" if Path("/tmp/.X11-unix/X0").exists() else ""
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            comm = (entry / "comm").read_text(encoding="utf-8", errors="replace").strip()
            raw = (entry / "environ").read_bytes().split(b"\0")
        except OSError:
            continue
        if not any(token in comm.lower() for token in prefer):
            continue
        for item in raw:
            if item.startswith(b"DISPLAY="):
                value = item.split(b"=", 1)[1].decode("utf-8", errors="replace")
                if value:
                    return value
    return ":0" if Path("/tmp/.X11-unix/X0").exists() else ""


def _notify_linux(message: str) -> None:
    env = _linux_session_env()
    shown = False
    if shutil.which("notify-send"):
        subprocess.run(
            ["notify-send", "--app-name=WoW Forever", "WoW Forever", message],
            env=env,
            timeout=8,
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        shown = True
    # Gaming Mode often hides desktop toasts, so also drop a short on-screen popup.
    if env.get("DISPLAY") and shutil.which("kdialog"):
        subprocess.Popen(
            ["kdialog", "--title", "WoW Forever", "--passivepopup", message, "10"],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        shown = True
    elif env.get("DISPLAY") and shutil.which("zenity"):
        subprocess.Popen(
            ["zenity", "--info", "--title=WoW Forever", f"--text={message}", "--timeout=10"],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        shown = True
    if not shown:
        print("no desktop notification tool found", file=sys.stderr)


def _notify_windows(message: str) -> None:
    safe = message.replace("'", "''")
    script = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "Add-Type -AssemblyName System.Drawing; "
        "$n = New-Object System.Windows.Forms.NotifyIcon; "
        "$n.Icon = [System.Drawing.SystemIcons]::Information; "
        "$n.Visible = $true; "
        f"$n.ShowBalloonTip(8000, 'WoW Forever', '{safe}', 'Info'); "
        "Start-Sleep -Seconds 9; "
        "$n.Dispose()"
    )
    subprocess.Popen(
        [
            "powershell",
            "-NoProfile",
            "-WindowStyle",
            "Hidden",
            "-Command",
            script,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def notify_addons_updated(count: int) -> None:
    if count <= 0:
        return
    message = update_message(count)
    print(message)
    try:
        if sys.platform == "win32":
            _notify_windows(message)
        else:
            _notify_linux(message)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"notification failed: {exc}", file=sys.stderr)


def run_update(args: argparse.Namespace) -> tuple[int, set[str], bool]:
    """Return (failed_count, updated addon folders, saw_network_error)."""
    if not args.dry_run:
        args.addons.mkdir(parents=True, exist_ok=True)
    args.staging.mkdir(parents=True, exist_ok=True)
    state_path = args.staging / STATE_NAME
    state = load_state(state_path)
    skip = set(curseforge_projects.REPO_OWNED)
    enabled: list[str] = []
    updated: set[str] = set()
    failed = 0
    network_error = False

    for project in curseforge_projects.update_projects():
        label = project.label
        try:
            zip_path = curseforge_fetch.fetch_project(
                project.project_id,
                args.staging,
                name_filter=project.name_filter,
                prefer=project.prefer,
            )
        except SystemExit as exc:
            failed += 1
            print(f"fail {label}: {exc}", file=sys.stderr)
            continue
        except (OSError, urllib.error.URLError, TimeoutError) as exc:
            failed += 1
            network_error = True
            print(f"fail {label}: {exc}", file=sys.stderr)
            continue
        stamp = f"{zip_path.name}:{zip_path.stat().st_size}"
        key = str(project.project_id)
        if state.get(key) == stamp:
            print(f"current {label} ({zip_path.name})")
            continue
        if args.dry_run:
            print(f"would update {label} → {zip_path.name}")
            updated.update({label})
            continue
        try:
            installed = unzip_addons.unzip_to(zip_path, args.addons, skip=skip)
        except (OSError, zipfile.BadZipFile) as exc:
            failed += 1
            print(f"fail {label}: {exc}", file=sys.stderr)
            continue
        state[key] = stamp
        names = [
            name
            for name in installed
            if name not in curseforge_projects.DO_NOT_AUTO_ENABLE
        ]
        enabled.extend(names)
        updated.update(names or [label])
        print(f"updated {label}: {', '.join(installed) or zip_path.name}")

    # Forever loads Addon_Forever.toc (older builds used _Camelot). Hunter's
    # Field Guide ships the 16001 file as _Mainline.toc only.
    if not args.dry_run:
        _mirror_forever_toc(args.addons, "HuntersFieldGuide", "HuntersFieldGuide_Mainline.toc")
        ensure_forever_interface_tocs(args.addons)

    if not args.dry_run:
        save_state(state_path, state)
        if args.wtf_account and enabled:
            enable_addons.enable_names(args.wtf_account, enabled)

    if failed:
        print(f"{failed} CurseForge project(s) failed", file=sys.stderr)
    return failed, updated, network_error


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--addons", required=True, type=Path)
    ap.add_argument("--staging", required=True, type=Path)
    ap.add_argument("--wtf-account", type=Path, default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if game_running() and not args.dry_run:
        print("Forever is running — skip CurseForge addon update")
        return 0

    updated: set[str] = set()
    failed = 0
    attempts = 1 if args.dry_run else UPDATE_ATTEMPTS
    for attempt in range(1, attempts + 1):
        try:
            wait_for_dns()
        except OSError as exc:
            failed = 1
            print(f"fail DNS: {exc}", file=sys.stderr)
            if attempt < attempts:
                print(f"retry CurseForge update ({attempt}/{attempts})", file=sys.stderr)
                time.sleep(20 * attempt)
                continue
            break
        failed, batch, network_error = run_update(args)
        updated.update(batch)
        if failed == 0:
            break
        if attempt < attempts:
            reason = "network" if network_error else "project"
            print(
                f"retry CurseForge update after {reason} failure ({attempt}/{attempts})",
                file=sys.stderr,
            )
            time.sleep(20 * attempt)

    if not args.dry_run:
        notify_addons_updated(len(updated))

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
