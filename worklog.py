#!/usr/bin/env python3
"""Work-time tracker.

This Mac profile is used for work only, so any time at the keyboard counts.
A background process samples every 20 seconds: how long since your last
keystroke or mouse move, which app has focus, and whether a program you
name is running or using CPU.

    stint watch              # the loop the timer runs
    stint today              # today in detail
    stint week               # this week against your target
    stint week last          # the week before
    stint balance            # surplus/deficit, week by week
    stint day yesterday      # one day
    stint day 2026-11-28     # ...by date
    stint day friday         # ...by weekday (most recent)
    stint report --days 30   # several days at once
    stint leave              # days off that reduce the target
    stint off 2026-12-24     # mark a day off
    stint off 24 Dec to 2 Jan
    stint off friday half
    stint unoff 2            # drop day-off entry 2
    stint activity           # time by activity, today
    stint activity week      # ...this week
    stint activity month
    stint detour start reading the news   # and later, stint detour stop
    stint detour 09:00-10:30 building the tracker
    stint detour monday 1:30 side project
    stint detours             # time excluded, and why
    stint undetour 2
    stint restore            # put back the last thing removed
    stint add 2026-11-28 09:30-12:51 writing
    stint add 2026-11-26 2:30 Claude
    stint manual             # hand-entered time on record
    stint undo               # drop the last entry you added
    stint remove 3           # drop entry 3 from that list
    stint setup              # set your hours, first time
    stint settings           # show them
    stint probe              # check it can read the Mac

The log is plain text in activity.log, in this folder. Days off go in
leave.txt, and time you add by hand - work away from the Mac, or days
before tracking started - goes in manual.txt. All three are read
together, so hand-entered time counts everywhere.
"""
import os, sys, time, json, datetime, subprocess, collections, warnings

# Where the code lives, and where your hours live. Keeping them apart
# means updating the code never touches your data or your settings.
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.expanduser(os.environ.get("STINT_HOME")
                          or os.environ.get("WORKTRACKER_HOME")
                          or "~/stint")

LOG           = os.path.join(DATA, "activity.log")
LEAVE_FILE    = os.path.join(DATA, "leave.txt")
MANUAL_FILE   = os.path.join(DATA, "manual.txt")
ACTIVITY_FILE = os.path.join(DATA, "activities.txt")
DETOUR_FILE   = os.path.join(DATA, "detour.txt")
TRASH_FILE    = os.path.join(DATA, "removed.txt")
SETTINGS_FILE = os.path.join(DATA, "settings.json")
RUNNING_FILE  = os.path.join(DATA, "detour_running.json")

DEFAULT_SETTINGS = {
    "weekly_target_hours": 37.5,
    "work_weekdays":       [0, 1, 2, 3, 4],      # Monday = 0
    "daily_target_hours":  {},                   # e.g. {"0": 6, "4": 3}
    "idle_limit_seconds":  300,
    "gap_minutes":         20,
    "sample_seconds":      20,
    "watch_processes":     [],
    "busy_cpu_percent":    10.0,
    "breaks":              {},                   # see worklog_breaks.py
    # Never counted as work: the lock screen, the password prompt, the
    # screen saver. Matched against the frontmost app's name.
    "ignore_apps":         ["loginwindow", "SecurityAgent",
                            "ScreenSaverEngine", "LockScreen"],
}


def load_settings():
    """Settings from settings.json, falling back to the defaults."""
    values = dict(DEFAULT_SETTINGS)
    try:
        with open(SETTINGS_FILE) as fh:
            stored = json.load(fh)
        if isinstance(stored, dict):
            values.update({k: v for k, v in stored.items()
                           if k in DEFAULT_SETTINGS})
    except (OSError, ValueError):
        pass
    return values


def save_settings(values):
    os.makedirs(DATA, exist_ok=True)
    merged = dict(DEFAULT_SETTINGS)
    merged.update(values)
    with open(SETTINGS_FILE, "w") as fh:
        json.dump(merged, fh, indent=2, sort_keys=True)
        fh.write("\n")
    return merged


SETTINGS = load_settings()

WEEKLY_TARGET_HOURS = float(SETTINGS["weekly_target_hours"])
WORK_WEEKDAYS       = tuple(int(d) for d in SETTINGS["work_weekdays"])
PER_DAY_HOURS       = {int(k): float(v)
                       for k, v in SETTINGS["daily_target_hours"].items()}
SAMPLE_SECONDS      = int(SETTINGS["sample_seconds"])
IDLE_LIMIT          = int(SETTINGS["idle_limit_seconds"])
GAP_MINUTES         = int(SETTINGS["gap_minutes"])
BUSY_CPU            = float(SETTINGS["busy_cpu_percent"])
PROJECT_MARKERS     = tuple(SETTINGS["watch_processes"])
IGNORE_APPS         = tuple(a.strip().lower()
                            for a in SETTINGS["ignore_apps"] if a.strip())


def ignored(app):
    """True for the lock screen and anything else that is not work."""
    return (app or "").strip().lower() in IGNORE_APPS

NEW_STAMP = "%Y-%m-%d %H:%M:%S"
OLD_STAMP = "%Y-%m-%d %H:%M"
WEEKDAYS  = ["monday", "tuesday", "wednesday", "thursday", "friday",
             "saturday", "sunday"]

DAILY_TARGET = (WEEKLY_TARGET_HOURS * 60.0 / len(WORK_WEEKDAYS)
                if WORK_WEEKDAYS else 0.0)        # minutes


def target_for_weekday(weekday):
    """Minutes expected on this weekday, before any leave."""
    if weekday in PER_DAY_HOURS:
        return PER_DAY_HOURS[weekday] * 60.0
    return DAILY_TARGET if weekday in WORK_WEEKDAYS else 0.0

LABELS = {
    "python": "Python", "python3": "Python", "code": "VS Code",
    "google chrome": "Chrome", "microsoft outlook": "Outlook",
    "microsoft word": "Word", "microsoft excel": "Excel",
    "microsoft teams": "Teams", "zoom.us": "Zoom", "iterm2": "iTerm",
    "system settings": "Settings",
}


# What counts as what. Edit activities.txt to change this without
# touching the code: one line per activity, "Activity: app, app, app".
DEFAULT_ACTIVITIES = {
    "Python":   ["Python"],
    "Coding":   ["Claude", "VS Code", "Code", "Terminal", "iTerm",
                 "Antigravity", "ChatGPT", "GitHub", "Coding", "Xcode"],
    "Writing":  ["Word", "Pages", "TeXShop", "Overleaf", "Writing",
                 "Documentation", "Obsidian"],
    "Reading":  ["Preview", "Skim", "Zotero", "Reading", "Books"],
    "Meeting":  ["Zoom", "Teams", "Meeting", "FaceTime"],
    "Admin":    ["Outlook", "Mail", "Excel", "Numbers", "Calendar", "Slack",
                 "Admin"],
    "Web":      ["Chrome", "Safari", "Firefox", "Arc"],
    "Other":    ["Finder", "Settings", "Notes", "Other", "manual", "work",
                 "Home", "Office"],
}

_ACTIVITY_INDEX = None


def load_activities():
    """{lowercased app name: activity}. activities.txt overrides."""
    global _ACTIVITY_INDEX
    if _ACTIVITY_INDEX is not None:
        return _ACTIVITY_INDEX
    index = {}
    for activity, apps in DEFAULT_ACTIVITIES.items():
        for app in apps:
            index[app.lower()] = activity
    if os.path.exists(ACTIVITY_FILE):
        with open(ACTIVITY_FILE) as fh:
            for raw in fh:
                line = raw.split("#")[0].strip()
                if not line or ":" not in line:
                    continue
                activity, apps = line.split(":", 1)
                for app in apps.split(","):
                    if app.strip():
                        index[app.strip().lower()] = activity.strip()
    _ACTIVITY_INDEX = index
    return index


def activity_for(name):
    """Which activity an app or imported label belongs to."""
    return load_activities().get((name or "").strip().lower(), "Other")


def write_default_activities():
    """Put the built-in grouping in a file so it can be edited."""
    if os.path.exists(ACTIVITY_FILE):
        return False
    with open(ACTIVITY_FILE, "w") as fh:
        fh.write("# Which apps count as which activity.\n")
        fh.write("# One line per activity:  Activity: app, app, app\n")
        fh.write("# Anything not listed here counts as Other.\n\n")
        for activity, apps in DEFAULT_ACTIVITIES.items():
            fh.write("%-9s %s\n" % (activity + ":", ", ".join(apps)))
    return True


def label_for(name):
    low = (name or "?").strip().lower()
    if low in LABELS:
        return LABELS[low]
    pretty = (name or "?").strip()
    for prefix in ("Microsoft ", "Google ", "Apple "):
        if pretty.startswith(prefix):
            pretty = pretty[len(prefix):]
    return pretty


# ---------------------------------------------------------------- the Mac

def idle_seconds():
    try:
        out = subprocess.run(["/usr/sbin/ioreg", "-c", "IOHIDSystem"],
                             capture_output=True, text=True, timeout=15).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for line in out.splitlines():
        if "HIDIdleTime" in line:
            digits = "".join(c for c in line.split("=")[-1] if c.isdigit())
            if digits:
                return int(digits) / 1_000_000_000.0
    return None


def frontmost_app():
    try:
        asn = subprocess.run(["/usr/bin/lsappinfo", "front"],
                             capture_output=True, text=True,
                             timeout=10).stdout.strip()
        if not asn:
            return "?"
        text = subprocess.run(["/usr/bin/lsappinfo", "info", "-only", "name", asn],
                              capture_output=True, text=True,
                              timeout=10).stdout.strip()
        return text.split('"')[-2] if '"' in text else (text or "?")
    except (OSError, subprocess.SubprocessError):
        return "?"


def msi_state():
    try:
        out = subprocess.run(["/bin/ps", "-Ao", "pcpu,command"],
                             capture_output=True, text=True, timeout=15).stdout
    except (OSError, subprocess.SubprocessError):
        return False, False
    open_, busy = False, False
    for line in out.splitlines()[1:]:
        if "worklog" in line:
            continue
        if not any(m in line for m in PROJECT_MARKERS):
            continue
        open_ = True
        try:
            if float(line.split(None, 1)[0]) >= BUSY_CPU:
                busy = True
        except (ValueError, IndexError):
            pass
    return open_, busy


# ---------------------------------------------------------------------- log

def last_stamp():
    try:
        with open(LOG, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            back = min(400, fh.tell())
            fh.seek(-back, os.SEEK_END)
            tail = fh.read().decode("utf-8", "replace").strip().splitlines()
        return tail[-1].split("\t")[0] if tail else None
    except (OSError, IndexError):
        return None


def sample(previous=None):
    idle = idle_seconds()
    open_, busy = msi_state()
    at_keyboard = idle is not None and idle <= IDLE_LIMIT
    if not (at_keyboard or busy):
        return None
    app = frontmost_app()
    if ignored(app) and not busy:
        return previous          # the Mac is locked, or asking for a password

    stamp = datetime.datetime.now().strftime(NEW_STAMP)
    if stamp == (previous if previous is not None else last_stamp()):
        return previous
    flags = []
    if open_:
        flags.append("msi")
    if busy:
        flags.append("busy")
    if not at_keyboard:
        flags.append("away")
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, "a") as fh:
        fh.write("\t".join([stamp, app] + flags) + "\n")
    return stamp


def watch():
    previous = last_stamp()
    while True:
        time.sleep(max(1.0, SAMPLE_SECONDS - (time.time() % SAMPLE_SECONDS)))
        try:
            previous = sample(previous) or previous
        except Exception:
            pass


def parse(raw):
    raw = raw.rstrip("\n")
    if not raw:
        return None
    if "\t" in raw:
        bits  = raw.split("\t")
        stamp = bits[0]
        app   = bits[1] if len(bits) > 1 else "?"
        flags = set(bits[2:])
    else:
        bits = raw.split(" ", 2)
        if len(bits) < 2:
            return None
        stamp = bits[0] + " " + bits[1]
        app   = bits[2] if len(bits) > 2 else "?"
        flags = set()
    for fmt, weight in ((NEW_STAMP, SAMPLE_SECONDS / 60.0), (OLD_STAMP, 1.0)):
        try:
            return datetime.datetime.strptime(stamp, fmt), app, flags, weight
        except ValueError:
            continue
    return None


def slot(when):
    """Round down to the sampling grid, so manual time can't double count."""
    return when.replace(second=(when.second // SAMPLE_SECONDS)
                        * SAMPLE_SECONDS, microsecond=0)


def parse_clock(text):
    for fmt in ("%H:%M", "%H.%M", "%H%M"):
        try:
            return datetime.datetime.strptime(text, fmt).time()
        except ValueError:
            continue
    return None


def parse_span(text):
    """'2:30' or '150m' or '2.5' -> minutes, else None."""
    text = text.strip().lower()
    try:
        if text.endswith("m"):
            return float(text[:-1])
        if text.endswith("h"):
            return float(text[:-1]) * 60
        if ":" in text:
            h, m = text.split(":")
            return int(h) * 60 + int(m)
        return float(text) * 60
    except ValueError:
        return None


def parse_manual_line(raw):
    """'2026-11-28 09:30-12:51 writing' -> (start, end, app), or None.

    The date may be written any way resolve_date understands: 2026-11-28,
    monday, yesterday, '28 Nov'. A two-word date is allowed.
    """
    line = raw.split("#")[0].strip()
    if not line:
        return None
    bits = line.split()
    if len(bits) < 2:
        return None

    day, rest = resolve_date(bits[0]), bits[1:]
    if day is None and len(bits) >= 3:
        day, rest = resolve_date(" ".join(bits[:2])), bits[2:]
    if day is None or not rest:
        return None

    # "09:30 12:51" means the same as "09:30-12:51": if the next word is
    # also a clock time, the two are a range, not a duration and a note.
    if (len(rest) >= 2 and "-" not in rest[0]
            and parse_clock(rest[0]) and parse_clock(rest[1])):
        rest = ["%s-%s" % (rest[0], rest[1])] + rest[2:]

    app  = " ".join(rest[1:]).strip() or "manual"
    span = rest[0]
    if "-" in span:
        a, b = span.split("-", 1)
        t1, t2 = parse_clock(a), parse_clock(b)
        if not t1 or not t2:
            return None
        start = datetime.datetime.combine(day, t1)
        end   = datetime.datetime.combine(day, t2)
        if end <= start:
            return None
    else:
        mins = parse_span(span)
        if not mins or mins <= 0:
            return None
        start = datetime.datetime.combine(day, datetime.time(9, 0))
        end   = start + datetime.timedelta(minutes=mins)
    return start, end, app


def load_manual():
    """[(start, end, app)] from manual.txt."""
    out = []
    if not os.path.exists(MANUAL_FILE):
        return out
    with open(MANUAL_FILE) as fh:
        for raw in fh:
            entry = parse_manual_line(raw)
            if entry:
                out.append(entry)
    return out


def manual_lines():
    """Every line of manual.txt, with the index of the readable ones."""
    if not os.path.exists(MANUAL_FILE):
        return []
    with open(MANUAL_FILE) as fh:
        return fh.read().splitlines()


def remove_manual(number):
    """Delete the nth readable entry (1-based). Returns it, or None."""
    lines = manual_lines()
    found = 0
    for i, raw in enumerate(lines):
        entry = parse_manual_line(raw)
        if not entry:
            continue
        found += 1
        if found == number:
            push_trash("manual", lines[i])
            del lines[i]
            with open(MANUAL_FILE, "w") as fh:
                fh.write("\n".join(lines).rstrip("\n") + "\n")
            return entry
    return None


def append_leave(start, end=None, half=False):
    """Record a day off, or a range of them. Returns (start, end, half)."""
    if end and end < start:
        return None
    end = end or start
    spec = (start.isoformat() if end == start
            else "%s..%s" % (start.isoformat(), end.isoformat()))
    fresh = (not os.path.exists(LEAVE_FILE)
             or os.path.getsize(LEAVE_FILE) == 0)
    with open(LEAVE_FILE, "a") as fh:
        if fresh:
            fh.write("# Days off, which reduce that week's target.\n")
            fh.write("# 2026-12-24   or   2026-12-24..2027-01-02"
                     "   or   2026-12-24 half\n")
        fh.write(spec + ("  half" if half else "") + "\n")
    return start, end, half


def parse_off_args(args):
    """['24','Dec','to','2','Jan','half'] -> (start, end, half)."""
    words = [w for w in args if w.strip()]
    half  = False
    if words and words[-1].lower() in ("half", "halfday", "half-day"):
        half = True
        words = words[:-1]
    joined = " ".join(words)
    for sep in (" to ", "..", " - "):
        if sep in joined:
            a, b = joined.split(sep, 1)
            return resolve_date(a.strip()), resolve_date(b.strip()), half
    return resolve_date(joined), None, half


def append_manual(line):
    """Validate and record one entry. Returns it, or None if unreadable.

    However the date was written, it is stored as 2026-11-28 so the file
    always reads the same way.
    """
    entry = parse_manual_line(line)
    if not entry:
        return None
    start, end, app = entry
    line = "%s %s-%s%s" % (start.strftime("%Y-%m-%d"),
                           start.strftime("%H:%M"), end.strftime("%H:%M"),
                           "" if app == "manual" else " " + app)
    fresh = (not os.path.exists(MANUAL_FILE)
             or os.path.getsize(MANUAL_FILE) == 0)
    with open(MANUAL_FILE, "a") as fh:
        if fresh:
            fh.write("# Hand-entered working time.\n")
            fh.write("# <date> <start-end or duration> [app]\n")
        fh.write(line.strip() + "\n")
    return entry


def push_trash(kind, raw):
    """Keep a removed line so it can be put back."""
    with open(TRASH_FILE, "a") as fh:
        fh.write("%s\t%s\n" % (kind, raw.strip()))


def peek_trash():
    """The last removed line, as (kind, raw), or None."""
    if not os.path.exists(TRASH_FILE):
        return None
    lines = [l for l in open(TRASH_FILE).read().splitlines() if "\t" in l]
    if not lines:
        return None
    kind, raw = lines[-1].split("\t", 1)
    return kind, raw


def restore_last():
    """Put the last removed line back where it came from."""
    top = peek_trash()
    if not top:
        return None
    kind, raw = top
    target = {"manual": MANUAL_FILE, "leave": LEAVE_FILE,
              "detour": DETOUR_FILE}.get(kind)
    if not target:
        return None
    with open(target, "a") as fh:
        fh.write(raw + "\n")
    lines = [l for l in open(TRASH_FILE).read().splitlines() if "\t" in l]
    with open(TRASH_FILE, "w") as fh:
        fh.write("\n".join(lines[:-1]) + ("\n" if lines[:-1] else ""))
    return kind, raw


def detour_running():
    """(started, note) if a detour is in progress, else None."""
    try:
        with open(RUNNING_FILE) as fh:
            state = json.load(fh)
        started = datetime.datetime.strptime(state["started"], NEW_STAMP)
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return started, state.get("note") or "detour"


def detour_start(note="detour"):
    """Begin a detour now. Returns when it began."""
    running = detour_running()
    if running:
        return running[0]
    os.makedirs(DATA, exist_ok=True)
    now = datetime.datetime.now().replace(microsecond=0)
    with open(RUNNING_FILE, "w") as fh:
        json.dump({"started": now.strftime(NEW_STAMP), "note": note}, fh)
    return now


def detour_stop(at=None):
    """End it and write it down. Returns (start, end, note).

    Pass `at` to end it at a particular moment - used when you walked
    away and the detour should stop where you stopped, not now.
    """
    running = detour_running()
    if not running:
        return None
    started, note = running
    end = (at or datetime.datetime.now()).replace(microsecond=0)
    if end < started:
        end = started
    try:
        os.remove(RUNNING_FILE)
    except OSError:
        with open(RUNNING_FILE, "w") as fh:
            fh.write("{}")
    if (end - started).total_seconds() >= 60 and end.date() == started.date():
        append_detour("%s %s-%s %s" % (started.strftime("%Y-%m-%d"),
                                       started.strftime("%H:%M"),
                                       end.strftime("%H:%M"), note))
    return started, end, note


def parse_detour_line(raw):
    """-> (date, start, end, minutes, note). start/end or minutes is set."""
    line = raw.split("#")[0].strip()
    if not line:
        return None
    bits = line.split()
    if len(bits) < 2:
        return None
    if looks_like_time(bits[0]):
        # "08:40-11:05 building stint" - no day given, so today
        day, rest = datetime.date.today(), bits
    else:
        day, rest = resolve_date(bits[0]), bits[1:]
        if day is None and len(bits) >= 3:
            day, rest = resolve_date(" ".join(bits[:2])), bits[2:]
    if day is None or not rest:
        return None
    if (len(rest) >= 2 and "-" not in rest[0]
            and parse_clock(rest[0]) and parse_clock(rest[1])):
        rest = ["%s-%s" % (rest[0], rest[1])] + rest[2:]

    note = " ".join(rest[1:]).strip() or "detour"
    span = rest[0]
    if "-" in span:
        a, b = span.split("-", 1)
        t1, t2 = parse_clock(a), parse_clock(b)
        if not t1 or not t2:
            return None
        start = datetime.datetime.combine(day, t1)
        end   = datetime.datetime.combine(day, t2)
        if end <= start:
            return None
        return day, start, end, None, note
    mins = parse_span(span)
    if not mins or mins <= 0:
        return None
    return day, None, None, mins, note


def load_detours():
    out = []
    if os.path.exists(DETOUR_FILE):
        with open(DETOUR_FILE) as fh:
            for raw in fh:
                entry = parse_detour_line(raw)
                if entry:
                    out.append(entry)
    running = detour_running()
    if running:                       # the one in progress counts live
        started, note = running
        now = datetime.datetime.now()
        if now > started:
            out.append((started.date(), started, now, None, note))
    return out


def append_detour(line):
    entry = parse_detour_line(line)
    if not entry:
        return None
    fresh = (not os.path.exists(DETOUR_FILE)
             or os.path.getsize(DETOUR_FILE) == 0)
    with open(DETOUR_FILE, "a") as fh:
        if fresh:
            fh.write("# Time to leave out of the totals.\n")
            fh.write("# <date> <start-end or duration> [what it was]\n")
        # Write the day out in full. Storing "08:40-11:05" as typed would
        # mean "today" again every time the file is read.
        day, a, b, mins, note = entry
        span = ("%s-%s" % (a.strftime("%H:%M"), b.strftime("%H:%M"))
                if a else "%dm" % int(round(mins)))
        fh.write("%s %s %s\n" % (day.isoformat(), span, note))
    return entry


def remove_detour(number):
    if not os.path.exists(DETOUR_FILE):
        return None
    with open(DETOUR_FILE) as fh:
        lines = fh.read().splitlines()
    found = 0
    for i, raw in enumerate(lines):
        entry = parse_detour_line(raw)
        if not entry:
            continue
        found += 1
        if found == number:
            push_trash("detour", lines[i])
            del lines[i]
            with open(DETOUR_FILE, "w") as fh:
                fh.write("\n".join(lines).rstrip("\n") + "\n")
            return entry
    return None


def apply_detours(rows):
    """Drop the samples covered by a detour. Returns (rows, minutes cut)."""
    detours = load_detours()
    if not detours:
        return rows, 0.0
    cut = 0.0
    ranges = [(a, b) for _, a, b, m, _ in detours if a]
    if ranges:
        keep = []
        for row in rows:
            if any(a <= row[0] < b for a, b in ranges):
                cut += row[3]
            else:
                keep.append(row)
        rows = keep
    # a bare duration takes time off the end of that day
    for day, a, b, mins, _ in detours:
        if a:
            continue
        same = [r for r in rows if r[0].date() == day]
        same.sort(key=lambda r: r[0], reverse=True)
        drop, left = set(), mins
        for r in same:
            if left <= 0:
                break
            drop.add(r[0])
            left -= r[3]
            cut  += r[3]
        if drop:
            rows = [r for r in rows
                    if not (r[0].date() == day and r[0] in drop)]
    return rows, cut


def read_log(include_manual=True, with_detours=True):
    rows = []
    if os.path.exists(LOG):
        with open(LOG) as fh:
            for raw in fh:
                row = parse(raw)
                if row:
                    rows.append(row)
    if include_manual:
        have = set(slot(r[0]) for r in rows)
        weight = SAMPLE_SECONDS / 60.0
        step = datetime.timedelta(seconds=SAMPLE_SECONDS)
        for start, end, app in load_manual():
            t = slot(start)
            while t < end:
                if t not in have:
                    rows.append((t, app, {"manual"}, weight))
                    have.add(t)
                t += step
    rows = [r for r in rows if not ignored(r[1])]
    rows.sort(key=lambda r: r[0])
    if with_detours:
        rows, _ = apply_detours(rows)
    return rows


def minutes_by_day(rows=None):
    rows = read_log() if rows is None else rows
    out = collections.defaultdict(float)
    for when, _, _, w in rows:
        out[when.date()] += w
    return out


# ----------------------------------------------------------------- targets

def leave_entries():
    """[(start, end, half, line number)] from leave.txt, in file order."""
    out = []
    if not os.path.exists(LEAVE_FILE):
        return out
    with open(LEAVE_FILE) as fh:
        lines = fh.read().splitlines()
    for i, raw in enumerate(lines):
        line = raw.split("#")[0].strip()
        if not line:
            continue
        bits = line.split()
        spec = bits[0]
        half = len(bits) > 1 and bits[1].lower().startswith("half")
        try:
            if ".." in spec:
                a, b = spec.split("..")
                start = datetime.datetime.strptime(a, "%Y-%m-%d").date()
                end   = datetime.datetime.strptime(b, "%Y-%m-%d").date()
            else:
                start = datetime.datetime.strptime(spec, "%Y-%m-%d").date()
                end   = start
        except ValueError:
            continue
        if end < start:
            continue
        out.append((start, end, half, i))
    return out


def load_leave():
    """{date: 1.0 full day off, 0.5 half day} from leave.txt."""
    out = {}
    for start, end, half, _ in leave_entries():
        d = start
        while d <= end:
            out[d] = 0.5 if half else 1.0
            d += datetime.timedelta(days=1)
    return out


def remove_leave(number):
    """Delete the nth day-off entry (1-based). Returns it, or None."""
    entries = leave_entries()
    if number < 1 or number > len(entries):
        return None
    start, end, half, index = entries[number - 1]
    with open(LEAVE_FILE) as fh:
        lines = fh.read().splitlines()
    push_trash("leave", lines[index])
    del lines[index]
    with open(LEAVE_FILE, "w") as fh:
        fh.write("\n".join(lines).rstrip("\n") + "\n")
    return start, end, half


_FIRST_DAY = None


def first_day():
    """The earliest day on record. Nothing before it carries a target."""
    global _FIRST_DAY
    if _FIRST_DAY is None:
        days = [r[0].date() for r in read_log()] + list(load_leave())
        _FIRST_DAY = min(days) if days else datetime.date.today()
    return _FIRST_DAY


def day_target(date, leave=None):
    """Minutes expected on this date, after any leave."""
    base = target_for_weekday(date.weekday())
    if not base or date < first_day():
        return 0.0
    off = (leave if leave is not None else load_leave()).get(date, 0.0)
    return base * (1.0 - off)


def week_start(date):
    return date - datetime.timedelta(days=date.weekday())


def week_days(monday):
    return [monday + datetime.timedelta(days=i) for i in range(7)]


# ------------------------------------------------------------------ shared

def sittings(times):
    out, cur = [], [times[0], times[0]]
    for t in times[1:]:
        if (t - cur[1]).total_seconds() > GAP_MINUTES * 60:
            out.append(cur)
            cur = [t, t]
        else:
            cur[1] = t
    out.append(cur)
    return out


def hm(minutes):
    m = int(round(abs(minutes)))
    return "%s%dh%02dm" % ("-" if minutes < -0.5 else "", m // 60, m % 60)


def signed(minutes):
    m = int(round(minutes))
    if abs(m) < 1:
        return "level"
    return "%s%dh%02dm" % ("+" if m > 0 else "-", abs(m) // 60, abs(m) % 60)


def day_figures(rows):
    mins   = sum(w for _, _, _, w in rows)
    blocks = sittings([t for t, _, _, _ in rows])
    apps   = collections.defaultdict(float)
    for _, app, _, w in rows:
        apps[label_for(app)] += w
    msi_open = sum(w for _, _, f, w in rows if "msi" in f)
    msi_busy = sum(w for _, _, f, w in rows if "busy" in f)
    return mins, blocks, apps, msi_open, msi_busy


def top(apps, n):
    return sorted(apps.items(), key=lambda kv: -kv[1])[:n]


def looks_like_time(token):
    """True for 09:00 or 09:00-10:30, which name a time and not a day."""
    if "-" in token:
        a, b = token.split("-", 1)
        return bool(parse_clock(a) and parse_clock(b))
    return bool(parse_clock(token))


def resolve_date(arg):
    arg = (arg or "").strip().lower()
    today = datetime.date.today()
    if arg in ("", "today"):
        return today
    if arg == "yesterday":
        return today - datetime.timedelta(days=1)
    for name in WEEKDAYS:
        if name.startswith(arg) and len(arg) >= 3:
            back = (today.weekday() - WEEKDAYS.index(name)) % 7
            return today - datetime.timedelta(days=back)
    for fmt in ("%Y-%m-%d", "%d %b", "%b %d", "%d/%m", "%m/%d"):
        try:
            with warnings.catch_warnings():     # a day without a year is fine
                warnings.simplefilter("ignore")
                d = datetime.datetime.strptime(arg, fmt).date()
            return d if "%Y" in fmt else d.replace(year=today.year)
        except ValueError:
            continue
    return None


# ------------------------------------------------------------------ output

def show_day(date):
    rows = [r for r in read_log() if r[0].date() == date]
    header = date.strftime("%A %d %B %Y")
    leave  = load_leave()
    target = day_target(date, leave)
    if not rows:
        print("%s - nothing recorded." % header)
        if target:
            print("Target %s, so %s outstanding." % (hm(target), hm(target)))
        return
    mins, blocks, apps, msi_open, msi_busy = day_figures(rows)
    print("\n%s" % header)
    print("%s worked over %d sitting%s"
          % (hm(mins), len(blocks), "" if len(blocks) == 1 else "s"))
    if target:
        left = target - mins
        print("Target %s - %s" % (hm(target),
                                  "%s still to do" % hm(left) if left > 0
                                  else "done, %s over" % hm(-left)))
    elif date in leave:
        print("Day off, no target.")
    print("\nSittings")
    for a, b in blocks:
        span = int((b - a).total_seconds() / 60) + 1
        print("   %s - %s   %d min" % (a.strftime("%H:%M"),
                                       b.strftime("%H:%M"), span))
    print("\nWhere the time went")
    for name, n in top(apps, 12):
        bar = "#" * max(1, int(round(n / max(mins, 1) * 28)))
        print("   %-20s %8s  %s" % (name[:20], hm(n), bar))
    if msi_open:
        print("\nWatched app open %s, busy %s"
              % (hm(msi_open), hm(msi_busy)))


def show_week(monday):
    per_day = minutes_by_day()
    leave   = load_leave()
    today   = datetime.date.today()
    days    = week_days(monday)

    print("\nWeek of %s" % monday.strftime("%A %d %B %Y"))
    print("%-12s %9s %9s %9s" % ("", "worked", "target", "difference"))

    worked_total = target_total = 0.0
    elapsed_worked = elapsed_target = 0.0
    for d in days:
        worked = per_day.get(d, 0.0)
        target = day_target(d, leave)
        worked_total += worked
        target_total += target
        if d < today:
            elapsed_worked += worked
            elapsed_target += target
        if not worked and not target and d > today and d not in leave:
            continue
        note = ""
        if d in leave:
            note = " (leave)" if leave[d] >= 1.0 else " (half day)"
        if d > today:
            line = "%-12s %9s %9s %9s" % (d.strftime("%a %d"), "-",
                                          hm(target) if target else "off", "")
        else:
            diff = worked - target
            line = "%-12s %9s %9s %9s" % (
                d.strftime("%a %d"), hm(worked),
                hm(target) if target else "-",
                signed(diff) if (target or worked) else "")
        print(line + note)

    print("-" * 44)
    print("%-12s %9s %9s %9s" % ("week", hm(worked_total), hm(target_total),
                                 signed(worked_total - target_total)))

    left = target_total - worked_total
    if left > 0:
        print("\n%s left to reach %s this week." % (hm(left), hm(target_total)))
    else:
        print("\nWeek target met, %s over." % hm(-left))

    if monday == week_start(today):
        t_target = day_target(today, leave)
        t_worked = per_day.get(today, 0.0)
        if t_target:
            t_left = t_target - t_worked
            print("Today: %s of %s%s" % (
                hm(t_worked), hm(t_target),
                ", %s to go" % hm(t_left) if t_left > 0
                else ", %s over" % hm(-t_left)))
        print("Balance before today: %s" % signed(elapsed_worked -
                                                  elapsed_target))


def show_balance(weeks):
    per_day = minutes_by_day()
    if not per_day:
        print("Nothing recorded yet.")
        return
    leave   = load_leave()
    today   = datetime.date.today()
    first   = week_start(min(per_day))
    last    = week_start(today)
    mondays = []
    m = last - datetime.timedelta(weeks=weeks - 1)
    m = max(m, first)
    while m <= last:
        mondays.append(m)
        m += datetime.timedelta(weeks=1)

    print("\n%-16s %9s %9s %11s %11s"
          % ("week of", "worked", "target", "difference", "running"))
    running = 0.0
    for monday in mondays:
        worked = target = 0.0
        for d in week_days(monday):
            if d > today:
                continue
            worked += per_day.get(d, 0.0)
            target += day_target(d, leave)
        running += worked - target
        print("%-16s %9s %9s %11s %11s"
              % (monday.strftime("%d %b %Y"), hm(worked), hm(target),
                 signed(worked - target), signed(running)))
    print("\nRunning total counts only days up to today, so the current")
    print("week is still in progress.")


def show_manual():
    entries = load_manual()
    print("Hand-entered time file: %s" % MANUAL_FILE)
    if entries:
        print("\nOn record:")
        total = 0.0
        for i, (start, end, app) in enumerate(entries, start=1):
            mins = (end - start).total_seconds() / 60.0
            total += mins
            print("   %2d  %s  %s-%s  %7s  %s"
                  % (i, start.strftime("%a %d %b %Y"),
                     start.strftime("%H:%M"), end.strftime("%H:%M"),
                     hm(mins), app))
        counted = sum(w for _, _, f, w in read_log() if "manual" in f)
        print("\n%s entered, %s of it counted." % (hm(total), hm(counted)))
        if counted < total - 1:
            print("The rest overlaps time that was already tracked, or")
            print("another entry, so it is ignored rather than double counted.")
    else:
        print("\nNothing entered by hand yet.")
    print("\nAdd some with, for example:")
    print("   work add 2026-11-28 09:30-12:51 writing")
    print("   work add 2026-11-26 2:30 Claude      # when you forget the times")
    print("Remove one with  work remove <number>  , or the last one you")
    print("added with  work undo  . Or edit the file directly.")
    print("Anything overlapping already-tracked time is ignored, so you")
    print("cannot double count.")


def add_manual(args):
    if len(args) < 2:
        print("Usage: work add <date> <start-end or duration> [app]")
        print("   work add 2026-11-28 09:30-12:51 writing")
        print("   work add 2026-11-26 2:30 Claude")
        return
    entry = append_manual(" ".join(args))
    if not entry:
        print("Could not read that as an entry, so nothing was added.")
        print("Expected: <date> <start-end or duration> [app]")
        return
    start, end, app = entry
    mins = (end - start).total_seconds() / 60.0
    print("Added %s on %s (%s-%s) as %s."
          % (hm(mins), start.strftime("%a %d %b %Y"),
             start.strftime("%H:%M"), end.strftime("%H:%M"), app))
    show_week(week_start(start.date()))


def show_activity(period):
    """Time by activity over today, this week, or this month."""
    today = datetime.date.today()
    if period.startswith("w"):
        first, last, name = (week_start(today),
                             week_start(today) + datetime.timedelta(days=6),
                             "this week")
    elif period.startswith("m"):
        first, last, name = today.replace(day=1), today, today.strftime("%B")
    else:
        first = last = today
        name = "today"

    tally = collections.defaultdict(float)
    total = 0.0
    for when, app, _, wt in read_log():
        if first <= when.date() <= last:
            tally[activity_for(label_for(app))] += wt
            total += wt
    if not total:
        print("Nothing recorded for %s." % name)
        return
    print("\nTime by activity, %s - %s in total" % (name, hm(total)))
    for act, mins in sorted(tally.items(), key=lambda kv: -kv[1]):
        bar = "#" * max(1, int(round(mins / total * 30)))
        print("   %-12s %8s  %3d%%  %s"
              % (act, hm(mins), round(mins / total * 100), bar))
    if write_default_activities():
        print("\nGrouping written to %s - edit it to taste."
              % ACTIVITY_FILE)
    else:
        print("\nGrouping comes from %s." % ACTIVITY_FILE)


def show_detours():
    entries = load_detours()
    print("Excluded time file: %s" % DETOUR_FILE)
    if not entries:
        print("\nNothing excluded yet.")
    else:
        print("\nLeft out of the totals:")
        for i, (day, a, b, mins, note) in enumerate(entries, start=1):
            when = ("%s-%s" % (a.strftime("%H:%M"), b.strftime("%H:%M"))
                    if a else hm(mins) + " off the end")
            print("   %2d  %s  %-18s %s"
                  % (i, day.strftime("%a %d %b %Y"), when, note))
        kept, cut = apply_detours(read_log(with_detours=False))
        print("\n%s taken out of the totals in all." % hm(cut))
        print("Remove one with  work undetour <number>.")
    print("\nAdd one with, for example:")
    print("   work detour 09:00-10:30 building the tracker")
    print("   work detour monday 1:30 side project")
    print("A bare duration comes off the end of that day.")


def ask(prompt, default):
    try:
        answer = input("%s [%s]: " % (prompt, default)).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return str(default)
    return answer or str(default)


def setup():
    """Ask the few things that differ from person to person."""
    current = load_settings()
    print("\nSetting up. Press Enter to keep what is in brackets.\n")

    hours = current["weekly_target_hours"]
    while True:
        raw = ask("Hours you are contracted for each week", hours)
        try:
            hours = float(raw.replace(",", "."))
            break
        except ValueError:
            print("   a number, like 37.5 or 22.2")

    names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    default_days = ",".join(names[d] for d in current["work_weekdays"])
    while True:
        raw = ask("Days you work, comma separated", default_days)
        chosen = []
        for bit in raw.split(","):
            bit = bit.strip().lower()[:3]
            if bit in [n.lower() for n in names]:
                chosen.append([n.lower() for n in names].index(bit))
        if chosen:
            break
        print("   for example:  Mon,Tue,Wed,Thu,Fri")

    watch = ask("A program to watch, or none", 
                ",".join(current["watch_processes"]) or "none")
    processes = [] if watch.strip().lower() in ("none", "") \
        else [w.strip() for w in watch.split(",") if w.strip()]

    saved = save_settings({
        "weekly_target_hours": hours,
        "work_weekdays": sorted(set(chosen)),
        "watch_processes": processes,
    })
    per_day = hours * 60.0 / len(saved["work_weekdays"])
    print("\n%s a week over %d days, so %s a day."
          % (hm(hours * 60), len(saved["work_weekdays"]), hm(per_day)))
    print("Saved to %s" % SETTINGS_FILE)
    print("\nEverything else - the idle limit, how often it samples, what")
    print("counts as one sitting - is in that file too, with sensible")
    print("defaults. Different hours on different days go in")
    print('"daily_target_hours", for example {"0": 6, "4": 3}.')


def show_settings():
    print("Settings file: %s" % SETTINGS_FILE)
    if not os.path.exists(SETTINGS_FILE):
        print("   (not written yet - run  work setup  )")
    print("Your hours live in: %s" % DATA)
    print()
    names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    print("   %s a week" % hm(WEEKLY_TARGET_HOURS * 60))
    for d in range(7):
        t = target_for_weekday(d)
        if t:
            print("   %s  %s" % (names[d], hm(t)))
    print()
    print("   a sitting breaks after %d minutes quiet" % GAP_MINUTES)
    print("   idle after %d minutes away" % (IDLE_LIMIT // 60))
    print("   sampled every %d seconds" % SAMPLE_SECONDS)
    if IGNORE_APPS:
        print("   never counted: %s" % ", ".join(SETTINGS["ignore_apps"]))
    if PROJECT_MARKERS:
        print("   watching: %s" % ", ".join(PROJECT_MARKERS))


def show_leave():
    leave = load_leave()
    print("Target: %s a week, %s per weekday (Mon-Fri)."
          % (hm(WEEKLY_TARGET_HOURS * 60), hm(DAILY_TARGET)))
    print("Leave file: %s" % LEAVE_FILE)
    entries = leave_entries()
    if entries:
        print("\nDays off on record:")
        for i, (start, end, half, _) in enumerate(entries, start=1):
            span = start.strftime("%a %d %b %Y") if end == start else \
                   "%s to %s" % (start.strftime("%a %d %b %Y"),
                                 end.strftime("%a %d %b %Y"))
            print("   %2d  %-34s %s" % (i, span,
                                        "half day" if half else "full day"))
        print("\nRemove one with  work unoff <number>.")
    else:
        print("\nNo days off recorded yet.")
    print("\nTo add some, put one per line in that file:")
    print("   2026-12-24")
    print("   2026-12-27..2027-01-02        # a range")
    print("   2027-01-15  half              # half day")
    print("Weekends already have no target, so they need no entry.")


def report(days):
    rows = read_log()
    if not rows:
        print("Nothing recorded yet. Is the tracker running?")
        print("Check with:  launchctl list | grep stint")
        return
    leave = load_leave()
    first = datetime.date.today() - datetime.timedelta(days=days - 1)
    by_day = collections.defaultdict(list)
    for row in rows:
        if row[0].date() >= first:
            by_day[row[0].date()].append(row)

    total = target_sum = 0.0
    apps_all = collections.defaultdict(float)
    for day in sorted(by_day):
        mins, blocks, apps, msi_open, msi_busy = day_figures(by_day[day])
        total += mins
        target_sum += day_target(day, leave)
        for k, v in apps.items():
            apps_all[k] += v
        print("\n%s   %s   (%d sittings)"
              % (day.strftime("%a %d %b"), hm(mins), len(blocks)))
        for a, b in blocks:
            span = int((b - a).total_seconds() / 60) + 1
            print("     %s-%s   %d min" % (a.strftime("%H:%M"),
                                           b.strftime("%H:%M"), span))
        print("     " + "   ".join("%s %s" % (n, hm(c))
                                   for n, c in top(apps, 4)))

    n_days = len(by_day)
    print("\n" + "=" * 54)
    print("%s across %d days   (average %s a day)"
          % (hm(total), n_days, hm(total / max(n_days, 1))))
    print("Target for those days %s, so %s"
          % (hm(target_sum), signed(total - target_sum)))
    print("\nWhere the time went:")
    for name, n in top(apps_all, 10):
        bar = "#" * max(1, int(round(n / max(total, 1) * 30)))
        print("   %-22s %8s  %s" % (name[:22], hm(n), bar))


def probe():
    idle = idle_seconds()
    open_, busy = msi_state()
    if idle is None:
        print("FAILED - could not read idle time from macOS.")
        return
    print("Seconds since you last touched the Mac: %.0f" % idle)
    print("App in front: %r" % frontmost_app())
    print("Watched app open: %s   busy: %s" % (open_, busy))
    print("This sample counts as work: %s"
          % ("yes" if (idle <= IDLE_LIMIT or busy) else "no"))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "watch"
    arg = " ".join(sys.argv[2:])
    if cmd == "watch":
        watch()
    elif cmd == "tick":
        sample()
    elif cmd == "today":
        show_day(datetime.date.today())
    elif cmd == "day":
        date = resolve_date(arg)
        if date is None:
            print("Could not read %r as a day." % arg)
            print("Try: yesterday, friday, 2026-11-28, or '28 Nov'")
        else:
            show_day(date)
    elif cmd == "week":
        base = datetime.date.today()
        if arg.strip().lower() in ("last", "previous"):
            base -= datetime.timedelta(weeks=1)
        elif arg.strip():
            d = resolve_date(arg)
            if d:
                base = d
        show_week(week_start(base))
    elif cmd == "balance":
        n = 8
        if "--weeks" in sys.argv:
            n = int(sys.argv[sys.argv.index("--weeks") + 1])
        show_balance(n)
    elif cmd == "detour" and arg.strip().lower().startswith("start"):
        note = " ".join(sys.argv[3:]).strip() or "detour"
        began = detour_start(note)
        print("Detour running since %s (%s)."
              % (began.strftime("%H:%M"), note))
        print("Stop it with  stint detour stop  , or in the window.")
    elif cmd == "detour" and arg.strip().lower() in ("stop", "end"):
        done = detour_stop()
        if not done:
            print("No detour is running.")
        else:
            a, b, note = done
            mins = (b - a).total_seconds() / 60.0
            print("Detour ended: %s, %s-%s (%s)."
                  % (hm(mins), a.strftime("%H:%M"), b.strftime("%H:%M"), note))
            if mins < 1:
                print("Under a minute, so nothing was taken off.")
            else:
                show_week(week_start(a.date()))
    elif cmd == "detour":
        entry = append_detour(" ".join(sys.argv[2:]))
        if not entry:
            print("Could not read that. Try:")
            print("   work detour 09:00-10:30 building the tracker")
            print("   work detour monday 1:30 side project")
        else:
            day, a, b, mins, note = entry
            print("Excluding %s on %s (%s)."
                  % (("%s-%s" % (a.strftime("%H:%M"), b.strftime("%H:%M")))
                     if a else hm(mins), day.strftime("%a %d %b %Y"), note))
            show_week(week_start(day))
    elif cmd == "restore":
        back = restore_last()
        if not back:
            print("Nothing to put back.")
        else:
            kind, raw = back
            print("Restored: %s" % raw)
            entry = (parse_manual_line(raw) if kind == "manual"
                     else parse_detour_line(raw) if kind == "detour" else None)
            day = (entry[0].date() if kind == "manual" and entry
                   else entry[0] if kind == "detour" and entry else None)
            if day:
                show_week(week_start(day))
    elif cmd == "detours":
        show_detours()
    elif cmd == "undetour":
        try:
            n = int(arg.strip())
        except ValueError:
            print("Which one? Run  work detours  for the numbers.")
            n = None
        if n is not None:
            gone = remove_detour(n)
            if not gone:
                print("There is no excluded entry %s." % n)
            else:
                print("Put %s back into the totals."
                      % gone[0].strftime("%a %d %b %Y"))
                show_week(week_start(gone[0]))
    elif cmd == "activity":
        show_activity(arg.strip().lower() or "day")
    elif cmd == "leave":
        show_leave()
    elif cmd == "unoff":
        try:
            n = int(arg.strip())
        except ValueError:
            print("Which one? Run  work leave  for the numbers.")
            n = None
        if n is not None:
            gone = remove_leave(n)
            if not gone:
                print("There is no day-off entry %s." % n)
            else:
                a, b, h = gone
                print("Removed %s%s (%s)."
                      % (a.strftime("%a %d %b %Y"),
                         "" if b == a else " to " + b.strftime("%a %d %b %Y"),
                         "half day" if h else "full day"))
                show_week(week_start(a))
    elif cmd == "off":
        start, end, half = parse_off_args(sys.argv[2:])
        if start is None:
            print("Which day? For example:")
            print("   work off 2026-12-24")
            print("   work off 24 Dec to 2 Jan")
            print("   work off friday half")
        else:
            got = append_leave(start, end, half)
            if not got:
                print("That range ends before it starts.")
            else:
                a, b, h = got
                print("Marked %s%s as %s."
                      % (a.strftime("%a %d %b %Y"),
                         "" if b == a else " to " + b.strftime("%a %d %b %Y"),
                         "a half day" if h else "off"))
                show_week(week_start(a))
    elif cmd == "manual":
        show_manual()
    elif cmd in ("undo", "remove"):
        entries = load_manual()
        if not entries:
            print("No hand-entered time to remove.")
        else:
            n = len(entries)
            if cmd == "remove":
                try:
                    n = int(arg.strip())
                except ValueError:
                    print("Which one? Run  work manual  for the numbers.")
                    n = None
            if n is not None:
                gone = remove_manual(n)
                if not gone:
                    print("There is no entry %s. Run  work manual  to see"
                          " the list." % n)
                else:
                    start, end, app = gone
                    mins = (end - start).total_seconds() / 60.0
                    print("Removed %s on %s (%s-%s), %s."
                          % (hm(mins), start.strftime("%a %d %b %Y"),
                             start.strftime("%H:%M"), end.strftime("%H:%M"),
                             app))
                    show_week(week_start(start.date()))
    elif cmd == "add":
        add_manual(sys.argv[2:])
    elif cmd == "report":
        n = 7
        if "--days" in sys.argv:
            n = int(sys.argv[sys.argv.index("--days") + 1])
        report(n)
    elif cmd == "setup":
        setup()
    elif cmd == "settings":
        show_settings()
    elif cmd == "probe":
        probe()
    else:
        print(__doc__)
