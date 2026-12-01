#!/bin/bash
# Install worktracker into ~/worktracker and start it.
set -e
DEST="$HOME/worktracker"
SRC="$(cd "$(dirname "$0")" && pwd)"
AGENTS="$HOME/Library/LaunchAgents"
PY="$(command -v python3 || echo /usr/bin/python3)"

echo "Installing into $DEST"
mkdir -p "$DEST" "$AGENTS"
cp "$SRC"/worklog*.py "$DEST"/
[ -f "$SRC/icon.png" ] && cp "$SRC/icon.png" "$DEST"/

# --- a small app bundle, so the window has a name and an icon
APP="$DEST/WorkTracker.app"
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
exec "$PY" "$DEST/worklog_window.py"
LAUNCH
chmod +x "$APP/Contents/MacOS/WorkTracker"
[ -f "$DEST/icon.png" ] && sips -s format icns "$DEST/icon.png" \
    --out "$APP/Contents/Resources/icon.icns" >/dev/null 2>&1 || true
touch "$APP"

# --- the counting loop
cat > "$AGENTS/com.worktracker.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>com.worktracker</string>
    <key>ProgramArguments</key>
    <array>
        <string>/usr/bin/python3</string>
        <string>$DEST/worklog.py</string>
        <string>watch</string>
    </array>
    <key>RunAtLoad</key><true/>
    <key>KeepAlive</key><true/>
    <key>StandardErrorPath</key><string>/tmp/worktracker.err</string>
</dict>
</plist>
PLIST

# --- the nightly spreadsheet
cat > "$AGENTS/com.worktracker.excel.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>com.worktracker.excel</string>
    <key>ProgramArguments</key>
    <array>
        <string>$PY</string>
        <string>$DEST/worklog_excel.py</string>
    </array>
    <key>StartCalendarInterval</key>
    <dict><key>Hour</key><integer>23</integer><key>Minute</key><integer>50</integer></dict>
    <key>StandardErrorPath</key><string>/tmp/worktracker-excel.err</string>
</dict>
</plist>
PLIST

for job in com.worktracker com.worktracker.excel; do
    launchctl unload "$AGENTS/$job.plist" 2>/dev/null || true
    launchctl load "$AGENTS/$job.plist"
done

echo
echo "Done. Counting has started."
echo
echo "  open $APP            the floating window"
echo "  python3 $DEST/worklog.py today"
echo "  python3 $DEST/worklog.py week"
echo
echo "A shortcut is handy:"
echo "  echo \"alias work='python3 $DEST/worklog.py'\" >> ~/.zshrc && source ~/.zshrc"
echo
echo "Set your weekly hours at the top of $DEST/worklog.py"
echo "For the menu bar item:  pip3 install rumps && python3 $DEST/worklog_menubar.py"
