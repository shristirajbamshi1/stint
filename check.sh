#!/bin/bash
# Is stint actually working? Run this any time:  bash check.sh
CODE="$(cd "$(dirname "$0")" && pwd)"
DATA="${STINT_HOME:-${WORKTRACKER_HOME:-$HOME/stint}}"
PY="$(command -v python3 || echo /usr/bin/python3)"
APP="$DATA/Stint.app"
good=0; bad=0

yes() { printf "  ok     %s\n" "$1"; good=$((good+1)); }
no()  { printf "  BROKEN %s\n" "$1"; bad=$((bad+1)); }
hm()  { printf "  -      %s\n" "$1"; }

echo
echo "Code:  $CODE"
echo "Hours: $DATA"
echo

echo "Counting"
if [ -f "$DATA/activity.log" ]; then
    age=$("$PY" - "$DATA/activity.log" <<'PYEOF'
import sys, datetime
try:
    last = [l for l in open(sys.argv[1]) if l.strip()][-1]
    when = datetime.datetime.strptime(" ".join(last.split()[:2]),
                                      "%Y-%m-%d %H:%M:%S")
    print(int((datetime.datetime.now() - when).total_seconds()))
except Exception:
    print(-1)
PYEOF
)
    if [ "$age" -lt 0 ]; then
        no "cannot read the last line of activity.log"
    elif [ "$age" -lt 120 ]; then
        yes "last sample ${age}s ago"
    elif [ "$age" -lt 1800 ]; then
        hm "last sample $((age / 60))m ago - fine if you were away"
    else
        no "last sample $((age / 60))m ago - counting has stopped"
    fi
else
    no "no activity.log in $DATA"
fi

echo
echo "Background jobs"
for job in com.stint com.stint.breaks com.stint.menubar com.stint.excel; do
    line="$(launchctl list | awk -v j="$job" '$3 == j')"
    if [ -z "$line" ]; then
        no "$job is not loaded"
        continue
    fi
    pid="$(echo "$line" | awk '{print $1}')"
    code="$(echo "$line" | awk '{print $2}')"
    if [ "$pid" != "-" ]; then
        yes "$job running (pid $pid)"
    elif [ "$job" = "com.stint.excel" ]; then
        hm "$job waits for 23:50 (last exit $code)"
    else
        no "$job is loaded but not running (last exit $code)"
    fi
done

echo
echo "Windows"
stuck="$(pgrep -f 'worklog_breaks.py (now|detour)' || true)"
if [ -n "$stuck" ]; then
    for pid in $stuck; do
        no "a break window has been open since $(ps -p "$pid" -o lstart= 2>/dev/null)"
    done
    echo "         close it with:  kill $stuck"
else
    yes "no break window left hanging"
fi
if pgrep -qf worklog_window.py; then
    yes "the dashboard is open"
else
    hm "the dashboard is closed (open $APP)"
fi

echo
echo "The app"
if [ -x "$APP/Contents/MacOS/stint-python" ]; then
    yes "runs its own copy of python, so macOS calls it Stint"
else
    no "no python inside the bundle - it will show as Python in the Dock"
fi
grep -q LSUIElement "$APP/Contents/Info.plist" 2>/dev/null \
    && yes "stays out of the Dock" || no "no LSUIElement in Info.plist"
[ -f "$APP/Contents/Resources/icon.icns" ] \
    && yes "has its icon" || no "icon.icns was never built"

echo
echo "Python bits"
for mod in tkinter AppKit rumps openpyxl; do
    if "$PY" -c "import $mod" 2>/dev/null; then
        yes "$mod"
    elif [ "$mod" = "openpyxl" ]; then
        hm "openpyxl missing - the spreadsheet falls back to CSV"
    else
        no "$mod missing - pip3 install $mod"
    fi
done

echo
echo "Recent complaints"
found=0
for log in /tmp/com.stint*.err; do
    [ -s "$log" ] || continue
    # chatter is not a complaint
    recent="$(grep -v -e '^spaces: ' -e '^already ' -e '^A break after ' \
                      -e '^detour ended ' "$log" | tail -3)"
    [ -n "$recent" ] || continue
    found=1
    echo "  $log"
    echo "$recent" | sed 's/^/      /'
done
[ "$found" = 0 ] && yes "the logs are empty"

echo
if [ "$bad" = 0 ]; then
    echo "All good - $good checks passed."
else
    echo "$bad thing(s) need attention, $good fine."
fi
