#!/bin/sh
set -eu
ROOT=/home/arduino/ArduinoApps/dotpulse-avatar
IMAGE=ghcr.io/arduino/app-bricks/python-apps-base:0.10.1
[ -f "$ROOT/board/unoq_avatar_daemon.py" ] || exit 1
router_gid=$(stat -c %g /run/arduino-router.sock)
red=$(readlink -f /sys/class/leds/unoq:user-red1)
green=$(readlink -f /sys/class/leds/unoq:user-green1)
blue=$(readlink -f /sys/class/leds/unoq:user-blue1)
led_gid=$(stat -c %g "$red/brightness")
exec docker run -d --pull=never --name dotpulse-avatar --label org.dotpulse.project=dotpulse-avatar --network host \
  --user 1000:1000 --group-add "$router_gid" --group-add "$led_gid" --cap-drop=ALL --read-only --security-opt=no-new-privileges \
  --mount "type=bind,src=$ROOT/board,dst=/app,readonly" \
  --mount "type=bind,src=$ROOT/data,dst=/data" \
  --mount type=bind,src=/run/arduino-router.sock,dst=/run/arduino-router.sock,readonly \
  --mount "type=bind,src=$red,dst=/run/dotpulse-leds/unoq:user-red1" \
  --mount "type=bind,src=$green,dst=/run/dotpulse-leds/unoq:user-green1" \
  --mount "type=bind,src=$blue,dst=/run/dotpulse-leds/unoq:user-blue1" \
  --entrypoint python3 "$IMAGE" -u -B /app/unoq_avatar_daemon.py --db /data/dotpulse.sqlite3 --led-root /run/dotpulse-leds --port 8769

