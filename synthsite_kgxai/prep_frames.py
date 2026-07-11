#!/usr/bin/env python3
"""Split a clip into agent windows and extract the frames each subagent will read.

This is step 1 of the runbook — pure, deterministic, no API. Given a clip it:

  1. computes ``n_agents`` + contiguous windows via the locked spawn rule
     (``windows.py``);
  2. samples ``FRAMES_PER_WINDOW`` evenly-spaced timestamps inside each window and
     decodes those frames from the *native* video (OpenCV, single pass, read-only);
  3. resizes each to <=640 px long-edge and saves it under
     ``artifacts/<id>/frames/``;
  4. writes ``artifacts/<id>/frames.json`` — the manifest the orchestrator hands to
     the Sonnet subagent(s): per window, the ordered list of ``{frame_id, t_s,
     path}`` so a subagent can ``Read`` each PNG and ground boxes on it.

Frame identity: ``frame_id`` is the native frame index ``round(t_s * native_fps)`` and
``t_s = frame_id / native_fps`` exactly — so a box drawn on a frame maps to a precise
video timestamp (the demo overlay and ``validate_kg`` both rely on this).

Usage:
    python -m synthsite_kgxai.prep_frames <video_id>          # a gallery clip
    python -m synthsite_kgxai.prep_frames /path/to/clip.mp4   # any clip (probed with cv2)
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Dict, List, Optional

import cv2

from . import config, paths, windows


def _resize_long_edge(frame, max_edge: int):
    h, w = frame.shape[:2]
    long_edge = max(h, w)
    if long_edge <= max_edge:
        return frame
    scale = max_edge / float(long_edge)
    return cv2.resize(frame, (int(round(w * scale)), int(round(h * scale))),
                      interpolation=cv2.INTER_AREA)


def _sample_times(t0: float, t1: float, k: int) -> List[float]:
    """``k`` timestamps spanning ``[t0, t1]`` with a small inset off each edge.

    The inset avoids the very first frame (often a fade/black frame) and decoding
    past the last frame, while still covering hazards that start near t0.
    """
    span = t1 - t0
    if k <= 1 or span <= 0:
        return [t0 + span / 2.0]
    m = min(0.15, span * 0.04)
    a, b = t0 + m, t1 - m
    return [a + i * (b - a) / (k - 1) for i in range(k)]


def _plan_windows(duration_s: float, native_fps: float, k: int) -> List[dict]:
    """Build the window plan: for each window, a deduped, ordered frame list."""
    plan: List[dict] = []
    for wi, (t0, t1) in enumerate(windows.windows_for(duration_s), start=1):
        seen = set()
        frames: List[dict] = []
        for t in _sample_times(t0, t1, k):
            fid = int(round(t * native_fps))
            if fid in seen:
                continue
            seen.add(fid)
            frames.append({"frame_id": fid, "t_s": round(fid / native_fps, 4)})
        frames.sort(key=lambda d: d["frame_id"])
        plan.append({"index": wi, "t0": round(t0, 4), "t1": round(t1, 4), "frames": frames})
    return plan


def _probe(video_path: Path) -> Dict[str, float]:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"OpenCV could not open {video_path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
    n = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0
    w = cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0.0
    h = cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0.0
    cap.release()
    if fps <= 0 or n <= 0:
        raise RuntimeError(f"could not probe fps/frame-count from {video_path}")
    return {"native_fps": float(fps), "duration_s": float(n) / float(fps),
            "width": int(w), "height": int(h)}


def prep(video_id: str, filename: str, duration_s: float, native_fps: float,
         out_dir: Optional[Path] = None, frames_per_window: Optional[int] = None,
         max_edge: Optional[int] = None) -> Path:
    """Decode the source once, save each planned frame, write ``frames.json``."""
    k = frames_per_window or config.FRAMES_PER_WINDOW
    max_edge = max_edge or config.FRAME_MAX_EDGE_PX

    video_path = paths.VIDEO_ROOT / filename
    if not video_path.is_file():
        video_path = Path(filename)  # allow an absolute/relative path for non-gallery clips
    if not video_path.is_file():
        raise FileNotFoundError(f"source video missing: {filename}")

    out_dir = out_dir or paths.artifact_dir(video_id)
    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    plan = _plan_windows(duration_s, native_fps, k)

    # Flatten to native-index-sorted targets for a single decode pass.
    targets = []
    for win in plan:
        for fr in win["frames"]:
            targets.append({"win": win["index"], "frame_id": fr["frame_id"], "t_s": fr["t_s"], "ref": fr})
    targets.sort(key=lambda d: d["frame_id"])

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"OpenCV could not open {video_path}")
    try:
        idx, p, last = 0, 0, None
        while p < len(targets):
            ok, frame = cap.read()
            if not ok:
                break
            last = frame
            while p < len(targets) and targets[p]["frame_id"] <= idx:
                _emit(targets[p], frame, frames_dir, out_dir, max_edge)
                p += 1
            idx += 1
        while p < len(targets) and last is not None:  # rounded past the last decoded frame
            _emit(targets[p], last, frames_dir, out_dir, max_edge)
            p += 1
    finally:
        cap.release()

    payload = {
        "video_id": video_id,
        "filename": filename,
        "duration_s": round(duration_s, 4),
        "native_fps": native_fps,
        "n_agents": windows.n_agents_for(duration_s),
        "frames_per_window": k,
        "max_edge_px": max_edge,
        "windows": plan,
    }
    out_path = out_dir / "frames.json"
    out_path.write_text(json.dumps(payload, indent=2))
    return out_path


def _emit(target: dict, frame, frames_dir: Path, out_dir: Path, max_edge: int) -> None:
    resized = _resize_long_edge(frame, max_edge)
    h, w = resized.shape[:2]
    name = f"win{target['win']}_f{target['frame_id']:04d}.png"
    cv2.imwrite(str(frames_dir / name), resized)
    target["ref"]["path"] = str((frames_dir / name).relative_to(out_dir))
    target["ref"]["w"] = w
    target["ref"]["h"] = h


def _gallery_meta(video_id: str) -> Optional[dict]:
    for v in config.gallery_config()["videos"]:
        if v["video_id"] == video_id:
            return v
    return None


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("clip", help="a gallery video_id, or a path to any .mp4")
    ap.add_argument("--frames", type=int, default=None, help="frames per window (default from config)")
    args = ap.parse_args(argv)

    meta = _gallery_meta(args.clip)
    if meta:
        out = prep(meta["video_id"], meta["filename"], meta["duration_s"],
                   meta["native_fps"], frames_per_window=args.frames)
    else:
        path = Path(args.clip)
        if not path.is_file():
            ap.error(f"{args.clip!r} is neither a gallery video_id nor an existing file")
        pr = _probe(path)
        out = prep(path.stem, str(path), pr["duration_s"], pr["native_fps"],
                   frames_per_window=args.frames)

    payload = json.loads(out.read_text())
    n_frames = sum(len(w["frames"]) for w in payload["windows"])
    print(f"wrote {out}")
    print(f"  {payload['video_id']}: {payload['n_agents']} window(s), {n_frames} frame(s) "
          f"@ {payload['native_fps']}fps, {payload['duration_s']}s")
    for w in payload["windows"]:
        ts = ", ".join(f"{fr['t_s']}s" for fr in w["frames"])
        print(f"    window {w['index']} [{w['t0']}–{w['t1']}s]: {ts}")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
