#!/bin/bash
# Stop stint and remove its background jobs.
# Your hours are left where they are.
AGENTS="$HOME/Library/LaunchAgents"
DATA="${STINT_HOME:-${WORKTRACKER_HOME:-$HOME/stint}}"
for job in com.stint com.stint.excel com.stint.menubar \
           com.stint.breaks; do
    launchctl unload "$AGENTS/$job.plist" 2>/dev/null
    rm -f "$AGENTS/$job.plist"
done
pkill -f worklog_window.py 2>/dev/null
pkill -f worklog_menubar.py 2>/dev/null
pkill -f worklog_breaks.py 2>/dev/null
echo "Stopped."
echo "Your hours are still in $DATA - delete that folder yourself if you"
echo "want them gone. The code is wherever you cloned it."
