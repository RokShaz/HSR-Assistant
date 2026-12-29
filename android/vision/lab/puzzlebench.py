"""Runs entirely on the device, with synthetic pixels only."""
import base64
import json
from time import perf_counter_ns
from types import SimpleNamespace

import numpy as np
from bot import timed


def measure(key):
    a = np.zeros((720, 1280, 3), np.uint8)
    if key in ("horizontal", "vertical"):
        a[300:312, 580:710] = [30, 206, 70]
        a[296:317, 510:516] = 255
        if key == "vertical":
            a = a.transpose(1, 0, 2).copy()
        def read():
            return timed.gauge(a)
    else:
        y, x = np.ogrid[:720, :1280]
        for radius in ([180] if key == "ring" else [100, 151, 205]):
            ring = np.abs(np.hypot(x-640, y-360)-radius) < 4
            a[ring & (np.abs(np.arctan2(y-360, x-640)-1.2) > .19)] = [252, 181, 44]
        a[np.hypot(x-600, y-370) < 12] = 245
        view = SimpleNamespace(image=a)
        def read():
            return timed.maze(view, ["順時針", "61%"])
    times = []
    for i in range(110):
        start = perf_counter_ns()
        result = read()
        elapsed = perf_counter_ns() - start
        if not result:
            return key + " unavailable"
        if i >= 10:
            times.append(elapsed/1e6)
    p50, p95 = np.percentile(times, [50, 95])
    return f"{key} n=100 P50={p50:.2f} P95={p95:.2f}ms"


def vision(bridge, flip):
    img = np.zeros((192, 384, 3), np.uint8)
    img[32:160, 32:160] = (245, 45, 40)
    img[32:160, 224:352] = (40, 80, 245)
    if flip:
        img = img[:, ::-1]
    rgb = base64.b64encode(img.tobytes()).decode("ascii")
    start = perf_counter_ns()
    reply = json.loads(str(bridge.puzzleRead(
        'Which side is the red square on? Return only JSON {"side":"left"} or {"side":"right"}.',
        rgb, 384, 192)))
    elapsed = (perf_counter_ns()-start)/1e9
    expected = "right" if flip else "left"
    return f"expected {expected}, got {str(reply)[:60]}, {elapsed:.2f}s"
