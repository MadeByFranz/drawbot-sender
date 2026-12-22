"""EiBotBoard serial layer. Replaces ebb_serial.py/ebb_motion.py.
Never swallows errors: every failure raises, the runner decides what to do.
Optional trace(msg) callback records every command and raw reply for debugging."""
import time

class EBBError(Exception): pass
class EBBTimeout(EBBError): pass

def list_ports():
    from serial.tools.list_ports import comports
    return [(p.device, p.description or "", p.hwid or "", p.vid, p.pid) for p in comports()]

class EBB:
    LATE_WAIT_S = 0.5          # after a timeout, keep listening this long and log/accept a late reply
    IO_TIMEOUT_S = 0.5         # normal replies take ~3-35 ms; fail fast instead of freezing the pen

    def __init__(self, port=None, opener=None, timeout=2.0, log=print, trace=None):
        self.port, self.opener, self.timeout, self.log, self.trace = port, opener, timeout, log, trace
        self.ser = None
        self.version = ""
        self.stats = {"cmds": 0, "timeouts": 0, "late": 0, "recover": {}, "rtt_ms": []}

    def _t(self, msg):
        if self.trace: self.trace(msg)

    # ---- connection -------------------------------------------------
    def _candidates(self):
        ports = list_ports()
        pref = [p[0] for p in ports if (p[3], p[4]) == (0x04D8, 0xFD92) or "EiBot" in p[1]]
        return pref + [p[0] for p in ports if p[0] not in pref]

    def open(self):
        self.close()
        if self.opener:
            self.ser = self.opener()
            self.version = self.query("v", trailing=False)
            self._fast()
            return self.version
        import serial
        names = [self.port] if self.port else self._candidates()
        if not names:
            raise EBBError("No serial ports found. Is the board plugged in and the driver installed?")
        last = None
        for n in names:
            try:
                s = serial.Serial(n, 115200, timeout=self.timeout, write_timeout=self.timeout)
            except Exception as e:
                last = e; self._t("open %s failed: %s" % (n, e)); continue
            self.ser = s
            try:
                v = self.query("v", trailing=False)
            except EBBError as e:
                last = e; self.close(); continue
            if v.startswith("EBB") or self.port:
                self.port, self.version = n, v
                self._fast()
                self._t("OPEN %s -> %s" % (n, v))
                return v
            self.close()
        raise EBBError("No EiBotBoard answered (%s). Use --port COMx." % (last or "no reply"))

    def _fast(self):
        try: self.ser.timeout = self.IO_TIMEOUT_S
        except Exception: pass

    def close(self):
        if self.ser is not None:
            try: self.ser.close()
            except Exception: pass
        self.ser = None

    def reconnect(self, wait_s=20, sleep=time.sleep):
        self._t("RECONNECT")
        self.close()
        end = time.monotonic() + wait_s
        err = None
        while True:
            try:
                return self.open()
            except Exception as e:
                err = e
            if time.monotonic() > end:
                raise EBBError("Could not reconnect: %s" % err)
            sleep(0.5)

    # ---- low level --------------------------------------------------
    def _raw_readline(self, timeout=None):
        # Every serial error (Windows drops the port mid-read, the timeout setter can fail too)
        # must become an EBBError so the recovery code sees it. Nothing may escape as SerialException.
        old = None
        try:
            if timeout is not None:
                old = self.ser.timeout
                self.ser.timeout = timeout
            return self.ser.readline()
        except Exception as e:
            raise EBBError("serial read failed: %s" % e)
        finally:
            if old is not None:
                try: self.ser.timeout = old
                except Exception: pass

    def _write(self, cmd):
        if self.ser is None:
            raise EBBError("not connected")
        try:
            stale = b""
            try:
                n = getattr(self.ser, "in_waiting", 0)
                if n: stale = self.ser.read(n)
            except Exception: pass
            if stale: self._t("STALE bytes discarded before %s: %r" % (cmd, stale))
            self.ser.write((cmd + "\r").encode("ascii"))
        except Exception as e:
            raise EBBError("serial write failed: %s" % e)
        self.stats["cmds"] += 1
        self._t(">> %s" % cmd)

    def _readline(self, cmd, t0):
        raw = self._raw_readline()
        if raw:
            self._t("<< %r (%.1f ms)" % (raw, (time.monotonic() - t0) * 1000))
            return raw.decode("ascii", "replace").strip()
        # timeout: listen a bit longer to learn whether the reply is merely late
        self.stats["timeouts"] += 1
        late = self._raw_readline(self.LATE_WAIT_S)
        waiting = getattr(self.ser, "in_waiting", "?") if self.ser else "?"
        if late:
            self.stats["late"] += 1
            self._t("TIMEOUT on %s, then LATE reply %r after %.0f ms (accepted)" % (cmd, late, (time.monotonic() - t0) * 1000))
            return late.decode("ascii", "replace").strip()
        self._t("TIMEOUT on %s: nothing for %.0f ms (in_waiting=%s)" % (cmd, (time.monotonic() - t0) * 1000, waiting))
        return ""

    def command(self, cmd):
        t0 = time.monotonic()
        self._write(cmd)
        r = self._readline(cmd, t0)
        if r == "":
            raise EBBTimeout("no reply to %r" % cmd)
        if cmd[:2] == "SM": self.stats["rtt_ms"].append((time.monotonic() - t0) * 1000)
        if r != "OK":
            raise EBBError("%r -> %r" % (cmd, r))

    def query(self, cmd, trailing=True):
        t0 = time.monotonic()
        self._write(cmd)
        r = self._readline(cmd, t0)
        if r == "":
            raise EBBTimeout("no reply to %r" % cmd)
        if r.startswith("!"):
            raise EBBError("%r -> %r" % (cmd, r))
        if r != "OK" and trailing:
            extra = self._raw_readline()      # trailing OK
            self._t("<< %r (trailing)" % extra)
        return r

    # ---- EBB commands -----------------------------------------------
    def enable_motors(self, res=1): self.command("EM,%d,%d" % (res, res))
    def disable_motors(self): self.command("EM,0,0")
    def move(self, ms, m1, m2): self.command("SM,%d,%d,%d" % (ms, m1, m2))
    def pen(self, up, delay_ms): self.command("SP,%d,%d" % (1 if up else 0, max(0, int(delay_ms))))
    def set_servo(self, idx, val): self.command("SC,%d,%d" % (idx, int(val)))
    def button(self):
        r = self.query("QB")
        return r[:1] == "1"
    def pen_is_up(self): return self.query("QP")[:1] != "0"
    def clear_steps(self): self.command("CS")
    def steps(self):
        try:
            a, b = self.query("QS").split(",")[:2]
            return int(a), int(b)
        except ValueError as ex:
            raise EBBError("bad QS reply: %s" % ex)
