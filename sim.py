"""Fake EBB for testing without hardware. Can lose replies / commands to exercise recovery."""
import random

class FakeBoard:
    def __init__(self, spm=200.0, drop_reply=0.0, drop_cmd=0.0, seed=1):
        self.spm, self.rng = spm, random.Random(seed)
        self.drop_reply, self.drop_cmd = drop_reply, drop_cmd
        self.m1 = self.m2 = 0
        self.pen_down = False
        self.segs = []            # (x0,y0,x1,y1,pen_down)
        self.out = b""
        self.cmds = 0
        self.lost = 0
        self.timeout = 2.0

    # transport interface used by ebb.EBB
    def reset_input_buffer(self): self.out = b""
    @property
    def in_waiting(self): return len(self.out)
    def read(self, n):
        d, self.out = self.out[:n], self.out[n:]; return d
    def close(self): pass
    def readline(self):
        if not self.out: return b""
        line, _, rest = self.out.partition(b"\n")
        self.out = rest
        return line + b"\n"
    def write(self, data):
        cmd = data.decode().strip()
        self.cmds += 1
        if self.rng.random() < self.drop_cmd:
            self.lost += 1; return
        reply = self._exec(cmd)
        if self.rng.random() < self.drop_reply:
            self.lost += 1; return
        self.out += reply.encode()

    def xy(self): return ((self.m1 + self.m2) / 2 / self.spm, (self.m1 - self.m2) / 2 / self.spm)

    def _exec(self, c):
        p = c.split(",")
        n = p[0].upper()
        if n == "V": return "EBBv13_and_above EBB Firmware Version 2.5.1 (sim)\r\nOK\r\n" if False else "EBBv13 sim 2.5.1\r\n"
        if n == "SM":
            x0, y0 = self.xy()
            self.m1 += int(p[2]); self.m2 += int(p[3])
            x1, y1 = self.xy()
            self.segs.append((x0, y0, x1, y1, self.pen_down))
            return "OK\r\n"
        if n == "SP": self.pen_down = (p[1] == "0"); return "OK\r\n"
        if n in ("SC", "EM"): return "OK\r\n"
        if n == "CS": self.m1 = self.m2 = 0; return "OK\r\n"
        if n == "QS": return "%d,%d\r\nOK\r\n" % (self.m1, self.m2)
        if n == "QB": return "0\r\nOK\r\n"
        if n == "QP": return ("0" if self.pen_down else "1") + "\r\nOK\r\n"
        return "!8 Err: Unknown command\r\n"

    def svg(self, path, W=420, H=297):
        s = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="-5 -5 %g %g" width="%gmm" height="%gmm">' % (W+10, H+10, W+10, H+10),
             '<rect width="%g" height="%g" fill="#fff" stroke="#999"/>' % (W, H)]
        for x0, y0, x1, y1, d in self.segs:
            if d: s.append('<line x1="%.3f" y1="%.3f" x2="%.3f" y2="%.3f" stroke="#000" stroke-width="0.4"/>' % (x0, y0, x1, y1))
        s.append("</svg>"); open(path, "w").write("\n".join(s))
