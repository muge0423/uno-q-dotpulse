#!/bin/sh
# Use only for the verified UNO Q core 1.0.0 / current DotPulse deployment.
# On this board the preinstalled arduino-flash script uses a legacy offset.
set -eu
ROOT=/home/arduino/ArduinoApps/dotpulse-avatar
PLATFORM=/home/arduino/.arduino15/packages/arduino/hardware/zephyr/1.0.0
IMAGE="$ROOT/tasks-20261217/build/dotpulse-immediate.elf-zsk.bin"
BACKUP="$ROOT/tasks-20261217/sketch-before.bin"
[ "${1:-}" = "--confirm-dot-pulse-sketch-only" ] || { echo "Explicit sketch-only confirmation required" >&2; exit 2; }
grep -Fqx 'unoq.upload.address=0x08100000' "$PLATFORM/boards.txt"
grep -Fqx 'unoq.upload.maximum_size=786432' "$PLATFORM/boards.txt"
echo "a123ec19de8900c3fc98ae4fd06695169cbd97b87e06bc846c7b5431eccfff39  $BACKUP" | sha256sum -c -
echo "fee07de92393d10155daba56dbf39b6a4e8c0f16381cd1dbec3d479ce66b87e7  $IMAGE" | sha256sum -c -
test "$(stat -c %s "$IMAGE")" -eq 84372
test "$(stat -c %s "$IMAGE")" -le 786432
exec /opt/openocd/bin/openocd -d2 -s /opt/openocd -f openocd_gpiod.cfg \
  -c "gdb port disabled; telnet port disabled; tcl port disabled; reset_config srst_only srst_push_pull; init; reset; halt; flash write_image erase $IMAGE 0x08100000 bin; verify_image $IMAGE 0x08100000 bin; reset run; shutdown"

