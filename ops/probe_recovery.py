import json
import subprocess
import time
from urllib.request import urlopen

def run(*cmd):
    return subprocess.check_output(cmd,text=True,timeout=12).strip()
def status():
    with urlopen("http://127.0.0.1:8769/v1/status",timeout=2) as r:
        return json.load(r)
before=status()
assert before["connected"] and before["mcu"]["state"]=="custom"
run("docker","pause","dotpulse-avatar")
try:
    time.sleep(4.15)
    raw=run("sh","/home/arduino/ArduinoApps/dotpulse-avatar/ops/rpc_probe.sh","status").splitlines()
    no_link=list(map(int,raw[0].split(",")))
    assert no_link[2] == 7 and no_link[4] == before["mcu"]["watchdog_trips"]+1, (before,raw)
finally:
    run("docker","unpause","dotpulse-avatar")
t=time.monotonic()
while time.monotonic()-t<10:
    try:
        after=status()
        if after["connected"] and after["mcu"]["state"]=="custom" and after["recoveries"]>before["recoveries"] and after["mcu"]["watchdog_trips"]==no_link[4]:
            print(json.dumps({"before":before,"while_paused":{"status":no_link,"matrix_max":max(map(int,raw[1]))},"after":after,"after_unpause_to_confirmed_ms":round((time.monotonic()-t)*1000,2)},separators=(",",":")))
            break
    except (OSError, TimeoutError):
        pass
    time.sleep(.055)
else:
    raise TimeoutError("Daemon did not recover automatically")
