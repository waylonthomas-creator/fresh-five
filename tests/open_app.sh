#!/bin/sh
# Opens the app on a virtual screen, as a new user without any tools, and checks that it stays open without errors.
export HOME="$(mktemp -d)" GDK_BACKEND=x11 GSK_RENDERER=cairo
log="$HOME/log"
Xvfb :77 -screen 0 1000x900x24 >/dev/null 2>&1 &
screen=$!
sleep 2
DISPLAY=:77 dbus-run-session -- timeout 12 ./fresh-five >"$log" 2>&1
code=$?
kill $screen
cat "$log"
[ $code = 124 ] || { echo "The app closed by itself (exit $code)"; exit 1; }
! grep -E 'Traceback|Tick failed|Error:' "$log"
