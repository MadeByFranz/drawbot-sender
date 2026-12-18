"""Minimal G-code interpreter for pen plotting (Fusion 360 / Grbl-style output).
Produces events: ('xy',x,y) ('pen',down_bool) ('dwell',sec). Units: mm, G-code coordinates."""
import re, math

TOK = re.compile(r'([A-Za-z])\s*([-+]?(?:\d+\.?\d*|\.\d+))')
IGNORED_G = {17, 21, 20, 90, 91, 94, 93, 40, 41, 42, 43, 49, 54, 55, 56, 57, 58, 59, 61, 64, 80, 98, 99}

def _clean(line):
    line = re.sub(r'\([^)]*\)', ' ', line)
    line = line.split(';')[0]
    return line.strip()

def _arc_points(x0, y0, x1, y1, cx, cy, cw, tol):
    r = math.hypot(x0 - cx, y0 - cy)
    a0 = math.atan2(y0 - cy, x0 - cx)
    a1 = math.atan2(y1 - cy, x1 - cx)
    sweep = a1 - a0
    if cw:
        while sweep >= -1e-9: sweep -= 2 * math.pi
    else:
        while sweep <= 1e-9: sweep += 2 * math.pi
    step = 2 * math.acos(max(0.0, 1 - tol / r)) if r > tol else abs(sweep)
    step = max(step, 1e-3)
    n = max(1, int(math.ceil(abs(sweep) / step)))
    pts = [(cx + r * math.cos(a0 + sweep * k / n), cy + r * math.sin(a0 + sweep * k / n)) for k in range(1, n)]
    pts.append((x1, y1))
    return pts

def parse(text, pen_mode="auto", z_down_max=0.0, arc_tol=0.02):
    warnings, events = [], []
    if pen_mode == "auto":
        pen_mode = "m3" if re.search(r'(?im)^\s*N?\d*\s*M0?[34]\b', text) else "z"
    x = y = 0.0
    z = None
    scale, absolute, motion = 1.0, True, 0
    pen = False
    seen = set()

    def warn(msg):
        if msg not in seen:
            seen.add(msg); warnings.append(msg)

    for raw in text.splitlines():
        line = _clean(raw)
        if not line or line.startswith('%'):
            continue
        words = [(c.upper(), float(v)) for c, v in TOK.findall(line)]
        g, m, val = [], [], {}
        for c, v in words:
            if c == 'G': g.append(int(round(v)))
            elif c == 'M': m.append(int(round(v)))
            else: val[c] = v
        end = False
        for c in g:
            if c in (0, 1, 2, 3): motion = c
            elif c == 20: scale = 25.4
            elif c == 21: scale = 1.0
            elif c == 90: absolute = True
            elif c == 91: absolute = False
            elif c == 4:
                events.append(('dwell', val.get('P', val.get('S', 0.0)) / (1000.0 if 'P' in val else 1.0)))
            elif c in (18, 19): warn("G%d plane ignored; only XY (G17) supported" % c)
            elif c in (28, 30, 53, 92): warn("G%d ignored" % c)
            elif c not in IGNORED_G: warn("unsupported G%d ignored" % c)
        for c in m:
            if c in (2, 30): end = True
            elif c in (3, 4) and pen_mode == "m3":
                if not pen: events.append(('pen', True)); pen = True
            elif c == 5 and pen_mode == "m3":
                if pen: events.append(('pen', False)); pen = False
        has_xyz = any(k in val for k in 'XYZ')
        has_arc = motion in (2, 3) and any(k in val for k in 'IJR')
        if (has_xyz or has_arc) and not any(c in g for c in (28, 30, 53, 92)):
            def tgt(old, k):
                if k not in val: return old
                v = val[k] * scale
                return v if absolute else old + v
            nx, ny = tgt(x, 'X'), tgt(y, 'Y')
            nz = tgt(z if z is not None else 1e9, 'Z') if 'Z' in val else z
            new_down = pen
            if pen_mode == "z" and 'Z' in val:
                new_down = nz <= z_down_max
            if new_down and not pen:
                events.append(('pen', True)); pen = True
            if (nx, ny) != (x, y) or has_arc:
                if motion in (2, 3):
                    cw = motion == 2
                    if 'R' in val:
                        r = val['R'] * scale
                        dx, dy = nx - x, ny - y
                        d = math.hypot(dx, dy)
                        if d < 1e-9: warn("R arc with zero length ignored"); pts = []
                        else:
                            hd = math.sqrt(max(0.0, 4 * r * r - d * d)) / d
                            if cw: hd = -hd
                            if r < 0: hd = -hd
                            cx = x + 0.5 * (dx - dy * hd); cy = y + 0.5 * (dy + dx * hd)
                            pts = _arc_points(x, y, nx, ny, cx, cy, cw, arc_tol)
                    else:
                        cx, cy = x + val.get('I', 0.0) * scale, y + val.get('J', 0.0) * scale
                        pts = _arc_points(x, y, nx, ny, cx, cy, cw, arc_tol)
                    for p in pts: events.append(('xy', p[0], p[1]))
                else:
                    events.append(('xy', nx, ny))
            x, y, z = nx, ny, nz
            if pen_mode == "z" and pen and not new_down:
                events.append(('pen', False)); pen = False
        if end: break
    if pen: events.append(('pen', False))
    return events, warnings, pen_mode
