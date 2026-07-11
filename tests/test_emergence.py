#!/usr/bin/env python3
"""Emergence + faithfulness tests — the danger must be READ from the topology, never stamped on.

Run standalone (no pytest needed):   python tests/test_emergence.py
or under pytest:                      python -m pytest tests/test_emergence.py

These encode WHY the design is faithful (Rule 10):
  * a worker under a *suspended* load, overlapping in time, reads as a hazard — and only that;
  * a load that is grounded, or a worker merely *beside* a suspended load, reads as safe;
  * tampering with the stored reading (flipping it, or erasing the trigger) is REFUSED by the
    validator (I8 emergence consistency + I9 no silent suppression). If either check could pass
    on a tampered graph, the graph and the verdict could drift apart — which is the whole thing
    this project exists to prevent.
"""

from __future__ import annotations

import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from synthsite_kgxai import derive_reading, validate_kg  # noqa: E402

PROV = {"asserted_by": "test"}


def _base_graph(label: str, load_state: str, relation: str) -> dict:
    """A minimal, schema-valid v3.0 graph: one worker, one load, one spatial relation."""
    g = {
        "schema_version": "3.0", "video_id": "test_0000", "generator": "test",
        "label": label, "duration_s": 10.0, "native_fps": 16.0, "n_agents": 1,
        "nodes": {
            "scenes": [{"id": "S1", "label": "a lift on a site", "visible_cues": "a crane and a trailer",
                        "time_range_s": [0.0, 10.0], "provenance": PROV}],
            "entities": [
                {"id": "E1", "kind": "worker", "canonical_label": "a worker in a hi-vis vest",
                 "visible_attributes": "orange vest, hard hat", "state": "",
                 "first_s": 0.0, "last_s": 7.5, "scene_ids": ["S1"], "confidence": 0.8,
                 "regions": [{"frame_id": 80, "t_s": 5.0, "bbox": [0.28, 0.72, 0.345, 1.0]}], "provenance": PROV},
                {"id": "E2", "kind": "load", "canonical_label": "a large steel pipe",
                 "visible_attributes": "several metres long", "state": load_state,
                 "first_s": 0.0, "last_s": 7.5, "scene_ids": ["S1"], "confidence": 0.75,
                 "regions": [{"frame_id": 80, "t_s": 5.0, "bbox": [0.16, 0.26, 0.45, 0.56]}], "provenance": PROV},
            ],
            "events": [],
        },
        "relations": {
            "spatial": [{"id": "SP1", "subject": "E1", "object": "E2", "relation": relation,
                         "time_range_s": [0.1, 7.5], "frame_id": 80, "confidence": 0.7, "provenance": PROV}],
            "causal": [], "possession": [],
        },
    }
    g["derived"] = derive_reading.derive_reading(g)
    return g


def _schema_ok(g: dict) -> None:
    import json
    schema = json.loads((Path(__file__).resolve().parents[1] / "synthsite_kgxai" / "kg_schema.json").read_text())
    errs = validate_kg.check_schema(g, schema)
    assert not errs, f"schema errors: {errs}"


def test_worker_under_suspended_load_reads_as_hazard() -> None:
    g = _base_graph("unsafe", "suspended", "under")
    d = g["derived"]
    assert d["hazard"] is True, "worker under a suspended load must read as a hazard"
    assert d["trigger"]["worker"] == "E1" and d["trigger"]["load"] == "E2" and d["trigger"]["spatial_id"] == "SP1"
    assert d["trigger"]["where"]["frame_id"] == 80
    assert d["trigger"]["where"]["bbox"] == [0.28, 0.72, 0.345, 1.0], "trigger box is the endangered worker's box"
    assert abs(d["confidence"] - 0.7) < 1e-6, "confidence is the weakest supporting fact (min)"
    _schema_ok(g)
    viol, warn = validate_kg.validate_graph_dict(g)
    assert not viol, f"clean hazard graph must validate: {viol}"
    assert not any(m.startswith("[W1]") for m in warn), "unsafe label + hazard reading should not warn"


def test_grounded_load_reads_as_safe() -> None:
    g = _base_graph("safe", "grounded", "under")  # resting load can't fall on anyone
    assert g["derived"]["hazard"] is False and g["derived"]["trigger"] is None
    viol, warn = validate_kg.validate_graph_dict(g)
    assert not viol, f"grounded-load graph must validate: {viol}"


def test_worker_beside_suspended_load_reads_as_safe() -> None:
    g = _base_graph("safe", "suspended", "beside")  # a lift is active but the worker is clear
    d = g["derived"]
    assert d["hazard"] is False and d["trigger"] is None
    assert abs(d["confidence"] - 0.6) < 1e-6, "safe-with-an-active-lift is the lower-confidence safe reading"
    viol, _ = validate_kg.validate_graph_dict(g)
    assert not viol, f"beside-a-suspended-load graph must validate: {viol}"


def test_tampering_the_reading_is_refused_by_I8_and_I9() -> None:
    g = _base_graph("unsafe", "suspended", "under")
    # (a) flip the stored hazard to False while a qualifying subgraph plainly exists
    t = copy.deepcopy(g); t["derived"]["hazard"] = False; t["derived"]["trigger"] = None
    viol, _ = validate_kg.validate_graph_dict(t)
    assert any(m.startswith("[I8]") for m in viol), "flipping the reading must trip I8"
    assert any(m.startswith("[I9]") for m in viol), "hiding a real hazard must trip I9 (no silent suppression)"
    # (b) invent a hazard the graph does not contain
    s = _base_graph("safe", "grounded", "under")
    s["derived"] = copy.deepcopy(g["derived"])  # graft the hazard reading onto a safe scene
    viol, _ = validate_kg.validate_graph_dict(s)
    assert any(m.startswith("[I8]") for m in viol), "an invented hazard must trip I8"
    assert any(m.startswith("[I9]") for m in viol), "an invented hazard must trip I9"
    # (c) nudge only the confidence
    c = copy.deepcopy(g); c["derived"]["confidence"] = 0.99
    viol, _ = validate_kg.validate_graph_dict(c)
    assert any(m.startswith("[I8]") for m in viol), "a doctored confidence must trip I8"


def test_label_disagreement_only_warns_never_fails() -> None:
    # the honest teaching case: labeled unsafe, but the load can't be confirmed suspended → reads safe
    g = _base_graph("unsafe", "unclear", "under")
    assert g["derived"]["hazard"] is False, "an unclear load state must not manufacture a hazard"
    viol, warn = validate_kg.validate_graph_dict(g)
    assert not viol, f"the honest miss must still be a VALID graph: {viol}"
    assert any(m.startswith("[W1]") for m in warn), "the label/reading disagreement must surface as a warning"


def _run_all() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} passed")
    return 0


if __name__ == "__main__":
    sys.exit(_run_all())
