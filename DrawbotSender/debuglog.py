"""Per-run debug log: every command, raw reply, timing, recovery decisions, summary."""
import os, sys, time, platform, json

class DebugLog:
    def __init__(self, cfg):
        d = cfg.get("log_dir", "logs")
        if not os.path.isabs(d): d = os.path.join(os.path.dirname(os.path.abspath(__file__)), d)
        os.makedirs(d, exist_ok=True)
        self.path = os.path.join(d, time.strftime("run-%Y%m%d-%H%M%S.log"))
        self.f = open(self.path, "w", encoding="utf-8", buffering=1)
        self.t0 = time.monotonic()
        self.log("START %s | python %s | %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), sys.version.split()[0], platform.platform()))
        try:
            import serial; self.log("pyserial %s" % serial.VERSION)
        except Exception: pass
        self.log("CONFIG " + json.dumps(cfg, sort_keys=True))

    def log(self, msg):
        try: self.f.write("%9.3f %s\n" % (time.monotonic() - self.t0, msg))
        except Exception: pass

    def summary(self, stats):
        r = stats.get("rtt_ms", [])
        self.log("SUMMARY commands=%d timeouts=%d late_replies=%d recoveries=%s" % (
            stats.get("cmds", 0), stats.get("timeouts", 0), stats.get("late", 0), stats.get("recover", {})))
        if r:
            r = sorted(r)
            self.log("SUMMARY move round-trip ms: mean=%.1f median=%.1f p95=%.1f max=%.1f n=%d" % (
                sum(r) / len(r), r[len(r) // 2], r[int(len(r) * .95)], r[-1], len(r)))

    def close(self):
        try: self.f.close()
        except Exception: pass
