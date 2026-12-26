#!/usr/bin/env bash
# Installs a desktop menu launcher for IO Dev Agent on Linux / Raspberry Pi
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
DESKTOP_DIR="${HOME}/.local/share/applications"
mkdir -p "${DESKTOP_DIR}"

cat > "${DESKTOP_DIR}/io-dev-agent.desktop" << EOF
[Desktop Entry]
Type=Application
Name=IO Dev Agent
Comment=Electronics Wiring Mapper & Shared Dev Library Studio
Exec=${APP_DIR}/start_linux.sh
Path=${APP_DIR}
Terminal=false
Categories=Education;Electronics;Development;
EOF

chmod +x "${APP_DIR}/start_linux.sh" "${DESKTOP_DIR}/io-dev-agent.desktop"
echo "Installed desktop launcher: ${DESKTOP_DIR}/io-dev-agent.desktop"
