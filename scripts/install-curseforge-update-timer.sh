#!/usr/bin/env bash
# systemd --user timer: refresh Forever CurseForge addons after boot, wake, or 04:00.
set -euo pipefail
# shellcheck source=lib.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib.sh"

UNIT_DIR="${HOME}/.config/systemd/user"
mkdir -p "$UNIT_DIR"
chmod +x "${REPO_ROOT}/scripts/update-curseforge-addons.sh"
chmod +x "${REPO_ROOT}/scripts/watch-curseforge-wake.py"

cat > "${UNIT_DIR}/wow-curseforge-addons.service" <<EOF
[Unit]
Description=Update WoW Forever CurseForge addons
After=network-online.target
Wants=network-online.target
StartLimitIntervalSec=20min
StartLimitBurst=4

[Service]
Type=oneshot
WorkingDirectory=${REPO_ROOT}
Environment=WOW_FOREVER_COUCH=${REPO_ROOT}
ExecStart=${REPO_ROOT}/scripts/update-curseforge-addons.sh
Restart=on-failure
RestartSec=90
Nice=10
EOF

cat > "${UNIT_DIR}/wow-curseforge-addons.timer" <<EOF
[Unit]
Description=CurseForge addon update for WoW Forever (boot, wake catch-up, daily)

[Timer]
OnBootSec=2min
OnCalendar=04:00
Persistent=true
RandomizedDelaySec=90s

[Install]
WantedBy=timers.target
EOF

cat > "${UNIT_DIR}/wow-curseforge-addons-wake.service" <<EOF
[Unit]
Description=Refresh WoW Forever CurseForge addons after sleep
After=default.target

[Service]
Type=simple
WorkingDirectory=${REPO_ROOT}
Environment=WOW_FOREVER_COUCH=${REPO_ROOT}
Environment=PYTHONUNBUFFERED=1
ExecStart=/usr/bin/python3 ${REPO_ROOT}/scripts/watch-curseforge-wake.py
Restart=always
RestartSec=10

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable --now wow-curseforge-addons.timer
systemctl --user enable --now wow-curseforge-addons-wake.service
systemctl --user --no-pager --full status wow-curseforge-addons.timer | sed -n '1,20p' || true
systemctl --user --no-pager --full status wow-curseforge-addons-wake.service | sed -n '1,12p' || true
echo "Timer installed. Manual run: ${REPO_ROOT}/scripts/update-curseforge-addons.sh"
