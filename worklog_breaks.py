#!/usr/bin/env python3
"""A break when you have been working an hour without stopping.

    python3 worklog_breaks.py           # run it
    python3 worklog_breaks.py now       # show the window once, to see it

It watches the sitting you are in - the same one the tracker counts -
and interrupts once it passes an hour, inside the hours you set. Walk
away and the sitting ends, so you are never nudged at an empty desk or
scolded for a break you have already taken.

Settings, if ~/stint/settings.json exists:

    "breaks": {
        "from_hour": 9,
        "to_hour": 17,
        "after_minutes": 60,
        "snooze_minutes": 10
    }
"""
import os, sys, time, json, random, datetime, subprocess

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
    "from_hour":        9,   # no nudges before this hour
    "to_hour":          17,  # or after it
    "after_minutes":    60,  # unbroken work before a break is suggested
    "snooze_minutes":   10,
    "detour_minutes":   30,  # how often to ask whether you are still off
    "detour_idle_minutes": 5,  # walk away and a running detour ends itself
}

POLL_SECONDS = 30
GIVE_UP_SECONDS = 600     # a window nobody answers goes away by itself

# Worked through in order, with a countdown for each.
ROUTINE = [
    ("Take a break", "Step away from the screen. Stand up and stretch.", 60),
    ("Drink water",  "A glass of water.",                                60),
]

BG, FG, DIM = "#1c1c1e", "#f2f2f7", "#8e8e93"
RED = "#ff453a"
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


def current_sitting():
    """(when this stretch of work began, minutes worked in it)."""
    if W is None:
        return None, 0.0
    try:
        today = datetime.date.today()
        rows = sorted((t, wt) for t, _, _, wt in W.read_log()
                      if t.date() == today)
        if not rows:
            return None, 0.0
        start = last = rows[0][0]
        for t, _ in rows[1:]:
            if (t - last).total_seconds() > W.GAP_MINUTES * 60:
                start = t
            last = t
        # a sitting that ended a while ago is not the one you are in
        if (datetime.datetime.now() - last).total_seconds() > \
                W.GAP_MINUTES * 60:
            return None, 0.0
        return start, sum(wt for t, wt in rows if t >= start)
    except Exception:
        return None, 0.0


def sitting_text():
    _start, mins = current_sitting()
    mins = int(round(mins))
    if mins < 25:
        return ""
    return ("You have been at it %dh%02dm." % (mins // 60, mins % 60)
            if mins >= 60 else "You have been at it %d minutes." % mins)


def notify(title, message):
    """A macOS notification: the one thing that shows over full-screen apps."""
    try:
        subprocess.Popen(
            ["/usr/bin/osascript", "-e",
             'display notification %s with title %s sound name "Ping"'
             % (json.dumps(message), json.dumps(title))],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def float_over_everything(root):
    """Try to let this window show on whatever Space you are on.

    An ordinary window cannot cover another app's full-screen Space.
    Becoming an accessory app and marking the window as auxiliary is
    the combination that sometimes can.
    """
    try:
        from AppKit import NSApp
        ACCESSORY            = 1          # NSApplicationActivationPolicy
        CAN_JOIN_ALL_SPACES  = 1 << 0
        FULLSCREEN_AUXILIARY = 1 << 8
        STATUS_LEVEL         = 25
        NSApp.setActivationPolicy_(ACCESSORY)
        root.update_idletasks()
        for window in NSApp.windows():
            window.setCollectionBehavior_(window.collectionBehavior()
                                          | CAN_JOIN_ALL_SPACES
                                          | FULLSCREEN_AUXILIARY)
            window.setLevel_(STATUS_LEVEL)
        NSApp.activateIgnoringOtherApps_(True)
    except Exception as exc:
        sys.stderr.write("could not float the popup: %r\n" % (exc,))


def popup(conf):
    """Work through the routine, a minute each. True if snoozed."""
    state = {"step": 0, "left": ROUTINE[0][2], "snoozed": False,
             "running": True}
    notify("Time for a break", "%s - %s" % (ROUTINE[0][0], ROUTINE[0][1]))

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
    float_over_everything(root)
    root.after(1000, tick)
    root.after(GIVE_UP_SECONDS * 1000, finish)   # unanswered: close itself
    root.mainloop()
    return state["snoozed"]


def detour_check(conf):
    """Ask whether a long-running detour is still running. True if stopped."""
    running = W.detour_running() if W else None
    if not running:
        return False
    started, note = running
    mins = (datetime.datetime.now() - started).total_seconds() / 60.0

    stopped = {"yes": False}
    root = tk.Tk()
    root.title("Detour")
    root.configure(bg=BG)
    root.resizable(False, False)
    root.attributes("-topmost", True)
    pad = tk.Frame(root, bg=BG, padx=30, pady=24)
    pad.pack()
    tk.Label(pad, text="Still on a detour?", bg=BG, fg=RED,
             font=("Helvetica", 24, "bold")).pack(anchor="w")
    tk.Label(pad, text="%s so far \u2014 %s" % (hm(mins), note), bg=BG,
             fg=FG, font=("Helvetica", 13)).pack(anchor="w", pady=(6, 0))
    tk.Label(pad, text="None of it is counting as work.", bg=BG, fg=DIM,
             font=("Helvetica", 11)).pack(anchor="w", pady=(8, 0))

    def keep(_event=None):
        root.destroy()

    def stop(_event=None):
        stopped["yes"] = True
        W.detour_stop()
        root.destroy()

    row = tk.Frame(pad, bg=BG)
    row.pack(anchor="e", pady=(18, 0))
    for text, action in (("Still detouring", keep),
                         ("Back to work", stop)):
        b = tk.Label(row, text=text, bg=BTN, fg=FG, padx=16, pady=7,
                     font=("Helvetica", 11), cursor="pointinghand")
        b.pack(side="left", padx=(10, 0))
        b.bind("<Button-1>", lambda _e, a=action: a())
        b.bind("<Enter>", lambda e: e.widget.config(bg=BTN_HOV))
        b.bind("<Leave>", lambda e: e.widget.config(bg=BTN))
    root.bind("<Escape>", keep)
    root.update_idletasks()
    w, h = root.winfo_width(), root.winfo_height()
    root.geometry("+%d+%d" % ((root.winfo_screenwidth() - w) // 2,
                              (root.winfo_screenheight() - h) // 3))
    root.lift()
    float_over_everything(root)
    notify("Still on a detour?", "%s so far, not counting" % hm(mins))
    root.after(120 * 1000, keep)
    root.mainloop()
    return stopped["yes"]


def hm(minutes):
    m = int(round(abs(minutes)))
    return "%dh%02dm" % (m // 60, m % 60) if m >= 60 else "%d min" % m


def within_hours(conf, now):
    return int(conf["from_hour"]) <= now.hour < int(conf["to_hour"])


ANSWERED_YES = 2          # the dialog's way of saying snoozed / stopped


def in_its_own_process(mode):
    """Show one dialog as a separate process, and wait for it.

    Tk on macOS does not clean up after itself well enough to open a
    second window later in the same process: destroy() returns, but the
    window stays on screen as a dead picture because nothing pumps the
    event loop again. A process that exits cannot leave a ghost behind.
    """
    try:
        return subprocess.call([sys.executable,
                                os.path.abspath(__file__), mode])
    except Exception as exc:
        sys.stderr.write("could not show the %s window: %r\n" % (mode, exc))
        return 0


def run():
    conf = settings()
    print("A break after %d minutes unbroken, between %02d:00 and %02d:00"
          % (conf["after_minutes"], conf["from_hour"], conf["to_hour"]))

    done_at = {}                 # sitting start -> minutes when last nudged
    detour_asked = {}            # detour start -> minutes when last asked
    hold_until = datetime.datetime.min

    # Starting up in the middle of a stretch is not a reason to interrupt:
    # take the minutes already worked as though they had just been nudged,
    # so the next break is a full stretch away.
    began, worked = current_sitting()
    if began is not None:
        done_at[began] = worked
        print("already %d minutes into a stretch - next break after %d more"
              % (worked, conf["after_minutes"]))

    while True:
        time.sleep(POLL_SECONDS)
        now = datetime.datetime.now()
        if now < hold_until:
            continue
        conf = settings()

        # walked away? end the detour where you stopped, not now
        running = W.detour_running() if W else None
        if running and W is not None:
            idle = W.idle_seconds()
            limit = float(conf["detour_idle_minutes"]) * 60
            if idle is not None and idle > limit:
                stopped = W.detour_stop(
                    at=now - datetime.timedelta(seconds=idle))
                if stopped:
                    print("detour ended at %s - you went idle"
                          % stopped[1].strftime("%H:%M"))
                detour_asked.clear()
                continue

        # a detour that has been running a while gets its own question
        if running and at_the_mac():
            mins = (now - running[0]).total_seconds() / 60.0
            asked = detour_asked.get(running[0], 0.0)
            if mins >= asked + float(conf["detour_minutes"]):
                detour_asked[running[0]] = mins
                in_its_own_process("detour")
            continue              # no break nudges while off on a detour

        if not within_hours(conf, now):
            continue
        if not at_the_mac():
            continue

        start, mins = current_sitting()
        if start is None:
            continue
        # forget sittings that have finished
        done_at = {k: v for k, v in done_at.items() if k == start}
        due_at = done_at.get(start, 0.0) + float(conf["after_minutes"])
        if mins < due_at:
            continue

        done_at[start] = mins        # another hour before the next one
        if in_its_own_process("now") == ANSWERED_YES:
            del done_at[start]       # snoozed: ask again shortly
            hold_until = now + datetime.timedelta(
                minutes=int(conf["snooze_minutes"]))


if __name__ == "__main__":
    asked = sys.argv[1] if len(sys.argv) > 1 else ""
    if asked in ("now", "detour"):
        shown = popup if asked == "now" else detour_check
        try:
            answered = shown(settings())
        finally:
            sys.stdout.flush()
            sys.stderr.flush()
        # Leave by the shortest road. Tk on macOS can hang on the way
        # out, and a dialog process that will not die is a window that
        # will not close.
        os._exit(ANSWERED_YES if answered else 0)
    else:
        run()
