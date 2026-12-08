#!/usr/bin/env python3
"""Floating window: today's hours, how they sit against your target, and
where the time went.

Keep it beside worklog.py and worklog_excel.py. The background loop does
the counting; this window only reads the log.

    python3 worklog_window.py
"""
import os, sys, time, datetime, subprocess, collections, threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

try:
    import worklog as W
except ImportError:
    sys.exit("Could not find worklog.py - keep this file beside it.")

def leave_the_dock_alone():
    """Register as an accessory app before anything draws.

    Done after Tk starts, macOS has already put a tile in the Dock and
    keeps it there. This has to happen first.
    """
    try:
        from AppKit import NSApplication
        NSApplication.sharedApplication().setActivationPolicy_(1)
    except Exception:
        pass


leave_the_dock_alone()

try:
    import tkinter as tk
except ImportError:
    sys.exit("This needs Python with Tk installed.")

REFRESH_SECONDS = 15
MAX_ROWS        = 5

XLSX   = os.path.join(W.DATA, "worktime.xlsx")   # data, not code
LOCK   = os.path.join(W.DATA, "window.pid")
RAISE  = os.path.join(W.DATA, "window.raise")
EXPORT = os.path.join(HERE, "worklog_excel.py")

BG, FG, DIM   = "#1c1c1e", "#f2f2f7", "#8e8e93"
RULE, TRACK   = "#2f2f31", "#262628"
BAR, BAR_NOW  = "#2a7d4f", "#30d158"
AHEAD, BEHIND = "#30d158", "#ff9f0a"
RESTING       = "#5e5e63"
BTN, BTN_HOV  = "#2c2c2e", "#3a3a3c"
FIELD, ERROR  = "#323234", "#ff6961"
RED, RED_DIM  = "#ff453a", "#5a2a28"

WIDTH, ROW_H = 250, 24

EXTRA_LABELS = {
    "chatgpt": "ChatGPT", "antigravity": "Antigravity", "claude": "Claude",
    "finder": "Finder", "terminal": "Terminal", "safari": "Safari",
    "preview": "Preview", "notes": "Notes", "mail": "Mail",
    "slack": "Slack", "texshop": "TeXShop", "skim": "Skim",
    "zotero": "Zotero", "obsidian": "Obsidian",
}


def label_for(name):
    low = (name or "?").strip().lower()
    return EXTRA_LABELS.get(low, W.label_for(name))[:16]


def short(minutes):
    m = int(round(abs(minutes)))
    return ("%dm" % m) if m < 60 else ("%d:%02d" % (m // 60, m % 60))


def signed(minutes):
    m = int(round(minutes))
    if abs(m) < 1:
        return "level"
    return "%s%s" % ("+" if m > 0 else "−", short(abs(m)))


# ------------------------------------------------------------------ figures

def period_window(period, rng, today):
    """(first date, last date, label) for the app breakdown."""
    if period == "week":
        first = W.week_start(today)
        return first, first + datetime.timedelta(days=6), "this week"
    if period == "month":
        return today.replace(day=1), today, today.strftime("%B")
    if period == "range" and rng:
        a, b = rng
        return a, b, "%s \u2013 %s" % (a.strftime("%d %b"),
                                        b.strftime("%d %b"))
    return today, today, "today"


def current_sitting(t_rows):
    """(start, last sample, minutes worked) of the latest sitting."""
    if not t_rows:
        return None
    times = sorted(t for t, _, _, _ in t_rows)
    start = last = times[0]
    for t in times[1:]:
        if (t - last).total_seconds() > W.GAP_MINUTES * 60:
            start = t
        last = t
    worked = sum(wt for t, _, _, wt in t_rows if t >= start)
    return start, last, worked


def summarise(period="day", rng=None, grouping="app"):
    rows   = W.read_log()
    today  = datetime.date.today()
    leave  = W.load_leave()
    monday = W.week_start(today)

    t_rows = [r for r in rows if r[0].date() == today]
    times  = [t for t, _, _, _ in t_rows]

    raw_today = [r for r in W.read_log(with_detours=False)
                 if r[0].date() == today]

    p_first, p_last, p_label = period_window(period, rng, today)
    p_rows = [r for r in rows if p_first <= r[0].date() <= p_last]

    tally = collections.defaultdict(float)
    for _, app, _, wt in p_rows:
        name = label_for(app)
        tally[W.activity_for(name) if grouping == "activity" else name] += wt
    ranked  = sorted(tally.items(), key=lambda kv: -kv[1])
    current = label_for((t_rows or raw_today)[-1][1]) \
        if (t_rows or raw_today) else None
    if grouping == "activity" and current:
        current = W.activity_for(current)

    shown, rest = ranked[:MAX_ROWS], ranked[MAX_ROWS:]
    if current and current not in [n for n, _ in shown]:
        promoted = [r for r in rest if r[0] == current]
        if promoted:
            demoted = shown[-1]
            shown = shown[:-1] + promoted
            rest  = [r for r in rest if r[0] != current] + [demoted]
    if rest:
        shown = shown + [("other", sum(n for _, n in rest))]

    per_day = collections.defaultdict(float)
    for when, _, _, wt in rows:
        per_day[when.date()] += wt

    # everything before this week, so past deficits stay visible
    carried = 0.0
    if per_day:
        d = min(min(per_day), min(leave) if leave else min(per_day))
        while d < monday:
            carried += per_day.get(d, 0.0) - W.day_target(d, leave)
            d += datetime.timedelta(days=1)

    week_worked = week_target = before_worked = before_target = 0.0
    for d in W.week_days(monday):
        week_worked += per_day.get(d, 0.0)
        week_target += W.day_target(d, leave)
        if d < today:
            before_worked += per_day.get(d, 0.0)
            before_target += W.day_target(d, leave)

    worked_today = sum(wt for _, _, _, wt in t_rows)
    target_today = W.day_target(today, leave)

    return {
        "today":    worked_today,
        "target":   target_today,
        "sittings": len(W.sittings(times)) if times else 0,
        "started":  times[0].strftime("%H:%M") if times else None,
        "sitting":  current_sitting(t_rows),
        "apps":     shown,
        "current":  current,
        "week":     week_worked,
        "week_target": week_target,
        "balance":  before_worked - before_target,
        "carried":  carried,
        "msi_open": sum(wt for _, _, f, wt in t_rows if "msi" in f),
        "msi_busy": sum(wt for _, _, f, wt in t_rows if "busy" in f),
        "p_total":  sum(wt for _, _, _, wt in p_rows),
        "p_label":  p_label,
        "p_days":   len(set(r[0].date() for r in p_rows)),
        "excluded": max(0.0, sum(wt for _, _, _, wt in raw_today)
                        - sum(wt for _, _, _, wt in t_rows)),
        "raw_today": sum(wt for _, _, _, wt in raw_today),
        "day_off":  today in leave,
        "detour":   W.detour_running(),
    }


# -------------------------------------------------------------------- window

def running_elsewhere():
    """True if another copy of THIS window is up.

    Checking only that the recorded id is alive is not enough: macOS
    reuses process ids, so a dead window's id can belong to something
    else entirely. Ask what that process actually is.
    """
    try:
        with open(LOCK) as fh:
            pid = int(fh.read().strip())
    except (OSError, ValueError):
        return False
    if pid == os.getpid():
        return False
    try:
        out = subprocess.run(["/bin/ps", "-p", str(pid), "-o", "command="],
                             capture_output=True, text=True,
                             timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return "worklog_window.py" in out


def ask_the_other_one_to_show():
    """Leave a note the running window picks up within a second."""
    try:
        with open(RAISE, "w") as fh:
            fh.write(str(os.getpid()))
    except OSError:
        pass


def claim_the_lock():
    try:
        os.makedirs(W.DATA, exist_ok=True)
        with open(LOCK, "w") as fh:
            fh.write(str(os.getpid()))
    except OSError:
        pass


class Window:
    def __init__(self):
        self.busy = False
        self.root = tk.Tk()
        self.root.title("Stint")
        self.set_icon()
        self.root.configure(bg=BG)
        self.root.attributes("-topmost", True)
        self.root.resizable(False, False)
        self.root.geometry("+40+60")

        pad = tk.Frame(self.root, bg=BG, padx=18, pady=14)
        pad.pack(fill="both", expand=True)

        self.total = tk.Label(pad, text="--", bg=BG, fg=FG,
                              font=("Helvetica", 30, "bold"))
        self.total.pack(anchor="w")

        self.sub = tk.Label(pad, text="", bg=BG, fg=DIM,
                            font=("Helvetica", 10))
        self.sub.pack(anchor="w", pady=(1, 0))

        self.gauge = tk.Canvas(pad, width=WIDTH, height=8, bg=BG,
                               highlightthickness=0, bd=0)
        self.gauge.pack(anchor="w", pady=(10, 4))

        self.pace = tk.Label(pad, text="", bg=BG, fg=DIM,
                             font=("Helvetica", 10), justify="left")
        self.pace.pack(anchor="w")

        tk.Frame(pad, bg=RULE, height=1, width=WIDTH).pack(fill="x",
                                                           pady=(11, 9))

        picker = tk.Frame(pad, bg=BG)
        picker.pack(anchor="w", fill="x", pady=(0, 7))
        self.period = "day"
        self.range  = None
        self.period_tabs = {}
        for key, text in (("day", "Day"), ("week", "Week"),
                          ("month", "Month"), ("range", "Range")):
            t = tk.Label(picker, text=text, bg=BG, fg=DIM,
                         font=("Helvetica", 9), padx=7, pady=2,
                         cursor="pointinghand")
            t.pack(side="left", padx=(0, 3))
            t.bind("<Button-1>", lambda _e, k=key: self.set_period(k))
            self.period_tabs[key] = t
        self.period_total = tk.Label(picker, text="", bg=BG, fg=DIM,
                                     font=("Helvetica", 9))
        self.period_total.pack(side="right")

        group = tk.Frame(pad, bg=BG)
        group.pack(anchor="w", fill="x", pady=(0, 7))
        self.grouping = "app"
        self.group_tabs = {}
        for key, text in (("app", "by app"), ("activity", "by activity")):
            t = tk.Label(group, text=text, bg=BG, fg=DIM,
                         font=("Helvetica", 9), padx=7, pady=2,
                         cursor="pointinghand")
            t.pack(side="left", padx=(0, 3))
            t.bind("<Button-1>", lambda _e, k=key: self.set_grouping(k))
            self.group_tabs[key] = t

        self.canvas = tk.Canvas(pad, width=WIDTH, height=ROW_H * 3, bg=BG,
                                highlightthickness=0, bd=0)
        self.canvas.pack(anchor="w")

        self.msi = tk.Label(pad, text="", bg=BG, fg=DIM,
                            font=("Helvetica", 9))
        self.msi.pack(anchor="w", pady=(7, 0))

        self.excl = tk.Label(pad, text="", bg=BG, fg=DIM,
                             font=("Helvetica", 9))
        self.excl.pack(anchor="w")

        foot = tk.Frame(pad, bg=BG)
        foot.pack(anchor="w", fill="x", pady=(6, 0))
        self.dot = tk.Label(foot, text="●", bg=BG, fg=RESTING,
                            font=("Helvetica", 11))
        self.dot.pack(side="left")
        self.state = tk.Label(foot, text="", bg=BG, fg=DIM,
                              font=("Helvetica", 10))
        self.state.pack(side="left", padx=(5, 0))

        self.detour_btn = tk.Label(pad, text="Start a detour", bg=BTN,
                                   fg=DIM, font=("Helvetica", 10), pady=5,
                                   cursor="pointinghand")
        self.detour_btn.pack(fill="x", pady=(11, 0))
        self.detour_btn.bind("<Button-1>", lambda _e: self.toggle_detour())
        self.detour_btn.bind("<Enter>", lambda _e: self.hover_detour(True))
        self.detour_btn.bind("<Leave>", lambda _e: self.hover_detour(False))

        bar = tk.Frame(pad, bg=BG)
        bar.pack(fill="x", pady=(8, 0))

        self.add_btn = tk.Label(bar, text="Add time / leave", bg=BTN, fg=FG,
                                font=("Helvetica", 10), pady=6,
                                cursor="pointinghand")
        self.add_btn.pack(side="left", fill="x", expand=True)
        self.add_btn.bind("<Button-1>", lambda _e: self.add_dialog())
        self.add_btn.bind("<Enter>",
                          lambda _e: self.add_btn.config(bg=BTN_HOV))
        self.add_btn.bind("<Leave>", lambda _e: self.add_btn.config(bg=BTN))

        tk.Frame(bar, bg=BG, width=8).pack(side="left")

        self.btn = tk.Label(bar, text="Spreadsheet", bg=BTN, fg=FG,
                            font=("Helvetica", 10), pady=6,
                            cursor="pointinghand")
        self.btn.pack(side="left", fill="x", expand=True)
        self.btn.bind("<Button-1>", lambda _e: self.open_excel())
        self.btn.bind("<Enter>",
                      lambda _e: self.busy or self.btn.config(bg=BTN_HOV))
        self.btn.bind("<Leave>",
                      lambda _e: self.busy or self.btn.config(bg=BTN))

        # once the Cocoa window really exists, not before
        self.root.after(400, self.follow_me_between_spaces)
        self.root.after(2500, self.follow_me_between_spaces)
        self.refresh()
        self.root.mainloop()

    # ---------------------------------------------------------- spreadsheet

    def open_excel(self):
        if self.busy:
            return
        self.busy = True
        self.btn.config(text="Updating…", fg=DIM)
        threading.Thread(target=self._export_and_open, daemon=True).start()

    def _export_and_open(self):
        note = None
        try:
            r = subprocess.run([sys.executable, EXPORT],
                               capture_output=True, text=True, timeout=180)
            if r.returncode != 0:
                note = "export failed"
        except Exception:
            note = "export failed"
        try:
            subprocess.run(["/usr/bin/open",
                            XLSX if os.path.exists(XLSX) else HERE],
                           timeout=30)
        except Exception:
            note = "could not open"
        self.root.after(0, lambda: self._done(note))

    def _done(self, note):
        self.busy = False
        self.btn.config(text=note or "Open spreadsheet", bg=BTN, fg=FG)
        if note:
            self.root.after(4000,
                            lambda: self.btn.config(text="Open spreadsheet"))

    def watch_for_raise(self):
        """Another copy was launched: come to the front instead."""
        if os.path.exists(RAISE):
            try:
                os.remove(RAISE)
            except OSError:
                pass
            try:
                # Hiding and re-showing puts the window on whichever
                # desktop you are on now; lift alone cannot cross Spaces.
                self.root.withdraw()
                self.root.update_idletasks()
                self.root.deiconify()
                self.root.lift()
                self.root.attributes("-topmost", True)
                self.root.focus_force()
                try:                      # and bring the app itself forward
                    subprocess.Popen(
                        ["/usr/bin/osascript", "-e",
                         'tell application "System Events" to set frontmost '
                         'of (first process whose unix id is %d) to true'
                         % os.getpid()],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except Exception:
                    pass
            except Exception:
                pass
        self.root.after(1000, self.watch_for_raise)

    def set_icon(self):
        """Use the clock icon rather than the Python rocket.

        The app bundle launches the framework's Python, so macOS shows
        Python's own icon in the Dock. The only way past that is to
        replace the icon of the running process.
        """
        path = os.path.join(HERE, "icon.png")
        if not os.path.exists(path):
            return
        try:
            self._icon = tk.PhotoImage(file=path)       # keep a reference
            self.root.iconphoto(True, self._icon)
        except Exception:
            pass
        try:
            from AppKit import NSApplication, NSImage
            image = NSImage.alloc().initWithContentsOfFile_(path)
            if image is not None:
                NSApplication.sharedApplication() \
                    .setApplicationIconImage_(image)
        except Exception as exc:
            sys.stderr.write("could not set the dock icon: %r\n" % (exc,))

    def follow_me_between_spaces(self):
        """Show on every desktop, not only the one it was opened on.

        Most of this person's apps are full-screen, so each lives on its
        own Space. A plain window would sit on Desktop 1 for ever.
        """
        try:
            from AppKit import NSApp
            ACCESSORY            = 1       # no Dock icon, no app menu
            CAN_JOIN_ALL_SPACES  = 1 << 0
            FULLSCREEN_AUXILIARY = 1 << 8
            STATUS_LEVEL         = 25

            # Out of the Dock entirely. This is a utility window driven
            # from the menu bar, and an accessory app's windows are also
            # the kind macOS will let float over full-screen Spaces.
            NSApp.setActivationPolicy_(ACCESSORY)

            self.root.update_idletasks()
            windows = list(NSApp.windows())
            for window in windows:
                window.setCollectionBehavior_(
                    window.collectionBehavior()
                    | CAN_JOIN_ALL_SPACES | FULLSCREEN_AUXILIARY)
                window.setLevel_(STATUS_LEVEL)
            NSApp.activateIgnoringOtherApps_(True)
            sys.stderr.write("spaces: adjusted %d window(s), hidden from the "
                             "dock\n" % len(windows))
        except Exception as exc:
            sys.stderr.write("could not set the window to follow spaces: "
                             "%r\n" % (exc,))

    # ---------------------------------------------------------- detouring

    def hover_detour(self, on):
        running = W.detour_running()
        base = RED_DIM if running else BTN
        self.detour_btn.config(bg=BTN_HOV if (on and not running)
                               else (RED if (on and running) else base))

    def toggle_detour(self):
        if W.detour_running():
            W.detour_stop()
        else:
            W.detour_start("detour")
        self.refresh_now()

    # ---------------------------------------------------------- the period

    def set_grouping(self, key):
        self.grouping = key
        self.refresh_now()

    def set_period(self, key):
        if key == "range":
            self.range_dialog()
            return
        self.period = key
        self.refresh_now()

    def range_dialog(self):
        win = tk.Toplevel(self.root)
        win.title("Range")
        win.configure(bg=BG)
        win.resizable(False, False)
        win.attributes("-topmost", True)
        box = tk.Frame(win, bg=BG, padx=18, pady=16)
        box.pack()
        tk.Label(box, text="Show the app breakdown between two dates.",
                 bg=BG, fg=DIM, font=("Helvetica", 10)).grid(
                     row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))
        entries = {}
        for i, name in enumerate(("From", "To"), start=1):
            tk.Label(box, text=name, bg=BG, fg=DIM,
                     font=("Helvetica", 10)).grid(row=i, column=0, sticky="w",
                                                  pady=3)
            e = tk.Entry(box, bg=FIELD, fg=FG, insertbackground=FG,
                         relief="flat", width=20, font=("Helvetica", 11),
                         highlightthickness=0)
            e.grid(row=i, column=1, padx=(10, 0), pady=3)
            entries[name] = e
        entries["From"].insert(0, (datetime.date.today() -
                                   datetime.timedelta(days=30)).isoformat())
        entries["To"].insert(0, datetime.date.today().isoformat())
        note = tk.Label(box, text="", bg=BG, fg=ERROR,
                        font=("Helvetica", 10))
        note.grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 0))

        def apply(_event=None):
            a = W.resolve_date(entries["From"].get().strip())
            b = W.resolve_date(entries["To"].get().strip())
            if a is None or b is None or b < a:
                note.config(text="Could not read those dates.")
                return
            self.range  = (a, b)
            self.period = "range"
            win.destroy()
            self.refresh_now()

        row = tk.Frame(box, bg=BG)
        row.grid(row=4, column=0, columnspan=2, sticky="e", pady=(12, 0))
        for text, cmd in (("Cancel", win.destroy), ("Show", apply)):
            b = tk.Label(row, text=text, bg=BTN, fg=FG, padx=14, pady=5,
                         font=("Helvetica", 10), cursor="pointinghand")
            b.pack(side="left", padx=(8, 0))
            b.bind("<Button-1>", lambda _e, c=cmd: c())
        win.bind("<Return>", apply)
        win.bind("<Escape>", lambda _e: win.destroy())
        entries["From"].focus_set()

    # ------------------------------------------------------------ add time

    def add_dialog(self):
        win = tk.Toplevel(self.root)
        win.title("Add")
        win.configure(bg=BG)
        win.resizable(False, False)
        win.attributes("-topmost", True)
        win.transient(self.root)

        box = tk.Frame(win, bg=BG, padx=18, pady=16)
        box.pack(fill="both")

        mode = tk.StringVar(value="work")

        tabs = tk.Frame(box, bg=BG)
        tabs.pack(anchor="w", pady=(0, 12))
        tab_widgets = {}

        blurb = tk.Label(box, text="", bg=BG, fg=DIM,
                         font=("Helvetica", 10), justify="left")
        blurb.pack(anchor="w", pady=(0, 10))

        body = tk.Frame(box, bg=BG)
        body.pack(anchor="w", fill="x")

        msg = tk.Label(box, text="", bg=BG, fg=DIM,
                       font=("Helvetica", 10), justify="left")
        msg.pack(anchor="w", pady=(10, 0))

        def field(parent, name, hint, row, width=22):
            tk.Label(parent, text=name, bg=BG, fg=DIM,
                     font=("Helvetica", 10)).grid(row=row, column=0,
                                                  sticky="w", pady=3)
            e = tk.Entry(parent, bg=FIELD, fg=FG, insertbackground=FG,
                         relief="flat", width=width,
                         font=("Helvetica", 11), highlightthickness=0)
            e.grid(row=row, column=1, sticky="w", padx=(10, 0), pady=3)
            tk.Label(parent, text=hint, bg=BG, fg="#6a6a6e",
                     font=("Helvetica", 9)).grid(row=row, column=2,
                                                 sticky="w", padx=(8, 0))
            return e

        # ---- worked time
        work_pane = tk.Frame(body, bg=BG)
        w_date = field(work_pane, "Date", "monday, yesterday, 2026-11-28", 0)
        w_time = field(work_pane, "Time", "09:30-12:51  or  2:30", 1)
        w_app  = field(work_pane, "App", "optional", 2)
        w_date.insert(0, datetime.date.today().isoformat())

        # ---- leave
        leave_pane = tk.Frame(body, bg=BG)
        l_from = field(leave_pane, "From", "24 Dec, monday, 2026-12-24", 0)
        l_to   = field(leave_pane, "To", "leave empty for a single day", 1)
        half   = tk.BooleanVar(value=False)
        tk.Checkbutton(leave_pane, text="half day", variable=half,
                       bg=BG, fg=FG, selectcolor=FIELD, activebackground=BG,
                       activeforeground=FG, highlightthickness=0, bd=0,
                       font=("Helvetica", 10)).grid(row=2, column=1,
                                                    sticky="w", pady=(6, 0))

        # ---- detour
        detour_pane = tk.Frame(body, bg=BG)
        d_date = field(detour_pane, "Date", "today, monday, 2026-11-28", 0)
        d_time = field(detour_pane, "Time", "09:00-10:30  or  1:30", 1)
        d_what = field(detour_pane, "What", "building the tracker", 2)
        d_date.insert(0, datetime.date.today().isoformat())

        # ---- remove
        remove_pane = tk.Frame(body, bg=BG)
        listbox = tk.Listbox(remove_pane, bg=FIELD, fg=FG, width=46,
                             height=9, relief="flat", highlightthickness=0,
                             selectbackground=BAR_NOW, selectforeground=BG,
                             activestyle="none", font=("Menlo", 10))
        listbox.grid(row=0, column=0, sticky="w")
        scroll = tk.Scrollbar(remove_pane, command=listbox.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        listbox.config(yscrollcommand=scroll.set)
        rows_index = []

        undo_btn = tk.Label(remove_pane, text="", bg=BTN, fg=FG, padx=12,
                            pady=5, font=("Helvetica", 10),
                            cursor="pointinghand")
        undo_btn.grid(row=1, column=0, sticky="w", pady=(9, 0))

        def refresh_undo():
            top = W.peek_trash()
            if top:
                undo_btn.config(text="Undo: put back the last removal",
                                bg=BTN, fg=FG)
                undo_btn.grid()
            else:
                undo_btn.grid_remove()

        def undo(_event=None):
            back = W.restore_last()
            if not back:
                msg.config(text="Nothing to put back.", fg=ERROR)
                return
            msg.config(text="Restored: %s" % back[1], fg=AHEAD)
            fill_list()
            refresh_undo()
            self.refresh_now()

        undo_btn.bind("<Button-1>", undo)
        undo_btn.bind("<Enter>", lambda _e: undo_btn.config(bg=BTN_HOV))
        undo_btn.bind("<Leave>", lambda _e: undo_btn.config(bg=BTN))

        def fill_list():
            listbox.delete(0, "end")
            rows_index.clear()
            for i, (start, end, app) in enumerate(W.load_manual(), start=1):
                mins = (end - start).total_seconds() / 60.0
                listbox.insert("end", "%s  %s-%s  %6s  %s"
                               % (start.strftime("%d %b"),
                                  start.strftime("%H:%M"),
                                  end.strftime("%H:%M"), short(mins), app))
                rows_index.append(("work", i))
            for i, (start, end, half, _) in enumerate(W.leave_entries(),
                                                      start=1):
                span = start.strftime("%d %b") if end == start else \
                       "%s-%s" % (start.strftime("%d %b"),
                                  end.strftime("%d %b"))
                listbox.insert("end", "off  %-14s %s"
                               % (span, "half day" if half else "full day"))
                rows_index.append(("leave", i))
            for i, (day, a, b, mins, note) in enumerate(W.load_detours(),
                                                        start=1):
                when = ("%s-%s" % (a.strftime("%H:%M"), b.strftime("%H:%M"))
                        if a else short(mins))
                listbox.insert("end", "out  %s  %-12s %s"
                               % (day.strftime("%d %b"), when, note))
                rows_index.append(("detour", i))
            if not rows_index:
                listbox.insert("end", "  nothing added by hand yet")

        def drop(_event=None):
            sel = listbox.curselection()
            if not sel or not rows_index:
                msg.config(text="Pick a line first.", fg=ERROR)
                return
            kind, number = rows_index[sel[0]]
            gone = (W.remove_manual(number) if kind == "work" else
                    W.remove_leave(number) if kind == "leave" else
                    W.remove_detour(number))
            if not gone:
                msg.config(text="Could not remove that one.", fg=ERROR)
                return
            if kind == "work":
                start, end, app = gone
                mins = (end - start).total_seconds() / 60.0
                msg.config(text="Removed %s on %s (%s)."
                                % (short(mins), start.strftime("%a %d %b"),
                                   app), fg=AHEAD)
            elif kind == "detour":
                msg.config(text="Put %s back into the totals."
                                % gone[0].strftime("%a %d %b"), fg=AHEAD)
            else:
                start, end, half = gone
                msg.config(text="Removed day off on %s."
                                % start.strftime("%a %d %b"), fg=AHEAD)
            fill_list()
            refresh_undo()
            self.refresh_now()

        def show_mode(which):
            mode.set(which)
            work_pane.pack_forget()
            leave_pane.pack_forget()
            detour_pane.pack_forget()
            remove_pane.pack_forget()
            msg.config(text="")
            if which == "work":
                blurb.config(text="Work you did away from this Mac, or\n"
                                  "before tracking started.")
                work_pane.pack(anchor="w")
                w_time.focus_set()
            elif which == "leave":
                blurb.config(text="A day off reduces that week's target\n"
                                  "by %s." % short(W.DAILY_TARGET))
                leave_pane.pack(anchor="w")
                l_from.focus_set()
            elif which == "detour":
                blurb.config(text="Time to leave out of the totals -\n"
                                  "side projects, personal detours.")
                detour_pane.pack(anchor="w")
                d_time.focus_set()
            else:
                blurb.config(text="Anything you added by hand. Tracked time\n"
                                  "cannot be removed here.")
                fill_list()
                refresh_undo()
                remove_pane.pack(anchor="w")
            for key, widget in tab_widgets.items():
                widget.config(bg=BTN_HOV if key == which else BTN,
                              fg=FG if key == which else DIM)
            action = getattr(self, "_dialog_action", None)
            if action is not None:
                action.config(text="Remove" if which == "remove" else "Add")

        for key, text in (("work", "Worked"), ("leave", "Day off"),
                          ("detour", "Detour"), ("remove", "Remove")):
            t = tk.Label(tabs, text=text, bg=BTN, fg=DIM, padx=14, pady=5,
                         font=("Helvetica", 10), cursor="pointinghand")
            t.pack(side="left", padx=(0, 6))
            t.bind("<Button-1>", lambda _e, k=key: show_mode(k))
            tab_widgets[key] = t

        def save(_event=None):
            if mode.get() == "work":
                line = " ".join(x for x in (w_date.get().strip(),
                                            w_time.get().strip(),
                                            w_app.get().strip()) if x)
                entry = W.append_manual(line)
                if not entry:
                    msg.config(text="Could not read that. Date as monday or\n"
                                    "2026-11-28, time as 09:30-12:51 or 2:30.",
                               fg=ERROR)
                    return
                start, end, app = entry
                mins = (end - start).total_seconds() / 60.0
                msg.config(text="Added %s on %s as %s."
                                % (short(mins), start.strftime("%a %d %b"),
                                   app), fg=AHEAD)
                w_time.delete(0, "end")
                w_time.focus_set()
            elif mode.get() == "detour":
                line = " ".join(x for x in (d_date.get().strip(),
                                            d_time.get().strip(),
                                            d_what.get().strip()) if x)
                entry = W.append_detour(line)
                if not entry:
                    msg.config(text="Could not read that. Time as\n"
                                    "09:00-10:30 or 1:30.", fg=ERROR)
                    return
                day, a, b, mins, note = entry
                msg.config(text="Excluding %s on %s."
                                % (("%s-%s" % (a.strftime("%H:%M"),
                                               b.strftime("%H:%M")))
                                   if a else short(mins),
                                   day.strftime("%a %d %b")), fg=AHEAD)
                d_time.delete(0, "end")
                d_what.delete(0, "end")
                d_time.focus_set()
            else:
                a = W.resolve_date(l_from.get().strip())
                b = W.resolve_date(l_to.get().strip()) \
                    if l_to.get().strip() else None
                if a is None or (l_to.get().strip() and b is None):
                    msg.config(text="Could not read those dates. Try 24 Dec,\n"
                                    "monday, or 2026-12-24.", fg=ERROR)
                    return
                got = W.append_leave(a, b, half.get())
                if not got:
                    msg.config(text="That range ends before it starts.",
                               fg=ERROR)
                    return
                start, end, h = got
                msg.config(text="Marked %s%s as %s."
                                % (start.strftime("%a %d %b"),
                                   "" if end == start
                                   else " to " + end.strftime("%a %d %b"),
                                   "a half day" if h else "off"), fg=AHEAD)
                l_from.delete(0, "end")
                l_to.delete(0, "end")
                l_from.focus_set()
            self.refresh_now()

        def act(_event=None):
            if mode.get() == "remove":
                drop()
            else:
                save()

        row = tk.Frame(box, bg=BG)
        row.pack(anchor="e", pady=(14, 0))
        buttons = {}
        for text, cmd in (("Close", win.destroy), ("Add", act)):
            b = tk.Label(row, text=text, bg=BTN, fg=FG, padx=16, pady=6,
                         font=("Helvetica", 10), cursor="pointinghand")
            b.pack(side="left", padx=(8, 0))
            b.bind("<Button-1>", lambda _e, c=cmd: c())
            b.bind("<Enter>", lambda e: e.widget.config(bg=BTN_HOV))
            b.bind("<Leave>", lambda e: e.widget.config(bg=BTN))
            buttons[text] = b
        self._dialog_action = buttons["Add"]

        win.bind("<Return>", act)
        win.bind("<Escape>", lambda _e: win.destroy())
        show_mode("work")

    def refresh_now(self):
        """Redraw straight away rather than waiting for the next tick."""
        try:
            self.refresh(schedule=False)
        except Exception:
            pass

    # --------------------------------------------------------------- drawing

    def draw_gauge(self, worked, target, detouring=False):
        g = self.gauge
        g.delete("all")
        g.create_rectangle(0, 0, WIDTH, 8, fill=TRACK, width=0)
        if target <= 0:
            return
        frac = min(1.0, worked / target)
        if frac > 0:
            colour = RED if detouring else (AHEAD if frac >= 1 else BAR_NOW)
            g.create_rectangle(0, 0, max(3, int(WIDTH * frac)), 8,
                               fill=colour, width=0)

    empty_note = "no activity yet"

    def draw_apps(self, apps, current, working):
        c = self.canvas
        c.delete("all")
        if not apps:
            c.configure(height=ROW_H)
            c.create_text(0, ROW_H / 2, anchor="w",
                          text=self.empty_note, fill=DIM,
                          font=("Helvetica", 10))
            return
        top = max(n for _, n in apps)
        c.configure(height=ROW_H * len(apps))
        for i, (name, mins) in enumerate(apps):
            y0, y1 = i * ROW_H + 3, i * ROW_H + 19
            live = working and name == current
            c.create_rectangle(0, y0, WIDTH, y1, fill=TRACK, width=0)
            c.create_rectangle(0, y0, max(3, int(WIDTH * (mins / float(top)))),
                               y1, fill=BAR_NOW if live else BAR, width=0)
            c.create_text(7, (y0 + y1) / 2, anchor="w", text=name,
                          fill=FG if live else "#d8d8dc",
                          font=("Helvetica", 10, "bold" if live else "normal"))
            c.create_text(WIDTH - 7, (y0 + y1) / 2, anchor="e",
                          text=short(mins), fill=DIM, font=("Helvetica", 9))

    def refresh(self, schedule=True):
        s = summarise(self.period, self.range, self.grouping)
        idle = W.idle_seconds()
        working = idle is not None and idle <= W.IDLE_LIMIT

        total = int(round(s["today"]))
        detour = s["detour"]
        self.total.config(text="%dh%02dm" % (total // 60, total % 60),
                          fg=RED if detour else FG)
        if detour:
            since = datetime.datetime.now() - detour[0]
            self.detour_btn.config(
                text="Stop the detour  \u00b7  %s"
                     % short(since.total_seconds() / 60.0),
                bg=RED_DIM, fg=RED)
        else:
            self.detour_btn.config(text="Start a detour", bg=BTN, fg=DIM)

        bits = []
        if s["sittings"]:
            bits.append("%d sitting%s" % (s["sittings"],
                                          "" if s["sittings"] == 1 else "s"))
        if s["sitting"]:
            start, last, in_sitting = s["sitting"]
            if working:
                bits.append("this one since %s \u00b7 %s"
                            % (start.strftime("%H:%M"), short(in_sitting)))
            else:
                bits.append("last %s\u2013%s \u00b7 %s"
                            % (start.strftime("%H:%M"),
                               last.strftime("%H:%M"), short(in_sitting)))
        if not bits and s["excluded"] >= 1:
            self.sub.config(text="all of today set aside as detour")
        else:
            self.sub.config(text="   ".join(bits) or "nothing yet")

        self.draw_gauge(s["today"], s["target"], bool(s["detour"]))

        if s["day_off"]:
            line1 = "day off — no target"
        elif s["target"]:
            left = s["target"] - s["today"]
            line1 = ("%s of %s  ·  %s to go"
                     % (short(s["today"]), short(s["target"]), short(left))
                     if left > 0 else
                     "%s of %s  ·  done, %s over"
                     % (short(s["today"]), short(s["target"]), short(-left)))
        else:
            line1 = "%s  ·  no target today" % short(s["today"])
        line2 = "week %s of %s  ·  %s" % (short(s["week"]),
                                               short(s["week_target"]),
                                               signed(s["balance"]))
        lines = [line1, line2]
        if abs(s["carried"]) >= 1:
            lines.append("carried in %s" % signed(s["carried"]))
        self.pace.config(text="\n".join(lines),
                         fg=BEHIND if (s["balance"] + s["carried"]) < -5
                         else DIM)

        for key, widget in self.period_tabs.items():
            on = key == self.period
            widget.config(fg=FG if on else DIM, bg=BTN if on else BG)
        for key, widget in self.group_tabs.items():
            on = key == self.grouping
            widget.config(fg=FG if on else DIM, bg=BTN if on else BG)
        self.period_total.config(
            text="%s  %s" % (s["p_label"], short(s["p_total"])))

        self.empty_note = ("all of it set aside as detour"
                           if s["excluded"] >= 1 and s["raw_today"] >= 1
                           else "no activity yet")
        self.draw_apps(s["apps"], s["current"],
                       working and self.period == "day")

        self.msi.config(text="%s open %s  ·  busy %s"
                        % (W.PROJECT_MARKERS[0] if W.PROJECT_MARKERS else "app",
                           short(s["msi_open"]),
                           short(s["msi_busy"]))
                        if s["msi_open"] else "")

        self.excl.config(text="%s left out as detour" % short(s["excluded"])
                         if s["excluded"] >= 1 else "")

        self.dot.config(fg=AHEAD if working else RESTING)
        self.state.config(fg=DIM)
        if s["detour"]:
            self.dot.config(fg=RED)
            self.state.config(text="on a detour \u2014 not counting",
                              fg=RED)
        elif working:
            self.state.config(text="on %s now" % (s["current"] or "?"),
                              fg=DIM)
        elif idle is None:
            self.state.config(text="cannot read idle time")
        else:
            self.state.config(text="idle %d min" % int(idle // 60))

        if schedule:
            self.root.after(REFRESH_SECONDS * 1000, self.refresh)


if __name__ == "__main__":
    claim_the_lock()           # recorded so the menu bar can find this one
    try:
        Window()
    finally:
        try:
            if os.path.exists(LOCK) and \
                    open(LOCK).read().strip() == str(os.getpid()):
                os.remove(LOCK)
        except OSError:
            pass
