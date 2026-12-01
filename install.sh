#!/bin/bash
# Set up worktracker. The code stays where you cloned it; your hours and
# settings live in a separate folder, so updating never touches them.
set -e

CODE="$(cd "$(dirname "$0")" && pwd)"
DATA="${WORKTRACKER_HOME:-$HOME/worktracker}"
AGENTS="$HOME/Library/LaunchAgents"
PY="$(command -v python3 || echo /usr/bin/python3)"

echo "Code:  $CODE"
echo "Hours: $DATA"
echo

mkdir -p "$DATA" "$AGENTS"

write_agent() {                       # label, then the arguments
    local label="$1"; shift
    local args=""
    for a in "$@"; do
        args="$args
        <string>$a</string>"
    done
    cat > "$AGENTS/$label.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>$label</string>
    <key>ProgramArguments</key>
    <array>$args
    </array>
    <key>EnvironmentVariables</key>
    <dict><key>WORKTRACKER_HOME</key><string>$DATA</string></dict>
    $EXTRA
    <key>StandardErrorPath</key><string>/tmp/$label.err</string>
</dict>
</plist>
PLIST
}

# --- the counter, always running
EXTRA='<key>RunAtLoad</key><true/>
    <key>KeepAlive</key><true/>'
write_agent com.worktracker "$PY" "$CODE/worklog.py" watch

# --- the spreadsheet, nightly
EXTRA='<key>StartCalendarInterval</key>
    <dict><key>Hour</key><integer>23</integer><key>Minute</key><integer>50</integer></dict>'
write_agent com.worktracker.excel "$PY" "$CODE/worklog_excel.py"

# --- the hourly nudge to stand up
EXTRA='<key>RunAtLoad</key><true/>
    <key>KeepAlive</key><true/>'
write_agent com.worktracker.breaks "$PY" "$CODE/worklog_breaks.py"

# --- a small app bundle for the window, kept with your data
APP="$DATA/WorkTracker.app"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key>            <string>WorkTracker</string>
    <key>CFBundleDisplayName</key>     <string>Work Tracker</string>
    <key>CFBundleIdentifier</key>      <string>com.worktracker.window</string>
    <key>CFBundleExecutable</key>      <string>WorkTracker</string>
    <key>CFBundleIconFile</key>        <string>icon</string>
    <key>CFBundlePackageType</key>     <string>APPL</string>
    <key>NSHighResolutionCapable</key> <true/>
</dict>
</plist>
PLIST
cat > "$APP/Contents/MacOS/WorkTracker" <<LAUNCH
#!/bin/bash
export WORKTRACKER_HOME="$DATA"
exec "$PY" "$CODE/worklog_window.py"
LAUNCH
chmod +x "$APP/Contents/MacOS/WorkTracker"
[ -f "$CODE/icon.png" ] && sips -s format icns "$CODE/icon.png" \
    --out "$APP/Contents/Resources/icon.icns" >/dev/null 2>&1 || true
touch "$APP"

# --- your hours, asked once
if [ ! -f "$DATA/settings.json" ]; then
    WORKTRACKER_HOME="$DATA" "$PY" "$CODE/worklog.py" setup
else
    echo "Keeping the settings already in $DATA/settings.json"
fi

for job in com.worktracker com.worktracker.excel com.worktracker.breaks; do
    launchctl unload "$AGENTS/$job.plist" 2>/dev/null || true
    launchctl load "$AGENTS/$job.plist"
done

SHELLRC="$HOME/.zshrc"
LINE="alias work='WORKTRACKER_HOME=\"$DATA\" python3 \"$CODE/worklog.py\"'"
if ! grep -qF "alias work=" "$SHELLRC" 2>/dev/null; then
    echo "$LINE" >> "$SHELLRC"
    echo
    echo "Added a 'work' shortcut to $SHELLRC"
fi

cat <<DONE

Counting has started. Open a new Terminal tab, then:

   work today
   work week
   open $APP

Optional:
   pip3 install openpyxl     the spreadsheet (CSV is written without it)
   pip3 install rumps        the menu bar item

To change your hours later:  work setup
DONE
