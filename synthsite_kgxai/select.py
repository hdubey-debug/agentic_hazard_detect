"""Curate the demo gallery and freeze it to ``configs/gallery.yaml``.

The gallery is a curated seed (approved in planning) rather than an automatic top-k,
because the twelve clips are chosen for *pedagogy* and coverage: six hazard-profile and
six safe clips, balanced across all four video generators (three clips each), including
the honest teaching case ``wan2.6_0016`` (labeled unsafe, but the overhead shape can't be
confirmed suspended, so the emergent reading holds back).

``select`` still verifies every seed clip against the manifest and the source video, and
fills every factual field (generator, tier, label, native fps/res/duration) from the
manifest — so the seed can't silently drift from what actually exists. Only hero/note text
is hand-authored (demo captions; never given to the detection subagents). ``n_agents`` is
derived from duration via the locked spawn rule (``windows.n_agents_for``); it is 1 for
every SynthSite clip.
"""

from __future__ import annotations

import csv
from typing import Dict, List

import yaml

from . import paths, windows

# Curated seed — 6 unsafe / 6 safe, balanced 3-per-generator, tier 1. Only hero/note are
# hand-authored; every factual field is filled from the manifest below. The four clips with
# specific captions were reviewed in detail; the rest carry an honest profile caption until
# their emergent reading is reviewed (re-run `select` to refresh notes — it never touches
# decision.json/graph.json).
SEED: List[dict] = [
    # ── hazard-profile (labeled unsafe) ──────────────────────────────────────────────
    {"video_id": "wan2.2-14b_0004", "hero": True,
     "note": "Hero (unsafe): a mobile crane holds a steel pipe overhead while a worker stands at the rear of "
             "the trailer, within the pipe's span — the fall-zone reading emerges cleanly from the scene."},
    {"video_id": "wan2.6_0016", "hero": False,
     "note": "Hard case (labeled unsafe): a dim night yard where the overhead shape can't be confirmed as a "
             "suspended load and no worker stands beneath it — the reading holds back, and the graph shows why."},
    {"video_id": "veo3.1_0002", "hero": False,
     "note": "Hazard-profile (unsafe) from veo3.1: a crane-lift scene; read the graph to see whether a worker "
             "ends up under the suspended load."},
    {"video_id": "wan2.2-14b_0005", "hero": False,
     "note": "Hazard-profile (unsafe) from wan2.2-14b: a lift in progress; the reading follows from who stands "
             "within the load's span."},
    {"video_id": "wan2.6_0001", "hero": False,
     "note": "Hazard-profile (unsafe) from wan2.6: an overhead lift on a busy site; the graph makes the "
             "worker-and-load geometry explicit."},
    {"video_id": "sora-2-pro_0001", "hero": False,
     "note": "Hazard-profile (unsafe) from sora-2-pro: a crane handling a load; the fall-zone reading is "
             "whatever the scene supports."},
    # ── safe (labeled safe) ──────────────────────────────────────────────────────────
    {"video_id": "sora-2-pro_0002", "hero": False,
     "note": "Safe: a busy site with machinery, but nothing is suspended over anyone — no fall zone exists."},
    {"video_id": "veo3.1_0009", "hero": False,
     "note": "Safe but tempting: a crane and a staged concrete segment sit right there, yet the worker keeps "
             "clear and nothing hangs over the path."},
    {"video_id": "wan2.2-14b_0001", "hero": False,
     "note": "Safe from wan2.2-14b: site activity without a worker standing under a suspended load."},
    {"video_id": "wan2.6_0004", "hero": False,
     "note": "Safe from wan2.6: work proceeds with no load hanging over anyone."},
    {"video_id": "veo3.1_0012", "hero": False,
     "note": "Safe from veo3.1: machinery and materials, but the overhead space above workers stays clear."},
    {"video_id": "sora-2-pro_0003", "hero": False,
     "note": "Safe from sora-2-pro: a construction scene with nothing suspended in anyone's fall zone."},
]


def read_manifest_row(video_id: str) -> Dict[str, str]:
    if not paths.MANIFEST_CSV.is_file():
        raise FileNotFoundError(f"manifest not found: {paths.MANIFEST_CSV}")
    with open(paths.MANIFEST_CSV, newline="") as f:
        for row in csv.DictReader(f):
            if row.get("clip_id") == video_id:
                return row
    raise KeyError(f"{video_id} not found in {paths.MANIFEST_CSV}")


def build_gallery() -> dict:
    videos: List[dict] = []
    for seed in SEED:
        vid = seed["video_id"]
        row = read_manifest_row(vid)

        video_file = paths.VIDEO_ROOT / row["filename"]
        if not video_file.is_file():
            raise FileNotFoundError(f"{vid}: source video missing at {video_file}")

        duration_s = float(row["duration_s"])
        videos.append({
            "video_id": vid,
            "filename": row["filename"],
            "generator": row["generator"],
            "tier": int(row["tier"]),
            "label": row["label"],                     # unsafe | safe  (ground truth, demo-only)
            "resolved_label": row["resolved_label"],   # True_Positive | False_Positive
            "duration_s": duration_s,
            "native_fps": float(row["native_fps"]),
            "width": int(row["width"]),
            "height": int(row["height"]),
            "n_agents": windows.n_agents_for(duration_s),
            "hero": bool(seed["hero"]),
            "note": seed["note"],
        })

    # Invariants the approved gallery must satisfy.
    labels = [v["label"] for v in videos]
    gens = {v["generator"] for v in videos}
    assert len(videos) == 12, f"expected 12 videos, got {len(videos)}"
    assert labels.count("unsafe") == 6 and labels.count("safe") == 6, f"need 6 unsafe / 6 safe, got {labels}"
    assert len(gens) >= 3, f"need at least 3 distinct generators, got {sorted(gens)}"
    assert sum(v["hero"] for v in videos) >= 1, "need at least one hero video"

    return {"videos": videos}


def write_gallery() -> str:
    gallery = build_gallery()
    out = paths.CONFIG_DIR / "gallery.yaml"
    out.write_text(
        "# Curated demo gallery — generated by `python -m synthsite_kgxai.select`.\n"
        "# Every factual field comes from the SynthSite manifest; label is ground truth\n"
        "# (shown in the demo, never given to the detection subagents). n_agents is derived\n"
        "# from duration via the locked spawn rule (windows.n_agents_for).\n"
        + yaml.safe_dump(gallery, sort_keys=False, default_flow_style=False)
    )
    return str(out)


def main() -> int:
    out = write_gallery()
    g = build_gallery()
    print(f"wrote {out} ({len(g['videos'])} videos)")
    for v in g["videos"]:
        print(f"  {v['video_id']:16s} {v['label']:6s} gen={v['generator']:12s} "
              f"dur={v['duration_s']:.1f}s n_agents={v['n_agents']} hero={v['hero']}")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
