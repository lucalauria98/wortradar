#!/bin/bash
# Baut WortRadar.app auf dem Schreibtisch – zum Starten per Doppelklick.
# Erneut ausführen, falls sich der Projektpfad mal ändert: bash tools/make_app.sh
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP="$HOME/Desktop/WortRadar.app"
MACOS_DIR="$APP/Contents/MacOS"

rm -rf "$APP"
mkdir -p "$MACOS_DIR"

cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>WortRadar</string>
  <key>CFBundleDisplayName</key><string>WortRadar</string>
  <key>CFBundleIdentifier</key><string>de.lucalauria.wortradar</string>
  <key>CFBundleVersion</key><string>1.0</string>
  <key>CFBundleExecutable</key><string>WortRadar</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSUIElement</key><false/>
</dict>
</plist>
PLIST

cat > "$MACOS_DIR/WortRadar" <<SCRIPT
#!/bin/bash
# Von make_app.sh erzeugt – nicht von Hand bearbeiten, sondern tools/make_app.sh anpassen.
DIR="$PROJECT_DIR"
PORT=8000
URL="http://localhost:\$PORT"
LOG="\$DIR/wortradar.log"

cd "\$DIR" || { osascript -e 'display alert "WortRadar" message "Projektordner nicht gefunden: '"\$DIR"'"'; exit 1; }

# Läuft schon? Dann nur Browser öffnen.
if curl -s -o /dev/null --max-time 1 "\$URL"; then
  open "\$URL"
  exit 0
fi

source .venv/bin/activate
nohup python -m web --port "\$PORT" > "\$LOG" 2>&1 &
disown

for i in \$(seq 1 60); do
  if curl -s -o /dev/null --max-time 1 "\$URL"; then
    open "\$URL"
    exit 0
  fi
  sleep 0.5
done

osascript -e 'display alert "WortRadar" message "Server ist nach 30s nicht gestartet. Log: '"\$LOG"'"'
SCRIPT

chmod +x "$MACOS_DIR/WortRadar"
echo "Fertig: $APP"
