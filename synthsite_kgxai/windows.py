"""Agent-count math + timeline windows — the one place the spawn rule lives.

The rule (locked in planning): one Sonnet subagent comfortably reads ~20 s of video;
every extra ~10 s adds one more agent. So

    n_agents = max(1, ceil((duration_s - 10) / 10))

    <=20 s -> 1 agent      <=30 s -> 2      <=40 s -> 3   ...

The timeline is then split into ``n_agents`` equal, contiguous windows (each <=20 s),
one per agent. SynthSite clips are all <=10 s, so this is always a single agent /
single window — but the same runbook scales to longer videos unchanged.

Pure arithmetic, no OpenCV/ffmpeg import, so it stays trivially unit-testable and
cheap to import from ``select`` (which only needs the count).
"""

from __future__ import annotations

import math
from typing import List, Tuple


def n_agents_for(duration_s: float) -> int:
    """How many subagents to spawn for a clip of this length (>=1)."""
    return max(1, math.ceil((duration_s - 10.0) / 10.0))


def windows_for(duration_s: float) -> List[Tuple[float, float]]:
    """Split ``[0, duration_s]`` into ``n_agents_for`` equal contiguous windows.

    Returns a list of ``(t0, t1)`` second pairs. The last window ends exactly at
    ``duration_s`` (no rounding drift past the end).
    """
    n = n_agents_for(duration_s)
    step = duration_s / n
    out: List[Tuple[float, float]] = []
    for i in range(n):
        t0 = i * step
        t1 = duration_s if i == n - 1 else (i + 1) * step
        out.append((round(t0, 4), round(t1, 4)))
    return out
