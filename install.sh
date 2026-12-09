#!/bin/bash
# Set up stint. The code stays where you cloned it; your hours and
# settings live in a separate folder, so updating never touches them.
set -e

CODE="$(cd "$(dirname "$0")" && pwd)"
DATA="${STINT_HOME:-${WORKTRACKER_HOME:-$HOME/stint}}"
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
    <dict><key>STINT_HOME</key><string>$DATA</string></dict>
    $EXTRA
    <key>StandardErrorPath</key><string>/tmp/$label.err</string>
</dict>
</plist>
PLIST
}

# --- the counter, always running
EXTRA='<key>RunAtLoad</key><true/>
    <key>KeepAlive</key><true/>'
write_agent com.stint "$PY" "$CODE/worklog.py" watch

# --- the spreadsheet, nightly
EXTRA='<key>StartCalendarInterval</key>
    <dict><key>Hour</key><integer>23</integer><key>Minute</key><integer>50</integer></dict>'
write_agent com.stint.excel "$PY" "$CODE/worklog_excel.py"

# --- the hourly nudge to stand up
EXTRA='<key>RunAtLoad</key><true/>
    <key>KeepAlive</key><true/>'
write_agent com.stint.breaks "$PY" "$CODE/worklog_breaks.py"

# --- the menu bar item
EXTRA='<key>RunAtLoad</key><true/>
    <key>KeepAlive</key><true/>'
write_agent com.stint.menubar "$PY" "$CODE/worklog_menubar.py"

# --- a small app bundle for the window, kept with your data
#
# The executable has to live inside the bundle. Point it at the python in
# /Library/Frameworks and macOS walks up from that path, finds the Python.app
# inside the framework, and treats the whole thing as Python - rocket icon in
# the Dock, "Python" in the menu bar, and this Info.plist ignored. A copy of
# the same binary sitting in Contents/MacOS makes Stint the app instead.
APP="$DATA/Stint.app"
PYHOME="$("$PY" -c 'import sys; print(sys.base_prefix)' 2>/dev/null || true)"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key>            <string>Stint</string>
    <key>CFBundleDisplayName</key>     <string>Stint</string>
    <key>CFBundleIdentifier</key>      <string>com.stint.window</string>
    <key>CFBundleExecutable</key>      <string>Stint</string>
    <key>CFBundleIconFile</key>        <string>icon</string>
    <key>CFBundlePackageType</key>     <string>APPL</string>
    <key>NSHighResolutionCapable</key> <true/>
    <key>LSUIElement</key>             <true/>
</dict>
</plist>
PLIST

# A copy of python, so the thing macOS sees running is inside the bundle.
cp "$PY" "$APP/Contents/MacOS/stint-python" 2>/dev/null || true

cat > "$APP/Contents/MacOS/Stint" <<LAUNCH
#!/bin/bash
export STINT_HOME="$DATA"
HERE="\$(cd "\$(dirname "\$0")" && pwd)"

# The copied python needs telling where its own library lives.
if [ -x "\$HERE/stint-python" ] && PYTHONHOME="$PYHOME" "\$HERE/stint-python" -c "" 2>/dev/null; then
    export PYTHONHOME="$PYHOME"
    exec "\$HERE/stint-python" "$CODE/worklog_window.py" >> "$DATA/window.log" 2>&1
fi
exec "$PY" "$CODE/worklog_window.py" >> "$DATA/window.log" 2>&1
LAUNCH
chmod +x "$APP/Contents/MacOS/Stint"

# sips cannot turn a png straight into an icns. Resize, then iconutil.
if [ -f "$CODE/icon.png" ]; then
    SET="$(mktemp -d)/icon.iconset"
    mkdir -p "$SET"
    for s in 16 32 128 256 512; do
        sips -z $s $s "$CODE/icon.png" --out "$SET/icon_${s}x${s}.png" >/dev/null 2>&1 || true
        sips -z $((s*2)) $((s*2)) "$CODE/icon.png" \
             --out "$SET/icon_${s}x${s}@2x.png" >/dev/null 2>&1 || true
    done
    iconutil -c icns "$SET" -o "$APP/Contents/Resources/icon.icns" >/dev/null 2>&1 || true
    rm -rf "$(dirname "$SET")"
fi
touch "$APP"

# --- your hours, asked once
if [ ! -f "$DATA/settings.json" ]; then
    STINT_HOME="$DATA" "$PY" "$CODE/worklog.py" setup
else
    echo "Keeping the settings already in $DATA/settings.json"
fi

for job in com.stint com.stint.excel com.stint.breaks com.stint.menubar; do
    launchctl unload "$AGENTS/$job.plist" 2>/dev/null || true
    launchctl load "$AGENTS/$job.plist"
done

SHELLRC="$HOME/.zshrc"
LINE="alias stint='STINT_HOME=\"$DATA\" python3 \"$CODE/worklog.py\"'"
if ! grep -qF "alias stint=" "$SHELLRC" 2>/dev/null; then
    echo "$LINE" >> "$SHELLRC"
    echo
    echo "Added a 'stint' shortcut to $SHELLRC"
fi

cat <<DONE

Counting has started. Open a new Terminal tab, then:

   stint today
   stint week
   open $APP

Optional:
   pip3 install openpyxl     the spreadsheet (CSV is written without it)
   pip3 install rumps        the menu bar item

To change your hours later:  stint setup
DONE
