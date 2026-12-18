"""Board unplugged mid-plot: the job must report STUCK, wait, go home, come back and finish."""
import math, config
from job import build
from sim import FakeBoard
from ebb import EBB
from runner import Plotter, Control
from test_all import dist_to_path

class Flaky(FakeBoard):
    dead = False
    def __init__(self, dead_at, **kw):
        super().__init__(**kw); self.dead_at = dead_at
    def write(self, data):
        if not self.dead and self.cmds + 1 == self.dead_at: self.dead = True
        if self.dead:
            self.cmds += 1; self.lost += 1; return
        super().write(data)

def run(text, dead_at):
    cfg = config.load()
    cfg["reconnect_s"] = 0.01; cfg["stuck_wait_s"] = 0.01
    job = build(text, cfg)
    sim = Flaky(dead_at, spm=cfg["steps_per_mm"], seed=1)
    logs = []
    def log(m):
        logs.append(m)
        if m.startswith("STUCK"): sim.dead = False      # the user replugs the cable
    def opener():
        if sim.dead: raise OSError("device not functioning")
        return sim
    p = Plotter(cfg, EBB(opener=opener, log=log), Control(), log, sleep=lambda s: None, paced=False)
    p.run(job)
    return cfg, job, sim, logs

text = open("example_test.nc").read()
cfg, job, sim, logs = run(text, dead_at=900)
polys = [o["pts"] for o in job.ops if o["kind"] == "draw"]
drawn = [s for s in sim.segs if s[4]]
worst = max(max(dist_to_path((s[0], s[1]), polys), dist_to_path((s[2], s[3]), polys)) for s in drawn)
ink = sum(math.hypot(s[2]-s[0], s[3]-s[1]) for s in drawn)
print("STUCK seen:", any(m.startswith("STUCK") for m in logs), " home trip:", any("going back to 0,0" in m for m in logs))
print("Done:", any(m.startswith("Done") for m in logs), " worst off-path=%.3f mm  ink=%.1f (plan %.1f)  end=%s pen up=%s"
      % (worst, ink, job.draw_length_mm(), sim.xy(), not sim.pen_down))
assert any(m.startswith("STUCK") for m in logs) and any(m.startswith("Done") for m in logs)
assert worst < 0.1 and abs(ink - job.draw_length_mm()) < 1.0 and math.hypot(*sim.xy()) < 0.01
print("STUCK TEST OK")
