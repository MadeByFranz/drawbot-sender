# Drawbot sender (Python 3, EBB protocol)

Replaces Inkscape + `idraw.py`. Plots G-code from Fusion 360 straight to the board.

## Install (once)
1. Install Python 3 (python.org), tick "Add to PATH".
2. Double-click `Start_GUI.bat` (installs pyserial, opens the GUI).
   Or CLI: `py drawbot.py plot file.nc`

## Fusion 360
- Manufacture workspace -> 2D toolpath (2D Contour or Trace) with a dummy flat tool.
- Heights: Clearance/Retract/Feed = 2..5 mm, **Top = 0, Bottom = 0**.
  (Z <= 0 = pen down, Z > 0 = pen up.)
- Post: any Grbl / generic Fanuc-style post, output .nc. Arcs (G2/G3) are fine.
- Work origin (WCS) = bottom-left corner of your paper, X right, Y up.
- Max area: 420 x 297 mm. Out-of-area files are refused.
- Default is Z-based. Spindle M3/M5 as pen: set pen_mode "m3".

## Use
- Carriage at HOME (top-left), paper in place, pen up.
- GUI: Open G-code -> check preview/time -> Plot. Pause/Stop buttons. PRG button on the board also pauses.
- CLI: `py drawbot.py plot file.nc --dry-run` (check only), `--speed 15`, `--origin top-left`,
  `pen up|down`, `motors off`, `ports`. Keys: p = pause/resume, q = stop.
- Settings: `config.json` (created by "Save settings"). Defaults copied from your idraw_conf.py.

## If USB drops mid-plot
Reconnects, reads the board step counter (QS), works out whether the last move ran, continues exactly.
If position can't be proven it lifts the pen and stops ("POSITION LOST") - re-home and restart.
Moves are never blindly re-sent.

## Tested
Simulated board with 3 % lost replies/commands: geometry exact to 0.002 mm, returns home.
`python test_all.py`. NOT yet tested on real hardware - first run with pen UP / slow (`--speed 10`).

## Debug log
Every plot writes `logs/run-<time>.log`: each command sent, raw reply + timing, timeouts, how every
recovery was decided (command lost vs reply lost), and a summary. Send me the newest log if something misbehaves.
GUI: "Open logs folder". Turn off with `"debug_log": false` in config.json.

## GUI (black & gold)
Live toolpath view with a moving head, ETA, Trace frame (pen-up outline of the drawing to check paper placement),
speed sliders, pen test, port picker. Keys: Ctrl+O open, Space pause/resume, Esc stop.

GUI won't open? Python installer -> Modify -> tick "tcl/tk and IDLE". CLI works without it.
Scale: `steps_per_mm` = 100 (measured: 200 drew 2x size). Verify with a ruler on a 100 mm line; if off by factor f, multiply steps_per_mm by f.
