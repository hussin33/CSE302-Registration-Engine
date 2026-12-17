"""Graphical interface (presentation layer): a Banner-style "Register for Classes" page for the prototype.

    python -m regsys.gui

It is a thin layer on top of the same service functions the command line uses:
`service.register`, `service.drop`, `service.join_waitlist`, `service.leave_waitlist`,
`service.view_waitlist` and the read helpers in `db`.  No rule is checked here, exactly
like `cli.py`; every decision comes from the rules engine.

The decision text is produced by the CLI's own print functions (`cli.print_result`,
`cli.print_wait`), captured with `contextlib.redirect_stdout`, so what the window shows is
the same text the command line prints - character for character.

The look and the flow copy the university registration system (Banner 9 "Register for
Classes"): tabs Find Classes / Enter CRNs / Schedule and Options, a Summary table with
Pending and Registered rows and an Action dropdown, a "Registration Add Errors" band, and a
foot strip with Total / Registered / Billing hours, Min, Max and Save.  A section is first
added to the Summary as Pending; only Save sends it to the rules engine.  The data is the
project's own, and there is no real CRN in this data model - the CRN column shows the
section id.

Standard library only (tkinter).  Fictional data only: this is an educational prototype.
"""
import sys
import tkinter as tk
from contextlib import redirect_stdout
from io import StringIO
from tkinter import font as tkfont
from tkinter import ttk

from . import cli, db, rules, service

TITLE = "Register for Classes"
SEPARATOR = "-" * 64
DAYS = ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")

# Banner-like colours
BAR = "#1c4f82"
TAB_ACTIVE = "#3d86c6"
BAND = "#e8f0f8"
NAVY = "#123a63"
GRID_LINE = "#c9d6e3"
HOUR_BAND = "#f7fafd"
DAY_HEAD = "#dce8f4"
BLOCK_TEXT = "#122a45"
STATUS_GREEN = "#1f7a33"
STATUS_PENDING = "#a1541f"
STATUS_WAIT = "#1c4f82"
STATUS_ERROR = "#b3261e"
ROW_SELECTED = "#d6e6f6"

# alert band: pale fill, saturated border and text, so it reads from the back of a room
alert_colours = {
    "rejected": ("#fdecea", "#b3261e", "#8c1d18"),
    "accepted": ("#e9f6ec", "#1f7a33", "#125c24"),
    "info": (BAND, TAB_ACTIVE, NAVY),
}
ALERT_BG, ALERT_BORDER, ALERT_TEXT = alert_colours["info"]

# pale fills, dark text: readable on a projector
PALETTE = ("#6fa8d6", "#8cc073", "#e6a95c", "#b88ae0", "#66dcc8",
           "#e8789a", "#c99478", "#9d9dfa", "#d9cc66", "#9fc5e8", "#bcd98f")
DAY_NAMES = ("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")

PAD = 12             # the one outer gutter every band and panel lines up on
TABLE_HEAD = "#dfe7f0"
ROW_ALT = "#f7f9fc"
RULE = "#e3e9f0"

GUTTER = 74          # left strip holding the hour labels
HEADER_H = 38        # top strip holding the day names

# the line a Summary table shows instead of bare column headers when nothing is in it
SUMMARY_EMPTY = ("Nothing in the Summary yet  -  add a section from Find Classes or Enter CRNs, "
                 "then click Save.")


def _minutes(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _slots_text(slots):
    return ", ".join(f"{s['day']} {s['start']}-{s['end']}" for s in slots) or "-"


def _layout_blocks(blocks):
    """Give every block a lane inside its overlap cluster, so nothing is hidden."""
    by_day = {}
    for b in blocks:
        by_day.setdefault(b["day"], []).append(b)
    for items in by_day.values():
        items.sort(key=lambda b: (b["start"], b["end"]))
        cluster, cluster_end = [], None
        for b in items:
            if cluster and b["start"] >= cluster_end:
                _assign_lanes(cluster)
                cluster, cluster_end = [], None
            cluster.append(b)
            cluster_end = b["end"] if cluster_end is None else max(cluster_end, b["end"])
        if cluster:
            _assign_lanes(cluster)
    return blocks


def _assign_lanes(cluster):
    """Greedy lane assignment inside one cluster of overlapping blocks."""
    lanes = []
    for b in cluster:
        for i, end in enumerate(lanes):
            if b["start"] >= end:
                b["lane"] = i
                lanes[i] = b["end"]
                break
        else:
            b["lane"] = len(lanes)
            lanes.append(b["end"])
    for b in cluster:
        b["lanes"] = len(lanes)


class SectionTable(ttk.Frame):
    """The Banner-style sections table: one row per section, with an action dropdown per row."""

    COLUMNS = (("title", "Title", 4, 160), ("details", "Details", 2, 90),
               ("hour", "Hour", 1, 44), ("crn", "CRN", 1, 92),
               ("schedule", "Schedule", 3, 124), ("note", "Note", 1, 44),
               ("status", "Status", 2, 92), ("action", "Action", 2, 108))

    def __init__(self, parent, app, empty_text=None):
        super().__init__(parent)
        self.app = app
        self.rows = {}
        self.empty_text = empty_text
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        self.head = head = tk.Frame(self, bg=TABLE_HEAD)
        head.grid(row=0, column=0, sticky="ew")
        for i, (_, label, weight, minsize) in enumerate(self.COLUMNS):
            head.columnconfigure(i, weight=weight, minsize=minsize)
            tk.Label(head, text=label, bg=TABLE_HEAD, fg="#1f3b57", anchor="w",
                     font=(app.family, 10, "bold")).grid(row=0, column=i, sticky="ew",
                                                         padx=8, pady=8)
        head.update_idletasks()
        head.configure(width=1, height=head.winfo_reqheight())
        head.grid_propagate(False)      # the canvas decides the width, the header follows it
        self._widths = [c[3] for c in self.COLUMNS]
        self._raw = {}
        tk.Frame(self, bg=RULE, height=1).grid(row=0, column=0, sticky="sew")

        self.canvas = tk.Canvas(self, background="white", highlightthickness=0, height=320)
        self.scroll = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scroll.set)
        self.canvas.grid(row=1, column=0, sticky="nsew")
        self.scroll.grid(row=1, column=1, sticky="ns")
        self.body = tk.Frame(self.canvas, background="white")
        self._window = self.canvas.create_window((0, 0), window=self.body, anchor="nw")
        self.body.bind("<Configure>",
                       lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", self._on_configure)
        # one line inside the empty table, so a table with no rows still says what it is for
        self.empty = tk.Label(self.body, text="", bg="white", fg="#6b7785", anchor="center",
                              justify="center", font=(app.family, 11), padx=12, pady=16)
        for i, (_, _, weight, minsize) in enumerate(self.COLUMNS):
            self.body.columnconfigure(i, weight=weight, minsize=minsize)

    def refresh(self, rows, selected):
        """rows = [(section_id, values dict)]; widgets are updated in place, never rebuilt."""
        keep = {r[0] for r in rows}
        for sid in list(self.rows):
            if sid not in keep:
                gone = self.rows.pop(sid)
                for widget in gone["widgets"]:
                    widget.destroy()
                gone["frame"].destroy()       # the frame too, or it stays as an empty band

        self._raw = {sid: values for sid, values in rows}
        for index, (sid, values) in enumerate(rows):
            row = self.rows.get(sid)
            if row is None:
                row = self._make_row(sid, index)
                self.rows[sid] = row
            row["frame"].grid(row=index, column=0, columnspan=len(self.COLUMNS), sticky="ew")
            bg = ROW_SELECTED if sid == selected else ("#ffffff" if index % 2 == 0 else ROW_ALT)
            row["frame"].configure(bg=bg)
            for label in row["labels"].values():
                label.configure(bg=bg)
            word = values["status"]
            colour = ("#666666" if not word else STATUS_GREEN if word == "Registered"
                      else STATUS_WAIT if word == "Waitlisted"
                      else STATUS_ERROR if word.startswith("Errors") else STATUS_PENDING)
            row["status"].configure(text=word, bg=bg, fg=colour)
            combo = row["combo"]
            combo.configure(values=["None"] + values["actions"])
            if combo.get() not in ("None", ""):
                row["var"].set("None")
        if not rows and self.empty_text:
            self.empty.configure(text=self.empty_text)
            self.empty.grid(row=0, column=0, columnspan=len(self.COLUMNS), sticky="ew")
        else:
            self.empty.grid_remove()
        self.apply_widths(self.canvas.winfo_width())
        self._fill_texts()

    def apply_widths(self, total):
        """The header and the rows are two grids: give them the same explicit column widths."""
        if not total or total < 240:
            total = sum(c[3] for c in self.COLUMNS)
        widths = self._column_widths(total)
        self._widths = widths
        for i, width in enumerate(widths):
            self.head.columnconfigure(i, weight=0, minsize=width)
            for row in self.rows.values():
                row["frame"].columnconfigure(i, weight=0, minsize=width)

    @staticmethod
    def _column_widths(total):
        """His column proportions, scaled to the width the table actually has, summing exactly."""
        weights = [c[2] for c in SectionTable.COLUMNS]
        mins = [c[3] for c in SectionTable.COLUMNS]
        room = sum(mins)
        if total >= room:                          # spare room goes out by weight
            extra = total - room
            wsum = float(sum(weights))
            widths = [mins[i] + int(extra * weights[i] / wsum) for i in range(len(mins))]
        else:                                      # tight table: shrink the design proportionally
            scale = total / float(room)
            widths = [max(36, int(m * scale)) for m in mins]
        widths[-1] += total - sum(widths)          # rounding, so the last column reaches the edge
        return widths

    def _fill_texts(self):
        """Cell text is cut to its real column width, so a wide column shows the whole title."""
        keys = [c[0] for c in self.COLUMNS]
        for sid, row in self.rows.items():
            values = self._raw.get(sid, {})
            for key, label in row["labels"].items():
                room = max(24, self._widths[keys.index(key)] - 14)
                raw = str(values.get(key, ""))
                label.configure(text="\n".join(self._short(part, room)
                                               for part in raw.split("\n")))

    def _make_row(self, sid, index):
        frame = tk.Frame(self.body, bg="white")
        labels = {}
        for i, (key, _, _, _) in enumerate(self.COLUMNS):
            if key in ("status", "action"):
                continue
            label = tk.Label(frame, text="", bg="white", fg="#1c2a38", anchor="w",
                             font=(self.app.family, 10), padx=8, pady=6)
            label.grid(row=0, column=i, sticky="ew")
            label.bind("<Button-1>", lambda e, s=sid: self.app.select_section(s))
            labels[key] = label
        frame.columnconfigure(0, weight=4, minsize=160)
        frame.columnconfigure(1, weight=2, minsize=94)
        frame.columnconfigure(2, weight=1, minsize=34)
        frame.columnconfigure(3, weight=1, minsize=78)
        frame.columnconfigure(4, weight=3, minsize=132)
        frame.columnconfigure(5, weight=1, minsize=46)

        status = tk.Label(frame, text="", bg="white", fg=STATUS_GREEN, anchor="w",
                          font=(self.app.family, 10, "bold"), padx=8, pady=6)
        status.grid(row=0, column=6, sticky="ew")
        status.bind("<Button-1>", lambda e, s=sid: self.app.select_section(s))
        frame.columnconfigure(6, weight=2, minsize=96)

        var = tk.StringVar(value="None")
        combo = ttk.Combobox(frame, textvariable=var, state="readonly", width=9,
                             font=(self.app.family, 10), values=["None"])
        combo.grid(row=0, column=7, sticky="ew", padx=(4, 6), pady=2)
        combo.bind("<<ComboboxSelected>>", lambda e, s=sid: self._on_action(s))
        # A read-only Action box must not change on its own.  Tk's own wheel binding moves a
        # combobox to the next value and announces it as a pick, so one wheel notch over a row
        # ran Remove (or Web Drop Course) with nobody choosing it.  Swallow the wheel here, in
        # front of the class binding, so only a real choice in the list reaches _on_action.
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            combo.bind(sequence, lambda event: "break")
        frame.columnconfigure(7, weight=2, minsize=100)

        rule = tk.Frame(frame, bg=RULE, height=1)
        rule.grid(row=1, column=0, columnspan=len(self.COLUMNS), sticky="ew")

        widgets = list(labels.values()) + [status, combo, rule]
        return {"frame": frame, "labels": labels, "status": status, "combo": combo,
                "var": var, "widgets": widgets}

    def _on_configure(self, event):
        self.canvas.itemconfigure(self._window, width=event.width)
        self.apply_widths(event.width)
        self._fill_texts()

    def _short(self, text, width):
        measure = self.app._measure
        measure.configure(size=10, weight="normal")
        if measure.measure(text) <= width:
            return text
        while text and measure.measure(text + "...") > width:
            text = text[:-1]
        return text + "..." if text else ""

    def _on_action(self, section_id):
        row = self.rows.get(section_id)
        if row is None:
            return
        choice = row["var"].get()
        row["var"].set("None")
        if choice in ("", "None"):
            return
        self.app.apply_action(section_id, choice)


class App:
    """One window: Banner-style tabs, the week grid, the sections table and the decision area."""

    def __init__(self, root, db_path=None):
        self.root = root
        self.db_path = db_path or cli.DB_PATH
        self.con = None
        self.student_id = None
        self.section_id = None
        self.colours = {}
        self.pending = {}          # student id -> section ids added to the Summary, not yet saved
        self.pending_errors = {}   # student id -> {section id: message from the last Save}

        self._fonts()
        self.family = tkfont.nametofont("TkDefaultFont").actual("family")
        self._measure = tkfont.nametofont("TkDefaultFont").copy()
        self._build()
        self._open_db()

    # ------------------------------------------------------------------ setup
    def _fonts(self):
        for name, size, weight in (("TkDefaultFont", 11, "normal"),
                                   ("TkTextFont", 11, "normal"),
                                   ("TkMenuFont", 11, "normal"),
                                   ("TkHeadingFont", 10, "bold"),
                                   ("TkFixedFont", 13, "normal")):
            try:
                tkfont.nametofont(name).configure(size=size, weight=weight)
            except tk.TclError:
                pass

    def _build(self):
        self.root.title(f"{TITLE} - {self.db_path}")
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.root.geometry(f"{min(1600, max(1300, sw - 60))}x{min(940, max(740, sh - 120))}")
        self.root.minsize(1360, 700)
        self.root.configure(background="#f3f6f9")
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(4, weight=1)

        self._styles()
        self._build_masthead()
        self._build_tab_bar()
        self._build_alert()
        self._build_info_band()
        self._build_pages()
        self._build_footer()
        self._build_bottom()
        self.show_tab("Find Classes")
        self.root.bind("<Configure>", self._on_resize)
        self.root.update_idletasks()
        self._on_resize()

    def _on_resize(self, event=None):
        """On a short screen the Decision box gives height back to the tables, never the other way."""
        if event is not None and event.widget is not self.root:
            return
        height = self.root.winfo_height()
        tier = 2 if height >= 880 else (1 if height >= 780 else 0)
        if getattr(self, "_tier", None) == tier:
            self._fit_status()
            return
        self._tier = tier
        self._tight = tier < 2
        self.courses.configure(height=(4 if tier == 2 else 3 if tier == 1 else 2))
        self.result.configure(height=(4 if tier == 2 else 3))
        self._page_holder.grid_configure(pady=(PAD, PAD) if tier == 2
                                         else ((PAD, 4) if tier == 1 else (PAD, 2)))
        self._strip.configure(padding=((PAD, 8, PAD, PAD) if tier == 2 else (PAD, 4, PAD, 6)))
        self._buttons.grid_configure(pady=(0, 6) if tier == 2 else (0, 4))
        self._fit_status()

    def _set_status(self, text):
        """Keep the whole policy line; the label shows as much of it as the band has room for."""
        self._status_full = text
        self._fit_status()

    def _fit_status(self):
        full = getattr(self, "_status_full", "")
        line = getattr(self, "_status_line", None)
        if line is None or not getattr(self, "status", None):
            return
        avail = (line.winfo_width() - self.student_box.winfo_x()
                 - self.student_box.winfo_width() - 12)
        if avail < 120:
            if self.status.cget("text") != full:
                self.status.configure(text=full)
            return
        font = tkfont.Font(font=self.status.cget("font"))
        if font.measure(full) <= avail:
            text = full
        else:
            text = ""
            for part in full.split("   |   "):
                trial = part if not text else f"{text}   |   {part}"
                if font.measure(trial) <= avail:
                    text = trial
                    continue
                tail = part
                while tail and font.measure(f"{text}   |   {tail}...") > avail:
                    tail = tail[:-1]
                if text and len(tail) > 8:
                    text = f"{text}   |   {tail.rstrip(' ,')}..."
                elif not text:
                    while full and font.measure(full + "...") > avail:
                        full = full[:-1]
                    text = full.rstrip(" ,|") + "..."
                break
        if self.status.cget("text") != text:
            self.status.configure(text=text)

    def _styles(self):
        """A consistent, portal-like ttk theme with clear controls and restrained borders."""
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TFrame", background="#f3f6f9")
        style.configure("TLabelframe", background="white", bordercolor="#cbd6e2",
                        relief="solid", padding=2)
        style.configure("TLabelframe.Label", background="#f3f6f9", foreground="#1f3b57",
                        font=(self.family, 10, "bold"))
        style.configure("TLabel", background="#f3f6f9", foreground="#24384c",
                        font=(self.family, 10))
        style.configure("TButton", font=(self.family, 10), padding=(10, 5),
                        background="#e8eef5", foreground="#183b5b", bordercolor="#c5d2df")
        style.map("TButton", background=[("active", "#dce7f1"), ("disabled", "#edf0f3")],
                  foreground=[("disabled", "#8995a1")])
        style.configure("Accent.TButton", font=(self.family, 10, "bold"), padding=(14, 6),
                        background="#246da5", foreground="white", bordercolor="#1d5e91")
        style.map("Accent.TButton", background=[("active", "#195b8f"),
                                                  ("disabled", "#a8bdce")],
                  foreground=[("disabled", "#f4f7fa")])
        style.configure("TEntry", padding=(7, 5), fieldbackground="white",
                        bordercolor="#b9c8d7", insertcolor="#183b5b")
        style.configure("TCombobox", padding=(6, 4), fieldbackground="white",
                        background="white", arrowcolor="#315a7e")
        style.map("TCombobox", fieldbackground=[("readonly", "white")],
                  foreground=[("readonly", "#183b5b")])
        style.configure("Treeview", rowheight=28, font=(self.family, 10),
                        fieldbackground="white", background="white", bordercolor="#d5dee7",
                        lightcolor="#d5dee7", darkcolor="#d5dee7")
        style.configure("Treeview.Heading", font=(self.family, 10, "bold"),
                        background="#e8eef4", foreground="#1e3e5c", padding=(8, 8),
                        relief="flat")
        style.map("Treeview", background=[("selected", ROW_SELECTED)],
                  foreground=[("selected", "#122a45")])

    def _build_masthead(self):
        """Institutional masthead; clearly labels this as an academic demonstration."""
        mast = tk.Frame(self.root, bg="#112f50", height=68)
        mast.grid(row=0, column=0, sticky="ew")
        mast.grid_propagate(False)
        mast.columnconfigure(1, weight=1)

        mark = tk.Frame(mast, bg="#d5a94f", width=42, height=42)
        mark.grid(row=0, column=0, sticky="w", padx=(PAD, 11), pady=12)
        mark.grid_propagate(False)
        tk.Label(mark, text="U", bg="#d5a94f", fg="#173653",
                 font=(self.family, 22, "bold")).place(relx=0.5, rely=0.48, anchor="center")

        brand = tk.Frame(mast, bg="#112f50")
        brand.grid(row=0, column=1, sticky="w", pady=8)
        tk.Label(brand, text="UNIVERSITY PORTAL", bg="#112f50", fg="#b8c9da",
                 font=(self.family, 9, "bold")).pack(anchor="w")
        tk.Label(brand, text="Student Registration", bg="#112f50", fg="white",
                 font=(self.family, 16, "bold")).pack(anchor="w", pady=(1, 0))

        right = tk.Frame(mast, bg="#112f50")
        right.grid(row=0, column=2, sticky="e", padx=(12, PAD), pady=9)
        tk.Label(right, text="ACADEMIC DEMO ENVIRONMENT", bg="#112f50", fg="#e4c77e",
                 font=(self.family, 9, "bold")).pack(anchor="e")
        self.student_name = tk.Label(right, text="No student selected", bg="#112f50",
                                     fg="white", font=(self.family, 10), anchor="e")
        self.student_name.pack(anchor="e", pady=(4, 0))

    def _build_tab_bar(self):
        bar = tk.Frame(self.root, bg=BAR, height=46)
        bar.grid(row=1, column=0, sticky="ew")
        bar.grid_propagate(False)
        bar.rowconfigure(0, weight=1)
        self.tabs = {}
        strip = tk.Frame(bar, bg=BAR)
        strip.grid(row=0, column=0, sticky="nsw", padx=(PAD, 0))
        for name in ("Find Classes", "Enter CRNs", "Schedule and Options", "Class Details",
                     "Transcript"):
            tab = tk.Label(strip, text=name, bg=BAR, fg="#cddced", padx=18, pady=0,
                           font=(self.family, 11, "bold"), cursor="hand2")
            tab.pack(side="left", fill="y")
            tab.bind("<Button-1>", lambda e, n=name: self.show_tab(n))
            self.tabs[name] = tab
        bar.columnconfigure(1, weight=1)
        self.active_tab = "Find Classes"

    def _build_alert(self):
        """The alert band: outcome of the last action, in the style of a web registration page."""
        self.alert = tk.Frame(self.root, bg=ALERT_BG, highlightthickness=1,
                              highlightbackground=ALERT_BORDER, highlightcolor=ALERT_BORDER)
        self.alert.columnconfigure(1, weight=1)
        self.alert_accent = tk.Frame(self.alert, bg=ALERT_BORDER, width=6)
        self.alert_accent.grid(row=0, column=0, sticky="ns")
        self.alert_inner = tk.Frame(self.alert, bg=ALERT_BG)
        self.alert_inner.grid(row=0, column=1, sticky="ew", padx=(14, 6), pady=8)
        self.alert_inner.columnconfigure(0, weight=1)
        self.alert_head = tk.Label(self.alert_inner, text="", bg=ALERT_BG, fg=ALERT_TEXT, anchor="w",
                                   font=(self.family, 15, "bold"))
        self.alert_head.grid(row=0, column=0, sticky="w")
        self.alert_body = tk.Frame(self.alert_inner, bg=ALERT_BG)
        self.alert_body.grid(row=1, column=0, sticky="ew", pady=(4, 0))
        self.alert_dismiss = tk.Label(self.alert, text="Dismiss  x", bg=ALERT_BG, fg=ALERT_TEXT,
                                      font=(self.family, 10, "underline"), cursor="hand2")
        self.alert_dismiss.grid(row=0, column=2, sticky="ne", padx=(8, 14), pady=8)
        self.alert_dismiss.bind("<Button-1>", lambda e: self.clear_alert())
        self.alert.grid(row=2, column=0, sticky="ew", padx=PAD, pady=(8, 0))
        self.alert.grid_remove()

    def _alert(self, kind, headline, lines):
        bg, border, fg = alert_colours[kind]
        self.alert.configure(bg=bg, highlightbackground=border, highlightcolor=border)
        self.alert_accent.configure(bg=border)
        for widget in (self.alert_inner, self.alert_head, self.alert_body, self.alert_dismiss):
            widget.configure(bg=bg)
        self.alert_head.configure(text=headline, fg=fg)
        self.alert_dismiss.configure(fg=fg)
        for child in self.alert_body.winfo_children():
            child.destroy()
        for line in lines:
            tk.Label(self.alert_body, text=line, bg=bg, fg=fg, anchor="w", justify="left",
                     font=(self.family, 12)).pack(anchor="w")
        self.alert.grid()

    def clear_alert(self):
        for child in self.alert_body.winfo_children():
            child.destroy()
        self.alert.grid_remove()

    def _build_info_band(self):
        band = tk.Frame(self.root, bg=BAND, highlightthickness=1,
                        highlightbackground="#d5e0ea")
        band.grid(row=3, column=0, sticky="ew", padx=PAD, pady=(8, 0))
        band.columnconfigure(1, weight=1)
        tk.Label(band, text="Student   \u203a   Registration   \u203a   Select a Term   \u203a   "
                            "Register for Classes", bg=BAND, fg="#3d5a75", anchor="w",
                 font=(self.family, 10), padx=PAD, pady=(6)).grid(row=0, column=0, columnspan=3,
                                                                   sticky="w")
        self.term_title = tk.Label(band, text="", bg=BAND, fg=NAVY,
                                   font=(self.family, 15, "bold"), padx=PAD, pady=2)
        self.term_title.grid(row=1, column=0, sticky="w")
        self.summary = tk.Label(band, text="", bg=BAND, fg=NAVY,
                                font=(self.family, 11, "bold"), padx=PAD)
        self.summary.grid(row=1, column=2, sticky="e")
        demo = tk.Label(band, text="SIMULATION", bg="#fff3d8", fg="#77541a",
                        font=(self.family, 8, "bold"), padx=8, pady=4)
        demo.grid(row=0, column=3, sticky="ne", padx=(0, PAD), pady=(5, 0))

        line = tk.Frame(band, bg=BAND)
        line.grid(row=2, column=0, columnspan=3, sticky="ew", padx=PAD, pady=(0, 8))
        tk.Label(line, text="Student:", bg=BAND, fg=NAVY,
                 font=(self.family, 11, "bold")).pack(side="left")
        self.student_box = ttk.Combobox(line, state="readonly", width=32, font=(self.family, 11))
        self.student_box.pack(side="left", padx=(8, 18))
        self.student_box.bind("<<ComboboxSelected>>", lambda e: self._on_student())
        self.status = tk.Label(line, text="", bg=BAND, fg="#3d5a75", font=(self.family, 10),
                               anchor="w", justify="left")
        self.status.pack(side="left")
        self._status_line = line
        self._status_full = ""
        line.bind("<Configure>", lambda e: self._fit_status())

    def _build_pages(self):
        # The tabs hold more than a short window can show: a five-line alert band plus the
        # Decision box can leave the page barely 100px tall, and a squeezed page drew its
        # bands on top of each other (the Enter CRN hint over the Courses title, the week grid
        # 20px high).  The pages get their natural height and the strip scrolls instead.
        self._page_holder = tk.Frame(self.root, bg="#f3f6f9")
        self._page_holder.grid(row=4, column=0, sticky="nsew", padx=PAD, pady=PAD)
        self._page_holder.rowconfigure(0, weight=1)
        self._page_holder.columnconfigure(0, weight=1)
        self.page_canvas = tk.Canvas(self._page_holder, bg="#f3f6f9", highlightthickness=0)
        self.page_canvas.grid(row=0, column=0, sticky="nsew")
        self.page_scroll = ttk.Scrollbar(self._page_holder, orient="vertical",
                                         command=self.page_canvas.yview)
        self.page_canvas.configure(yscrollcommand=self.page_scroll.set)
        self.page_scroll.grid(row=0, column=1, sticky="ns")
        self.page_scroll.grid_remove()          # only there when the page really does not fit
        self.pages = tk.Frame(self.page_canvas, bg="#f3f6f9")
        self.pages.rowconfigure(0, weight=1)
        self.pages.columnconfigure(0, weight=1)
        self._pages_window = self.page_canvas.create_window((0, 0), window=self.pages, anchor="nw")
        self.page_canvas.bind("<Configure>", lambda e: self._fit_pages())
        self.pages.bind("<Configure>", lambda e: self._fit_pages())

        self.page_find = tk.Frame(self.pages, bg="#f3f6f9", padx=PAD, pady=PAD)
        self.page_crn = tk.Frame(self.pages, bg="#f3f6f9", padx=PAD, pady=PAD)
        self.page_schedule = tk.Frame(self.pages, bg="#f3f6f9", padx=PAD, pady=PAD)
        self.page_details = tk.Frame(self.pages, bg="#f3f6f9", padx=PAD, pady=PAD)
        self.page_transcript = tk.Frame(self.pages, bg="#f3f6f9", padx=PAD, pady=PAD)
        for page in (self.page_find, self.page_crn, self.page_schedule, self.page_details,
                     self.page_transcript):
            page.grid(row=0, column=0, sticky="nsew")

        # --- Find Classes: every section of the term, with a search box (Banner "Find Classes")
        self.page_find.rowconfigure(1, weight=1)
        self.page_find.columnconfigure(0, weight=1)
        search = ttk.Frame(self.page_find, padding=(0, 0, 0, 8))
        search.grid(row=0, column=0, sticky="ew")
        ttk.Label(search, text="Search:", font=(self.family, 11, "bold")).pack(side="left")
        self.search_entry = ttk.Entry(search, width=30, font=(self.family, 12))
        self.search_entry.pack(side="left", padx=(8, 6), ipady=2)
        self.search_entry.bind("<KeyRelease>", lambda e: self.refresh_sections())
        ttk.Button(search, text="Clear", command=self.clear_search).pack(side="left")
        self.found = tk.Label(search, text="", bg="#f3f6f9", fg="#3d5a75", font=(self.family, 10))
        self.found.pack(side="left", padx=(14, 0))
        tk.Label(search, text="course code, title or section id  -  choose Web Register in a row, "
                              "then Save", bg="#f3f6f9", fg="#3d5a75",
                 font=(self.family, 10)).pack(side="right")
        find_box = ttk.LabelFrame(self.page_find, text=" Search Results ", padding=4)
        find_box.grid(row=1, column=0, sticky="nsew")
        find_box.rowconfigure(0, weight=1, minsize=96)
        find_box.columnconfigure(0, weight=1)
        self.table_find = SectionTable(find_box, self)
        self.table_find.grid(row=0, column=0, sticky="nsew")

        # --- Enter CRNs: type a CRN (section id), see the Summary below it
        self.page_crn.rowconfigure(2, weight=1, minsize=110)
        self.page_crn.columnconfigure(0, weight=1)

        band = ttk.Frame(self.page_crn, padding=(0, 0, 0, 8))
        band.grid(row=0, column=0, sticky="ew")
        ttk.Label(band, text="Enter CRN:", font=(self.family, 11, "bold")).pack(side="left")
        self.crn_entry = ttk.Entry(band, width=18, font=(self.family, 12))
        self.crn_entry.pack(side="left", padx=(8, 6), ipady=2)
        self.crn_entry.bind("<Return>", lambda e: self.submit_crn())
        ttk.Button(band, text="Add to Summary", style="Accent.TButton",
                   command=self.submit_crn).pack(side="left")
        self.crn_hint = tk.Label(band, text="section id (CSE302-1) or course code (CSE 302)  -  "
                                             "or click a course below",
                                 bg="#f3f6f9", fg="#3d5a75", anchor="w", justify="left",
                                 font=(self.family, 10))
        self.crn_hint.pack(side="left", padx=(14, 0))
        band.bind("<Configure>", lambda e: self._fit_crn_hint())

        courses_box = ttk.LabelFrame(self.page_crn,
                                     text=" Courses you can register this term ", padding=4)
        courses_box.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        courses_box.columnconfigure(0, weight=1)
        self.courses = ttk.Treeview(courses_box, columns=("code", "title", "credits", "sections"),
                                    show="headings", height=4, selectmode="browse")
        for key, label, width in (("code", "Course", 110), ("title", "Title", 300),
                                  ("credits", "Hours", 70), ("sections", "Sections available", 470)):
            self.courses.heading(key, text=label, anchor="w")
            self.courses.column(key, width=width, anchor="w", stretch=(key in ("title", "sections")))
        courses_scroll = ttk.Scrollbar(courses_box, orient="vertical", command=self.courses.yview)
        self.courses.configure(yscrollcommand=courses_scroll.set)
        self.courses.grid(row=0, column=0, sticky="nsew")
        courses_scroll.grid(row=0, column=1, sticky="ns")
        self.courses.bind("<<TreeviewSelect>>", self._on_course_pick)
        self._filling = False

        crn_box = ttk.LabelFrame(self.page_crn, text=" Summary ", padding=4)
        crn_box.grid(row=2, column=0, sticky="nsew")
        crn_box.rowconfigure(0, weight=1, minsize=96)
        crn_box.columnconfigure(0, weight=1)
        self.table_crn = SectionTable(crn_box, self, empty_text=SUMMARY_EMPTY)
        self.table_crn.grid(row=0, column=0, sticky="nsew")

        # --- Schedule and Options: the week calendar and the Summary
        self.page_schedule.rowconfigure(0, weight=1)
        self.page_schedule.columnconfigure(0, weight=1, minsize=500)
        self.page_schedule.columnconfigure(1, weight=0, minsize=760)

        grid_box = ttk.LabelFrame(self.page_schedule, text=" Schedule ", padding=4)
        grid_box.grid(row=0, column=0, sticky="nsew", padx=(0, PAD))
        grid_box.rowconfigure(0, weight=1)
        grid_box.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(grid_box, background="white", highlightthickness=0,
                                width=700, height=430)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.canvas.bind("<Configure>", lambda e: self._draw_schedule())

        table_box = ttk.LabelFrame(self.page_schedule, text=" Summary ", padding=4)
        table_box.grid(row=0, column=1, sticky="nsew")
        table_box.rowconfigure(0, weight=1)
        table_box.columnconfigure(0, weight=1)
        self.table = SectionTable(table_box, self, empty_text=SUMMARY_EMPTY)
        self.table.grid(row=0, column=0, sticky="nsew")

        # --- Schedule Details page: one line per enrolled course
        self.page_details.rowconfigure(0, weight=1)
        self.page_details.columnconfigure(0, weight=1)
        box = ttk.LabelFrame(self.page_details, text=" Course details ", padding=6)
        box.grid(row=0, column=0, sticky="nsew")
        box.rowconfigure(0, weight=1)
        box.columnconfigure(0, weight=1)
        self.details = ttk.Treeview(box, columns=("code", "title", "credits", "pre", "premet",
                                                  "seats", "time"),
                                    show="headings", height=12)
        for key, label, width in (("code", "Course", 110), ("title", "Title", 300),
                                  ("credits", "Credits", 80), ("pre", "Prerequisite", 150),
                                  ("premet", "Prerequisite met", 210), ("seats", "Seats", 90),
                                  ("time", "Meeting time", 230)):
            self.details.heading(key, text=label, anchor="w")
            self.details.column(key, width=width, anchor="w", stretch=True)
        self.details.tag_configure("met", foreground=STATUS_GREEN)
        self.details.tag_configure("notmet", foreground="#a1541f")
        self.details_scroll = ttk.Scrollbar(box, orient="vertical", command=self.details.yview)
        self.details.configure(yscrollcommand=self.details_scroll.set)
        self.details.grid(row=0, column=0, sticky="nsew")
        self.details_scroll.grid(row=0, column=1, sticky="ns")
        self.details_empty = tk.Label(box, text="", bg="white", fg="#6b7785",
                                      anchor="center", justify="center",
                                      font=(self.family, 11), padx=12, pady=12)

        # --- Transcript page: what the student has completed, and what it adds up to
        self.page_transcript.rowconfigure(1, weight=1)
        self.page_transcript.columnconfigure(0, weight=1)
        bar = tk.Frame(self.page_transcript, bg=BAND)
        bar.grid(row=0, column=0, sticky="ew", pady=(0, PAD))
        self.transcript_summary = tk.Label(bar, text="", bg=BAND, fg=NAVY, anchor="w",
                                           font=(self.family, 11, "bold"), padx=PAD, pady=8)
        self.transcript_summary.pack(side="left", fill="x", expand=True)
        box = ttk.LabelFrame(self.page_transcript, text=" Completed courses ", padding=6)
        box.grid(row=1, column=0, sticky="nsew")
        box.rowconfigure(0, weight=1)
        box.columnconfigure(0, weight=1)
        self.transcript = ttk.Treeview(box, columns=("code", "title", "credits", "term", "grade",
                                                     "status"), show="headings", height=12)
        for key, label, width in (("code", "Course", 130), ("title", "Title", 360),
                                  ("credits", "Credits", 90), ("term", "Term", 110),
                                  ("grade", "Grade", 90), ("status", "Status", 150)):
            self.transcript.heading(key, text=label, anchor="w")
            self.transcript.column(key, width=width, anchor="w", stretch=True)
        self.transcript.tag_configure("passed", foreground=STATUS_GREEN)
        self.transcript.tag_configure("notpassed", foreground="#7a7f87")
        self.transcript_scroll = ttk.Scrollbar(box, orient="vertical", command=self.transcript.yview)
        self.transcript.configure(yscrollcommand=self.transcript_scroll.set)
        self.transcript.grid(row=0, column=0, sticky="nsew")
        self.transcript_scroll.grid(row=0, column=1, sticky="ns")
        self.transcript_empty = tk.Label(box, text="", bg="white", fg="#6b7785",
                                         anchor="center", justify="center",
                                         font=(self.family, 11), padx=12, pady=12)

    def _fit_pages(self):
        """The tab gets its natural height; the strip scrolls when the window is shorter than that."""
        if not hasattr(self, "page_canvas"):
            return
        width = max(1, self.page_canvas.winfo_width())
        view = max(1, self.page_canvas.winfo_height())
        height = max(view, self.pages.winfo_reqheight())
        self.page_canvas.itemconfigure(self._pages_window, width=width, height=height)
        self.page_canvas.configure(scrollregion=(0, 0, width, height))
        if height > view + 1:
            self.page_scroll.grid()
        else:
            self.page_canvas.yview_moveto(0)
            self.page_scroll.grid_remove()

    def _fit_crn_hint(self):
        """The Enter CRN hint wraps inside its band instead of running past the right edge."""
        hint = getattr(self, "crn_hint", None)
        if hint is None:
            return
        room = hint.master.winfo_width() - hint.winfo_x() - 4
        if room > 120 and hint.cget("wraplength") != room:
            hint.configure(wraplength=room)

    def _build_footer(self):
        """Banner's foot-of-page strip on every tab: hour totals on the left, Save on the right."""
        footer = tk.Frame(self.root, bg=BAND, highlightthickness=1, highlightbackground="#c9d7e4")
        footer.grid(row=5, column=0, sticky="ew", padx=PAD, pady=(0, 4))
        self.footer_total = tk.Label(footer, text="", bg=BAND, fg=NAVY, anchor="w",
                                     font=(self.family, 11, "bold"), padx=12, pady=7)
        self.footer_total.pack(side="left")
        self.footer_sections = tk.Label(footer, text="", bg=BAND, fg="#3d5a75", anchor="w",
                                        font=(self.family, 10), pady=7)
        self.footer_sections.pack(side="left")
        self.save_button = ttk.Button(footer, text="Save", style="Accent.TButton",
                                       command=self.save_pending)
        self.save_button.pack(side="right", padx=(0, 12), pady=4)
        self.footer_meter = tk.Canvas(footer, width=200, height=14, bg=BAND, highlightthickness=0)
        self.footer_meter.pack(side="right", padx=(0, 14))
        self.footer_meter.bind("<Configure>", lambda e: self._draw_meter())

    def _build_bottom(self):
        strip = ttk.Frame(self.root, padding=(PAD, 8, PAD, PAD))
        strip.grid(row=6, column=0, sticky="ew")
        self._strip = strip
        strip.columnconfigure(0, weight=1)

        buttons = ttk.Frame(strip)
        buttons.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        self._buttons = buttons
        for i, (text, cmd) in enumerate((("Web Drop Course", self.do_drop),
                                         ("Join waitlist", self.do_join_waitlist),
                                         ("Leave waitlist", self.do_leave_waitlist),
                                         ("View waitlist", self.do_view_waitlist))):
            ttk.Button(buttons, text=text, command=cmd).grid(row=0, column=i, padx=(0, 6))
        ttk.Button(buttons, text="Clear", command=self.clear_result).grid(row=0, column=6, padx=(18, 0))

        box = ttk.LabelFrame(strip, text=" Decision - exact command-line output ", padding=4)
        box.grid(row=1, column=0, sticky="ew")
        box.columnconfigure(0, weight=1)
        self.result = tk.Text(box, wrap="word", height=6, font="TkFixedFont", padx=10, pady=6,
                              relief="flat", background="#fbfbfb")
        scroll = ttk.Scrollbar(box, orient="vertical", command=self.result.yview)
        self.result.configure(yscrollcommand=scroll.set)
        self.result.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self.result.tag_configure("accepted", foreground="#0b6b2f")
        self.result.tag_configure("rejected", foreground="#a11d1d")
        self.result.tag_configure("plain", foreground="#222222")
        self.result.tag_configure("header", foreground="#555555")
        self.result.configure(state="disabled")

    def show_tab(self, name):
        self.active_tab = name
        for tab_name, widget in self.tabs.items():
            active = tab_name == name
            widget.configure(bg=TAB_ACTIVE if active else BAR,
                             fg="white" if active else "#cddced")
        {"Find Classes": self.page_find,
         "Enter CRNs": self.page_crn,
         "Schedule and Options": self.page_schedule,
         "Class Details": self.page_details,
         "Transcript": self.page_transcript}[name].tkraise()

    # -------------------------------------------------------------- database
    def _open_db(self):
        if not db.is_initialised(self.db_path):
            self._write([f"Error: database not found ({self.db_path}).",
                         "Run first:  python -m regsys.cli init"], "rejected")
            self._alert("rejected", "Database not found",
                        [f"{self.db_path} does not exist yet.",
                         "Build it first:  python -m regsys.cli init"])
            self._set_status(f"Database: {self.db_path}  -  not built")
            self._set_enabled(False)
            return
        self.con = db.connect(self.db_path)
        db.migrate(self.con)
        self._set_enabled(True)
        self.refresh_all()
        self._write(["Ready. Pick a student, then choose an action in a row.",
                     "The decision below is the same text the command line prints."], "plain")

    def _set_enabled(self, enabled):
        self._walk_state(self.root, "normal" if enabled else "disabled")

    def _walk_state(self, widget, state):
        for child in widget.winfo_children():
            if isinstance(child, ttk.Button) and child.cget("text") not in ("Clear", "View waitlist"):
                child.configure(state=state)
            self._walk_state(child, state)

    def _colour(self, course_code):
        if course_code not in self.colours:
            self.colours[course_code] = PALETTE[len(self.colours) % len(PALETTE)]
        return self.colours[course_code]

    def refresh_all(self):
        if self.con is None:
            return
        pol = db.get_policy(self.con)
        self.term_title.configure(text=f"Register for Classes   \u00b7   Term: {pol['term_name']}")
        self._set_status(f"window {pol['reg_open']} to {pol['reg_close']}   |   now "
                         f"{pol['simulated_now']}   |   max credits {pol['max_credits']}, "
                         f"grade {pol['passing_grade']}, waitlist "
                         f"{'on' if pol['waitlist_enabled'] else 'off'}")
        self.refresh_students()
        self.refresh_sections()
        self.refresh_details()
        self.refresh_courses()
        self.refresh_transcript()
        self.refresh_schedule()
        self.refresh_footer()

    # ------------------------------------------------------- eligible courses
    def eligible_courses(self):
        """Courses the rules would let this student register, in the rules engine's own terms.

        A course is listed when the engine would not refuse it for being already passed,
        already registered, or missing a prerequisite - the same three checks
        `rules.validate_registration` runs for every section of that course.
        """
        if self.con is None or not self.student_id:
            return []
        policy = db.get_policy(self.con)
        completed = db.get_completed(self.con, self.student_id)
        enrolled_courses = {e["course_code"] for e in service.view_enrollment(self.con, self.student_id)}
        sections = db.list_sections(self.con)
        rows = []
        for c in self.con.execute("SELECT course_code, title, credit_hours FROM course "
                                  "ORDER BY course_code"):
            code = c["course_code"]
            if rules.check_already(code, completed, enrolled_courses, policy):
                continue
            if rules.check_prerequisites(code, db.get_prerequisites(self.con, code), completed,
                                         policy["passing_grade"]):
                continue
            mine = [s for s in sections if s["course_code"] == code]
            rows.append({
                "code": code,
                "title": c["title"],
                "credits": c["credit_hours"],
                "section_ids": [s["section_id"] for s in mine],
                "sections": ", ".join(f"{s['section_id']} ({db.seats_taken(self.con, s['section_id'])}"
                                       f"/{s['capacity']})" for s in mine) or "no sections this term",
            })
        return rows

    def refresh_courses(self):
        if not hasattr(self, "courses"):
            return
        self._filling = True
        self.courses.delete(*self.courses.get_children())
        for row in self.eligible_courses():
            self.courses.insert("", "end", iid=row["code"],
                                values=(row["code"], row["title"], row["credits"], row["sections"]))
        self._filling = False

    def _on_course_pick(self, event=None):
        """Clicking a course fills the Enter CRN box, so the flow is pick, Submit, alert."""
        if self._filling or not self.courses.selection():
            return
        code = self.courses.item(self.courses.selection()[0], "values")[0]
        self.crn_entry.delete(0, "end")
        self.crn_entry.insert(0, code)
        self.crn_entry.focus_set()

    # ------------------------------------------------------------ typed input
    def _lookup(self, text):
        """Match the typed text against a section id first, then a course code."""
        key = "".join(text.split()).upper()
        for s in db.list_sections(self.con):
            if "".join(s["section_id"].split()).upper() == key:
                return "section", s["section_id"]
        for c in self.con.execute("SELECT course_code FROM course ORDER BY course_code"):
            if "".join(c["course_code"].split()).upper() == key:
                return "course", c["course_code"]
        return None, None

    def submit_crn(self):
        """The Submit button: register the typed section id, or resolve a course code to one."""
        if self.con is None:
            return
        typed = self.crn_entry.get().strip()
        if not typed:
            self._write(["Error: type a section id (CSE302-1) or a course code (CSE 302)."], "rejected")
            self._alert("rejected", "Nothing submitted",
                        ["Type a section id (CSE302-1) or a course code (CSE 302)."])
            return
        if not self.student_id:
            self._write(["Error: choose a student first."], "rejected")
            self._alert("rejected", "Action not started", ["Choose a student first."])
            return
        kind, value = self._lookup(typed)
        if kind == "section":
            self.section_id = value
            self.add_pending()
            if value in self._pending():
                self.crn_entry.delete(0, "end")     # the next typing starts on a clean line
        elif kind == "course":
            self._register_course(value)
        else:
            self._write([f"Error: no section id or course code matches {typed}."], "rejected")
            self._alert("rejected", "Nothing registered",
                        [f"No section id or course code matches {typed}.",
                         "Section ids look like CSE302-1, course codes like CSE 302."])

    def _register_course(self, code):
        """Register a course code in the first of its sections that the rules engine accepts."""
        section_ids = [s["section_id"] for s in db.list_sections(self.con)
                       if s["course_code"] == code]
        if not section_ids:
            self._write([f"Error: {code} has no sections this term."], "rejected")
            self._alert("rejected", "Nothing registered",
                        [f"{code} has no sections in this term, so there is nothing to register in."])
            return
        policy = db.get_policy(self.con)
        at = service._time(None, policy)
        plan = [(sid, rules.validate_registration(
                    service._context(self.con, self.student_id, sid, policy), policy, at))
                for sid in section_ids]
        winner = next((sid for sid, d in plan if d.accepted), None)
        if winner:
            self.section_id = winner
            self.add_pending(note=f"You typed {code}; it resolved to {winner}.")
            if winner in self._pending():
                self.crn_entry.delete(0, "end")     # the next typing starts on a clean line
            return
        for sid, _ in plan:                     # every section really is tried; all are refused
            self.section_id = sid
            self.do_register()
        self._alert("rejected", "Registration failed",
                    [f"No section of {code} accepted the registration."] +
                    [f"{sid}: " + "; ".join(str(r) for r in d.reasons) for sid, d in plan])

    def refresh_students(self):
        rows = list(self.con.execute("SELECT student_id, name FROM student ORDER BY student_id"))
        self._student_rows = {f"{r['student_id']}  {r['name']}": r["student_id"] for r in rows}
        self.student_box.configure(values=list(self._student_rows))
        if self.student_id is None and rows:
            self.student_id = rows[0]["student_id"]
        for label, sid in self._student_rows.items():
            if sid == self.student_id:
                self.student_box.set(label)
                self.student_name.configure(text=label)

    def refresh_sections(self):
        if self.con is None:
            return
        enrolled = set()
        if self.student_id:
            enrolled = {e["section_id"] for e in service.view_enrollment(self.con, self.student_id)}
        rows = []
        for s in db.list_sections(self.con):
            sid = s["section_id"]
            course = db.get_course(self.con, s["course_code"])
            queue = service.view_waitlist(self.con, sid)
            position = next((i for i, e in enumerate(queue, start=1)
                             if e["student_id"] == self.student_id), None)
            if sid in enrolled:
                actions = ["Web Drop Course"]
                status = "Registered"
            elif position:
                actions = ["Leave Waitlist"]
                status = "Waitlisted"
            elif sid in self._pending():
                actions = ["Remove"]
                status = "Errors" if sid in self.pending_errors.get(
                    self.student_id, {}) else "Pending"
            else:
                actions = ["Web Register", "Join Waitlist"]
                status = ""
            rows.append((sid, {
                "title": course["title"] if course else s["course_code"],
                "details": f"{s['course_code']}\n{sid}",
                "hour": course["credit_hours"] if course else "-",
                "crn": sid,
                "schedule": self._schedule_text(db.get_slots(self.con, sid)),
                "note": f"WL {position}" if position else "",
                "status": status,
                "actions": actions,
            }))
        needle = self.search_entry.get().strip().lower() if hasattr(self, "search_entry") else ""
        found = [r for r in rows if not needle or needle in " ".join(
            [r[0], r[1]["title"], r[1]["details"].replace("\n", " ")]).lower()]
        added = [r for r in rows if r[1]["status"]]
        self.table_find.refresh(found, self.section_id)
        self.table_crn.refresh(added, self.section_id)
        self.table.refresh(added, self.section_id)
        self.found.configure(text=f"{len(found)} of {len(rows)} sections")
        self._show_summary()

    def _details_empty(self, text):
        """Swap the grid for a plain centred line, the way the Transcript tab does it."""
        if text is None:
            self.details_empty.grid_remove()
            self.details.grid()
            self.details_scroll.grid()
            return
        self.details.grid_remove()
        self.details_scroll.grid_remove()
        self.details_empty.configure(text=text)
        self.details_empty.grid(row=0, column=0, sticky="nsew")

    def refresh_details(self):
        self.details.delete(*self.details.get_children())
        if self.con is None or not self.student_id:
            self._details_empty("Choose a student to see the course details.")
            return
        enrolled = service.view_enrollment(self.con, self.student_id)
        if not enrolled:
            self._details_empty(f"Nothing is registered for {self.student_id} yet.\n"
                                "Add a section to the Summary, then click Save.")
            return
        self._details_empty(None)
        policy = db.get_policy(self.con)
        passed = rules.passed_courses(db.get_completed(self.con, self.student_id),
                                      policy["passing_grade"])
        for e in enrolled:
            sec = db.get_section(self.con, e["section_id"])
            course = db.get_course(self.con, e["course_code"])
            prereqs = db.get_prerequisites(self.con, e["course_code"])
            missing = [p for p in prereqs if p not in passed]
            if not prereqs:
                state, tag = "no prerequisite", "met"
            elif missing:
                state, tag = "not met: " + ", ".join(missing), "notmet"
            else:
                state, tag = "met", "met"
            self.details.insert("", "end", tags=(tag,), values=(
                e["course_code"], course["title"] if course else "-", e["credits"],
                ", ".join(prereqs) or "none", state,
                f"{db.seats_taken(self.con, e['section_id'])}/{sec['capacity']}",
                _slots_text(db.get_slots(self.con, e["section_id"]))))

    def refresh_transcript(self):
        """Completed courses, their grades, and what the student has actually earned."""
        self.transcript.delete(*self.transcript.get_children())
        if self.con is None or not self.student_id:
            return
        policy = db.get_policy(self.con)
        rows = db.get_completed(self.con, self.student_id)
        passed = 0
        credits = 0
        for c in rows:
            ok = rules.is_passing(c["grade"], policy["passing_grade"])
            credit = db.credits_of(self.con, c["course_code"], policy["default_credit_hours"])
            course = db.get_course(self.con, c["course_code"])
            if ok:
                passed += 1
                credits += credit
            self.transcript.insert("", "end", tags=("passed" if ok else "notpassed",), values=(
                c["course_code"], course["title"] if course else "-", credit, c["term_id"],
                c["grade"], "Passed" if ok else "Not passed"))
        if rows:
            self.transcript_empty.grid_remove()
            self.transcript.grid()
            self.transcript_scroll.grid()
            self.transcript_summary.configure(
                text=f"{len(rows)} completed course{'s' if len(rows) != 1 else ''} on record   |   "
                     f"{passed} passed   |   {credits} credits earned   |   "
                     f"passing grade {policy['passing_grade']}")
        else:
            self.transcript.grid_remove()
            self.transcript_scroll.grid_remove()
            self.transcript_empty.configure(
                text=f"No completed courses on record for {self.student_id}.\n"
                     f"Nothing has been recorded in completed_course for this student yet.")
            self.transcript_empty.grid(row=0, column=0, sticky="nsew")
            self.transcript_summary.configure(text="No completed courses on record")

    @staticmethod
    def _schedule_text(slots):
        if not slots:
            return "-"
        first = f"{slots[0]['day']} {slots[0]['start']}-{slots[0]['end']}"
        return first + (f"  +{len(slots) - 1}" if len(slots) > 1 else "")

    def _show_summary(self):
        if not self.student_id:
            self.summary.configure(text="")
            return
        rows = service.view_enrollment(self.con, self.student_id)
        credits = sum(e["credits"] for e in rows)
        self.summary.configure(text=f"{len(rows)} section{'s' if len(rows) != 1 else ''}, {credits} credits")

    # --------------------------------------------------------------- schedule
    def _hour_range(self):
        """Grid runs from the earliest start to the latest end in the database (default 08-17)."""
        rows = self.con.execute("SELECT start, end FROM meeting").fetchall()
        if not rows:
            return 8, 17
        first = min(_minutes(r["start"]) for r in rows) // 60
        last = -(-max(_minutes(r["end"]) for r in rows) // 60)
        return int(first), int(last)

    def _blocks(self):
        blocks = []
        if not self.student_id:
            return blocks
        for e in service.view_enrollment(self.con, self.student_id):
            for slot in db.get_slots(self.con, e["section_id"]):
                if slot["day"] not in DAYS:
                    continue
                blocks.append({"day": slot["day"], "start": _minutes(slot["start"]),
                               "end": _minutes(slot["end"]), "course": e["course_code"],
                               "section": e["section_id"], "credits": e["credits"],
                               "label": f"{slot['start']}-{slot['end']}"})
        return _layout_blocks(blocks)

    def refresh_schedule(self):
        self._draw_schedule()

    # ----------------------------------------------------------- credit total
    def refresh_footer(self):
        """Banner's foot-of-page figures, from the enrollment view, the Summary and the policy."""
        if self.con is None:
            self.footer_total.configure(text="Total Hours: database not loaded")
            self.footer_sections.configure(text="")
            self._draw_meter()
            return
        pol = db.get_policy(self.con)
        max_credits = pol["max_credits"]
        if not self.student_id:
            self.footer_total.configure(
                text=f"Total Hours: 0   |   Registered Hours: 0   |   Billing Hours: 0   |   "
                     f"Max: {max_credits}")
            self.footer_sections.configure(text="   \u00b7   no student selected")
            self._draw_meter(0, max_credits)
            return
        rows = service.view_enrollment(self.con, self.student_id)
        registered = sum(e["credits"] for e in rows)
        failed = self.pending_errors.get(self.student_id, {})
        waiting = sum(db.credits_of(self.con, db.get_section(self.con, sec)["course_code"],
                                    pol["default_credit_hours"])
                      for sec in self._pending()
                      if sec not in failed and db.get_section(self.con, sec))
        self.footer_total.configure(
            text=f"Total Hours: {registered + waiting}   |   Registered Hours: {registered}   |   "
                 f"Billing Hours: {registered}   |   Max: {max_credits}")
        self.footer_sections.configure(
            text=f"   \u00b7   {len(rows)} registered, {len(self._pending())} pending   \u00b7   "
                 f"{self.student_id}")
        self._draw_meter(registered + waiting, max_credits)

    def _draw_meter(self, credits=None, max_credits=None):
        """A slim bar showing how full the credit load is. Decoration on real numbers only."""
        c = self.footer_meter
        if c is None:
            return
        if credits is None:
            if self.con is None or not self.student_id:
                c.delete("all")
                return
            pol = db.get_policy(self.con)
            max_credits = pol["max_credits"]
            credits = sum(e["credits"] for e in service.view_enrollment(self.con, self.student_id))
        c.delete("all")
        width, height = c.winfo_width(), 14
        if width < 40:
            width = 200
        c.create_rectangle(1, 2, width - 1, height - 2, fill="white", outline="#c9d7e4")
        if max_credits:
            filled = int((width - 4) * min(credits / max_credits, 1.0))
            if filled > 0:
                c.create_rectangle(2, 3, 2 + filled, height - 3,
                                   fill="#a1541f" if credits >= max_credits else STATUS_GREEN,
                                   outline="")

    def _draw_schedule(self):
        c = self.canvas
        c.delete("all")
        if self.con is None:
            return
        width, height = c.winfo_width(), c.winfo_height()
        if width < 200 or height < 90:      # a very short window still draws, just compressed
            return
        first, last = self._hour_range()
        hours = last - first
        row_h = (height - HEADER_H) / hours
        col_w = (width - GUTTER) / len(DAYS)

        for i, day in enumerate(DAYS):
            x = GUTTER + i * col_w
            c.create_rectangle(x, 0, x + col_w, HEADER_H, fill=DAY_HEAD, outline=GRID_LINE)
            c.create_text(x + col_w / 2, HEADER_H / 2,
                          text=DAY_NAMES[i] if col_w >= 95 else day,
                          font=(self.family, 11, "bold"), fill=NAVY)

        for h in range(hours + 1):
            y = HEADER_H + h * row_h
            if h < hours:
                if h % 2 == 1:
                    c.create_rectangle(GUTTER, y, width, y + row_h, fill=HOUR_BAND, outline="")
                every = max(1, int(24 // max(row_h, 1)) + 1)     # label every hour only if it fits
                if h % every == 0:
                    c.create_text(GUTTER - 10, y + 5, text=f"{(first + h - 1) % 12 + 1}{'am' if first + h < 12 else 'pm'}", anchor="ne",
                                  font=(self.family, 10), fill="#3a4a58")
            c.create_line(GUTTER, y, width, y, fill=GRID_LINE)
        for i in range(len(DAYS) + 1):
            x = GUTTER + i * col_w
            c.create_line(x, HEADER_H, x, height, fill=GRID_LINE)
        if row_h >= 56:
            for h in range(hours):
                y = HEADER_H + (h + 0.5) * row_h
                c.create_line(GUTTER, y, width, y, fill="#e6ebf0", dash=(2, 4))

        blocks = self._blocks()
        if not blocks:
            c.create_text(GUTTER + (width - GUTTER) / 2, HEADER_H + (height - HEADER_H) / 2,
                          text="No sections in the schedule yet.\nChoose an action in a row on "
                               "the right.", justify="center",
                          font=(self.family, 12), fill="#6b7785")
            return

        # one colour per course, fixed by the course code, so a block keeps its colour
        self.colours = {code: PALETTE[i % len(PALETTE)]
                        for i, code in enumerate(sorted({b["course"] for b in blocks}))}

        for b in blocks:
            day_i = DAYS.index(b["day"])
            lane_w = col_w / b["lanes"]
            x1 = GUTTER + day_i * col_w + b["lane"] * lane_w + 2
            x2 = x1 + lane_w - 4
            y1 = HEADER_H + (b["start"] - first * 60) / 60 * row_h + 2
            y2 = HEADER_H + (b["end"] - first * 60) / 60 * row_h - 2
            selected = b["section"] == self.section_id
            c.create_rectangle(x1, y1, x2, y2, fill=self._colour(b["course"]),
                               outline=NAVY if selected else "white",
                               width=2 if selected else 1)
            avail = max(24, x2 - x1 - 10)
            one_line = f"{b['course']} {self._status_word(avail - 18, 10)}"
            self._measure.configure(size=10, weight="normal")
            if self._measure.measure(one_line) <= avail - 18:
                lines = [(one_line, 10, "normal", BLOCK_TEXT)]
            else:
                lines = [(b["course"], 10, "normal", BLOCK_TEXT),
                         (self._status_word(avail, 9), 9, "normal", BLOCK_TEXT)]
            lines.append((b["section"], 9, "normal", BLOCK_TEXT))
            if y2 - y1 >= 70:
                lines.append((b["label"], 9, "normal", BLOCK_TEXT))
            self._block_text(x1 + 5, y1 + 4, avail, y2 - 2, lines, prefix="\u2713")

    def _status_word(self, width, size):
        """"(Registered)" when the block is wide enough for it, a short "REG" when it is not."""
        self._measure.configure(size=size, weight="normal")
        return "(Registered)" if self._measure.measure("(Registered)") <= width else "REG"

    def _fit(self, text, width, size, weight="normal"):
        """Shrink the font until the text fits the block, then shorten it with dots.

        Text that cannot fit even at the smallest size is shortened rather than dropped, so a
        narrow block still shows as much of its course code as it can.
        """
        self._measure.configure(size=size, weight=weight)
        while size > 8 and self._measure.measure(text) > width:
            size -= 1
            self._measure.configure(size=size)
        if self._measure.measure(text) <= width:
            return text, size
        while text and self._measure.measure(text + "...") > width:
            text = text[:-1]
        return (text + "...", size) if text else (None, size)

    def _block_text(self, x, y, width, bottom, lines, prefix=""):
        """Write a block's lines from (x, y) down to bottom.

        The first line is the course code and always goes in: it shrinks, then shortens, and if
        the block is shorter than one line the code is centred in it.  Only the extra lines
        (status, section id, time) are dropped when there is no room for them, so a block is
        never left as a colour with nothing in it.
        """
        for i, (text, size, weight, fill) in enumerate(lines):
            if bottom - y < 6:
                return
            px, pw, low = x, width, None
            if i == 0 and prefix:
                tick = self.canvas.create_text(x, y, text=prefix, anchor="nw",
                                               font=(self.family, 9, "bold"), fill=fill)
                box = self.canvas.bbox(tick)
                beside = max(20, width - (box[2] - x))
                if box[3] <= bottom + 1 and (self._fit(text, beside, size, weight)[0] == text
                                             or self._fit(text, width, size, weight)[0] != text):
                    px, pw, low = box[2] + 4, beside, box[3]
                else:
                    self.canvas.delete(tick)       # the course code needs the whole width
            text, size = self._fit(text, pw, size, weight)
            if not text:
                return
            item = self.canvas.create_text(px, y, text=text, anchor="nw",
                                           font=(self.family, size, weight)
                                           + (("underline",) if prefix and i == 0 else ()),
                                           fill=fill)
            box = self.canvas.bbox(item)
            while box[3] > bottom + 1 and size > 8:    # too tall for the block: shrink, never drop
                self.canvas.delete(item)
                size -= 1
                item = self.canvas.create_text(px, y, text=text, anchor="nw",
                                               font=(self.family, size, weight), fill=fill)
                box = self.canvas.bbox(item)
            if box[3] > bottom + 1:
                self.canvas.delete(item)
                if i == 0:                          # shorter than one line: centre the code in it
                    self.canvas.create_text(x + width / 2.0, (y + bottom) / 2.0, text=text,
                                            anchor="center", font=(self.family, 8, weight),
                                            fill=fill)
                return
            low = box[3] if low is None else max(low, box[3])
            y = low + 1
            if y > bottom:
                return

    # --------------------------------------------------------------- actions
    def select_student(self, student_id):
        for label, sid in getattr(self, "_student_rows", {}).items():
            if sid == student_id:
                self.student_box.set(label)
                self.student_name.configure(text=label)
                break
        self._on_student()

    def select_section(self, section_id):
        self.section_id = section_id
        self.refresh_sections()
        self._draw_schedule()

    def apply_action(self, section_id, action):
        """Run one of the row actions for that row's section (used by the Action dropdown)."""
        self.section_id = section_id
        self._draw_schedule()
        {"Web Register": self.add_pending,
         "Remove": self.remove_pending,
         "Web Drop Course": self.do_drop,
         "Join Waitlist": self.do_join_waitlist,
         "Leave Waitlist": self.do_leave_waitlist,
         "View Waitlist": self.do_view_waitlist}[action]()

    def _on_student(self):
        label = self.student_box.get()
        chosen = getattr(self, "_student_rows", {}).get(label)
        if self.student_id is not None and chosen != self.student_id:
            # unsaved Summary rows, the error band and the command-line text all belong to the
            # student we are leaving, so none of them may stay on screen under the new one
            self.pending.pop(self.student_id, None)
            self.pending_errors.pop(self.student_id, None)
            self.clear_result()
            self._write([f"Ready. Choose an action for {chosen}."], "plain")
            # the search box still holds the student we are leaving; typing a new query into
            # that text appends to it, matches nothing and leaves the table empty
            self.search_entry.delete(0, "end")
            # the typed CRN belongs to the student we are leaving in the same way
            self.crn_entry.delete(0, "end")
            # and so does the row he had picked: the bottom buttons act on it, so leaving it
            # selected would let a button act on the student we just left
            self.section_id = None
        self.student_id = chosen
        self.student_name.configure(text=label)
        self.refresh_sections()
        self.refresh_details()
        self.refresh_courses()
        self.refresh_transcript()
        self.refresh_schedule()
        self.refresh_footer()

    def _selection(self):
        if not self.student_id:
            self._write(["Error: choose a student first."], "rejected")
            self._alert("rejected", "Action not started", ["Choose a student first."])
            return None
        if not self.section_id:
            self._write(["Error: choose a section first."], "rejected")
            self._alert("rejected", "Action not started", ["Choose a section in the table first."])
            return None
        return self.student_id, self.section_id

    def _capture(self, func, *args):
        buf = StringIO()
        with redirect_stdout(buf):
            func(*args)
        return buf.getvalue().rstrip("\n")

    def _after_action(self):
        self.refresh_sections()
        self.refresh_details()
        self.refresh_courses()
        self.refresh_transcript()
        self.refresh_schedule()
        self.refresh_footer()

    def _decide_alert(self, action, sec, res, extra=(), body=None):
        """Headline and reasons for the alert band, taken from the rules engine's own decision."""
        d = res.decision
        if d.accepted:
            headline = {"register": "Registration complete",
                        "drop": "Drop complete",
                        "waitlist-join": "Waitlist request complete",
                        "waitlist-leave": "Waitlist request complete"}[action]
            lines = {"register": [f"{sec} was added to your schedule."],
                     "drop": [f"{sec} was removed from your schedule."],
                     "waitlist-join": [f"You joined the waitlist for {sec}."],
                     "waitlist-leave": [f"You left the waitlist for {sec}."]}[action]
            lines += list(extra)
            if action == "waitlist-join" and getattr(res, "position", None):
                lines.append(f"Position in queue: {res.position}")
            lines += [f"Waitlist: {sid2} {outcome}" + (f" ({note})" if note else "")
                      for sid2, outcome, note in getattr(res, "promoted", [])]
            self._alert("accepted", headline, lines)
            return
        headline = {"register": "Registration failed",
                    "drop": "Drop failed",
                    "waitlist-join": "Could not join the waitlist",
                    "waitlist-leave": "Could not leave the waitlist"}[action]
        self._alert("rejected", headline,
                    list(body) if body is not None else ([str(r) for r in d.reasons] or [d.status]))

    # ------------------------------------------------- Summary: add, remove, Save
    def _pending(self):
        return self.pending.setdefault(self.student_id, [])

    def clear_search(self):
        self.search_entry.delete(0, "end")
        self.refresh_sections()

    def add_pending(self, note=None):
        """Banner step 1: the section goes into the Summary as Pending. Nothing is registered yet."""
        if self.con is None:
            return
        choice = self._selection()
        if not choice:
            return
        sid, sec = choice
        enrolled = {e["section_id"] for e in service.view_enrollment(self.con, sid)}
        if sec in enrolled:
            self._write([f"{sec}: already registered."], "rejected")
            self._alert("rejected", "Registration Add Errors",
                        [f"Status: Registered  |  CRN: {sec}  |  You are already registered in this section."])
            return
        if sec in self._pending():
            self._alert("info", "Already in your Summary",
                        [f"{sec} is Pending.", "Click Save to submit your registration."])
            return
        self._pending().append(sec)
        self.pending_errors.get(sid, {}).pop(sec, None)
        self._write([f"{sec} added to the Summary as Pending.",
                     "Nothing is registered until you click Save."], "plain")
        self._alert("info", "Added to Summary",
                    [f"{sec} is Pending.", "Click Save to submit your registration."]
                    + ([note] if note else []))
        self._after_action()

    def remove_pending(self):
        if self.con is None:
            return
        choice = self._selection()
        if not choice:
            return
        sid, sec = choice
        if sec in self._pending():
            self._pending().remove(sec)
        self.pending_errors.get(sid, {}).pop(sec, None)
        self._write([f"{sec} removed from the Summary."], "plain")
        self._alert("info", "Removed from Summary", [f"{sec} was removed before saving."])
        self._after_action()

    def save_pending(self):
        """Banner step 2: Save sends every Pending row to the rules engine, one by one."""
        if self.con is None:
            return
        if not self.student_id:
            self._write(["Error: choose a student first."], "rejected")
            self._alert("rejected", "Action not started", ["Choose a student first."])
            return
        queue = list(self._pending())
        if not queue:
            self._write(["Nothing to save: the Summary has no Pending rows."], "plain")
            self._alert("info", "Nothing to save",
                        ["Add a section first: Find Classes, Enter CRNs, or Web Register in a row."])
            return
        done, failed, texts = [], [], []
        errors = self.pending_errors.setdefault(self.student_id, {})
        for sec in queue:
            try:
                res = service.register(self.con, self.student_id, sec)
            except ValueError as e:
                failed.append((sec, str(e)))
                errors[sec] = str(e)
                texts.append(f"Error: {e}")
                continue
            texts.append(self._capture(cli.print_result, "register", self.student_id, sec, res))
            if res.decision.accepted:
                done.append(sec)
                self._pending().remove(sec)
                errors.pop(sec, None)
                continue
            message = "; ".join(str(r) for r in res.decision.reasons) or res.decision.status
            failed.append((sec, message))
            errors[sec] = message
            if res.decision.codes() == ["SECTION_FULL"] and db.get_policy(self.con)["waitlist_enabled"]:
                texts.append(f"Tip: you can join the waitlist:  waitlist-join {self.student_id} {sec}")
        self._write(texts, "rejected" if failed else "accepted")
        if failed:
            lines = ([f"Registered: {', '.join(done)}"] if done else []) + [
                f"Status: Errors Preventing Registration  |  Action: Web Register  |  CRN: {sec}  |  {msg}"
                for sec, msg in failed]
            self._alert("rejected", "Registration Add Errors", lines)
        else:
            self._alert("accepted", "Registration complete",
                        [f"{sec} was added to your schedule." for sec in done])
        self._after_action()

    def do_register(self, note=None):
        if self.con is None:
            return
        choice = self._selection()
        if not choice:
            return
        sid, sec = choice
        try:
            res = service.register(self.con, sid, sec)
        except ValueError as e:
            self._write([f"Error: {e}"], "rejected")
            self._alert("rejected", "Registration failed", [str(e)])
            return
        text = [self._capture(cli.print_result, "register", sid, sec, res)]
        if res.decision.codes() == ["SECTION_FULL"] and db.get_policy(self.con)["waitlist_enabled"]:
            text.append(f"Tip: you can join the waitlist:  waitlist-join {sid} {sec}")
        self._write(text, "accepted" if res.decision.accepted else "rejected")
        self._decide_alert("register", sec, res, extra=[note] if note else ())
        self._after_action()

    def do_drop(self):
        if self.con is None:
            return
        choice = self._selection()
        if not choice:
            return
        sid, sec = choice
        try:
            res = service.drop(self.con, sid, sec)
        except ValueError as e:
            self._write([f"Error: {e}"], "rejected")
            self._alert("rejected", "Drop failed", [str(e)])
            return
        self._write([self._capture(cli.print_result, "drop", sid, sec, res)],
                    "accepted" if res.decision.accepted else "rejected")
        self._decide_alert("drop", sec, res)
        self._after_action()

    def do_join_waitlist(self):
        if self.con is None:
            return
        choice = self._selection()
        if not choice:
            return
        sid, sec = choice
        try:
            res = service.join_waitlist(self.con, sid, sec)
        except ValueError as e:
            self._write([f"Error: {e}"], "rejected")
            self._alert("rejected", "Could not join the waitlist", [str(e)])
            return
        self._write([self._capture(cli.print_wait, "waitlist-join", sid, sec, res)],
                    "accepted" if res.decision.accepted else "rejected")
        self._decide_alert("waitlist-join", sec, res)
        self._after_action()

    def do_leave_waitlist(self):
        if self.con is None:
            return
        choice = self._selection()
        if not choice:
            return
        sid, sec = choice
        try:
            res = service.leave_waitlist(self.con, sid, sec)
        except ValueError as e:
            self._write([f"Error: {e}"], "rejected")
            self._alert("rejected", "Could not leave the waitlist", [str(e)])
            return
        self._write([self._capture(cli.print_wait, "waitlist-leave", sid, sec, res)],
                    "accepted" if res.decision.accepted else "rejected")
        self._decide_alert("waitlist-leave", sec, res)
        self._after_action()

    def do_view_waitlist(self):
        if self.con is None:
            return
        if not self.section_id:
            self._write(["Error: choose a section first."], "rejected")
            return
        queue = service.view_waitlist(self.con, self.section_id)
        lines = [f"Waitlist for {self.section_id}: {len(queue)} waiting"]
        lines += [f"  {i}. {e['student_id']}  (joined {e['joined_at']})" for i, e in enumerate(queue, start=1)]
        self._write(lines, "plain")
        self._alert("info", f"Waitlist for {self.section_id}",
                    [f"{len(queue)} student(s) waiting"] +
                    [f"{i}. {e['student_id']}  (joined {e['joined_at']})"
                     for i, e in enumerate(queue, start=1)])

    # ---------------------------------------------------------------- output
    def _write(self, lines, tag="plain"):
        self.result.configure(state="normal")
        self.result.insert("end", SEPARATOR + "\n", "header")
        self.result.insert("end", "\n".join(lines) + "\n", tag)
        self.result.see("end")
        self.result.configure(state="disabled")

    def clear_result(self):
        self.result.configure(state="normal")
        self.result.delete("1.0", "end")
        self.result.configure(state="disabled")
        self.clear_alert()


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    db_path = None
    if "--db" in argv:
        db_path = argv[argv.index("--db") + 1]
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    App(root, db_path)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
