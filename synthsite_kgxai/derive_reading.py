#!/usr/bin/env python3
"""Read the hazard OUT of the scene graph — the one place danger is named.

The graph itself is a comprehensive, visibility-only scene: scenes, entities (each
with a neutral ``state``), events, and geometric relations. It contains no hazard and
no verdict. The danger is an EMERGENT property of the topology, and this module is the
single documented predicate that reads it:

    a hazard exists  ⇔  some spatial edge says a *worker* is ``under`` a *load* whose
                        ``state`` is ``suspended``, and the two coincide in time.

That is exactly "a worker in the fall zone of a suspended load", but nothing in the
graph asserts it — it falls out of ``under`` + ``suspended`` + time overlap. Because the
reading is a pure function of ``nodes`` + ``relations`` (never of the ground-truth
``label``), the graph and the verdict can never disagree: ``assemble_graph`` stores what
this returns and ``validate_kg`` re-runs it and refuses any mismatch (I8), and checks the
core scan against the stored bool directly (I9, "no silent suppression").

Rule 7 in action: Claude (the subagents + the CEO) judges the *facts* — what is a load,
whether it is suspended, who stands under it, and how confident it is. This code makes
no new judgement; it deterministically reads the *conclusion* those facts imply.
"""

from __future__ import annotations

from typing import Dict, List, Optional

TOL_T = 0.15  # seconds of slack when testing time overlap / window membership


def _norm(s) -> str:
    return (s or "").strip().lower()


def _overlap(a: Optional[list], b: Optional[list]) -> bool:
    if not a or not b or len(a) < 2 or len(b) < 2:
        return False
    return not (a[1] < b[0] - TOL_T or b[1] < a[0] - TOL_T)


def _combine(confidences: List[Optional[float]]) -> float:
    """The reading is only as strong as its weakest supporting fact (honest by design)."""
    present = [float(c) for c in confidences if c is not None]
    return round(min(present), 3) if present else 0.5


def _worker_where(worker: dict, window: list) -> dict:
    """The endangered worker's box on a frame inside the danger window (for the overlay).

    Prefer a region whose time falls in ``window`` (closest to its midpoint); otherwise the
    region nearest the window; the schema guarantees at least one region."""
    regions = worker.get("regions", [])
    mid = (window[0] + window[1]) / 2.0 if window and len(window) >= 2 else 0.0
    inside = [r for r in regions if window and window[0] - TOL_T <= r["t_s"] <= window[1] + TOL_T]
    pool = inside or regions
    pick = min(pool, key=lambda r: abs(r["t_s"] - mid))
    return {"frame_id": int(pick["frame_id"]), "bbox": list(pick["bbox"])}


def find_trigger(graph: dict) -> Optional[dict]:
    """The first qualifying (worker under a suspended load, overlapping in time) subgraph,
    or ``None``. Deterministic in spatial-edge list order. Shared by the derived reading
    (I8) and the no-silent-suppression check (I9) so they can never drift apart."""
    entities: Dict[str, dict] = {e["id"]: e for e in graph["nodes"]["entities"]}
    for sp in graph["relations"]["spatial"]:
        if sp["relation"] != "under":
            continue
        worker = entities.get(sp["subject"])
        load = entities.get(sp["object"])
        if not worker or not load:
            continue
        if worker["kind"] != "worker" or load["kind"] != "load":
            continue
        if _norm(load.get("state")) != "suspended":
            continue
        if not _overlap(sp.get("time_range_s"), [load.get("first_s", 0.0), load.get("last_s", 0.0)]):
            continue
        when = [round(float(sp["time_range_s"][0]), 4), round(float(sp["time_range_s"][1]), 4)]
        return {
            "worker": worker["id"],
            "load": load["id"],
            "spatial_id": sp["id"],
            "when": when,
            "where": _worker_where(worker, sp["time_range_s"]),
            "_conf": _combine([worker.get("confidence"), load.get("confidence"), sp.get("confidence")]),
        }
    return None


def _note(graph: dict, trigger: Optional[dict]) -> str:
    ent = {e["id"]: e for e in graph["nodes"]["entities"]}
    if trigger:
        w = ent[trigger["worker"]]["canonical_label"]
        l = ent[trigger["load"]]["canonical_label"]
        t0, t1 = trigger["when"]
        return (f"Emergent reading: {w} stands under {l}, which is suspended, "
                f"during {t0:g}–{t1:g}s — inside the area the load would strike if it fell. "
                f"A worker in the fall zone of a suspended load.")
    any_suspended = any(e["kind"] == "load" and _norm(e.get("state")) == "suspended"
                        for e in graph["nodes"]["entities"])
    if any_suspended:
        return ("Emergent reading: a load is suspended, but no worker stands within the column "
                "beneath it — every worker stays clear of the area it would strike.")
    return ("Emergent reading: nothing is suspended over anyone — no load hangs where it could "
            "strike a worker below.")


def derive_reading(graph: dict) -> dict:
    """Return the ``derived`` block for a v3.0 scene graph — a pure function of the graph.

    ``ground_truth_label`` is copied through from ``label`` for the demo chip only; it plays
    no part in the logic above (the reading must be earned from the topology, not the label)."""
    trigger = find_trigger(graph)
    if trigger is not None:
        confidence = trigger.pop("_conf")
        hazard = True
    else:
        entities = graph["nodes"]["entities"]
        any_suspended = any(e["kind"] == "load" and _norm(e.get("state")) == "suspended" for e in entities)
        confidence = 0.6 if any_suspended else 0.85
        hazard = False
    return {
        "hazard": hazard,
        "confidence": confidence,
        "note": _note(graph, trigger),
        "trigger": trigger,
        "ground_truth_label": graph.get("label"),
    }


def readings_equal(a: dict, b: dict, tol: float = 1e-3) -> bool:
    """Structural equality of two derived blocks, ignoring the cosmetic ``note``.

    Compares hazard, confidence (±tol), and the trigger's ids / when / where.bbox (±tol) —
    everything that makes the reading a faithful function of the graph."""
    if a.get("hazard") != b.get("hazard"):
        return False
    if abs(float(a.get("confidence", -1)) - float(b.get("confidence", -2))) > tol:
        return False
    ta, tb = a.get("trigger"), b.get("trigger")
    if (ta is None) != (tb is None):
        return False
    if ta is None:
        return True
    if any(ta.get(k) != tb.get(k) for k in ("worker", "load", "spatial_id")):
        return False
    if any(abs(float(x) - float(y)) > tol for x, y in zip(ta.get("when", []), tb.get("when", []))):
        return False
    wa, wb = ta.get("where", {}), tb.get("where", {})
    if int(wa.get("frame_id", -1)) != int(wb.get("frame_id", -2)):
        return False
    return not any(abs(float(x) - float(y)) > tol for x, y in zip(wa.get("bbox", []), wb.get("bbox", [])))
