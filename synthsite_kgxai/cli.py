"""kgxai command-line entry point — the deterministic (no-API) pipeline stages.

The one step that is NOT here is the reasoning itself: spawning the Sonnet subagents
and writing ``decision.json`` is done by Claude Code following the README runbook, not
by a script. Everything either side of it is deterministic and lives here:

    select     curate the 12-clip gallery                -> configs/gallery.yaml
    prep       windows + frames for each clip            -> artifacts/<id>/frames/, frames.json
    transcode  small web mp4 for the demo                -> artifacts/<id>/clip.web.mp4
    ── (Claude Code reads frames.json, spawns BLIND Sonnet describers -> reports/window_*.json) ──
    synthesize reports -> comprehensive decision         -> artifacts/<id>/decision.json  (deterministic)
    assemble   decision.json -> validated scene graph    -> artifacts/<id>/graph.json
    validate   re-run the hard gate over graph.json
    build      render the self-contained MINT demo       -> demo/dist/
    all        select -> prep -> transcode -> synthesize -> assemble -> validate -> build
    doctor     check environment + paths (no API key needed)

Run with the harness venv:
    …/rzenembed/rzen_venv/bin/python -m synthsite_kgxai.cli <command>
"""

from __future__ import annotations

import argparse
import shutil
import sys
from typing import List, Optional

from . import config, paths, prep_frames, transcode, validate_kg


def _gallery_videos(only: Optional[str]) -> List[dict]:
    vids = config.gallery_config()["videos"]
    if only:
        vids = [v for v in vids if v["video_id"] == only]
        if not vids:
            sys.exit(f"no gallery video with id {only!r}")
    return vids


def cmd_select(args) -> int:
    from . import select
    return select.main()


def cmd_prep(args) -> int:
    for v in _gallery_videos(args.video):
        out = prep_frames.prep(v["video_id"], v["filename"], v["duration_s"], v["native_fps"])
        print(f"  {v['video_id']}: {out}")
    return 0


def cmd_transcode(args) -> int:
    for v in _gallery_videos(args.video):
        out = transcode.transcode(v["video_id"], v["filename"])
        print(f"  {v['video_id']}: {out} ({out.stat().st_size // 1024} KB)")
    return 0


def cmd_synthesize(args) -> int:
    from . import synthesize_decision
    import json
    for v in _gallery_videos(args.video):
        art = paths.artifact_dir(v["video_id"])
        if not (art / "reports" / "window_1.json").is_file():
            print(f"  SKIP {v['video_id']}: no blind report yet (run the describer step per the README)")
            continue
        dec = synthesize_decision.synthesize(v["video_id"])
        (art / "decision.json").write_text(json.dumps(dec, indent=2))
        print(f"  {v['video_id']}: {len(dec['entities'])} entities, {len(dec['spatial'])} spatial edge(s)")
    return 0


def cmd_assemble(args) -> int:
    from . import assemble_graph
    bad = 0
    for v in _gallery_videos(args.video):
        art = paths.artifact_dir(v["video_id"])
        if not (art / "decision.json").is_file():
            print(f"  SKIP {v['video_id']}: no decision.json yet (run synthesize per the README)")
            continue
        graph = assemble_graph.assemble(v["video_id"])
        (art / "graph.json").write_text(__import__("json").dumps(graph, indent=2))
        viol, warn = validate_kg.validate_graph_dict(graph)
        reading = "hazard" if graph["derived"]["hazard"] else "no hazard"
        print(f"  {'VALID' if not viol else 'INVALID'} {v['video_id']}: reading={reading}, "
              f"{len(viol)} violation(s), {len(warn)} warning(s)")
        bad += bool(viol)
    return 1 if bad else 0


def cmd_validate(args) -> int:
    bad = 0
    for v in _gallery_videos(args.video):
        gpath = paths.artifact_dir(v["video_id"]) / "graph.json"
        if not gpath.is_file():
            print(f"  MISSING {v['video_id']}: {gpath} (run `assemble` first)", file=sys.stderr)
            bad += 1
            continue
        violations, warnings = validate_kg.validate_file(gpath)
        print(f"  {'VALID' if not violations else 'INVALID'} {v['video_id']}: "
              f"{len(violations)} violation(s), {len(warnings)} warning(s)")
        for m in violations:
            print(f"      {m}", file=sys.stderr)
        bad += bool(violations)
    return 1 if bad else 0


def cmd_build(args) -> int:
    from . import render_demo
    out = render_demo.build(run_bundle=not args.no_bundle)
    print(f"demo written to {out}")
    return 0


def cmd_doctor(args) -> int:
    ok = True
    print("paths:")
    for name, p in (("videos", paths.VIDEO_ROOT), ("manifest", paths.MANIFEST_CSV),
                    ("mint kit", paths.MINT_DEMO_PAGES), ("kg_schema", paths.KG_SCHEMA_PATH)):
        exists = p.exists()
        ok &= exists
        print(f"  [{'ok' if exists else 'MISSING'}] {name}: {p}")
    print("tools:")
    for tool in ("ffmpeg", "ffprobe", "node"):
        found = shutil.which(tool)
        ok &= bool(found)
        print(f"  [{'ok' if found else 'MISSING'}] {tool}: {found or '-'}")
    try:
        import cv2
        print(f"  [ok] cv2: {cv2.__version__}")
    except ImportError:
        ok = False
        print("  [MISSING] cv2 (pip install opencv-python-headless)")
    print("no API key required — detection runs inside Claude Code (Sonnet subagents).")
    return 0 if ok else 1


def cmd_all(args) -> int:
    for fn in (cmd_select, cmd_prep, cmd_transcode, cmd_synthesize, cmd_assemble, cmd_validate, cmd_build):
        rc = fn(args)
        if rc:
            return rc
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="kgxai", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn, needs_video in (
        ("select", cmd_select, False), ("prep", cmd_prep, True), ("transcode", cmd_transcode, True),
        ("synthesize", cmd_synthesize, True), ("assemble", cmd_assemble, True),
        ("validate", cmd_validate, True), ("doctor", cmd_doctor, False),
    ):
        p = sub.add_parser(name, help=(fn.__doc__ or name))
        p.set_defaults(func=fn)
        if needs_video:
            p.add_argument("--video", default=None, help="restrict to a single video_id")
    pb = sub.add_parser("build", help="render the demo")
    pb.add_argument("--no-bundle", action="store_true", help="render site/ only; skip build.mjs dist")
    pb.set_defaults(func=cmd_build)
    pa = sub.add_parser("all", help="run the whole deterministic chain")
    pa.add_argument("--video", default=None)
    pa.add_argument("--no-bundle", action="store_true")
    pa.set_defaults(func=cmd_all)
    return ap


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
