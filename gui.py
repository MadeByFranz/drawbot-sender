#!/usr/bin/env python3
"""DRAWBOT - dark-mode design-system GUI (tkinter; needs only pyserial)."""
import os, threading, tkinter as tk
from tkinter import ttk, filedialog, messagebox, font as tkfont

import config
from job import build, Job
from drawbot import make_plotter
from runner import Control, PositionLost
from ebb import EBBError

# ---- design tokens (dark-mode starter system) ----
BG, CARD, CARD2, EDGE = "#0c0a1d", "#131131", "#1b1945", "#2a2759"
BLUE, BLUE_H, VIOLET, PINK = "#3b82f6", "#6aa2ff", "#8b5cf6", "#ec4899"
TXT, MUT, DIM = "#f4f4fb", "#8e8cb0", "#4c4a7c"
RED, GREEN = "#f0586e", "#34d399"
PAGE = "#0f0d27"

def pick_font():
    fams = set(tkfont.families())
    for f in ("Montserrat", "Segoe UI Variable Text", "Segoe UI", "Helvetica Neue", "Helvetica"):
        if f in fams: return f
    return "TkDefaultFont"

def fmt_t(s):
    s = int(max(0, s)); return "%d:%02d:%02d" % (s // 3600, s // 60 % 60, s % 60) if s >= 3600 else "%d:%02d" % (s // 60, s % 60)

def rrect(c, x1, y1, x2, y2, r, **kw):
    r = max(1, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return c.create_polygon(pts, smooth=True, **kw)

class RBtn(tk.Canvas):
    """Rounded button. kinds: primary (blue), ghost (outlined), danger (red outline)."""
    STYLE = {"primary": (BLUE, "#ffffff", BLUE_H, BLUE), "ghost": (CARD2, TXT, EDGE, EDGE), "danger": (CARD2, RED, "#2b1530", RED)}
    def __init__(self, parent, text, command, kind="ghost", height=36, bg=CARD, font=None):
        super().__init__(parent, height=height, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self.text, self.command, self.kind, self.state_, self.hover, self.fnt = text, command, kind, "normal", False, font
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<Enter>", lambda e: self._h(True)); self.bind("<Leave>", lambda e: self._h(False))
        self.bind("<ButtonRelease-1>", self._click)
    def _h(self, v): self.hover = v; self.draw()
    def _click(self, e):
        if self.state_ == "normal" and 0 <= e.x <= self.winfo_width() and self.command: self.command()
    def draw(self):
        self.delete("all")
        w, h = self.winfo_width(), int(self["height"])
        fill, fg, hov, edge = self.STYLE[self.kind]
        if self.state_ == "disabled": fill, fg, edge = CARD2 if self.kind != "primary" else "#1f2a52", DIM, EDGE
        elif self.hover: fill = hov if self.kind == "primary" else CARD2 if self.kind == "danger" else hov
        rrect(self, 1, 1, w - 1, h - 1, 10, fill=fill, outline=edge)
        self.create_text(w / 2, h / 2, text=self.text, fill=fg, font=self.fnt)
    def config(self, **kw):
        if "state" in kw: self.state_ = str(kw.pop("state"))
        if "text" in kw: self.text = kw.pop("text")
        if kw: super().configure(**kw)
        self.draw()
    configure = config

class RCard(tk.Canvas):
    """Rounded card; put widgets in .body"""
    def __init__(self, parent, pad=12, radius=14):
        super().__init__(parent, bg=BG, highlightthickness=0, bd=0, height=20)
        self.pad, self.r, self._h = pad, radius, 20
        self.body = tk.Frame(self, bg=CARD)
        self.win = self.create_window(pad, pad, window=self.body, anchor="nw")
        self.bind("<Configure>", self._cfg)
        self.body.bind("<Configure>", self._body)
    def _cfg(self, e): self.itemconfigure(self.win, width=max(10, e.width - 2 * self.pad)); self._draw(e.width)
    def _body(self, e):
        h = self.body.winfo_reqheight() + 2 * self.pad
        if h != self._h: self._h = h; super().configure(height=h)
        self._draw(self.winfo_width())
    def _draw(self, w):
        self.delete("bg"); rrect(self, 1, 1, w - 1, self._h - 1, self.r, fill=CARD, outline=EDGE, tags="bg"); self.tag_lower("bg")

class Pill(tk.Canvas):
    def __init__(self, parent, height=8):
        super().__init__(parent, height=height, bg=BG, highlightthickness=0, bd=0)
        self.f = 0.0; self.bind("<Configure>", lambda e: self.draw())
    def set(self, f): self.f = max(0.0, min(1.0, f)); self.draw()
    def draw(self):
        self.delete("all"); w, h = self.winfo_width(), int(self["height"])
        rrect(self, 0, 0, w, h, h / 2, fill=CARD2, outline="")
        if self.f > 0.005:
            rrect(self, 0, 0, max(h, w * self.f), h, h / 2, fill=BLUE, outline="")

class App:
    def __init__(self, root):
        self.root, self.cfg = root, config.load()
        self.job = self.ctl = self.worker = self.plotter = None
        self.busy = False; self.est_s = 0.0
        self.trail, self.head, self.last_xy = [], None, (0.0, 0.0)
        self.F = pick_font()
        self.f_body, self.f_b = (self.F, 10), (self.F, 10, "bold")
        root.title("DRAWBOT"); root.configure(bg=BG); root.geometry("1220x800"); root.minsize(1040, 640)
        self._style(); self._build()
        root.bind("<Control-o>", lambda e: self.open())
        root.bind("<space>", lambda e: self.pause() if self.busy and (self.root.focus_get() is None or self.root.focus_get().winfo_class() not in ("Entry", "Text", "TCombobox")) else None)
        root.bind("<Escape>", lambda e: self.stop())
        self.refresh_ports(); self.set_state("Open a G-code file to begin.", MUT); self.redraw()

    # ---------- style ----------
    def _style(self):
        st = ttk.Style(); st.theme_use("clam")
        st.configure("TCombobox", fieldbackground=PAGE, background=PAGE, foreground=TXT, arrowcolor=BLUE_H, bordercolor=EDGE,
                     lightcolor=EDGE, darkcolor=EDGE, selectbackground=PAGE, selectforeground=TXT, padding=5)
        st.map("TCombobox", fieldbackground=[("readonly", PAGE)], foreground=[("readonly", TXT)])
        st.configure("Vertical.TScrollbar", background=EDGE, troughcolor=BG, bordercolor=BG, arrowcolor=MUT,
                     lightcolor=EDGE, darkcolor=EDGE, gripcount=0, relief="flat", width=10)
        st.map("Vertical.TScrollbar", background=[("active", BLUE), ("pressed", BLUE_H)], arrowcolor=[("active", TXT)])
        for k, v in (("background", PAGE), ("foreground", TXT), ("selectBackground", BLUE), ("selectForeground", "#fff")):
            self.root.option_add("*TCombobox*Listbox." + k, v)

    def btn(self, parent, text, cmd, kind="ghost", **kw): return RBtn(parent, text, cmd, kind, font=self.f_b if kind == "primary" else self.f_body, **kw)

    def card(self, parent, title):
        c = RCard(parent); c.pack(fill="x", pady=(0, 8))
        tk.Label(c.body, text=title, bg=CARD, fg=BLUE, font=(self.F, 11, "bold")).pack(anchor="w", pady=(0, 6))
        return c.body

    def entry(self, parent, var, w=5):
        return tk.Entry(parent, textvariable=var, width=w, bg=PAGE, fg=TXT, insertbackground=BLUE_H, relief="flat", font=self.f_body,
                        highlightthickness=1, highlightbackground=EDGE, highlightcolor=BLUE, justify="center")

    def slider(self, parent, label, key, lo, hi):
        row = tk.Frame(parent, bg=CARD); row.pack(fill="x", pady=3)
        tk.Label(row, text=label, bg=CARD, fg=MUT, font=self.f_body, width=7, anchor="w").pack(side="left")
        var = tk.DoubleVar(value=float(self.cfg[key])); self.v[key] = var
        val = tk.Label(row, text="%.0f" % var.get(), bg=CARD, fg=TXT, font=self.f_b, width=4); val.pack(side="right")
        s = tk.Scale(row, from_=lo, to=hi, orient="horizontal", variable=var, showvalue=False, bg=BLUE, fg=TXT, troughcolor=CARD2,
                     highlightthickness=0, bd=0, sliderrelief="flat", activebackground=BLUE_H, width=8, sliderlength=18,
                     command=lambda v, l=val: l.config(text="%.0f" % float(v)))
        s.pack(side="left", fill="x", expand=True)

    # ---------- layout ----------
    def _build(self):
        self.v = {}
        outer = tk.Frame(self.root, bg=BG, width=318); outer.pack(side="left", fill="y", padx=(14, 0), pady=14); outer.pack_propagate(False)
        sb = ttk.Scrollbar(outer, orient="vertical"); sb.pack(side="right", fill="y", padx=(6, 0))
        scv = tk.Canvas(outer, bg=BG, highlightthickness=0, bd=0, yscrollcommand=sb.set); scv.pack(side="left", fill="both", expand=True)
        sb.config(command=scv.yview)
        side = tk.Frame(scv, bg=BG); scv.create_window(0, 0, window=side, anchor="nw", width=292)
        def fit_region(*_):
            scv.configure(scrollregion=(0, 0, 292, max(side.winfo_reqheight(), scv.winfo_height())))
        side.bind("<Configure>", fit_region)
        scv.bind("<Configure>", fit_region)
        self.root.after(200, fit_region)
        def wheel(e):
            if side.winfo_reqheight() > scv.winfo_height(): scv.yview_scroll(int(-e.delta / 120), "units")
        outer.bind("<Enter>", lambda e: self.root.bind_all("<MouseWheel>", wheel))
        outer.bind("<Leave>", lambda e: self.root.unbind_all("<MouseWheel>"))
        tk.Label(side, text="Pen plotter sender", bg=BG, fg=MUT, font=self.f_b).pack(anchor="w")
        tk.Label(side, text="Drawbot", bg=BG, fg=TXT, font=(self.F, 22, "bold")).pack(anchor="w", pady=(0, 8))

        b = self.card(side, "File")
        self.btn(b, "Open G-code…", self.open).pack(fill="x")
        self.file_lbl = tk.Label(b, text="—", bg=CARD, fg=TXT, font=self.f_b, anchor="w", justify="left", wraplength=250); self.file_lbl.pack(fill="x", pady=(8, 0))
        self.info_lbl = tk.Label(b, text="Ctrl+O", bg=CARD, fg=MUT, font=(self.F, 9), anchor="w", justify="left", wraplength=250); self.info_lbl.pack(fill="x")

        b = self.card(side, "Plot")
        self.btn_start = self.btn(b, "Start plot", self.start, "primary", height=40); self.btn_start.pack(fill="x"); self.btn_start.config(state="disabled")
        r = tk.Frame(b, bg=CARD); r.pack(fill="x", pady=(8, 0)); r.columnconfigure((0, 1), weight=1, uniform="a")
        self.btn_pause = self.btn(r, "Pause  ␣", self.pause); self.btn_pause.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        self.btn_stop = self.btn(r, "Stop  Esc", self.stop, "danger"); self.btn_stop.grid(row=0, column=1, sticky="ew", padx=(4, 0))
        self.btn_pause.config(state="disabled"); self.btn_stop.config(state="disabled")
        self.btn_frame = self.btn(b, "Trace frame (pen up)", self.trace_frame); self.btn_frame.pack(fill="x", pady=(8, 0))

        b = self.card(side, "Speed  mm/s")
        self.slider(b, "Draw", "draw_speed_mm_s", 2, 88); self.slider(b, "Travel", "travel_speed_mm_s", 5, 88)

        b = self.card(side, "Pen")
        r = tk.Frame(b, bg=CARD); r.pack(fill="x")
        tk.Label(r, text="Up %", bg=CARD, fg=MUT, font=self.f_body).pack(side="left")
        self.v["pen_up_pct"] = tk.StringVar(value=str(self.cfg["pen_up_pct"])); self.entry(r, self.v["pen_up_pct"]).pack(side="left", padx=(6, 14))
        tk.Label(r, text="Down %", bg=CARD, fg=MUT, font=self.f_body).pack(side="left")
        self.v["pen_down_pct"] = tk.StringVar(value=str(self.cfg["pen_down_pct"])); self.entry(r, self.v["pen_down_pct"]).pack(side="left", padx=6)
        r = tk.Frame(b, bg=CARD); r.pack(fill="x", pady=(8, 0)); r.columnconfigure((0, 1), weight=1, uniform="a")
        self.btn(r, "Pen up", lambda: self.pen(True)).grid(row=0, column=0, sticky="ew", padx=(0, 4))
        self.btn(r, "Pen down", lambda: self.pen(False)).grid(row=0, column=1, sticky="ew", padx=(4, 0))

        b = self.card(side, "Machine")
        r = tk.Frame(b, bg=CARD); r.pack(fill="x")
        self.port_var = tk.StringVar(value=self.cfg.get("port") or "auto")
        self.port_cb = ttk.Combobox(r, textvariable=self.port_var, width=16); self.port_cb.pack(side="left", fill="x", expand=True)
        sc = self.btn(r, "Scan", self.refresh_ports, height=30); sc.config(width=60); sc.pack(side="left", padx=(6, 0))
        r = tk.Frame(b, bg=CARD); r.pack(fill="x", pady=(8, 0))
        tk.Label(r, text="Origin", bg=CARD, fg=MUT, font=self.f_body, width=6, anchor="w").pack(side="left")
        self.origin = tk.StringVar(value=self.cfg["origin"])
        ttk.Combobox(r, textvariable=self.origin, values=["bottom-left", "top-left", "drawing-top-left"], state="readonly", width=13).pack(side="left")
        r = tk.Frame(b, bg=CARD); r.pack(fill="x", pady=(8, 0))
        tk.Label(r, text="Move mm", bg=CARD, fg=MUT, font=self.f_body, width=8, anchor="w").pack(side="left")
        tk.Label(r, text="X", bg=CARD, fg=MUT, font=self.f_body).pack(side="left")
        self.v["offset_x_mm"] = tk.StringVar(value=str(self.cfg["offset_x_mm"])); self.entry(r, self.v["offset_x_mm"]).pack(side="left", padx=(4, 10))
        tk.Label(r, text="Y", bg=CARD, fg=MUT, font=self.f_body).pack(side="left")
        self.v["offset_y_mm"] = tk.StringVar(value=str(self.cfg["offset_y_mm"])); self.entry(r, self.v["offset_y_mm"]).pack(side="left", padx=(4, 0))
        for k in ("offset_x_mm", "offset_y_mm"):
            self.v[k].trace_add("write", lambda *a: self.on_offset())
        r = tk.Frame(b, bg=CARD); r.pack(fill="x", pady=(8, 0))
        tk.Label(r, text="Size", bg=CARD, fg=MUT, font=self.f_body, width=5, anchor="w").pack(side="left")
        self.paper_btns = {}
        for name in ("38x50", "A3", "A4"):
            pb = self.btn(r, name, lambda n=name: self.set_paper(n), height=30)
            pb.config(width=74); pb.pack(side="left", padx=(0, 4)); self.paper_btns[name] = pb
        r = tk.Frame(b, bg=CARD); r.pack(fill="x", pady=(8, 0))
        self.rot_btn = self.btn(r, "Rotate 90°", self.toggle_rotate, height=30)
        self.rot_btn.pack(fill="x")
        self.mark_paper()
        r = tk.Frame(b, bg=CARD); r.pack(fill="x", pady=(8, 0)); r.columnconfigure((0, 1), weight=1, uniform="a")
        self.btn(r, "Motors off", self.motors_off).grid(row=0, column=0, sticky="ew", padx=(0, 4))
        self.btn(r, "Save", self.save).grid(row=0, column=1, sticky="ew", padx=(4, 0))
        self.dbg_var = tk.BooleanVar(value=bool(self.cfg.get("debug_log", True)))
        r = tk.Frame(b, bg=CARD); r.pack(fill="x", pady=(8, 0))
        tk.Checkbutton(r, text="Debug log", variable=self.dbg_var, bg=CARD, fg=MUT, selectcolor=PAGE, activebackground=CARD,
                       activeforeground=TXT, font=(self.F, 9), highlightthickness=0, bd=0).pack(side="left")
        lb = self.btn(r, "Open logs", self.open_logs, height=26); lb.pack(side="right", fill="x", expand=True, padx=(10, 0))

        main = tk.Frame(self.root, bg=BG); main.pack(side="left", fill="both", expand=True, padx=14, pady=14)
        self.canvas = tk.Canvas(main, bg=BG, highlightthickness=0); self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self.redraw())
        self.bar = Pill(main); self.bar.pack(fill="x", pady=(10, 4))
        st = tk.Frame(main, bg=BG); st.pack(fill="x")
        self.status = tk.Label(st, text="", bg=BG, fg=BLUE_H, font=self.f_b, anchor="w"); self.status.pack(side="left")
        self.eta = tk.Label(st, text="", bg=BG, fg=MUT, font=self.f_body, anchor="e"); self.eta.pack(side="right")
        lf = tk.Frame(main, bg=EDGE, padx=1, pady=1); lf.pack(fill="x", pady=(8, 0))
        self.log = tk.Text(lf, height=6, bg=CARD, fg=MUT, insertbackground=BLUE_H, relief="flat", font=("Consolas", 9), wrap="word", padx=10, pady=6, highlightthickness=0, bd=0)
        self.log.pack(fill="x")

    # ---------- canvas ----------
    def geom(self):
        W, H = self.cfg["page_w_mm"], self.cfg["page_h_mm"]
        cw, ch = max(300, self.canvas.winfo_width()), max(200, self.canvas.winfo_height())
        s = min((cw - 90) / W, (ch - 90) / H)
        return s, (cw - W * s) / 2, (ch - H * s) / 2

    def P(self, x, y):
        s, ox, oy = self.geom(); return ox + x * s, oy + y * s

    def redraw(self):
        c = self.canvas; c.delete("all")
        cw, ch = max(300, c.winfo_width()), max(200, c.winfo_height())
        rrect(c, 1, 1, cw - 1, ch - 1, 18, fill=CARD, outline=EDGE)
        c.create_text(22, 22, text="Preview", fill=BLUE, font=(self.F, 11, "bold"), anchor="w")
        W, H = self.cfg["page_w_mm"], self.cfg["page_h_mm"]
        x0, y0 = self.P(0, 0); x1, y1 = self.P(W, H)
        rrect(c, x0, y0, x1, y1, 6, fill=PAGE, outline=EDGE)
        for gx in range(50, int(W), 50):
            a, _ = self.P(gx, 0); c.create_line(a, y0 + 4, a, y1 - 4, fill="#1a1840")
            c.create_text(a, y1 + 12, text=str(gx), fill=DIM, font=(self.F, 7))
        for gy in range(50, int(H), 50):
            _, b = self.P(0, gy); c.create_line(x0 + 4, b, x1 - 4, b, fill="#1a1840")
            c.create_text(x0 - 14, b, text=str(gy), fill=DIM, font=(self.F, 7))
        c.create_polygon(x0 + 2, y0 + 2, x0 + 16, y0 + 2, x0 + 2, y0 + 16, fill=BLUE, outline="")
        c.create_text(x0 + 22, y0 + 10, text="HOME", fill=BLUE_H, font=(self.F, 7, "bold"), anchor="w")
        if self.job:
            for o in self.job.ops:
                pts = [v for p in o["pts"] for v in self.P(*p)]
                if o["kind"] == "draw": c.create_line(*pts, fill="#4a4aa6", width=1)
                else: c.create_line(*pts, fill="#262456", dash=(3, 4))
        for seg in self.trail: c.create_line(*seg, fill=BLUE_H, width=2)
        self.head = None; self.draw_head(*self.last_xy)

    def draw_head(self, x, y):
        px, py = self.P(x, y)
        if self.head: self.canvas.delete(self.head)
        self.head = self.canvas.create_oval(px - 6, py - 6, px + 6, py + 6, outline="#ffffff", fill=PINK, width=2)

    # ---------- state ----------
    def set_state(self, text, color=BLUE_H): self.status.config(text=text, fg=color)
    def say(self, m): self.root.after(0, lambda: (self.log.insert("end", str(m) + "\n"), self.log.see("end")))
    def ui(self, fn): self.root.after(0, fn)

    def pull_cfg(self):
        c = self.cfg; p = self.port_var.get().strip()
        c["port"] = None if p in ("", "auto") else p
        for k in ("draw_speed_mm_s", "travel_speed_mm_s"): c[k] = float(self.v[k].get())
        for k in ("pen_up_pct", "pen_down_pct"): c[k] = int(float(self.v[k].get()))
        c["origin"] = self.origin.get(); c["debug_log"] = bool(self.dbg_var.get())
        for k in ("offset_x_mm", "offset_y_mm"):
            try: c[k] = float(self.v[k].get())
            except ValueError: c[k] = 0.0

    def save(self):
        try: self.pull_cfg(); config.save(self.cfg); self.say("Settings saved.")
        except ValueError: messagebox.showerror("Settings", "Check the numbers.")

    def refresh_ports(self):
        try:
            from ebb import list_ports
            ports = ["auto"] + [p[0] + "  " + p[1] for p in list_ports()]
        except Exception: ports = ["auto"]
        self.port_cb["values"] = ports
        self.port_cb.bind("<<ComboboxSelected>>", lambda e: self.port_var.set(self.port_var.get().split()[0]))

    def open_logs(self):
        d = os.path.join(os.path.dirname(os.path.abspath(__file__)), self.cfg.get("log_dir", "logs")); os.makedirs(d, exist_ok=True)
        try: os.startfile(d)
        except AttributeError: self.say("Logs: " + d)

    # ---------- file ----------
    PAPER = {"38x50": (380.0, 500.0), "A3": (420.0, 297.0), "A4": (297.0, 210.0)}   # mm

    def mark_paper(self):
        size = (self.cfg["page_w_mm"], self.cfg["page_h_mm"])
        for name, pb in self.paper_btns.items():
            pb.config(text=("● " if self.PAPER[name] == size else "") + name)
        self.rot_btn.config(text=("● " if self.cfg.get("rotate_90") else "") + "Rotate 90°")

    def on_offset(self):
        """Move X/Y changed: redraw the loaded file at its new position (short delay while typing)."""
        if getattr(self, "_off_after", None): self.root.after_cancel(self._off_after)
        self._off_after = self.root.after(250, self._apply_offset)

    def _apply_offset(self):
        self._off_after = None
        if self.busy: return
        if getattr(self, "job_path", None): self.load(self.job_path)
        else: self.redraw()

    def toggle_rotate(self):
        if self.busy: return
        self.cfg["rotate_90"] = not self.cfg.get("rotate_90", False)
        self.mark_paper()
        self.say("Rotate 90°: %s" % ("on" if self.cfg["rotate_90"] else "off"))
        if getattr(self, "job_path", None): self.load(self.job_path)
        else: self.redraw()

    def set_paper(self, name):
        if self.busy: return
        self.cfg["page_w_mm"], self.cfg["page_h_mm"] = self.PAPER[name]
        self.mark_paper()
        self.say("Paper set to %s (%g x %g mm)." % (name, *self.PAPER[name]))
        if getattr(self, "job_path", None): self.load(self.job_path)
        else: self.redraw()

    def open(self):
        if self.busy: return
        p = filedialog.askopenfilename(filetypes=[("G-code", "*.nc *.gcode *.tap *.ngc *.txt"), ("All files", "*.*")])
        if not p: return
        self.load(p)

    def load(self, p):
        self.job_path = p
        try:
            self.pull_cfg(); self.job = build(open(p, encoding="utf-8", errors="replace").read(), self.cfg)
        except Exception as e:
            messagebox.showerror("G-code", str(e)); return
        for w in self.job.warnings: self.say("warning: " + w)
        self.trail, self.last_xy = [], (0.0, 0.0)
        self.file_lbl.config(text=os.path.basename(p)); self.bar.set(0); self.eta.config(text="")
        if not self.job.ops:
            self.info_lbl.config(text="No pen-down moves found (pen mode: %s)." % self.job.pen_mode)
            self.btn_start.config(state="disabled"); self.set_state("Nothing to plot.", RED); self.redraw(); return
        bad, _ = self.job.out_of_bounds(self.cfg)
        b = self.job.draw_bounds(); self.est_s = self.job.estimate_s(self.cfg)
        self.info_lbl.config(text="%.1f × %.1f mm  •  ink %.1f m\nest. %s  •  %d paths" % (
            b[2] - b[0], b[3] - b[1], self.job.draw_length_mm() / 1000, fmt_t(self.est_s), sum(o["kind"] == "draw" for o in self.job.ops)))
        self.btn_start.config(state="disabled" if bad else "normal")
        self.set_state("Outside machine area - fix origin/offset." if bad else "Ready", RED if bad else GREEN)
        self.redraw()

    # ---------- run ----------
    def _begin(self, job, label):
        self.busy = True; self.ctl = Control(); self.trail = []; self.last_xy = (0.0, 0.0)
        self.plotter = make_plotter(self.cfg, None, self.ctl, self.say, self.on_progress)
        self.plotter.on_move = self.on_move
        for b, s in ((self.btn_start, "disabled"), (self.btn_pause, "normal"), (self.btn_stop, "normal"), (self.btn_frame, "disabled")): b.config(state=s)
        self.set_state(label, BLUE_H)
        self.worker = threading.Thread(target=self.work, args=(job,), daemon=True); self.worker.start()

    def start(self):
        try: self.pull_cfg()
        except ValueError: messagebox.showerror("Settings", "Check the numbers."); return
        if not messagebox.askokcancel("Start plot", "Carriage at HOME (top-left), paper in place, pen ready?"): return
        self._begin(self.job, "Plotting")

    def trace_frame(self):
        if not self.job or not self.job.ops: return
        try: self.pull_cfg()
        except ValueError: return
        x0, y0, x1, y1 = self.job.draw_bounds()
        ops = [{"kind": "travel", "pts": [(0, 0), (x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0), (0, 0)]}]
        if messagebox.askokcancel("Trace frame", "Carriage at HOME. The pen stays UP and traces the drawing's bounding box."):
            self._begin(Job(ops, [], "z"), "Tracing frame")

    def work(self, job):
        try: self.plotter.run(job)
        except PositionLost as e: self.say("POSITION LOST: %s - lift pen, re-home and restart." % e); self.ui(lambda: self.set_state("Position lost", RED))
        except EBBError as e: self.say("Board error: %s" % e); self.ui(lambda: self.set_state("Board error", RED))
        except Exception as e: self.say("Error: %r" % e); self.ui(lambda: self.set_state("Error", RED))
        else: self.ui(lambda: self.set_state("Stopped" if self.ctl.state == "stop" else "Finished", MUT if self.ctl.state == "stop" else GREEN))
        self.ui(self.finish_ui)

    def finish_ui(self):
        self.busy = False
        self.btn_start.config(state="normal" if self.job and self.job.ops else "disabled")
        self.btn_frame.config(state="normal"); self.btn_pause.config(state="disabled", text="Pause  ␣"); self.btn_stop.config(state="disabled")
        self.last_xy = (0.0, 0.0); self.redraw()

    def on_progress(self, f):
        def u():
            self.bar.set(f)
            if self.ctl and self.ctl.state == "pause": return
            self.eta.config(text="%d%%   %s left" % (f * 100, fmt_t(self.est_s * (1 - f))) if self.est_s else "%d%%" % (f * 100))
        self.ui(u)

    def on_move(self, x, y, pen_down):
        def u():
            if pen_down:
                a, b = self.P(*self.last_xy), self.P(x, y); seg = (a[0], a[1], b[0], b[1]); self.trail.append(seg)
                self.canvas.create_line(*seg, fill=BLUE_H, width=2)
            self.last_xy = (x, y); self.draw_head(x, y)
        self.ui(u)

    def pause(self):
        if self.ctl and self.busy:
            self.ctl.toggle_pause(); p = self.ctl.state == "pause"
            self.btn_pause.config(text="Resume  ␣" if p else "Pause  ␣"); self.set_state("Paused" if p else "Plotting", VIOLET if p else BLUE_H)

    def stop(self):
        if self.ctl and self.busy: self.ctl.stop(); self.set_state("Stopping…", RED)

    # ---------- machine tools ----------
    def quick(self, fn):
        if self.busy: return
        def go():
            try:
                self.pull_cfg(); p = make_plotter(self.cfg, None, None, self.say, debug=False); p.connect(); fn(p); p.board.close()
            except Exception as e: self.say("Error: %s" % e)
        threading.Thread(target=go, daemon=True).start()

    def pen(self, up):
        def f(p): p.servo_setup(); p.pen_up_state = not up; p.pen(up)
        self.quick(f)

    def motors_off(self): self.quick(lambda p: p.board.disable_motors())

if __name__ == "__main__":
    r = tk.Tk(); App(r); r.mainloop()
