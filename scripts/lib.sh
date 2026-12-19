#!/usr/bin/env bash
# Shared paths for wow-forever-couch. Source from other scripts:
#   # shellcheck source=lib.sh
#   source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib.sh"
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export REPO_ROOT
export WOW_COUCH_CONFIG="${WOW_COUCH_CONFIG:-$REPO_ROOT/config}"
export WOW_PREFIX="${WOW_PREFIX:-$HOME/Games/battlenet}"
export WOW_FOREVER="${WOW_FOREVER:-$WOW_PREFIX/pfx/drive_c/Program Files (x86)/World of Warcraft/_forever_}"
export WOW_ADDONS="${WOW_ADDONS:-$WOW_FOREVER/Interface/AddOns}"
export WOW_COMPAT_TOOL="${WOW_COMPAT_TOOL:-$HOME/.local/share/Steam/compatibilitytools.d/GE-Proton11-12}"
export STEAM_COMPAT_TOOLS_DIR="${STEAM_COMPAT_TOOLS_DIR:-$HOME/.local/share/Steam/compatibilitytools.d}"

# Resolve GE-Proton binary: prefer WOW_COMPAT_TOOL when present, else newest GE-Proton*/proton.
resolve_ge_proton() {
  local preferred="${WOW_COMPAT_TOOL}/proton"
  if [[ -x "$preferred" ]]; then
    printf '%s' "$preferred"
    return
  fi
  local newest=""
  local candidate
  # shellcheck disable=SC2012
  for candidate in $(ls -1d "${STEAM_COMPAT_TOOLS_DIR}"/GE-Proton*/proton 2>/dev/null | sort -V); do
    if [[ -x "$candidate" ]]; then
      newest="$candidate"
    fi
  done
  if [[ -n "$newest" ]]; then
    printf '%s' "$newest"
    return
  fi
  printf ''
}

export WOW_PROTON="$(resolve_ge_proton)"
if [[ -n "$WOW_PROTON" ]]; then
  export WOW_COMPAT_TOOL="$(cd "$(dirname "$WOW_PROTON")" && pwd)"
fi

# Setup drops Battle.net.exe under .battle.net/.extract before it writes
# .product.db and Launcher.db. Launching that copy shows
# "required application data could not be found".
battlenet_root() {
  printf '%s' "${WOW_PREFIX}/pfx/drive_c/Program Files (x86)/Battle.net"
}

battlenet_app_ready() {
  local root
  root="$(battlenet_root)"
  [[ -s "${root}/.product.db" && -f "${root}/Launcher.db" ]]
}

# Interrupted client updates delete Battle.net.exe and leave the downloaded
# stub as temp_<hash>.exe. Restore the launcher so Gaming Mode can start.
repair_battlenet_launcher() {
  local root extract dest candidate
  root="$(battlenet_root)"
  extract="${root}/.battle.net/.extract"
  dest="${root}/Battle.net.exe"
  if [[ -f "$dest" ]]; then
    return 0
  fi
  if [[ -f "${extract}/Battle.net.exe" ]]; then
    cp -f "${extract}/Battle.net.exe" "$dest"
    return 0
  fi
  candidate=""
  if [[ -d "$extract" ]]; then
    # Newest leftover stub from a Battle.net self-update.
    candidate="$(ls -1t "$extract"/temp_*.exe 2>/dev/null | head -1 || true)"
  fi
  if [[ -n "${candidate:-}" && -f "$candidate" ]] && python3 - "$candidate" << 'PY'
import sys
from pathlib import Path
data = Path(sys.argv[1]).read_bytes()
raise SystemExit(0 if data[:2] == b"MZ" and b"Battle.net" in data else 1)
PY
  then
    cp -f "$candidate" "$dest"
    if [[ -d "$extract" && ! -f "${extract}/Battle.net.exe" ]]; then
      cp -f "$candidate" "${extract}/Battle.net.exe"
    fi
  fi
}

find_battlenet_exe() {
  battlenet_app_ready || return 0
  repair_battlenet_launcher || true
  local root default_exe extract_exe
  root="$(battlenet_root)"
  default_exe="${root}/Battle.net.exe"
  extract_exe="${root}/.battle.net/.extract/Battle.net.exe"
  if [[ -f "$default_exe" ]]; then
    printf '%s' "$default_exe"
    return
  fi
  if [[ -f "$extract_exe" ]]; then
    printf '%s' "$extract_exe"
    return
  fi
}

forever_client_ready() {
  [[ -f "${WOW_FOREVER}/Wow.exe" ]] \
    || [[ -f "${WOW_FOREVER}/WowClassic.exe" ]] \
    || [[ -f "${WOW_FOREVER}/WowForever.exe" ]] \
    || [[ -d "${WOW_FOREVER}/Interface/AddOns" ]]
}

# Host profile: explicit WOW_COUCH_PROFILE wins; else auto-detect Steam Deck.
detect_couch_profile() {
  if [[ -n "${WOW_COUCH_PROFILE:-}" ]]; then
    printf '%s' "$WOW_COUCH_PROFILE"
    return
  fi
  local product=""
  if [[ -r /sys/devices/virtual/dmi/id/product_name ]]; then
    product="$(tr -d '\0' </sys/devices/virtual/dmi/id/product_name 2>/dev/null || true)"
  fi
  case "${product}" in
    *Jupiter*|*Galileo*|*SteamDeck*)
      printf 'deck'
      return
      ;;
  esac
  if [[ -f /etc/os-release ]] && grep -qiE 'steamos|steam deck' /etc/os-release 2>/dev/null; then
    printf 'deck'
    return
  fi
  if [[ -f /etc/os-release ]] && grep -qi 'bazzite' /etc/os-release 2>/dev/null; then
    # Living-room boxes are often NVIDIA; callers may still export deck/bazzite-nvidia.
    printf 'bazzite-nvidia'
    return
  fi
  printf 'default'
}

export WOW_COUCH_PROFILE="$(detect_couch_profile)"
_PROFILE_FILE="${REPO_ROOT}/profiles/${WOW_COUCH_PROFILE}.env"
if [[ -f "$_PROFILE_FILE" ]]; then
  # shellcheck disable=SC1090
  source "$_PROFILE_FILE"
fi
unset _PROFILE_FILE

mkdir -p "$WOW_COUCH_CONFIG"
