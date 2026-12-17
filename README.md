# Drawbot Sender

Python 3 sender for EBB-board pen plotters (EiBot / EBB protocol). Takes G-code from Fusion 360 and draws it with the pen.

## Quick start

1. Install Python 3 from python.org and tick **Add to PATH**.
2. Double-click `Start_GUI.bat`. It installs pyserial and opens the GUI.
3. Put the carriage at HOME (top-left), paper in place, pen up.
4. Open G-code, check the preview and time, then press **Start plot**.

CLI alternative: `py drawbot.py plot file.nc` (add `--dry-run` to check only).

## Fusion 360 settings

- 2D Contour or Trace toolpath, with a dummy flat tool.
- Heights: Top = 0, Bottom = 0. Clearance, Retract and Feed = 2 to 5 mm.
- Post: any Grbl or generic Fanuc-style post, output `.nc`.
- Work origin = bottom-left corner of the paper (X right, Y up).
- Maximum area: 420 x 297 mm. Files outside it are refused.

## Keys

- GUI: Ctrl+O open, Space pause/resume, Esc stop.
- CLI: p pause/resume, q stop.

## Settings

`config.json` is created by **Save settings**. Set `"debug_log": false` to turn off the debug log.

## Debug log

Each plot writes `logs/run-<time>.log` with every command, its reply, timeouts and recovery decisions. Send the newest log if something goes wrong.

## USB dropouts

The sender reconnects and reads the board's step counter to work out whether the last move ran, then carries on. If it cannot prove the position, it lifts the pen and stops with "POSITION LOST". Re-home and restart.

## Scale

`steps_per_mm` is 100. Check with a ruler on a 100 mm line. If it is off by a factor f, multiply `steps_per_mm` by f.

## Tests

`python test_all.py` runs against a simulated board. Not yet verified on the real plotter, so start with a slow speed (`--speed 10`) and the pen up.
