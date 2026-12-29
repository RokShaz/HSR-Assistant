"""Synthetic latency only. Does not capture a screen, run a model, or issue inputs."""
from pathlib import Path
import sys
from time import perf_counter_ns

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from test_device_puzzles import bar, maze
from bot import timed


def bench(name, read, frames):
    times = []
    for i in range(320):
        frame = frames[i % len(frames)]
        start = perf_counter_ns()
        data = read(frame)
        elapsed = perf_counter_ns() - start
        if data is None:
            raise RuntimeError(f"{name} failed to detect frame {i}")
        if i >= 20:
            times.append(elapsed / 1e6)
    p50, p95 = np.percentile(times, [50, 95])
    print(f"{name} (n=300) p50 {p50:.2f} ms   p95 {p95:.2f} ms")


if __name__ == "__main__":
    samples = [bar(x).image for x in range(480, 780, 10)]
    bench("horizontal", timed.gauge, samples)
    bench("vertical", timed.gauge, [frame.transpose(1, 0, 2).copy() for frame in samples])
    bench("single ring", timed.maze, [maze()])
