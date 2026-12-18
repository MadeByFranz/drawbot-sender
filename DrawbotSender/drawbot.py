#!/usr/bin/env python3
"""Drawbot sender - plots G-code (Fusion 360) on an EBB-based pen plotter.
   python drawbot.py plot file.nc            plot
   python drawbot.py plot file.nc --dry-run  check bounds/time, write preview.svg
   python drawbot.py pen up|down             test pen
   python drawbot.py motors off              release motors (move carriage by hand)
   python drawbot.py ports                   list serial ports
Keys while plotting:  p = pause/resume   q = stop (pen up, motors off)"""
import argparse, sys, threading, time

import config
from ebb import EBB, EBBError
from job import build
from runner import Plotter, Control, PositionLost

def keyboard_thread(ctl):
    def loop():
        try:
            import msvcrt
            while ctl.state != "stop":
                if msvcrt.kbhit():
                    ch = msvcrt.getwch().lower()
                    if ch == "p": ctl.toggle_pause()
                    if ch == "q": ctl.stop()
                time.sleep(0.05)
        except ImportError:
            import select
            while ctl.state != "stop":
                if select.select([sys.stdin], [], [], 0.1)[0]:
                    ch = sys.stdin.readline().strip().lower()
                    if ch == "p": ctl.toggle_pause()
                    if ch == "q": ctl.stop()
    threading.Thread(target=loop, daemon=True).start()

def apply_overrides(cfg, a):
    for k in ("port", "origin", "pen_mode"):
        if getattr(a, k, None): cfg[k] = getattr(a, k)
    if a.speed: cfg["draw_speed_mm_s"] = a.speed
    if a.travel: cfg["travel_speed_mm_s"] = a.travel
    if a.offset: cfg["offset_x_mm"], cfg["offset_y_mm"] = a.offset
    if a.page: cfg["page_w_mm"], cfg["page_h_mm"] = a.page
    return cfg

def make_plotter(cfg, sim=None, control=None, log=print, progress=None, debug=None):
    dbg = None
    if sim is None and (cfg.get("debug_log", True) if debug is None else debug):
        from debuglog import DebugLog
        dbg = DebugLog(cfg)
        plain = log
        def log(m, _p=plain, _d=dbg): _p(m); _d.log("LOG " + str(m))
        log("Debug log: %s" % dbg.path)
    if sim is not None:
        return Plotter(cfg, EBB(opener=lambda: sim, log=log), control, log, progress, sleep=lambda s: None, paced=False)
    return Plotter(cfg, EBB(cfg.get("port"), log=log, trace=dbg.log if dbg else None), control, log, progress, dbg=dbg)

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    pl = sub.add_parser("plot"); pl.add_argument("file")
    pl.add_argument("--dry-run", action="store_true"); pl.add_argument("--preview", default="preview.svg")
    pl.add_argument("--ignore-limits", action="store_true"); pl.add_argument("--sim", action="store_true")
    pl.add_argument("--yes", action="store_true", help="don't wait for Enter")
    for p in (pl,):
        p.add_argument("--port"); p.add_argument("--speed", type=float, help="draw mm/s"); p.add_argument("--travel", type=float)
        p.add_argument("--origin", choices=["bottom-left", "top-left"]); p.add_argument("--pen-mode", choices=["auto", "z", "m3"])
        p.add_argument("--offset", type=float, nargs=2, metavar=("X", "Y")); p.add_argument("--page", type=float, nargs=2, metavar=("W", "H"))
    pe = sub.add_parser("pen"); pe.add_argument("state", choices=["up", "down"]); pe.add_argument("--port")
    mo = sub.add_parser("motors"); mo.add_argument("state", choices=["off"]); mo.add_argument("--port")
    sub.add_parser("ports")
    a = ap.parse_args(argv)
    cfg = config.load()

    if a.cmd == "ports":
        from ebb import list_ports
        for p in list_ports(): print("%-8s %-40s %s" % (p[0], p[1], p[2]))
        return 0
    if a.cmd in ("pen", "motors"):
        if a.port: cfg["port"] = a.port
        pt = make_plotter(cfg, debug=False)
        pt.connect()
        if a.cmd == "pen":
            pt.servo_setup(); pt.pen_up_state = (a.state == "down"); pt.pen(a.state == "up")
        else:
            pt.board.disable_motors()
        pt.board.close(); return 0

    cfg = apply_overrides(cfg, a)
    job = build(open(a.file, encoding="utf-8", errors="replace").read(), cfg)
    for w in job.warnings: print("warning:", w)
    if not job.ops: print("Nothing to plot (no pen-down moves found). Pen mode used:", job.pen_mode); return 1
    bad, (x0, y0, x1, y1) = job.out_of_bounds(cfg)
    print("Pen mode: %s | %d paths | ink length %.0f m | est. time %.1f min" %
          (job.pen_mode, sum(o["kind"] == "draw" for o in job.ops), job.draw_length_mm() / 1000, job.estimate_s(cfg) / 60))
    print("Drawing box (carriage coords, mm): X %.1f..%.1f  Y %.1f..%.1f   page %gx%g" % (x0, x1, y0, y1, cfg["page_w_mm"], cfg["page_h_mm"]))
    job.to_svg(cfg, a.preview); print("Preview written:", a.preview)
    if bad and not a.ignore_limits:
        print("ERROR: drawing leaves the machine area. Fix origin/offset/page size or use --ignore-limits."); return 2
    if a.dry_run: return 0

    sim = None
    if a.sim:
        from sim import FakeBoard
        sim = FakeBoard(cfg["steps_per_mm"], drop_reply=0.01)
    elif not a.yes:
        input("Carriage at HOME corner (top-left), paper in place? Press Enter to start... ")
    ctl = Control()
    if not a.sim: keyboard_thread(ctl)
    last = [0]
    def prog(f):
        pct = int(f * 100)
        if pct != last[0]: last[0] = pct; print("\r%3d%%" % pct, end="", flush=True)
    pt = make_plotter(cfg, sim, ctl, progress=prog)
    try:
        pt.run(job)
    except PositionLost as e:
        print("\nPOSITION LOST: %s\nPen lifted. Re-home the carriage and restart." % e); return 3
    except EBBError as e:
        print("\nBoard error: %s" % e); return 4
    print()
    if sim: sim.svg("sim_result.svg", cfg["page_w_mm"], cfg["page_h_mm"]); print("sim: %d cmds, %d lost" % (sim.cmds, sim.lost))
    return 0

if __name__ == "__main__":
    sys.exit(main())
