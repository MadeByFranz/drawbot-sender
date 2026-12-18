import math, config
from job import build
from sim import FakeBoard
from drawbot import make_plotter
from runner import Control

def run(text, **kw):
    cfg = config.load()
    job = build(text, cfg)
    sim = FakeBoard(cfg["steps_per_mm"], **kw)
    logs = []
    make_plotter(cfg, sim, Control(), log=logs.append).run(job)
    return cfg, job, sim, logs

def dist_to_path(pt, polys):
    best = 1e9
    for pts in polys:
        for a, b in zip(pts, pts[1:]):
            dx, dy = b[0]-a[0], b[1]-a[1]; L2 = dx*dx+dy*dy
            t = 0 if L2 == 0 else max(0, min(1, ((pt[0]-a[0])*dx+(pt[1]-a[1])*dy)/L2))
            best = min(best, math.hypot(pt[0]-a[0]-t*dx, pt[1]-a[1]-t*dy))
    return best

text = open("example_test.nc").read()
for name, kw in [("clean", {}), ("lost replies 3%", dict(drop_reply=0.03)), ("lost cmds 3%", dict(drop_cmd=0.03)), ("both", dict(drop_reply=0.02, drop_cmd=0.02, seed=7))]:
    cfg, job, sim, logs = run(text, **kw)
    polys = [o["pts"] for o in job.ops if o["kind"] == "draw"]
    drawn = [(s[0], s[1], s[2], s[3]) for s in sim.segs if s[4]]
    worst = max(max(dist_to_path((s[0], s[1]), polys), dist_to_path((s[2], s[3]), polys)) for s in drawn)
    ink_len = sum(math.hypot(s[2]-s[0], s[3]-s[1]) for s in drawn)
    end = sim.xy()
    print("%-16s lost=%2d worst off-path=%.3f mm  ink=%.1f (plan %.1f)  end=(%.3f,%.3f)  pen up at end=%s" %
          (name, sim.lost, worst, ink_len, job.draw_length_mm(), end[0], end[1], not sim.pen_down))
    assert worst < 0.1 and abs(ink_len - job.draw_length_mm()) < 1.0 and math.hypot(*end) < 0.01
print("ALL OK")
