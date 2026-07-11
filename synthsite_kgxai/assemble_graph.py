#!/usr/bin/env python3
"""Turn the CEO's comprehensive ``decision.json`` into the validated scene graph ``graph.json``.

This is the step that makes the graph and the reasoning ONE thing. The CEO writes the
scene it read from the frames (local ids, per-frame boxes, geometric relations) with NO
interpretation. This script does NO new judgement — it is a deterministic transform
(Rule 7: code answers what code can):

  * assigns stable graph ids (scene-1 → S1, worker-1 → E1, ev-1 → EV1, sp-1 → SP1 …),
  * rewires every reference through that id map,
  * fills structural defaults (an entity's first/last time from its own boxes),
  * stamps provenance and copies the gallery/frames facts,
  * and finally READS the hazard out of the finished topology with ``derive_reading`` and
    stores it, purely derived, under ``derived``.

Because ``derived`` is a pure function of the assembled graph, a passing ``validate_kg``
(which re-runs the same predicate, I8) is a proof of faithfulness, not a second opinion.

Input contract (``artifacts/<id>/decision.json``) — see ``schemas/decision.schema.json``.
Usage:
    python -m synthsite_kgxai.assemble_graph <video_id> [--strict]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional

from . import config, derive_reading, paths, validate_kg

SUBAGENT_PROV = "Claude Sonnet 5 (frame reading)"
CEO_PROV = "Claude Opus 4.8 (CEO synthesis)"
DEFAULT_CONF = 0.7


class AssemblyError(RuntimeError):
    """A dangling reference or structural problem in decision.json (fail loud)."""


def _require(cond: bool, msg: str) -> None:
    if not cond:
        raise AssemblyError(msg)


def _gallery_meta(video_id: str) -> Optional[dict]:
    for v in config.gallery_config()["videos"]:
        if v["video_id"] == video_id:
            return v
    return None


def _regions_out(raw: List[dict]) -> List[dict]:
    out = []
    for r in raw:
        node = {"frame_id": int(r["frame_id"]), "t_s": round(float(r["t_s"]), 4), "bbox": list(r["bbox"])}
        if r.get("note"):
            node["note"] = r["note"]
        out.append(node)
    return out


def assemble(video_id: str) -> dict:
    art = paths.artifact_dir(video_id)
    dec_path = art / "decision.json"
    frames_path = art / "frames.json"
    _require(dec_path.is_file(), f"{dec_path} missing — the CEO must write decision.json first")
    _require(frames_path.is_file(), f"{frames_path} missing — run prep_frames first")

    dec = json.loads(dec_path.read_text())
    frames = json.loads(frames_path.read_text())
    meta = _gallery_meta(video_id) or {}
    duration = round(float(frames["duration_s"]), 4)

    scenes = dec.get("scenes", [])
    entities = dec.get("entities", [])
    events = dec.get("events", [])
    spatial = dec.get("spatial", [])
    causal = dec.get("causal", [])
    possession = dec.get("possession", [])

    # ── id maps (stable, list order) ──────────────────────────────────────────
    S = {s["local_id"]: f"S{i}" for i, s in enumerate(scenes, 1)}
    E = {e["local_id"]: f"E{i}" for i, e in enumerate(entities, 1)}
    EV = {v["local_id"]: f"EV{i}" for i, v in enumerate(events, 1)}
    SP = {s["local_id"]: f"SP{i}" for i, s in enumerate(spatial, 1)}
    C = {c["local_id"]: f"C{i}" for i, c in enumerate(causal, 1)}
    P = {p["local_id"]: f"P{i}" for i, p in enumerate(possession, 1)}

    n_windows = frames.get("n_agents", 1)
    all_windows = list(range(1, n_windows + 1))

    def scene_refs(local_ids) -> List[str]:
        out = []
        for s in local_ids or []:
            _require(s in S, f"reference to unknown scene {s!r}")
            out.append(S[s])
        return out

    # ── scenes ──────────────────────────────────────────────────────────────
    out_scenes: List[dict] = []
    for s in scenes:
        out_scenes.append({
            "id": S[s["local_id"]], "label": s["label"],
            "visible_cues": s.get("visible_cues", ""), "time_range_s": s["time_range"],
            "provenance": {"asserted_by": s.get("asserted_by", SUBAGENT_PROV), "source_windows": all_windows},
        })

    # ── entities (regions nested; first/last derived from boxes if absent) ────
    out_entities: List[dict] = []
    for e in entities:
        regs = _regions_out(e["regions"])
        ts = [r["t_s"] for r in regs]
        out_entities.append({
            "id": E[e["local_id"]], "kind": e["kind"], "canonical_label": e["canonical_label"],
            "visible_attributes": e.get("visible_attributes", ""), "state": e.get("state", ""),
            "first_s": round(float(e.get("first_s", min(ts))), 4),
            "last_s": round(float(e.get("last_s", max(ts))), 4),
            "scene_ids": scene_refs(e.get("scenes", [])),
            "confidence": round(float(e.get("confidence", DEFAULT_CONF)), 3),
            "regions": regs,
            "provenance": {"asserted_by": e.get("asserted_by", SUBAGENT_PROV), "source_windows": all_windows},
        })

    # ── events ────────────────────────────────────────────────────────────────
    out_events: List[dict] = []
    for ev in events:
        for p in ev.get("participants", []):
            _require(p["entity"] in E, f"event {ev['local_id']} references unknown entity {p['entity']!r}")
        out_events.append({
            "id": EV[ev["local_id"]], "label": ev.get("label", ev["summary"][:40]), "summary": ev["summary"],
            "participants": [{"entity_id": E[p["entity"]], "role": p["role"]} for p in ev.get("participants", [])],
            "time_range_s": ev["time_range"], "scene_ids": scene_refs(ev.get("scenes", [])),
            "provenance": {"asserted_by": CEO_PROV, "source_windows": all_windows},
        })

    # ── spatial relations (geometric only) ─────────────────────────────────────
    out_spatial: List[dict] = []
    for s in spatial:
        for role in ("subject", "object"):
            _require(s[role] in E, f"spatial {s['local_id']} {role} unknown entity {s[role]!r}")
        node = {"id": SP[s["local_id"]], "subject": E[s["subject"]], "object": E[s["object"]],
                "relation": s["relation"], "time_range_s": s["time_range"],
                "provenance": {"asserted_by": CEO_PROV, "source_windows": all_windows}}
        if s.get("frame_id") is not None:
            node["frame_id"] = int(s["frame_id"])
        if s.get("note"):
            node["note"] = s["note"]
        if s.get("confidence") is not None:
            node["confidence"] = round(float(s["confidence"]), 3)
        out_spatial.append(node)

    # ── causal relations ────────────────────────────────────────────────────────
    out_causal: List[dict] = []
    for c in causal:
        for role in ("cause", "effect"):
            _require(c[role] in EV, f"causal {c['local_id']} {role} unknown event {c[role]!r}")
        out_causal.append({
            "id": C[c["local_id"]], "cause": EV[c["cause"]], "effect": EV[c["effect"]], "type": c["type"],
            "evidence": c["evidence"], "counterfactual": c["counterfactual"],
            "provenance": {"asserted_by": CEO_PROV, "source_windows": all_windows},
        })

    # ── possession relations ────────────────────────────────────────────────────
    out_possession: List[dict] = []
    for p in possession:
        for role in ("controller", "controlled"):
            _require(p[role] in E, f"possession {p['local_id']} {role} unknown entity {p[role]!r}")
        node = {"id": P[p["local_id"]], "controller": E[p["controller"]], "controlled": E[p["controlled"]],
                "type": p["type"], "time_range_s": p.get("time_range", [0.0, duration]),
                "provenance": {"asserted_by": CEO_PROV, "source_windows": all_windows}}
        if p.get("description"):
            node["description"] = p["description"]
        out_possession.append(node)

    graph = {
        "schema_version": "3.0",
        "video_id": video_id,
        "generator": meta.get("generator", video_id.split("_")[0]),
        "label": meta.get("label", "safe"),
        "duration_s": duration,
        "native_fps": float(frames["native_fps"]),
        "n_agents": n_windows,
        "nodes": {"scenes": out_scenes, "entities": out_entities, "events": out_events},
        "relations": {"spatial": out_spatial, "causal": out_causal, "possession": out_possession},
        "meta": {"assembled_from": "decision.json", "refutation": dec.get("refutation")},
    }
    if meta.get("tier"):
        graph["tier"] = int(meta["tier"])

    # The reading is computed LAST, from the finished graph — never hand-authored.
    graph["derived"] = derive_reading.derive_reading(graph)
    return graph


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video_id")
    ap.add_argument("--strict", action="store_true", help="exit non-zero if the assembled graph is invalid")
    args = ap.parse_args(argv)

    try:
        graph = assemble(args.video_id)
    except AssemblyError as e:
        print(f"ASSEMBLY FAILED for {args.video_id}: {e}", file=sys.stderr)
        return 2

    out = paths.artifact_dir(args.video_id) / "graph.json"
    out.write_text(json.dumps(graph, indent=2))
    violations, warnings = validate_kg.validate_graph_dict(graph)
    schema = json.loads(paths.KG_SCHEMA_PATH.read_text())
    violations = validate_kg.check_schema(graph, schema) + violations

    d = graph["derived"]
    print(f"wrote {out}  (reading: {'HAZARD' if d['hazard'] else 'no hazard'} @ conf {d['confidence']}, "
          f"{len(graph['nodes']['entities'])} entities, {len(graph['relations']['spatial'])} spatial edge(s))")
    for wm in warnings:
        print(f"  WARN {wm}", file=sys.stderr)
    if violations:
        print(f"INVALID: {out} — {len(violations)} violation(s)", file=sys.stderr)
        for vm in violations:
            print(f"  {vm}", file=sys.stderr)
        return 1 if args.strict else 0
    print(f"VALID: {out} ({len(warnings)} warning(s))")
    return 0


if __name__ == "__main__":
    sys.exit(main())
