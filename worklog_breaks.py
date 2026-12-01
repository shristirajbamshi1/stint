#!/usr/bin/env python3
"""Hourly nudge to stand up, between set hours.

    python3 worklog_breaks.py           # run it
    python3 worklog_breaks.py now       # show the window once, to see it

It waits for the top of each hour inside the window you set, and only
interrupts if you are actually at the Mac - no nagging an empty desk.

Settings, if ~/worktracker/settings.json exists:

    "breaks": {
        "from_hour": 10,
        "to_hour": 17,
        "every_minutes": 60,
        "snooze_minutes": 10,
        "close_after_seconds": 120
    }
"""
import os, sys, time, random, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

try:
    import worklog as W
except ImportError:
    W = None

try:
    import tkinter as tk
except ImportError:
    sys.exit("This needs Python with Tk installed.")

DEFAULTS = {
    "from_hour":           10,
    "to_hour":             17,
    "every_minutes":       60,
    "snooze_minutes":      10,
    "close_after_seconds": 120,
}

NUDGES = [
    ("Stand up",      "Up on your feet for a minute. Shoulders back."),
    ("Stretch",       "Neck, shoulders, wrists. Slowly."),
    ("Take a break",  "Step away from the screen for a few minutes."),
    ("Drink water",   "A full glass. Now, not in a minute."),
]

BG, FG, DIM = "#1c1c1e", "#f2f2f7", "#8e8e93"
GREEN, BTN, BTN_HOV = "#30d158", "#2c2c2e", "#3a3a3c"


def settings():
    values = dict(DEFAULTS)
    if W is not None:
        try:
            stored = W.load_settings()
            extra = stored.get("breaks") if isinstance(stored, dict) else None
        except Exception:
            extra = None
        if isinstance(extra, dict):
            values.update({k: v for k, v in extra.items() if k in DEFAULTS})
    return values


def at_the_mac():
    """True if you have touched the Mac recently. Unknown counts as yes."""
    if W is None:
        return True
    try:
        idle = W.idle_seconds()
    except Exception:
        return True
    return idle is None or idle <= 300


def sitting_text():
    """How long the current stretch of work has been, if it is known."""
    if W is None:
        return ""
    try:
        today = datetime.date.today()
        rows = sorted((t, wt) for t, _, _, wt in W.read_log()
                      if t.date() == today)
        if not rows:
            return ""
        start = last = rows[0][0]
        for t, _ in rows[1:]:
            if (t - last).total_seconds() > W.GAP_MINUTES * 60:
                start = t
            last = t
        mins = int(round(sum(wt for t, wt in rows if t >= start)))
        if mins < 25:
            return ""
        return ("You have been at it %dh%02dm." % (mins // 60, mins % 60)
                if mins >= 60 else "You have been at it %d minutes." % mins)
    except Exception:
        return ""


def popup(conf):
    """Show the nudge. Returns True if snoozed."""
    title, line = random.choice(NUDGES)
    note = sitting_text()
    snoozed = {"yes": False}

    root = tk.Tk()
    root.title("Break")
    root.configure(bg=BG)
    root.resizable(False, False)
    root.attributes("-topmost", True)

    pad = tk.Frame(root, bg=BG, padx=30, pady=24)
    pad.pack()
    tk.Label(pad, text=title, bg=BG, fg=GREEN,
             font=("Helvetica", 26, "bold")).pack(anchor="w")
    tk.Label(pad, text=line, bg=BG, fg=FG,
             font=("Helvetica", 13)).pack(anchor="w", pady=(6, 0))
    if note:
        tk.Label(pad, text=note, bg=BG, fg=DIM,
                 font=("Helvetica", 11)).pack(anchor="w", pady=(10, 0))

    row = tk.Frame(pad, bg=BG)
    row.pack(anchor="e", pady=(20, 0))

    def close(_event=None):
        root.destroy()

    def snooze(_event=None):
        snoozed["yes"] = True
        root.destroy()

    for text, action in (("Snooze %d min" % conf["snooze_minutes"], snooze),
                         ("Done", close)):
        b = tk.Label(row, text=text, bg=BTN, fg=FG, padx=18, pady=8,
                     font=("Helvetica", 11), cursor="pointinghand")
        b.pack(side="left", padx=(10, 0))
        b.bind("<Button-1>", lambda _e, a=action: a())
        b.bind("<Enter>", lambda e: e.widget.config(bg=BTN_HOV))
        b.bind("<Leave>", lambda e: e.widget.config(bg=BTN))

    root.bind("<Escape>", close)
    root.bind("<Return>", close)

    root.update_idletasks()
    w, h = root.winfo_width(), root.winfo_height()
    x = (root.winfo_screenwidth() - w) // 2
    y = (root.winfo_screenheight() - h) // 3
    root.geometry("+%d+%d" % (x, y))

    # never leave it sitting there for ever
    root.after(int(conf["close_after_seconds"]) * 1000, close)
    root.lift()
    root.mainloop()
    return snoozed["yes"]


def next_due(conf, after):
    """The next reminder time at or after the given moment."""
    step  = max(5, int(conf["every_minutes"]))
    start = int(conf["from_hour"])
    end   = int(conf["to_hour"])
    when  = after.replace(second=0, microsecond=0)
    for _ in range(24 * 60):
        when += datetime.timedelta(minutes=1)
        # the end hour is included, so 10 to 17 ends with one at 17:00
        if when.hour < start or when.hour > end:
            continue
        if when.hour == end and when.minute > 0:
            continue
        minutes = (when.hour - start) * 60 + when.minute
        if minutes % step == 0:
            return when
    return after + datetime.timedelta(hours=1)


def run():
    conf = settings()
    print("Breaks every %d min between %02d:00 and %02d:00"
          % (conf["every_minutes"], conf["from_hour"], conf["to_hour"]))
    due = next_due(conf, datetime.datetime.now())
    while True:
        wait = (due - datetime.datetime.now()).total_seconds()
        if wait > 0:
            time.sleep(min(wait, 300))        # wake often, survive sleep
            if datetime.datetime.now() < due:
                continue
        conf = settings()
        if at_the_mac():
            if popup(conf):
                due = datetime.datetime.now() + datetime.timedelta(
                    minutes=int(conf["snooze_minutes"]))
                continue
        due = next_due(conf, datetime.datetime.now())


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "now":
        popup(settings())
    else:
        run()
