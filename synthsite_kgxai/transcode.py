#!/usr/bin/env python3
"""Transcode a demo clip to a small, self-contained web MP4 for the demo page.

The demo embeds each clip as a ``data:`` URI (no external files, plays offline), so we
want it SMALL: H.264 (broad browser support), <=640 px wide, no audio, faststart. The
source SynthSite clips are read-only; the output lands at
``artifacts/<id>/clip.web.mp4``.

Usage:
    python -m synthsite_kgxai.transcode <video_id>     # a gallery clip
    python -m synthsite_kgxai.transcode --all
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path
from typing import List, Optional

from . import config, paths


def transcode(video_id: str, filename: str, crf: int = 30, max_w: int = 640) -> Path:
    src = paths.VIDEO_ROOT / filename
    if not src.is_file():
        raise FileNotFoundError(f"source video missing: {src}")
    out = paths.artifact_dir(video_id) / "clip.web.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error", "-i", str(src),
        "-vf", f"scale='min({max_w},iw)':-2",
        "-an", "-c:v", "libx264", "-profile:v", "main", "-pix_fmt", "yuv420p",
        "-crf", str(crf), "-preset", "slow", "-movflags", "+faststart",
        str(out),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed for {video_id}:\n{proc.stderr}")
    return out


def _gallery() -> List[dict]:
    return config.gallery_config()["videos"]


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video_id", nargs="?", help="a gallery video_id")
    ap.add_argument("--all", action="store_true", help="transcode every gallery clip")
    ap.add_argument("--crf", type=int, default=30)
    args = ap.parse_args(argv)

    if args.all:
        targets = _gallery()
    elif args.video_id:
        targets = [v for v in _gallery() if v["video_id"] == args.video_id]
        if not targets:
            ap.error(f"no gallery video with id {args.video_id!r}")
    else:
        ap.error("give a video_id or --all")

    for v in targets:
        out = transcode(v["video_id"], v["filename"], crf=args.crf)
        kb = out.stat().st_size / 1024
        print(f"  {v['video_id']:16s} -> {out.name}  ({kb:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
