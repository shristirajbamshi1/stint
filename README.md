# stint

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
- **A nudge after an hour.** Once you have worked an hour without
  stopping, a short routine appears — take a break, then drink water —
  a minute each with a countdown. Nothing fires when you are away from
  the Mac, and a real break resets the hour.
- **Detours.** Time to leave out — side projects, personal errands —
  subtracted without touching the underlying record.

## Installing

Requires macOS and Python 3.

```
git clone https://github.com/shristirajbamshi1/stint.git
cd stint
./install.sh
```

It asks three questions — how many hours a week, which days you work,
and whether to watch a particular program — then starts counting and
adds a `stint` shortcut to your shell.

Optional extras:

```
pip3 install openpyxl     # the spreadsheet (CSV is written without it)
pip3 install rumps        # the menu bar item
```

## Code here, hours there

The code stays in the folder you cloned. Your hours, settings and
generated spreadsheet live in `~/stint`, which nothing in this
repository ever writes to. So updating is just:

```
git pull
```

Nothing of yours is touched. Point `STINT_HOME` somewhere else if
you would rather your data lived elsewhere:

```
STINT_HOME=~/Documents/hours ./install.sh
```

## Settings

`stint setup` covers the common ones. Everything else is in
`~/stint/settings.json`:

| Setting | Default | What it does |
|---|---|---|
| `weekly_target_hours` | 37.5 | hours you are contracted for |
| `work_weekdays` | `[0,1,2,3,4]` | Monday is 0 |
| `daily_target_hours` | `{}` | different hours on different days, e.g. `{"0": 6, "4": 3}` |
| `idle_limit_seconds` | 300 | how long away from the keyboard still counts |
| `gap_minutes` | 20 | a quiet stretch longer than this starts a new sitting |
| `sample_seconds` | 20 | how often it looks |
| `watch_processes` | `[]` | names to watch in the process list, for "open" and "busy" figures |
| `busy_cpu_percent` | 10 | CPU above which a watched program counts as busy |
| `breaks` | `{}` | the break routine: `{"from_hour": 9, "to_hour": 17, "after_minutes": 60, "snooze_minutes": 10}` |

Set `daily_target_hours` and the weekly figure becomes a total rather
than something divided evenly — useful for a contract like six hours on
Monday and three on Friday.

Which apps count as which activity is a separate file,
`~/stint/activities.txt`, written the first time you run
`stint activity`.

## Using it

```
stint setup                     your hours, any time
stint settings                  what it is using now
stint today                     today in detail
stint week                      this week against your target
stint balance                   surplus or deficit, week by week
stint day friday                any past day
stint activity week             time by activity rather than by app
stint add monday 09:00-12:00    time you spent away from the Mac
stint off 24 Dec to 2 Jan       days off
stint detour 2:00 side project  time to leave out
stint manual / leave / detours  what you have entered, numbered
stint remove 3 / unoff 2        take one out
stint restore                   put back the last thing removed
```

The window and the menu bar item do the same things with buttons.
The break routine runs on its own once installed.

## Where your data lives

Everything sits in `~/stint` as plain text you can read and edit:

| File | What it holds |
|---|---|
| `activity.log` | one line per 20-second sample: time, app, flags |
| `manual.txt` | time you entered by hand |
| `leave.txt` | days off |
| `detour.txt` | time to leave out of the totals |
| `activities.txt` | which apps count as which activity |
| `settings.json` | your hours and the handful of other settings |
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
