# Data contracts

Three JSON shapes flow through the pipeline. Detection is Claude's **blind** visual read;
the graph is the faithful, grounded scene; the hazard is an **emergent** property read out
of that scene, never annotated.

| stage | who writes it | file | schema |
|-------|---------------|------|--------|
| **1. per-window read** | Sonnet 5 subagent (one per window), a **blind scene describer** | *(returned in chat; saved to* `artifacts/<id>/reports/window_<k>.json`*)* | [`subagent_report.schema.json`](subagent_report.schema.json) |
| **2. decision** | Opus 4.8 CEO — `synthesize_decision.py` (deterministic) over the reads | `artifacts/<id>/decision.json` | [`decision.schema.json`](decision.schema.json) |
| **3. graph** | `assemble_graph.py` (deterministic) | `artifacts/<id>/graph.json` | [`../synthsite_kgxai/kg_schema.json`](../synthsite_kgxai/kg_schema.json) |

**Why three, not one — and why nothing says "hazard".** The subagent is a pure scene
describer: it inventories **what it can see** (scenes, entities, each load's neutral
`state` — *suspended* / *grounded* / *unclear* — per-frame boxes, and **geometric** spatial
relations), and is never told the ground-truth label, never asked to judge danger. The CEO
synthesis (`synthesize_decision.py`) maps those reads into one comprehensive scene, pins each
load's frame-verified suspension state, and — from the boxes — asserts the geometric
`under(worker, load)` edges. `assemble_graph.py` renumbers to `S*/E*/EV*/SP*/C*/P*` and then
calls `derive_reading` to read the hazard OUT of the finished topology (a worker under a
*suspended* load, coinciding in time). That reading is stored, purely derived, under
`derived` — there is **no hazard node and no verdict node**. `validate_kg.py` re-runs the
predicate and refuses any graph whose stored `derived` disagrees (I8) or that hides/invents a
qualifying subgraph (I9), so verdict↔graph consistency is automatic.

Boxes are **Claude-estimated**, normalized `[x1,y1,x2,y2]` with origin top-left — not a
detector's output. `frame_id`/`t_s` come from `frames.json` (`t_s = frame_id / native_fps`),
so a box maps to an exact video timestamp for the demo overlay. Keeping boxes is a documented
deviation from protocol-v3's box-free grounding; the *graph layout* stays symbolic (boxes
surface only on the video).
