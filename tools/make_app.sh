#!/bin/bash
# Baut WortRadar.app auf dem Schreibtisch – zum Starten per Doppelklick.
#
#   bash tools/make_app.sh            # LOKAL (Standard): lokales Postgres, Datenbank "wortradar", ohne Login
#   bash tools/make_app.sh --online   # ONLINE: Supabase aus der .env (wie vor der lokalen Phase)
#
# Der Modus wird fest ins Startskript der App geschrieben. Erneut ausführen, wenn sich der Projektpfad
# oder der Modus ändert.
set -euo pipefail

MODE="lokal"
case "${1:-}" in
  "" | --lokal) MODE="lokal" ;;
  --online) MODE="online" ;;
  *) echo "Aufruf: bash tools/make_app.sh [--lokal | --online]" >&2; exit 2 ;;
esac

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
MODE="$MODE"
PORT=8000
URL="http://localhost:\$PORT"
LOG="\$DIR/wortradar.log"
PIDFILE="\$DIR/.wortradar.pid"
MODEFILE="\$DIR/.wortradar.mode"

# Aus dem Finder gestartet ist der PATH fast leer.
export PATH="/opt/homebrew/bin:/opt/homebrew/opt/postgresql@16/bin:/usr/local/bin:\$PATH"

alert() { osascript -e "display alert \"WortRadar\" message \"\$1\""; }

cd "\$DIR" || { alert "Projektordner nicht gefunden: \$DIR"; exit 1; }

up() { curl -s -o /dev/null --max-time 1 "\$URL"; }

# PID unseres Servers: aus der PID-Datei, sonst wer auf dem Port lauscht (nur wenn es "python -m web" ist).
server_pid() {
  local pid=""
  [ -f "\$PIDFILE" ] && pid="\$(cat "\$PIDFILE" 2>/dev/null)"
  if [ -z "\$pid" ] || ! kill -0 "\$pid" 2>/dev/null; then
    pid="\$(lsof -ti tcp:\$PORT -sTCP:LISTEN 2>/dev/null | head -1)"
  fi
  if [ -n "\$pid" ] && ps -p "\$pid" -o command= 2>/dev/null | grep -q -- "-m web"; then
    echo "\$pid"
  fi
}

# Läuft schon?
if up; then
  if [ "\$(cat "\$MODEFILE" 2>/dev/null)" = "\$MODE" ]; then
    open "\$URL"
    exit 0
  fi
  # Läuft im anderen Modus (oder unbekannt): beenden und im richtigen Modus neu starten.
  PID="\$(server_pid)"
  if [ -z "\$PID" ]; then
    alert "Auf Port \$PORT läuft schon etwas anderes (kein WortRadar). Bitte beenden und nochmal starten."
    exit 1
  fi
  kill "\$PID" 2>/dev/null
  for i in \$(seq 1 10); do
    up || break
    sleep 0.5
  done
  if up; then
    alert "Der laufende Server (PID \$PID) lässt sich nicht beenden."
    exit 1
  fi
fi

if [ "\$MODE" = "lokal" ]; then
  # Lokales Postgres (Homebrew) bei Bedarf starten und kurz warten.
  if ! pg_isready -q 2>/dev/null; then
    brew services start postgresql@16 >/dev/null 2>&1
    for i in \$(seq 1 20); do
      pg_isready -q 2>/dev/null && break
      sleep 0.5
    done
  fi
  if ! pg_isready -q 2>/dev/null; then
    alert "Lokale Datenbank startet nicht. Prüfen mit: brew services list"
    exit 1
  fi
  # Leere Werte überschreibt die .env nicht -> kein Login, keine Supabase-Verbindung.
  export DATABASE_URL="postgresql://localhost:5432/wortradar"
  export SUPABASE_URL=""
  export SUPABASE_ANON_KEY=""
fi

source .venv/bin/activate
nohup python -m web --port "\$PORT" > "\$LOG" 2>&1 &
echo \$! > "\$PIDFILE"
echo "\$MODE" > "\$MODEFILE"
disown

for i in \$(seq 1 60); do
  if up; then
    open "\$URL"
    exit 0
  fi
  sleep 0.5
done

alert "Server ist nach 30s nicht gestartet. Log: \$LOG"
SCRIPT

chmod +x "$MACOS_DIR/WortRadar"
echo "Fertig ($MODE): $APP"
