"""Executes a Job on the board: paced streaming, pause/resume/stop, recovery from serial drops."""
import time

from ebb import EBB, EBBError, EBBTimeout

class Aborted(Exception): pass
class PositionLost(Exception): pass

class Control:
    """Shared flag object; the CLI keyboard thread / GUI buttons / PRG button set it."""
    def __init__(self): self.state = "run"          # run | pause | stop
    def toggle_pause(self):
        if self.state == "run": self.state = "pause"
        elif self.state == "pause": self.state = "run"
    def stop(self): self.state = "stop"

class Plotter:
    def __init__(self, cfg, board=None, control=None, log=print, progress=None, sleep=time.sleep, paced=True, dbg=None):
        self.cfg = cfg
        self.board = board or EBB(cfg.get("port"), log=log)
        self.ctl = control or Control()
        self.log, self.progress = log, progress or (lambda *a: None)
        self.sleep, self.paced, self.dbg = sleep, paced, dbg
        self.on_move = lambda x, y, pen_down: None
        self.spm = cfg["steps_per_mm"]
        self.abs = (0, 0)
        self.busy_until = 0.0
        self.pen_up_state = True
        self.have_qs = True
        self._last_poll = 0.0

    # ---- helpers ----------------------------------------------------
    def _steps(self, x, y):
        return (int(round((x + y) * self.spm)), int(round((x - y) * self.spm)))

    def _wait_until(self, t):
        d = t - time.monotonic()
        if d > 0 and self.paced: self.sleep(d)

    def _retry(self, fn, what):
        """For idempotent commands (pen, servo, query)."""
        for attempt in range(4):
            try: return fn()
            except EBBError as e:
                self.log("! %s failed (%s) - reconnecting" % (what, e))
                self.board.reconnect(self.cfg["reconnect_s"], self.sleep)
        raise EBBError("%s kept failing" % what)

    # ---- setup ------------------------------------------------------
    def connect(self):
        v = self.board.open()
        self.log("Connected: %s%s" % (v, " on " + str(self.board.port) if self.board.port else ""))

    def servo_setup(self):
        c = self.cfg
        slope = (c["servo_max"] - c["servo_min"]) / 100.0
        b = self.board
        self._retry(lambda: b.set_servo(4, round(c["servo_min"] + slope * c["pen_up_pct"])), "servo up")
        self._retry(lambda: b.set_servo(5, round(c["servo_min"] + slope * c["pen_down_pct"])), "servo down")
        self._retry(lambda: b.set_servo(11, 5 * c["servo_up_speed"]), "servo up speed")
        self._retry(lambda: b.set_servo(12, 5 * c["servo_down_speed"]), "servo down speed")

    def _pen_time_ms(self, up):
        c = self.cfg
        dist = abs(c["pen_up_pct"] - c["pen_down_pct"])
        spd = c["servo_up_speed" if up else "servo_down_speed"]
        return int(1000.0 * dist / spd) + c["pen_up_delay_ms" if up else "pen_down_delay_ms"]

    def pen(self, up):
        if up == self.pen_up_state: return
        self._wait_until(self.busy_until)           # let motion finish first
        ms = max(0, self._pen_time_ms(up))
        self._retry(lambda: self.board.pen(up, ms), "pen")
        self.busy_until = time.monotonic() + ms / 1000.0
        self._wait_until(self.busy_until)
        self.pen_up_state = up

    def start(self):
        self.connect()
        self.board.enable_motors(1)
        self.have_qs = False
        for attempt in range(4):
            try:
                self.board.clear_steps(); self.board.steps()
                self.have_qs = True
                break
            except EBBTimeout:
                continue                                  # lost reply, not "unsupported": try again
            except EBBError:
                break                                     # board answered with an error: no QS/CS
        if not self.have_qs:
            self.log("Note: step counter unavailable; automatic position recovery disabled.")
        self.abs = (0, 0)
        self.servo_setup()
        self.pen_up_state = False       # force a real pen-up command
        self.pen(True)

    def finish(self):
        try:
            self.pen(True)
            self._wait_until(self.busy_until)
            self.board.disable_motors()
        except Exception as e:
            self.log("cleanup: %s" % e)
        self.board.close()

    # ---- control ----------------------------------------------------
    def _poll(self):
        now = time.monotonic()
        if now - self._last_poll >= self.cfg["button_poll_s"] and self.paced:
            self._last_poll = now
            try:
                if self.board.button(): self.ctl.toggle_pause()
            except EBBError:
                pass                               # a missed poll is harmless

    def _check(self, drawing):
        self._poll()
        if self.ctl.state == "stop": raise Aborted()
        if self.ctl.state == "pause":
            self.log("-- paused (p to resume, q to quit) --")
            self.pen(True)
            while self.ctl.state == "pause":
                self.sleep(0.1)
                self._poll()
            if self.ctl.state == "stop": raise Aborted()
            self.log("-- resumed --")
            if drawing: self.pen(False)

    # ---- motion -----------------------------------------------------
    def _send(self, ms, target):
        d1, d2 = target[0] - self.abs[0], target[1] - self.abs[1]
        self._wait_until(self.busy_until - self.cfg["pace_lead_ms"] / 1000.0)
        t0 = max(time.monotonic(), self.busy_until)
        self.board.move(ms, d1, d2)               # raises on timeout; NEVER re-sent blindly
        self.abs = target
        self.busy_until = t0 + ms / 1000.0

    def _recover(self, targets, k, start_abs, drawing):
        """Slice k (0-based) failed. Work out from the step counter whether it ran."""
        self.log("! serial problem at slice %d - recovering" % k)
        self.sleep(0.2)                               # let any in-flight move finish
        actual = None
        if self.have_qs:
            try: actual = self.board.steps()          # try the existing connection first
            except EBBError: actual = None
        if actual is None:
            self.board.reconnect(self.cfg["reconnect_s"], self.sleep)
            if not self.have_qs:
                raise PositionLost("serial dropped and board cannot report position")
            self.sleep(0.2)
            actual = self._retry(self.board.steps, "read steps")
        before = targets[k - 1] if k > 0 else start_abs
        rec = self.board.stats["recover"]
        if self.dbg: self.dbg.log("RECOVER slice %d: board=%s  before=%s  target=%s" % (k, actual, before, targets[k]))
        if actual == before:
            rec["cmd_not_executed"] = rec.get("cmd_not_executed", 0) + 1
            self.abs = before; self.busy_until = time.monotonic(); return k
        if actual == targets[k]:
            rec["executed_reply_lost"] = rec.get("executed_reply_lost", 0) + 1
            self.abs = targets[k]; self.busy_until = time.monotonic(); return k + 1
        rec["mismatch"] = rec.get("mismatch", 0) + 1
        raise PositionLost("position mismatch after reconnect (board at %s, expected %s or %s)"
                           % (actual, before, targets[k]))

    def _run_slices(self, slices, drawing):
        targets = [self._steps(x, y) for _, x, y in slices]
        start_abs = self.abs
        base = self.done_ms
        cum = [0]
        for ms, _, _ in slices: cum.append(cum[-1] + ms)
        k = 0
        while k < len(slices):
            self._check(drawing)
            try:
                self._send(slices[k][0], targets[k])
                k += 1
            except EBBError as e:
                self.log("! %s" % e)
                k = self._recover(targets, k, start_abs, drawing)
            self.done_ms = base + cum[k]
            if k:
                t = targets[k - 1]
                self.on_move((t[0] + t[1]) / 2 / self.spm, (t[0] - t[1]) / 2 / self.spm, drawing)
            self.progress(self.done_ms / max(1, self.total_ms))

    def run(self, job):
        planned = [job.plan_op(o, self.cfg) for o in job.ops]
        self.total_ms = sum(ms for p in planned for ms, _, _ in p) or 1
        self.done_ms = 0
        t_start = time.monotonic()
        try:
            self.start()
            for i, (op, sl) in enumerate(zip(job.ops, planned)):
                drawing = op["kind"] == "draw"
                self._check(False)
                self.pen(not drawing)
                self.on_op(i, len(job.ops))
                self._run_slices(sl, drawing)
            self.pen(True)
            self.log("Done in %.0f s." % (time.monotonic() - t_start))
        except Aborted:
            self.log("Stopped.")
        finally:
            self.finish()
            if self.dbg:
                self.dbg.log("PLAN pen-down paths=%d steps_per_mm=%s" % (sum(o["kind"] == "draw" for o in job.ops), self.spm))
                self.dbg.summary(self.board.stats); self.dbg.close()

    def on_op(self, i, n): pass
