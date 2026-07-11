#!/usr/bin/env python3
"""SynthSite scene-graph validator — schema gate + semantic invariants.

Exit 0 iff a graph passes ``kg_schema.json`` (structure) AND all hard invariants
(I1–I9). Warnings never fail. The point of the hard gate is FAITHFULNESS: the graph must
be a grounded, self-consistent scene, and its emergent reading (``derived``) must be
exactly what the documented predicate reads out of that scene — never a danger asserted
by hand, and never a qualifying subgraph silently ignored.

Hard invariants
  I1  ids unique within each collection (scenes/entities/events/spatial/causal/possession).
  I2  every cross-reference resolves (entity.scene_ids; event participants + scenes;
      spatial subject/object; causal cause/effect; possession controller/controlled;
      derived.trigger worker/load/spatial_id).
  I3  every time range is ordered (t0<=t1) and within [0, duration].
  I4  grounding: every entity has >=1 region and >=1 scene; every bbox is ordered
      (x1<x2,y1<y2) in [0,1]; every region t_s ~= frame_id/native_fps and <= duration.
  I5  causal links form a DAG and each carries non-empty evidence + counterfactual.
  I6  provenance.asserted_by non-empty on every scene/entity/event/relation.
  I7  self-containment: no analysis jargon (bbox/cosine/pixel/iou/softmax) in any
      human-facing string (it would betray the machinery instead of describing the scene).
  I8  emergence consistency (the faithfulness gate): re-run derive_reading(graph) and
      assert the stored ``derived`` equals it, and that ground_truth_label == label. Since
      the reading is a pure function of the graph, verdict<->graph consistency is automatic.
  I9  no silent suppression: a qualifying subgraph (worker under a suspended load, in time)
      exists  <=>  derived.hazard is true. The danger can neither be invented nor hidden.

Warnings (never fail)
  W1  derived.hazard disagrees with the ground-truth label (the honest teaching case).
  W2  an entity takes part in no event and no relation (scene texture, not a defect).
  W3  soft location jargon (clip/frame/camera/window) leaked into human-facing text.

Usage:
    python -m synthsite_kgxai.validate_kg artifacts/<id>/graph.json [--schema PATH] [--skip-schema]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import derive_reading, paths

HARD_JARGON = re.compile(r"\b(bbox|cosine|pixel|iou|softmax)\b", re.IGNORECASE)
SOFT_JARGON = re.compile(r"\b(clip|frame|camera|window)\b", re.IGNORECASE)
TOL_T = 0.15    # seconds of slack for region timing / duration bounds
LABEL_TO_HAZARD = {"unsafe": True, "safe": False}


def _fail(v: List[str], code: str, msg: str) -> None:
    v.append(f"[{code}] {msg}")


def _range_ok(rng, duration: float) -> bool:
    return (isinstance(rng, list) and len(rng) == 2 and rng[0] <= rng[1] + 1e-9
            and rng[0] >= -TOL_T and rng[1] <= duration + TOL_T)


def _has_cycle(adj: Dict[str, List[str]]) -> bool:
    WHITE, GREY, BLACK = 0, 1, 2
    color: Dict[str, int] = {}

    def visit(u: str) -> bool:
        color[u] = GREY
        for w in adj.get(u, []):
            c = color.get(w, WHITE)
            if c == GREY or (c == WHITE and visit(w)):
                return True
        color[u] = BLACK
        return False

    return any(color.get(n, WHITE) == WHITE and visit(n) for n in list(adj))


def validate_graph_dict(graph: dict) -> Tuple[List[str], List[str]]:
    """Return (violations, warnings) for a schema-valid graph dict."""
    v: List[str] = []
    w: List[str] = []

    nodes = graph.get("nodes", {})
    rels = graph.get("relations", {})
    scenes = nodes.get("scenes", [])
    entities = nodes.get("entities", [])
    events = nodes.get("events", [])
    spatial = rels.get("spatial", [])
    causal = rels.get("causal", [])
    possession = rels.get("possession", [])
    derived = graph.get("derived", {})

    duration = float(graph.get("duration_s", 0.0))
    native_fps = float(graph.get("native_fps", 1.0)) or 1.0

    scene_ids = {s["id"] for s in scenes}
    ent_ids = {e["id"] for e in entities}
    ev_ids = {e["id"] for e in events}
    sp_ids = {s["id"] for s in spatial}
    ent_by_id = {e["id"]: e for e in entities}

    # ---- I1: unique ids within each collection --------------------------------
    for name, coll in (("scenes", scenes), ("entities", entities), ("events", events),
                       ("spatial", spatial), ("causal", causal), ("possession", possession)):
        seen = set()
        for item in coll:
            iid = item.get("id")
            if iid in seen:
                _fail(v, "I1", f"duplicate id {iid} in {name}")
            seen.add(iid)

    # ---- I2: referential integrity --------------------------------------------
    for e in entities:
        for sid in e.get("scene_ids", []):
            if sid not in scene_ids:
                _fail(v, "I2", f"entity {e['id']} references unknown scene {sid}")
    for ev in events:
        for p in ev.get("participants", []):
            if p["entity_id"] not in ent_ids:
                _fail(v, "I2", f"event {ev['id']} participant unknown entity {p['entity_id']}")
        for sid in ev.get("scene_ids", []):
            if sid not in scene_ids:
                _fail(v, "I2", f"event {ev['id']} references unknown scene {sid}")
    for s in spatial:
        for role in ("subject", "object"):
            if s[role] not in ent_ids:
                _fail(v, "I2", f"spatial {s['id']} {role} unknown entity {s[role]}")
    for c in causal:
        for role in ("cause", "effect"):
            if c[role] not in ev_ids:
                _fail(v, "I2", f"causal {c['id']} {role} unknown event {c[role]}")
    for p in possession:
        for role in ("controller", "controlled"):
            if p[role] not in ent_ids:
                _fail(v, "I2", f"possession {p['id']} {role} unknown entity {p[role]}")
    trig = derived.get("trigger")
    if trig:
        if trig["worker"] not in ent_ids:
            _fail(v, "I2", f"derived.trigger worker {trig['worker']} unknown entity")
        if trig["load"] not in ent_ids:
            _fail(v, "I2", f"derived.trigger load {trig['load']} unknown entity")
        if trig["spatial_id"] not in sp_ids:
            _fail(v, "I2", f"derived.trigger spatial_id {trig['spatial_id']} unknown spatial edge")

    # ---- I3: time ranges ordered + within bounds ------------------------------
    for s in scenes:
        if not _range_ok(s.get("time_range_s"), duration):
            _fail(v, "I3", f"scene {s['id']} time_range_s out of order/bounds: {s.get('time_range_s')}")
    for ev in events:
        if not _range_ok(ev.get("time_range_s"), duration):
            _fail(v, "I3", f"event {ev['id']} time_range_s out of order/bounds: {ev.get('time_range_s')}")
    for s in spatial:
        if not _range_ok(s.get("time_range_s"), duration):
            _fail(v, "I3", f"spatial {s['id']} time_range_s out of order/bounds: {s.get('time_range_s')}")
    for p in possession:
        if not _range_ok(p.get("time_range_s"), duration):
            _fail(v, "I3", f"possession {p['id']} time_range_s out of order/bounds: {p.get('time_range_s')}")
    if trig and not _range_ok(trig.get("when"), duration):
        _fail(v, "I3", f"derived.trigger when out of order/bounds: {trig.get('when')}")

    # ---- I4: grounding ---------------------------------------------------------
    for e in entities:
        if not e.get("regions"):
            _fail(v, "I4", f"entity {e['id']} has no grounding region")
        if not e.get("scene_ids"):
            _fail(v, "I4", f"entity {e['id']} belongs to no scene")
        if e.get("first_s", 0) > e.get("last_s", 0) + 1e-9:
            _fail(v, "I4", f"entity {e['id']} first_s>last_s ({e.get('first_s')}>{e.get('last_s')})")
        for r in e.get("regions", []):
            x1, y1, x2, y2 = r["bbox"]
            if not (x1 < x2 and y1 < y2):
                _fail(v, "I4", f"entity {e['id']} bbox not ordered (x1<x2,y1<y2): {r['bbox']}")
            if r["t_s"] > duration + TOL_T:
                _fail(v, "I4", f"entity {e['id']} region t_s {r['t_s']} exceeds duration {duration}")
            expect = r["frame_id"] / native_fps
            if abs(expect - r["t_s"]) > TOL_T:
                _fail(v, "I4", f"entity {e['id']} region t_s {r['t_s']} != frame_id/native_fps {expect:.3f}")

    # ---- I5: causal DAG + evidence/counterfactual -----------------------------
    adj: Dict[str, List[str]] = {}
    for c in causal:
        if c["cause"] == c["effect"]:
            _fail(v, "I5", f"causal {c['id']} is a self-loop ({c['cause']})")
        adj.setdefault(c["cause"], []).append(c["effect"])
        if not (c.get("evidence") or "").strip():
            _fail(v, "I5", f"causal {c['id']} has empty evidence")
        if not (c.get("counterfactual") or "").strip():
            _fail(v, "I5", f"causal {c['id']} has empty counterfactual")
    if _has_cycle(adj):
        _fail(v, "I5", "causal links contain a cycle (not a DAG)")

    # ---- I6: provenance --------------------------------------------------------
    for name, coll in (("scene", scenes), ("entity", entities), ("event", events),
                       ("spatial", spatial), ("causal", causal), ("possession", possession)):
        for item in coll:
            if not (item.get("provenance", {}).get("asserted_by") or "").strip():
                _fail(v, "I6", f"{name} {item.get('id')} missing provenance.asserted_by")

    # ---- I7: no analysis jargon in human-facing text --------------------------
    def _scan(ctx: str, text) -> None:
        if isinstance(text, str):
            mh = HARD_JARGON.search(text)
            if mh:
                _fail(v, "I7", f"{ctx} contains analysis jargon '{mh.group(0)}': {text[:70]!r}")
            ms = SOFT_JARGON.search(text)
            if ms:
                w.append(f"[W3] {ctx} contains location jargon '{ms.group(0)}': {text[:70]!r}")

    for s in scenes:
        _scan(f"scene {s['id']}.label", s.get("label"))
        _scan(f"scene {s['id']}.visible_cues", s.get("visible_cues"))
    for e in entities:
        _scan(f"entity {e['id']}.canonical_label", e.get("canonical_label"))
        _scan(f"entity {e['id']}.visible_attributes", e.get("visible_attributes"))
        for r in e.get("regions", []):
            _scan(f"entity {e['id']}.region.note", r.get("note"))
    for ev in events:
        _scan(f"event {ev['id']}.summary", ev.get("summary"))
    for s in spatial:
        _scan(f"spatial {s['id']}.note", s.get("note"))
    for c in causal:
        _scan(f"causal {c['id']}.evidence", c.get("evidence"))
        _scan(f"causal {c['id']}.counterfactual", c.get("counterfactual"))
    for p in possession:
        _scan(f"possession {p['id']}.description", p.get("description"))
    _scan("derived.note", derived.get("note"))

    # ---- I8: emergence consistency (the faithfulness gate) --------------------
    recomputed = derive_reading.derive_reading(graph)
    if not derive_reading.readings_equal(derived, recomputed):
        _fail(v, "I8", "stored derived reading != derive_reading(graph) — the graph and its "
                       "reading disagree (hazard/confidence/trigger mismatch)")
    if derived.get("ground_truth_label") != graph.get("label"):
        _fail(v, "I8", f"derived.ground_truth_label {derived.get('ground_truth_label')!r} != "
                       f"label {graph.get('label')!r}")

    # ---- I9: no silent suppression --------------------------------------------
    exists = derive_reading.find_trigger(graph) is not None
    if exists != bool(derived.get("hazard")):
        _fail(v, "I9", f"a qualifying (worker-under-suspended-load) subgraph {'exists' if exists else 'does not exist'} "
                       f"but derived.hazard is {derived.get('hazard')}")

    # ---- W1: reading vs ground-truth label ------------------------------------
    label = graph.get("label")
    if label in LABEL_TO_HAZARD and bool(derived.get("hazard")) != LABEL_TO_HAZARD[label]:
        w.append(f"[W1] reading hazard={derived.get('hazard')} disagrees with ground-truth label "
                 f"'{label}' (expected only for the honest teaching case)")

    # ---- W2: orphan entity -----------------------------------------------------
    linked = set()
    for ev in events:
        linked.update(p["entity_id"] for p in ev.get("participants", []))
    for s in spatial:
        linked.update((s["subject"], s["object"]))
    for p in possession:
        linked.update((p["controller"], p["controlled"]))
    if trig:
        linked.update((trig["worker"], trig["load"]))
    for e in entities:
        if e["id"] not in linked:
            w.append(f"[W2] entity {e['id']} ({e.get('canonical_label','')[:40]}) takes part in no event or relation")

    return v, w


# ── schema gate + CLI ────────────────────────────────────────────────────────────

def check_schema(graph: dict, schema: dict) -> List[str]:
    import jsonschema
    validator = jsonschema.Draft202012Validator(schema)
    return [f"[SCHEMA] {e.message} (at /{'/'.join(str(p) for p in e.absolute_path)})"
            for e in sorted(validator.iter_errors(graph), key=lambda e: list(e.absolute_path))]


def validate_file(graph_path: Path, schema_path: Optional[Path] = None,
                  skip_schema: bool = False) -> Tuple[List[str], List[str]]:
    graph = json.loads(Path(graph_path).read_text())
    if not skip_schema:
        schema = json.loads(Path(schema_path or paths.KG_SCHEMA_PATH).read_text())
        schema_violations = check_schema(graph, schema)
        if schema_violations:
            return schema_violations, []
    return validate_graph_dict(graph)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("graph", type=Path)
    ap.add_argument("--schema", type=Path, default=paths.KG_SCHEMA_PATH)
    ap.add_argument("--skip-schema", action="store_true")
    args = ap.parse_args(argv)

    violations, warnings = validate_file(args.graph, args.schema, args.skip_schema)
    for wm in warnings:
        print(f"  WARN {wm}", file=sys.stderr)
    if violations:
        print(f"INVALID: {args.graph} — {len(violations)} violation(s)", file=sys.stderr)
        for vm in violations:
            print(f"  {vm}", file=sys.stderr)
        return 1
    print(f"VALID: {args.graph} ({len(warnings)} warning(s))")
    return 0


if __name__ == "__main__":
    sys.exit(main())
