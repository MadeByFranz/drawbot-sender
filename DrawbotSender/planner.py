"""Velocity planning: junction-deviation look-ahead + trapezoid profiles, sliced into SM-sized steps."""
import math

def _unit(p, q):
    dx, dy = q[0] - p[0], q[1] - p[1]
    L = math.hypot(dx, dy)
    return (dx / L, dy / L), L

def _junction(u1, u2, a, dev, vmax, vmin=1.0):
    c = -(u1[0] * u2[0] + u1[1] * u2[1])
    if c > 0.999999: return vmin
    if c < -0.999999: return vmax
    s = math.sqrt(0.5 * (1 - c))
    return min(vmax, math.sqrt(max(vmin * vmin, a * dev * s / (1 - s))))

def _profile(L, v0, v1, vmax, a):
    vp = min(vmax, math.sqrt(max(0.0, (2 * a * L + v0 * v0 + v1 * v1) / 2)))
    vp = max(vp, v0, v1, 1e-3)
    da, dd = (vp * vp - v0 * v0) / (2 * a), (vp * vp - v1 * v1) / (2 * a)
    if da + dd > L:                       # numerical safety
        k = L / (da + dd); da *= k; dd *= k
    dc = L - da - dd
    ta, td, tc = (vp - v0) / a, (vp - v1) / a, dc / vp
    T = ta + tc + td
    def s_at(t):
        if t <= ta: return v0 * t + 0.5 * a * t * t
        if t <= ta + tc: return da + vp * (t - ta)
        u = min(t - ta - tc, td)
        return da + dc + vp * u - 0.5 * a * u * u
    return T, s_at

def plan(points, vmax, accel, deviation, slice_ms=30):
    """points: [(x,y)...] mm. Returns [(ms, x, y)...] = duration and end position of each slice."""
    pts = [points[0]]
    for p in points[1:]:
        if math.hypot(p[0] - pts[-1][0], p[1] - pts[-1][1]) > 1e-6:
            pts.append(p)
    if len(pts) < 2:
        return []
    segs = [_unit(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    n = len(segs)
    v = [0.0] * (n + 1)
    for i in range(1, n):
        v[i] = _junction(segs[i - 1][0], segs[i][0], accel, deviation, vmax)
    for i in range(n - 1, -1, -1):
        v[i] = min(v[i], math.sqrt(v[i + 1] ** 2 + 2 * accel * segs[i][1]))
    for i in range(n):
        v[i + 1] = min(v[i + 1], math.sqrt(v[i] ** 2 + 2 * accel * segs[i][1]))
    out = []
    for i, (u, L) in enumerate(segs):
        T, s_at = _profile(L, v[i], v[i + 1], vmax, accel)
        k = max(1, min(int(round(T * 1000.0 / slice_ms)), max(1, int(T * 1000))))
        prev_ms = 0
        for j in range(1, k + 1):
            t = T * j / k
            ms = int(round(t * 1000)) - prev_ms
            if ms < 1: ms = 1
            prev_ms += ms
            if j == k: x, y = pts[i + 1]
            else:
                s = s_at(t); x, y = pts[i][0] + u[0] * s, pts[i][1] + u[1] * s
            out.append((ms, x, y))
    return out
