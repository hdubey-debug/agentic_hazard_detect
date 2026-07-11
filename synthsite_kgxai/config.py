"""Load the demo-gallery config, and expose the frame-extraction budget.

The old three-XAI-layer config (concept probes, agent roster) is gone: detection is
now Claude's own reasoning over frames, so there are no probe prompts and no API
model roster to load. What remains is the curated gallery (which clips the demo
shows) plus a couple of frame-sampling constants used by ``prep_frames``.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

from . import paths

# Frame budget handed to each subagent window. ~9 evenly-spaced frames comfortably
# covers a <=20 s window without flooding the subagent's context; 640 px long-edge is
# plenty for a Sonnet vision read and keeps the base64 blocks small.
FRAMES_PER_WINDOW: int = 9
FRAME_MAX_EDGE_PX: int = 640


def _load_yaml(path: Path) -> dict:
    with open(path) as f:
        return yaml.safe_load(f)


@lru_cache(maxsize=1)
def gallery_config() -> dict:
    """The curated demo gallery. Produced by `select`; read everywhere else."""
    path = paths.CONFIG_DIR / "gallery.yaml"
    if not path.is_file():
        raise FileNotFoundError(
            f"{path} not found — run `python -m synthsite_kgxai.select` to build the gallery."
        )
    return _load_yaml(path)
