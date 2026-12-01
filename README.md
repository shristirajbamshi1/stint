# worktracker

A quiet work-hours tracker for macOS. It samples every 20 seconds whether
you are at the keyboard and which app is in front, and turns that into
daily, weekly and monthly hours against a target you set. No accounts, no
network, no cloud — a plain text log in a folder on your Mac.

It was built for someone doing part-time research who needed to know how
many hours they had actually worked, and how far ahead or behind their
contracted week they were.

## What you get

- **A background counter.** One minute of work recorded per minute at the
  keyboard. It starts at login and needs nothing from you.
- **A floating window.** Today's hours, progress against your daily
  target, your week, your running surplus or deficit, and where the time
  went by app or by activity — for the day, week, month, or any range.
- **A menu bar item.** `1:47 / 4:26 (41m)` — today, your target, and the
  sitting you are in. Click it for the window.
- **A spreadsheet.** Rebuilt nightly: a dashboard with a monthly chart,
  every sitting, every day, each week laid out with a running balance,
  and a monthly summary.
- **Hand-entered time.** Work away from the Mac, or from before you
  installed this, added by date and counted everywhere.
- **Days off.** Leave reduces that week's target instead of leaving a
  hole in it.
- **Detours.** Time to leave out — side projects, personal errands —
  subtracted without touching the underlying record.

## Installing

Requires macOS and Python 3. Then:

```
git clone https://github.com/shristirajbamshi1/worktracker.git
cd worktracker
./install.sh
```

That copies the scripts to `~/worktracker`, builds a small app bundle for
the window, and starts the background counter at login.

A shortcut is worth having:

```
echo "alias work='python3 ~/worktracker/worklog.py'" >> ~/.zshrc
source ~/.zshrc
```

Optional extras:

```
pip3 install openpyxl     # the spreadsheet (CSV is written without it)
pip3 install rumps        # the menu bar item
```

**Put your own hours in.** Open `~/worktracker/worklog.py` and set:

```python
WEEKLY_TARGET_HOURS = 37.5
WORK_WEEKDAYS       = (0, 1, 2, 3, 4)     # Monday = 0
```

## Using it

```
work today                      today in detail
work week                       this week against your target
work balance                    surplus or deficit, week by week
work day friday                 any past day
work activity week              time by activity rather than by app
work add monday 09:00-12:00     time you spent away from the Mac
work off 24 Dec to 2 Jan        days off
work detour 2:00 side project   time to leave out
work manual / leave / detours   what you have entered, numbered
work remove 3 / unoff 2         take one out
work restore                    put back the last thing removed
```

The window and the menu bar item do the same things with buttons.

## Where your data lives

Everything sits in `~/worktracker` as plain text you can read and edit:

| File | What it holds |
|---|---|
| `activity.log` | one line per 20-second sample: time, app, flags |
| `manual.txt` | time you entered by hand |
| `leave.txt` | days off |
| `detour.txt` | time to leave out of the totals |
| `activities.txt` | which apps count as which activity |
| `worktime.xlsx` | the generated spreadsheet |

Nothing leaves your Mac. `.gitignore` keeps all of it out of git.

## What it can and cannot see

It reads two things from macOS, both without special permission: how long
since your last keystroke or mouse move, and the name of the frontmost
app. It cannot see what you typed, what was on screen, or which document
you had open.

That also sets the limits. Time away from the Mac — reading on paper,
thinking, a meeting in someone else's office — is invisible, so add it by
hand. The app in front is where attention was, not what your machine was
doing: a long render while you read something else counts against the
thing you were reading. And on this design, every minute at the keyboard
on this user account counts as work, so it suits a profile used for work
and not much else.

## Licence

MIT. Do as you like with it.
