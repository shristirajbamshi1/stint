#!/bin/bash
# Stop and remove worktracker. Your log files are left alone.
AGENTS="$HOME/Library/LaunchAgents"
for job in com.worktracker com.worktracker.excel com.worktracker.menubar \
           com.worktracker.window; do
    launchctl unload "$AGENTS/$job.plist" 2>/dev/null
    rm -f "$AGENTS/$job.plist"
done
pkill -f worklog_window.py 2>/dev/null
pkill -f worklog_menubar.py 2>/dev/null
echo "Stopped and unloaded."
echo "Your data is still in ~/worktracker - delete that folder yourself"
echo "if you want it gone."
