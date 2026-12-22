"""Turn G-code events into plot operations (machine coordinates, mm, origin = carriage home, Y down)."""
import math
from gcode import parse
import planner

class Job:
    def __init__(self, ops, warnings, pen_mode):
        self.ops, self.warnings, self.pen_mode = ops, warnings, pen_mode

    def bounds(self):
        xs = [p[0] for o in self.ops for p in o["pts"]]
        ys = [p[1] for o in self.ops for p in o["pts"]]
        return (min(xs), min(ys), max(xs), max(ys)) if xs else (0, 0, 0, 0)

    def draw_bounds(self):
        pts = [p for o in self.ops if o["kind"] == "draw" for p in o["pts"]]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys)) if pts else (0, 0, 0, 0)

    def out_of_bounds(self, cfg, eps=0.01):
        x0, y0, x1, y1 = self.bounds()
        bad = x0 < -eps or y0 < -eps or x1 > cfg["page_w_mm"] + eps or y1 > cfg["page_h_mm"] + eps
        return bad, (x0, y0, x1, y1)

    def plan_op(self, op, cfg):
        draw = op["kind"] == "draw"
        v = min(cfg["draw_speed_mm_s" if draw else "travel_speed_mm_s"], cfg["max_speed_mm_s"])
        a = cfg["accel_draw_mm_s2" if draw else "accel_travel_mm_s2"]
        return planner.plan(op["pts"], v, a, cfg["corner_deviation_mm"], cfg["slice_ms"])

    def estimate_s(self, cfg):
        return sum(ms for o in self.ops for ms, _, _ in self.plan_op(o, cfg)) / 1000.0
        # (pen lift time not included)

    def draw_length_mm(self):
        return sum(math.hypot(b[0]-a[0], b[1]-a[1]) for o in self.ops if o["kind"] == "draw"
                   for a, b in zip(o["pts"], o["pts"][1:]))

    def to_svg(self, cfg, path):
        W, H = cfg["page_w_mm"], cfg["page_h_mm"]
        s = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="-5 -5 %g %g" width="%gmm" height="%gmm">' % (W + 10, H + 10, W + 10, H + 10),
             '<rect x="0" y="0" width="%g" height="%g" fill="#fff" stroke="#999"/>' % (W, H)]
        for o in self.ops:
            d = "M" + " L".join("%.3f,%.3f" % p for p in o["pts"])
            if o["kind"] == "draw":
                s.append('<path d="%s" fill="none" stroke="#000" stroke-width="0.4"/>' % d)
            else:
                s.append('<path d="%s" fill="none" stroke="#e66" stroke-width="0.15" stroke-dasharray="2,2"/>' % d)
        s.append('</svg>')
        open(path, "w").write("\n".join(s))

def order_paths(paths, start):
    """Greedy nearest-neighbour order: start from the pen's position and always go to the
    closest path, entering it from whichever end is nearer."""
    left, here, out = list(paths), start, []
    while left:
        best_i, best_d, best_rev = 0, None, False
        for i, p in enumerate(left):
            ds, de = math.dist(here, p[0]), math.dist(here, p[-1])
            d = min(ds, de)
            if best_d is None or d < best_d:
                best_i, best_d, best_rev = i, d, de < ds
        p = left.pop(best_i)
        if best_rev: p = p[::-1]
        out.append(p); here = p[-1]
    return out

def build(text, cfg):
    events, warnings, mode = parse(text, cfg["pen_mode"], cfg["z_down_max"], cfg["arc_tolerance_mm"])
    H = cfg["page_h_mm"]
    rot = bool(cfg.get("rotate_90"))
    def turn(x, y):                               # 90-degree turn: Fusion's portrait sheet -> landscape
        return (y, H - x) if rot else (x, y)
    ytop = max([turn(e[1], e[2])[1] for e in events if e[0] == 'xy'] or [0.0])
    def tf(x, y):
        x, y = turn(x, y)
        mx = x + cfg["offset_x_mm"]
        if cfg["origin"] == "drawing-top-left":   # drawing's top-left corner sits on the home corner
            my = ytop - y
        elif cfg["origin"] == "bottom-left":
            my = H - y
        else:
            my = y
        return (mx, my + cfg["offset_y_mm"])
    paths, pos, cur, down = [], tf(0, 0), None, False
    for e in events:
        if e[0] == 'xy':
            pos = tf(e[1], e[2])
            if down and cur is not None: cur.append(pos)
        elif e[0] == 'pen':
            if e[1] and not down: cur = [pos]
            if not e[1] and down:
                if cur and len(cur) > 1: paths.append(cur)
                cur = None
            down = e[1]
        # dwell: ignored for plotting
    paths = order_paths(paths, (0.0, 0.0))          # start at the drawing nearest the home corner
    ops, here = [], (0.0, 0.0)
    for p in paths:
        d = math.hypot(p[0][0] - here[0], p[0][1] - here[1])
        if d > cfg["min_travel_mm"]:
            ops.append({"kind": "travel", "pts": [here, p[0]]})
        else:
            p[0] = here          # tiny hop: join paths instead of lifting the pen
        ops.append({"kind": "draw", "pts": p})
        here = p[-1]
    if cfg["return_home"] and math.hypot(*here) > 1e-6:
        ops.append({"kind": "travel", "pts": [here, (0.0, 0.0)]})
    return Job(ops, warnings, mode)
