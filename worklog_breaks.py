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

# Worked through in order, with a countdown for each.
ROUTINE = [
    ("Take a break", "Step away from the screen. Stand up and stretch.", 60),
    ("Drink water",  "A glass of water.",                                60),
]

BG, FG, DIM = "#1c1c1e", "#f2f2f7", "#8e8e93"
TRACK = "#2f2f31"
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
    """Work through the routine, a minute each. True if snoozed."""
    state = {"step": 0, "left": ROUTINE[0][2], "snoozed": False,
             "running": True}

    root = tk.Tk()
    root.title("Break")
    root.configure(bg=BG)
    root.resizable(False, False)
    root.attributes("-topmost", True)

    pad = tk.Frame(root, bg=BG, padx=30, pady=24)
    pad.pack()

    step_label = tk.Label(pad, text="", bg=BG, fg=DIM,
                          font=("Helvetica", 11))
    step_label.pack(anchor="w")
    title = tk.Label(pad, text="", bg=BG, fg=GREEN,
                     font=("Helvetica", 26, "bold"))
    title.pack(anchor="w")
    line = tk.Label(pad, text="", bg=BG, fg=FG, font=("Helvetica", 13))
    line.pack(anchor="w", pady=(4, 0))

    clock = tk.Label(pad, text="", bg=BG, fg=FG,
                     font=("Helvetica", 44, "bold"))
    clock.pack(anchor="w", pady=(12, 0))

    bar = tk.Canvas(pad, width=320, height=6, bg=BG,
                    highlightthickness=0, bd=0)
    bar.pack(anchor="w", pady=(4, 0))

    note = tk.Label(pad, text=sitting_text(), bg=BG, fg=DIM,
                    font=("Helvetica", 11))
    note.pack(anchor="w", pady=(10, 0))

    def draw():
        name, says, length = ROUTINE[state["step"]]
        step_label.config(text="%d of %d" % (state["step"] + 1,
                                             len(ROUTINE)))
        title.config(text=name)
        line.config(text=says)
        left = max(0, state["left"])
        clock.config(text="%d:%02d" % (left // 60, left % 60))
        bar.delete("all")
        bar.create_rectangle(0, 0, 320, 6, fill=TRACK, width=0)
        done = 320 * (length - left) / float(length)
        if done > 0:
            bar.create_rectangle(0, 0, done, 6, fill=GREEN, width=0)

    def finish(_event=None):
        state["running"] = False
        root.destroy()

    def snooze(_event=None):
        state["snoozed"] = True
        finish()

    def skip(_event=None):
        advance()

    def advance():
        state["step"] += 1
        if state["step"] >= len(ROUTINE):
            title.config(text="Done")
            line.config(text="Back to it.")
            step_label.config(text="")
            clock.config(text="")
            bar.delete("all")
            root.after(2500, finish)
            state["running"] = False
            return
        state["left"] = ROUTINE[state["step"]][2]
        draw()

    def tick():
        if not state["running"]:
            return
        state["left"] -= 1
        if state["left"] <= 0:
            advance()
        else:
            draw()
        if state["running"]:
            root.after(1000, tick)

    row = tk.Frame(pad, bg=BG)
    row.pack(anchor="e", pady=(18, 0))
    for text, action in (("Snooze %d min" % conf["snooze_minutes"], snooze),
                         ("Skip", skip), ("Stop", finish)):
        b = tk.Label(row, text=text, bg=BTN, fg=FG, padx=16, pady=7,
                     font=("Helvetica", 11), cursor="pointinghand")
        b.pack(side="left", padx=(10, 0))
        b.bind("<Button-1>", lambda _e, a=action: a())
        b.bind("<Enter>", lambda e: e.widget.config(bg=BTN_HOV))
        b.bind("<Leave>", lambda e: e.widget.config(bg=BTN))

    root.bind("<Escape>", finish)
    root.bind("<space>", skip)

    draw()
    root.update_idletasks()
    w, h = root.winfo_width(), root.winfo_height()
    root.geometry("+%d+%d" % ((root.winfo_screenwidth() - w) // 2,
                              (root.winfo_screenheight() - h) // 3))
    root.lift()
    root.after(1000, tick)
    root.mainloop()
    return state["snoozed"]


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
