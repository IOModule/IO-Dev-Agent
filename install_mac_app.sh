#!/usr/bin/env bash
# Installs "IO Dev Agent.app" into ~/Applications for any macOS user (Intel or Apple Silicon)
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_BUNDLE="${HOME}/Applications/IO Dev Agent.app"
mkdir -p "${APP_BUNDLE}/Contents/MacOS" "${APP_BUNDLE}/Contents/Resources"

cat > "${APP_BUNDLE}/Contents/Info.plist" << 'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key>
  <string>IO Dev Agent</string>
  <key>CFBundleDisplayName</key>
  <string>IO Dev Agent</string>
  <key>CFBundleIdentifier</key>
  <string>com.iomodule.io-dev-agent</string>
  <key>CFBundleVersion</key>
  <string>1.2.0</string>
  <key>CFBundleShortVersionString</key>
  <string>1.2.0</string>
  <key>CFBundleExecutable</key>
  <string>IO-Dev-Agent</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleIconFile</key>
  <string>AppIcon</string>
  <key>NSHighResolutionCapable</key>
  <true/>
</dict>
</plist>
EOF

if [ -f "${APP_DIR}/assets/AppIcon.icns" ]; then
  cp "${APP_DIR}/assets/AppIcon.icns" "${APP_BUNDLE}/Contents/Resources/AppIcon.icns"
fi

cat > "${APP_BUNDLE}/Contents/MacOS/IO-Dev-Agent" << EOF
#!/usr/bin/env bash
set -euo pipefail
export PATH="/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin:\${PATH:-}"
APP_DIR="${APP_DIR}"
PORT="8765"
URL="http://localhost:\${PORT}/"
LOG_FILE="\${APP_DIR}/io_dev_agent.log"
PYTHON_BIN="\$(command -v python3 || echo /usr/bin/python3)"

if "\$PYTHON_BIN" -c "import socket, sys; s = socket.socket(); s.settimeout(0.4); sys.exit(0 if s.connect_ex(('127.0.0.1', \${PORT})) == 0 else 1)" 2>/dev/null; then
  open "\$URL"
  exit 0
fi

cd "\$APP_DIR"
nohup "\$PYTHON_BIN" -m io_dev_agent.cli gui --port "\$PORT" >"\$LOG_FILE" 2>&1 &
exit 0
EOF

chmod +x "${APP_BUNDLE}/Contents/MacOS/IO-Dev-Agent"
touch "${APP_BUNDLE}"
echo "Installed: ${APP_BUNDLE}"
echo "You can now launch 'IO Dev Agent' from ~/Applications or Spotlight!"
