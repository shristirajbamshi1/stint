#!/bin/bash
# Stop worktracker and remove its background jobs.
# Your hours are left where they are.
AGENTS="$HOME/Library/LaunchAgents"
DATA="${WORKTRACKER_HOME:-$HOME/worktracker}"
for job in com.worktracker com.worktracker.excel com.worktracker.menubar \
           com.worktracker.breaks; do
    launchctl unload "$AGENTS/$job.plist" 2>/dev/null
    rm -f "$AGENTS/$job.plist"
done
pkill -f worklog_window.py 2>/dev/null
pkill -f worklog_menubar.py 2>/dev/null
pkill -f worklog_breaks.py 2>/dev/null
echo "Stopped."
echo "Your hours are still in $DATA - delete that folder yourself if you"
echo "want them gone. The code is wherever you cloned it."
