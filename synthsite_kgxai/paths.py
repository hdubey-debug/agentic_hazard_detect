"""Centralized, env-overridable filesystem wiring.

Every external absolute path this project depends on lives here so the rest of the
package never hard-codes a location. Override any of them with the matching
environment variable (e.g. ``KGXAI_RZENEMBED_ROOT=/some/other/rzenembed``) — useful
when the sibling projects move or on a different machine.

NOTHING here is written to except this project's own ``artifacts/`` and ``demo/``:
the SynthSite dataset and the MINT kit are read-only inputs. There is no API key and
no ``anthropic`` dependency — detection runs inside Claude Code (Sonnet subagents),
not through the API.
"""

from __future__ import annotations

import os
from pathlib import Path


def _env_path(var: str, default: str) -> Path:
    return Path(os.environ.get(var, default)).expanduser()


# --- this project ---------------------------------------------------------------
PROJECT_ROOT: Path = Path(__file__).resolve().parents[1]
ARTIFACTS_DIR: Path = _env_path("KGXAI_ARTIFACTS_DIR", str(PROJECT_ROOT / "artifacts"))
CONFIG_DIR: Path = PROJECT_ROOT / "configs"
SCHEMAS_DIR: Path = PROJECT_ROOT / "schemas"
KG_SCHEMA_PATH: Path = Path(__file__).resolve().parent / "kg_schema.json"
DEMO_SITE_DIR: Path = PROJECT_ROOT / "demo" / "site"
DEMO_DIST_DIR: Path = PROJECT_ROOT / "demo" / "dist"

# --- sibling: the SynthSite dataset + the eval manifest (read-only) --------------
RZENEMBED_ROOT: Path = _env_path(
    "KGXAI_RZENEMBED_ROOT",
    "/mmfs1/scratch/jacks.local/hdubey/02-video-embeddings/rzenembed",
)
# SynthSite raw data: the source clips + the human safety labels.
SYNTHSITE_DATA: Path = RZENEMBED_ROOT / "synthsite_data"
VIDEO_ROOT: Path = SYNTHSITE_DATA / "videos"
LABELS_CSV: Path = SYNTHSITE_DATA / "synthetic_video_labels.csv"
# Per-clip factual manifest (generator, tier, resolved_label, native fps/res/duration).
MANIFEST_CSV: Path = (
    RZENEMBED_ROOT / "synthsite_videospectra_eval" / "outputs" / "manifest" / "full_manifest.csv"
)

# --- sibling: the MINT brand kit (demo-page template + assets) -------------------
MINT_ROOT: Path = _env_path(
    "KGXAI_MINT_ROOT", "/mmfs1/scratch/jacks.local/hdubey/mint-brand"
)
MINT_DEMO_PAGES: Path = MINT_ROOT / "demo-pages"
MINT_BRAND_DIR: Path = MINT_ROOT / "brand"


def artifact_dir(video_id: str) -> Path:
    return ARTIFACTS_DIR / video_id
