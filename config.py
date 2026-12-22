"""Settings. Edit config.json (created next to the scripts) instead of this file."""
import json, os

DEFAULTS = {
    # --- machine (from your idraw_conf.py) ---
    "steps_per_mm": 100.0,          # 2540 steps/inch (board runs 8x; measured: 200 gave 2x size)
    "page_w_mm": 380.0,             # machine travel X (38 cm)
    "page_h_mm": 500.0,             # machine travel Y (50 cm)
    "origin": "bottom-left",        # G-code (0,0) = paper bottom-left ("top-left" = carriage home corner)
    "offset_x_mm": 0.0,             # shift whole drawing
    "offset_y_mm": 0.0,
    "port": None,                   # e.g. "COM5"; None = auto-detect
    # --- speeds ---
    "draw_speed_mm_s": 20.0,        # your old default: 25 % ~= 20 mm/s
    "travel_speed_mm_s": 60.0,      # your old default: 75 % ~= 60 mm/s
    "max_speed_mm_s": 88.0,         # keep <= this (old driver 110 % limit)
    "accel_draw_mm_s2": 100.0,
    "accel_travel_mm_s2": 100.0,
    "corner_deviation_mm": 0.05,    # higher = faster through corners
    "slice_ms": 30,                 # motor update interval
    "arc_tolerance_mm": 0.02,
    # --- pen servo (from your idraw_conf.py + screenshot) ---
    "pen_up_pct": 30, "pen_down_pct": 65,
    "servo_min": 7500, "servo_max": 28000,
    "servo_up_speed": 150, "servo_down_speed": 150,   # %/s
    "pen_up_delay_ms": 0, "pen_down_delay_ms": 0,
    # --- G-code interpretation ---
    "pen_mode": "z",                # z | m3 | auto (auto = m3 if the file has M3)
    "z_down_max": 0.0,              # Z <= this = pen down
    # --- behaviour ---
    "return_home": True,
    "pace_lead_ms": 15,             # send next move this long before the last one ends
    "button_poll_s": 0.5,
    "reconnect_s": 20,
    "rotate_90": False,             # turn the loaded drawing 90 degrees (portrait sheet on landscape machine)
    "recover_attempts": 3,          # tries before the job reports STUCK and waits
    "stuck_wait_s": 3,              # how often a stuck job re-checks the board
    "debug_log": True,              # writes logs/run-YYYYMMDD-HHMMSS.log
    "log_dir": "logs",
    "min_travel_mm": 0.25,          # skip pen-up hops shorter than this
}

def load(path=None):
    cfg = dict(DEFAULTS)
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            cfg.update(json.load(f))
    return cfg

def save(cfg, path=None):
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
