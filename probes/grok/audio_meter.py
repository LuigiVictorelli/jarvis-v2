import argparse
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import psutil
from comtypes import CLSCTX_ALL
from pycaw.pycaw import (
    AudioUtilities,
    EDataFlow,
    ERole,
    IAudioMeterInformation,
    IAudioSessionControl2,
    ISimpleAudioVolume,
)


def log(message):
    print(datetime.now().astimezone().isoformat(), message, flush=True)


def peaks(manager, app, known):
    sessions = manager.GetSessionEnumerator()
    grok = (0.0, 0, 0.0, 0)
    other = 0.0
    for i in range(sessions.GetCount()):
        control = sessions.GetSession(i).QueryInterface(IAudioSessionControl2)
        pid = control.GetProcessId()
        peak = control.QueryInterface(IAudioMeterInformation).GetPeakValue()
        if pid and pid not in known:
            try:
                process = psutil.Process(pid)
                if process.name() == app.name() and process.parent() == app:
                    known[pid] = process
                    log(f"child pid={pid} parent={app.pid} exe={process.name()!r}")
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        if pid in known and known[pid].is_running():
            volume = control.QueryInterface(ISimpleAudioVolume)
            grok = max(grok, (peak, pid, volume.GetMasterVolume(), volume.GetMute()))
        else:
            other = max(other, peak)
    return grok, other


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--stop-file", type=Path, required=True)
    args = parser.parse_args()
    app = psutil.Process(args.pid)
    if app.name() != "Grok Bot.exe" or args.stop_file.exists():
        parser.error("Need the Grok Bot PID and an absent stop file")
    known = {app.pid: app}
    devices: Any = AudioUtilities.GetDeviceEnumerator()
    render = EDataFlow.eRender.value, ERole.eMultimedia.value
    raw = devices.GetDefaultAudioEndpoint(*render)
    device = AudioUtilities.CreateDevice(raw)
    if device is None:
        raise RuntimeError("No default render endpoint")
    meter = raw.Activate(IAudioMeterInformation._iid_, CLSCTX_ALL, None).QueryInterface(
        IAudioMeterInformation
    )
    volume = device.EndpointVolume
    manager = device.AudioSessionManager
    log(
        f"ready app={app.pid} exe={app.name()!r} default=render/multimedia "
        f"name={device.FriendlyName!r} id={device.id}"
    )
    samples = active = 0
    last = time.perf_counter()
    deadline = last + 900
    max_gap = next_log = 0
    while True:
        start = time.perf_counter()
        if (
            not app.is_running()
            or devices.GetDefaultAudioEndpoint(*render).GetId() != device.id
        ):
            raise RuntimeError("Grok Bot exited or default output changed")
        (peak, pid, level, muted), other = peaks(manager, app, known)
        output = meter.GetPeakValue()
        master = volume.GetMasterVolumeLevelScalar()
        if volume.GetMute() or not master or (peak and (muted or not level)):
            raise RuntimeError("Muted or silent volume")
        now = time.perf_counter()
        max_gap = max(max_gap, now - last)
        last = now
        samples += 1
        active += peak > 0
        stop = args.stop_file.exists()
        if peak or now >= next_log or stop:
            log(
                f"sample pid={pid} session={peak:.8g} endpoint={output:.8g} "
                f"other={other:.8g} volume={level:.6g} mute={muted} "
                f"master={master:.6g} master_mute=0 n={samples}"
            )
            next_log = now if peak else now + 0.9
        if stop:
            break
        if now >= deadline:
            raise TimeoutError("No stop file after 15 minutes")
        time.sleep(max(0, start + 0.02 - time.perf_counter()))
    log(f"stopped samples={samples} active={active} max_gap_ms={max_gap * 1000:.1f}")


if __name__ == "__main__":
    main()
