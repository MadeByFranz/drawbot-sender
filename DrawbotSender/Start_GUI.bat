@echo off
cd /d "%~dp0"
py -3 -m pip install -q pyserial
py -3 gui.py
