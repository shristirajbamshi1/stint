#!/usr/bin/env python3
"""Today's hours in the macOS menu bar.

Needs rumps:   pip3 install rumps
Run:           python3 worklog_menubar.py

Click the title to open the floating window.
Right-click (or control-click) for the menu.

Keep it beside worklog.py. It only reads the log - the background loop
does the counting.
"""
import os, sys, subprocess, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

try:
    import worklog as W
except ImportError:
    sys.exit("Could not find worklog.py - keep this file beside it.")

try:
    import rumps
except ImportError:
    sys.exit("This needs rumps. Install it with:  pip3 install rumps")

try:
    import objc
    from Foundation import NSObject
    from AppKit import NSApp
    HAVE_APPKIT = True
except ImportError:
    HAVE_APPKIT = False

REFRESH_SECONDS = 30
WINDOW = os.path.join(HERE, "worklog_window.py")
EXPORT = os.path.join(HERE, "worklog_excel.py")
XLSX   = os.path.join(W.DATA, "worktime.xlsx")

RIGHT_CLICK_TYPES = (3, 4)          # NSEventTypeRightMouseDown / Up
CONTROL_KEY       = 1 << 18


def hm(minutes):
    m = int(round(abs(minutes)))
    return "%s%d:%02d" % ("-" if minutes < -0.5 else "", m // 60, m % 60)


def sitting_minutes(rows, today):
    """Minutes worked in the sitting you are in now."""
    mine = sorted((t, wt) for t, _, _, wt in rows if t.date() == today)
    if not mine:
        return 0.0
    start = last = mine[0][0]
    for t, _ in mine[1:]:
        if (t - last).total_seconds() > W.GAP_MINUTES * 60:
            start = t
        last = t
    return sum(wt for t, wt in mine if t >= start)


def figures():
    rows   = W.read_log()
    today  = datetime.date.today()
    monday = W.week_start(today)
    leave  = W.load_leave()

    by_day = {}
    for when, _, _, wt in rows:
        by_day[when.date()] = by_day.get(when.date(), 0.0) + wt

    worked_today = by_day.get(today, 0.0)
    target_today = W.day_target(today, leave)

    week_w = week_t = 0.0
    for d in W.week_days(monday):
        week_w += by_day.get(d, 0.0)
        week_t += W.day_target(d, leave)

    carried = 0.0
    if by_day:
        d = min(by_day)
        while d < monday:
            carried += by_day.get(d, 0.0) - W.day_target(d, leave)
            d += datetime.timedelta(days=1)

    return (worked_today, target_today, week_w, week_t, carried,
            sitting_minutes(rows, today))


def open_window():
    subprocess.Popen([sys.executable, WINDOW])


def open_spreadsheet():
    try:
        subprocess.run([sys.executable, EXPORT], timeout=180,
                       capture_output=True)
    except Exception:
        pass
    subprocess.Popen(["/usr/bin/open", XLSX if os.path.exists(XLSX) else HERE])


if HAVE_APPKIT:
    class ClickHandler(NSObject):
        """Left click opens the window; right click shows the menu."""

        def initWithItem_menu_(self, item, menu):
            self = objc.super(ClickHandler, self).init()
            if self is None:
                return None
            self.item = item
            self.menu = menu
            return self

        def clicked_(self, _sender):
            event = NSApp.currentEvent()
            wants_menu = False
            if event is not None:
                try:
                    wants_menu = (event.type() in RIGHT_CLICK_TYPES
                                  or bool(int(event.modifierFlags())
                                          & CONTROL_KEY))
                except Exception:
                    wants_menu = False
            if wants_menu:
                self.item.popUpStatusItemMenu_(self.menu)
            else:
                open_window()


class WorkBar(rumps.App):
    def __init__(self):
        super(WorkBar, self).__init__("--", quit_button=None)
        self.handler = None
        # built once and updated in place - rebuilding the menu would
        # re-attach it to the status item and undo the click rewiring
        self.rows = {
            "today":   rumps.MenuItem("Today"),
            "togo":    rumps.MenuItem(""),
            "week":    rumps.MenuItem("Week"),
            "carried": rumps.MenuItem("Carried in"),
        }
        self.menu = [
            self.rows["today"], self.rows["togo"], None,
            self.rows["week"], self.rows["carried"], None,
            rumps.MenuItem("Open the window", callback=self.open_window),
            rumps.MenuItem("Open the spreadsheet", callback=self.open_xlsx),
            None,
            rumps.MenuItem("Quit", callback=rumps.quit_application),
        ]
        self.tick(None)
        rumps.Timer(self.tick, REFRESH_SECONDS).start()
        rumps.Timer(self.wire_click, 1).start()

    # the status item only exists once the app is running, so this runs
    # on a short timer and then stops itself
    def wire_click(self, sender):
        sender.stop()
        if not HAVE_APPKIT:
            return
        try:
            item = self._nsapp.nsstatusitem
            menu = item.menu()
            self.handler = ClickHandler.alloc().initWithItem_menu_(item, menu)
            item.setMenu_(None)
            button = item.button()
            button.setTarget_(self.handler)
            button.setAction_("clicked:")
            button.sendActionOn_(1 << 1 | 1 << 4)   # left and right mouse up
        except Exception as exc:
            sys.stderr.write("could not rewire the click: %r\n" % (exc,))

    def tick(self, _sender):
        try:
            today, target, week_w, week_t, carried, sitting = figures()
        except Exception:
            self.title = "--"
            return

        left = target - today
        title = hm(today) if target <= 0 or left <= 0 \
            else "%s / %s" % (hm(today), hm(target))
        # the sitting figure only means anything while you are at the Mac
        try:
            idle = W.idle_seconds()
            at_it = idle is not None and idle <= W.IDLE_LIMIT
        except Exception:
            at_it = False
        if at_it and sitting >= 1:
            title += " (%s)" % hm(sitting)
        self.title = title

        self.rows["today"].title = "Today  %s of %s" % (hm(today),
                                                        hm(target))
        self.rows["togo"].title = "   %s" % ("%s to go" % hm(left)
                                             if left > 0
                                             else "done, %s over" % hm(-left))
        self.rows["week"].title = "Week  %s of %s" % (hm(week_w), hm(week_t))
        self.rows["carried"].title = "Carried in  %s" % hm(carried)

    def open_window(self, _sender):
        open_window()

    def open_xlsx(self, _sender):
        open_spreadsheet()


if __name__ == "__main__":
    WorkBar().run()
