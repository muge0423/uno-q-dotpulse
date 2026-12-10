#!/bin/sh
set -eu
ROOT=/home/arduino/ArduinoApps/dotpulse-avatar
IMAGE=ghcr.io/arduino/app-bricks/python-apps-base:0.10.1
router_gid=$(stat -c %g /run/arduino-router.sock)
mode=${1:-status}
case "$mode" in
  test) set -- /ops/probe_mcu.py ;;
  status) set -- -c 'from arduino.app_utils import Bridge; print(Bridge.call("dp_status",timeout=2)); print(Bridge.call("dp_frame",timeout=2))' ;;
  *) exit 2 ;;
esac
exec docker run --rm --pull=never --network none --user 1000:1000 --group-add "$router_gid" \
  --cap-drop=ALL --read-only --security-opt=no-new-privileges \
  --mount type=bind,src=/run/arduino-router.sock,dst=/run/arduino-router.sock,readonly \
  --mount "type=bind,src=$ROOT/ops,dst=/ops,readonly" --entrypoint python3 "$IMAGE" -u -B "$@"

