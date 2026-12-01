#!/usr/bin/env python3
"""Write the work log out as an Excel workbook.

Keep this beside worklog.py. It reads the same activity.log and builds
worktime.xlsx in the same folder, replacing it each time.

    python3 worklog_excel.py                 # all history
    python3 worklog_excel.py --days 30       # just the last 30 days
    python3 worklog_excel.py --out ~/Desktop/hours.xlsx

Five sheets:
    Dashboard  the headline figures, with a monthly chart
    Sittings   every sitting, with each day's total underneath its sittings
    Days       one row per day, against your target
    Week view  each week laid out day by day, with totals and a running
               surplus or deficit
    Months     one row per month

Every duration is a real Excel time: it reads as 1:08 and still adds up,
so =SUM() over a week gives 12:30 rather than 12.5.

If openpyxl is not installed it writes CSV files instead.
"""
import os, sys, csv, datetime, collections

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

try:
    import worklog as W
except ImportError:
    sys.exit("Could not find worklog.py - keep this file beside it.")

DEFAULT_OUT = os.path.join(W.DATA, "worktime.xlsx")
DURATION    = "[h]:mm"
SIGNED      = "[h]:mm;-[h]:mm"      # needs the 1904 date mode, set below


def as_time(minutes):
    """Excel stores a duration as a fraction of a day."""
    return round(minutes / 1440.0, 8)


def top3(tally):
    return ", ".join(n for n, _ in
                     sorted(tally.items(), key=lambda kv: -kv[1])[:3])


# ------------------------------------------------------------------ shaping

def gather(days=None):
    leave = W.load_leave()
    rows = W.read_log()
    if days:
        first = datetime.date.today() - datetime.timedelta(days=days - 1)
        rows = [r for r in rows if r[0].date() >= first]

    by_day = collections.defaultdict(list)
    for r in rows:
        by_day[r[0].date()].append(r)

    days_out, sittings_out = [], []
    for day in sorted(by_day):
        day_rows = by_day[day]
        mins, blocks, apps, _open, _busy = W.day_figures(day_rows)
        times = [t for t, _, _, _ in day_rows]

        for i, (start, end) in enumerate(blocks, start=1):
            inside = [r for r in day_rows if start <= r[0] <= end]
            tally = collections.defaultdict(float)
            for _, app, _, w in inside:
                tally[W.label_for(app)] += w
            sittings_out.append({
                "date": day, "weekday": day.strftime("%A"), "n": i,
                "start": start, "end": end,
                "worked": sum(w for _, _, _, w in inside),
                "apps": top3(tally),
            })

        days_out.append({
            "date": day, "weekday": day.strftime("%A"),
            "worked": mins, "target": W.day_target(day, leave),
            "sittings": len(blocks),
            "first": times[0].strftime("%H:%M"),
            "last": times[-1].strftime("%H:%M"),
            "apps": top3(apps),
        })

    return (sittings_out, days_out, weeks(days_out, leave),
            months(days_out, leave))


def weeks(days_out, leave):
    """One row per calendar week, with a running balance."""
    if not days_out:
        return []
    today  = datetime.date.today()
    worked = {d["date"]: d["worked"] for d in days_out}
    monday = W.week_start(min(worked))
    last   = W.week_start(max(max(worked), today))
    out, running = [], 0.0
    while monday <= last:
        w = t = 0.0
        for d in W.week_days(monday):
            if d > today:
                continue
            w += worked.get(d, 0.0)
            t += W.day_target(d, leave)
        running += w - t
        out.append({"monday": monday, "worked": w, "target": t,
                    "difference": w - t, "running": running})
        monday += datetime.timedelta(weeks=1)
    return out


def months(days_out, leave):
    buckets = collections.defaultdict(lambda: {
        "worked": 0.0, "target": 0.0, "days": 0, "sittings": 0,
        "apps": collections.defaultdict(float)})
    for d in days_out:
        b = buckets[(d["date"].year, d["date"].month)]
        b["worked"]   += d["worked"]
        b["days"]     += 1
        b["sittings"] += d["sittings"]

    # The target is every working day in the month, not only the days
    # that happen to have hours against them - otherwise a month where
    # you worked less could never show a deficit.
    today = datetime.date.today()
    for key in list(buckets):
        year, month = key
        d = datetime.date(year, month, 1)
        while d.month == month and d.year == year and d <= today:
            buckets[key]["target"] += W.day_target(d, leave)
            d += datetime.timedelta(days=1)

    # app totals per month, straight from the log rows of those days
    out = []
    for (year, month) in sorted(buckets):
        b = buckets[(year, month)]
        out.append({
            "month":    datetime.date(year, month, 1),
            "days":     b["days"],
            "worked":   b["worked"],
            "target":   b["target"],
            "average":  b["worked"] / b["days"] if b["days"] else 0.0,
            "sittings": b["sittings"],
        })
    return out


def month_apps(days_out, rows_by_day):
    """Top 3 apps per month, keyed (year, month)."""
    tally = collections.defaultdict(lambda: collections.defaultdict(float))
    for day, rows in rows_by_day.items():
        for _, app, _, w in rows:
            tally[(day.year, day.month)][W.label_for(app)] += w
    return {k: top3(v) for k, v in tally.items()}


# ------------------------------------------------------------------- output

def dashboard_figures(days_out, sits):
    """The headline numbers for the top sheet."""
    today  = datetime.date.today()
    monday = W.week_start(today)
    leave  = W.load_leave()
    worked = {d["date"]: d["worked"] for d in days_out}

    def span(first, last):
        w = t = 0.0
        d = first
        while d <= last:
            w += worked.get(d, 0.0)
            t += W.day_target(d, leave)
            d += datetime.timedelta(days=1)
        return w, t

    w_today, t_today = span(today, today)
    w_week,  t_week  = span(monday, monday + datetime.timedelta(days=6))
    w_month, t_month = span(today.replace(day=1), today)

    first = W.first_day()
    w_all, t_all = span(first, today)
    c_w, c_t = span(first, monday - datetime.timedelta(days=1))

    last_monday = monday - datetime.timedelta(weeks=1)
    w_lw, t_lw = span(last_monday, last_monday + datetime.timedelta(days=6))

    days = len(days_out)
    return [
        ("Rebuilt %s" % datetime.datetime.now().strftime("%d %b %Y, %H:%M"),
         None, None),
        (None, None, None),
        ("TODAY", w_today, w_today - t_today),
        ("This week", w_week, w_week - t_week),
        ("Last week", w_lw, w_lw - t_lw),
        ("This month", w_month, w_month - t_month),
        (None, None, None),
        ("BALANCE", None, None),
        ("Carried in, before this week", c_w - c_t, None),
        ("Overall, to today", w_all - t_all, None),
        (None, None, None),
        ("TOTALS SINCE %s" % first.strftime("%d %b %Y"), None, None),
        ("Hours worked", w_all, None),
        ("Target for the same period", t_all, None),
        ("Days worked", days, None),
        ("Sittings", len(sits), None),
        ("Average per day worked", w_all / days if days else 0, None),
        ("Days off taken", sum(1 for d in leave if d <= today), None),
        (None, None, None),
        ("Weekly target", W.WEEKLY_TARGET_HOURS * 60, None),
        ("Daily target, Mon-Fri", W.DAILY_TARGET, None),
    ]


def write_xlsx(path, sits, days_out, weeks_out, months_out, m_apps):
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.utils.datetime import CALENDAR_MAC_1904
    from openpyxl.chart import BarChart, Reference

    wb = Workbook()
    # Excel can only display a negative duration in the 1904 date system,
    # which is the Mac default. Without this, "-1:10" would show as ####.
    wb.epoch = CALENDAR_MAC_1904
    wb.remove(wb.active)
    head = Font(bold=True)
    total_font = Font(bold=True)
    total_fill = PatternFill("solid", fgColor="EFEFEF")
    week_fill  = PatternFill("solid", fgColor="DCE6F1")

    def sheet(title, headers, widths):
        ws = wb.create_sheet(title)
        ws.append(headers)
        for i, w in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(i)].width = w
        for cell in ws[1]:
            cell.font = head
            cell.alignment = Alignment(horizontal="left")
        ws.freeze_panes = "A2"
        return ws

    # ---- Dashboard
    ws = wb.create_sheet("Dashboard")
    for col, width in (("A", 32), ("B", 13), ("C", 13)):
        ws.column_dimensions[col].width = width
    ws["A1"] = "Work Dashboard"
    ws["A1"].font = Font(bold=True, size=16)
    ws["C3"] = "vs target"
    ws["C3"].font = head

    plain = {"Days worked", "Sittings", "Days off taken"}
    row = 3
    for label, value, diff in dashboard_figures(days_out, sits):
        row += 1
        if label is None:
            continue
        cell = ws.cell(row=row, column=1, value=label)
        if label.startswith("Rebuilt"):
            cell.font = Font(italic=True, size=9)
        elif label.isupper() or label.startswith("TOTALS"):
            cell.font = head
        if value is not None:
            c = ws.cell(row=row, column=2)
            if label in plain:
                c.value = value
            else:
                c.value = as_time(value)
                c.number_format = SIGNED if value < 0 else DURATION
        if diff is not None:
            c = ws.cell(row=row, column=3, value=as_time(diff))
            c.number_format = SIGNED
    ws.freeze_panes = "A4"

    # ---- Sittings, with each day's total under its sittings
    ws = sheet("Sittings",
               ["Date", "Day", "#", "Start", "End", "Worked", "Main 3 apps"],
               [12, 11, 5, 8, 8, 10, 40])
    per_day = collections.defaultdict(list)
    for r in sits:
        per_day[r["date"]].append(r)

    for day in sorted(per_day):
        rows = per_day[day]
        for r in rows:
            ws.append([r["date"], r["weekday"], r["n"],
                       r["start"].strftime("%H:%M"),
                       r["end"].strftime("%H:%M"),
                       as_time(r["worked"]), r["apps"]])
            ws.cell(row=ws.max_row, column=1).number_format = "yyyy-mm-dd"
            ws.cell(row=ws.max_row, column=6).number_format = DURATION
        # the day's total
        ws.append([day, rows[0]["weekday"], "", "", "day total",
                   as_time(sum(r["worked"] for r in rows)), ""])
        last = ws.max_row
        ws.cell(row=last, column=1).number_format = "yyyy-mm-dd"
        ws.cell(row=last, column=6).number_format = DURATION
        for c in range(1, 8):
            ws.cell(row=last, column=c).font = total_font
            ws.cell(row=last, column=c).fill = total_fill
        ws.append([])

    # ---- Days
    ws = sheet("Days",
               ["Date", "Day", "Worked", "Target", "Difference", "Sittings",
                "First", "Last", "Main 3 apps"],
               [12, 11, 10, 10, 11, 9, 8, 8, 40])
    for d in days_out:
        ws.append([d["date"], d["weekday"], as_time(d["worked"]),
                   as_time(d["target"]),
                   as_time(d["worked"] - d["target"]),
                   d["sittings"], d["first"], d["last"], d["apps"]])
    for row in ws.iter_rows(min_row=2):
        row[0].number_format = "yyyy-mm-dd"
        for c in (row[2], row[3]):
            c.number_format = DURATION
        row[4].number_format = SIGNED
    if days_out:
        n = len(days_out)
        r = n + 3
        ws.cell(row=r, column=1, value="Total").font = head
        c = ws.cell(row=r, column=3, value="=SUM(C2:C%d)" % (n + 1))
        c.number_format, c.font = DURATION, head
        ws.cell(row=r + 1, column=1, value="Average day").font = head
        c = ws.cell(row=r + 1, column=3, value="=AVERAGE(C2:C%d)" % (n + 1))
        c.number_format = DURATION
        c = ws.cell(row=r, column=5, value="=SUM(E2:E%d)" % (n + 1))
        c.number_format, c.font = SIGNED, head

    # ---- Week view
    ws = sheet("Week view",
               ["Day", "Date", "Worked", "Target", "Difference", "Note"],
               [10, 12, 10, 10, 11, 22])
    worked_by_day = {d["date"]: d["worked"] for d in days_out}
    today = datetime.date.today()
    leave = W.load_leave()
    for wk in weeks_out:
        r = ws.max_row + 1
        ws.cell(row=r, column=1,
                value="Week of %s" % wk["monday"].strftime("%d %b %Y"))
        for c in range(1, 7):
            ws.cell(row=r, column=c).font = head
            ws.cell(row=r, column=c).fill = week_fill

        for d in W.week_days(wk["monday"]):
            worked = worked_by_day.get(d, 0.0)
            target = W.day_target(d, leave)
            note   = ""
            if d in leave:
                note = "leave" if leave[d] >= 1.0 else "half day"
            elif d.weekday() not in W.WORK_WEEKDAYS:
                note = "weekend"
            if not worked and not target and not (d in leave):
                continue
            if d > today and not note:
                note = "still to come"
            ws.append([d.strftime("%a"), d, as_time(worked),
                       as_time(target),
                       as_time(worked - target) if d <= today else None,
                       note])
            row = ws[ws.max_row]
            row[1].number_format = "yyyy-mm-dd"
            row[2].number_format = DURATION
            row[3].number_format = DURATION
            row[4].number_format = SIGNED

        r = ws.max_row + 1
        ws.cell(row=r, column=1, value="week total").font = total_font
        for c, v, fmt in ((3, wk["worked"], DURATION),
                          (4, wk["target"], DURATION),
                          (5, wk["difference"], SIGNED)):
            cell = ws.cell(row=r, column=c, value=as_time(v))
            cell.number_format, cell.font = fmt, total_font
        cell = ws.cell(row=r, column=6, value=as_time(wk["running"]))
        cell.number_format, cell.font = SIGNED, total_font
        ws.cell(row=r, column=2, value="running →").font = total_font
        for c in range(1, 7):
            ws.cell(row=r, column=c).fill = total_fill
        ws.append([])

    # ---- Months
    ws = sheet("Months",
               ["Month", "Days worked", "Worked", "Target", "Difference",
                "Average day", "Sittings", "Main 3 apps"],
               [16, 12, 10, 10, 11, 12, 9, 40])
    for m in months_out:
        key = (m["month"].year, m["month"].month)
        ws.append([m["month"], m["days"], as_time(m["worked"]),
                   as_time(m["target"]),
                   as_time(m["worked"] - m["target"]),
                   as_time(m["average"]), m["sittings"], m_apps.get(key, "")])
    for row in ws.iter_rows(min_row=2):
        row[0].number_format = "mmmm yyyy"
        for c in (row[2], row[3], row[5]):
            c.number_format = DURATION
        row[4].number_format = SIGNED

    # decimal hours for the chart - Excel cannot plot durations directly
    months_ws = wb["Months"]
    months_ws.cell(row=1, column=10, value="Chart hours").font = head
    for i, m in enumerate(months_out, start=2):
        months_ws.cell(row=i, column=10, value=round(m["worked"] / 60.0, 2))
    months_ws.column_dimensions["J"].hidden = True

    if months_out:
        chart = BarChart()
        chart.type = "col"
        chart.title = "Hours a month"
        chart.y_axis.title = "hours"
        chart.height, chart.width = 8, 16
        data = Reference(months_ws, min_col=10, min_row=1,
                         max_row=len(months_out) + 1)
        cats = Reference(months_ws, min_col=1, min_row=2,
                         max_row=len(months_out) + 1)
        chart.add_data(data, titles_from_data=True)
        chart.set_categories(cats)
        chart.legend = None
        wb["Dashboard"].add_chart(chart, "E4")

    wb.move_sheet("Dashboard", offset=-wb.sheetnames.index("Dashboard"))
    wb.save(path)
    return path


def write_csv(stem, sits, days_out, weeks_out, months_out, m_apps):
    made = []
    p = stem + "-sittings.csv"
    with open(p, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["Date", "Day", "#", "Start", "End", "Worked",
                    "Main 3 apps"])
        per_day = collections.defaultdict(list)
        for r in sits:
            per_day[r["date"]].append(r)
        for day in sorted(per_day):
            for r in per_day[day]:
                w.writerow([r["date"], r["weekday"], r["n"],
                            r["start"].strftime("%H:%M"),
                            r["end"].strftime("%H:%M"),
                            W.hm(r["worked"]), r["apps"]])
            w.writerow([day, per_day[day][0]["weekday"], "", "", "day total",
                        W.hm(sum(r["worked"] for r in per_day[day])), ""])
            w.writerow([])
    made.append(p)

    p = stem + "-days.csv"
    with open(p, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["Date", "Day", "Worked", "Target", "Difference",
                    "Sittings", "First", "Last", "Main 3 apps"])
        for d in days_out:
            w.writerow([d["date"], d["weekday"], W.hm(d["worked"]),
                        W.hm(d["target"]), W.signed(d["worked"] - d["target"]),
                        d["sittings"], d["first"], d["last"], d["apps"]])
    made.append(p)

    p = stem + "-weeks.csv"
    with open(p, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["Week of", "Worked", "Target", "Difference", "Running"])
        for wk in weeks_out:
            w.writerow([wk["monday"], W.hm(wk["worked"]), W.hm(wk["target"]),
                        W.signed(wk["difference"]), W.signed(wk["running"])])
    made.append(p)

    p = stem + "-months.csv"
    with open(p, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["Month", "Days worked", "Worked", "Average day",
                    "Sittings", "Main 3 apps"])
        for m in months_out:
            key = (m["month"].year, m["month"].month)
            w.writerow([m["month"].strftime("%Y-%m"), m["days"],
                        W.hm(m["worked"]), W.hm(m["average"]),
                        m["sittings"], m_apps.get(key, "")])
    made.append(p)
    return made


if __name__ == "__main__":
    days = None
    if "--days" in sys.argv:
        days = int(sys.argv[sys.argv.index("--days") + 1])
    out = DEFAULT_OUT
    if "--out" in sys.argv:
        out = os.path.expanduser(sys.argv[sys.argv.index("--out") + 1])

    sits, days_out, weeks_out, months_out = gather(days)
    if not days_out:
        sys.exit("Nothing recorded yet - nothing to export.")

    rows_by_day = collections.defaultdict(list)
    for r in W.read_log():
        rows_by_day[r[0].date()].append(r)
    m_apps = month_apps(days_out, rows_by_day)

    try:
        import openpyxl           # noqa: F401
    except ImportError:
        made = write_csv(os.path.splitext(out)[0], sits, days_out,
                         weeks_out, months_out, m_apps)
        print("openpyxl is not installed, so I wrote CSV instead:")
        for m in made:
            print("   %s" % m)
        sys.exit(0)

    print("Wrote %s" % write_xlsx(out, sits, days_out, weeks_out,
                                  months_out, m_apps))
    print("   %d sittings, %d days, %d weeks, %d months"
          % (len(sits), len(days_out), len(weeks_out), len(months_out)))
