# Agentic Hazard Detection — guide for AI agents

You are operating inside **agentic_hazard_detect** (package `synthsite_kgxai`), a Claude-Code-native
construction-safety demo where a hazard **emerges from a scene knowledge graph** rather than being
predicted by a classifier. Read this file before acting. Most of the time you are here to **run the
demo for someone** — that is §1. The rest explains how detection works and how to reproduce it.

## 0. One-liner

Blind Sonnet 5 subagents inventory a construction clip (never told "hazard"); an Opus 4.8 orchestrator
synthesizes one comprehensive scene graph; a documented predicate reads the hazard out of the topology
(`worker under a suspended load, coincident in time`); a validator refuses any graph whose stored
reading disagrees. No API key, no `anthropic` SDK — it all runs inside Claude Code.

## 1. The common task: open the demo

The demo is **pre-built, self-contained, and offline.** Do not rebuild it — the built bundle IS the
deliverable, and rebuilding needs the sibling MINT brand kit that is not in this repo.

1. The page is **`demo/dist/synthsite-kgxai/index.html`** (everything embedded as `data:` URIs).
2. Serve it over HTTP and hand back the URL — do **not** rely on `file://` (browsers block the bundled
   web font there; it works but looks unpolished):
   ```bash
   cd demo/dist/synthsite-kgxai && python3 -m http.server 8000   # → http://localhost:8000/
   ```
3. Any Python 3 works. No install, no virtualenv, no API key.

If the user only wants to *see* the demo, you are done after step 2.

## 2. What the demo shows

A non-scrolling two-pane app:

- **Left:** a clip rail — six hazard-profile clips, six safe.
- **Right of that:** the selected clip (with a box overlay) beside an **interactive force-directed scene
  graph** (co-occurring nodes attract; recurring nodes pull central). Toggle Scenes / People / Objects /
  Events / Relations; zoom, pan, drag. Click a node or edge → the video seeks to *when* and boxes *where*.
- **Three explainability tags** — `Counterfactual` (what would have to change for the reading to flip),
  `Faithful` (the verdict is computed only from the graph; the validator enforces it), `Grounded` (every
  claim ties to a boxed frame and a timestamp).
- When a hazard emerges, its `worker → suspended-load` subgraph glows **red**, and *"Jump to the emergent
  hazard"* seeks the clip and boxes the worker inside the load's fall zone.

The honest outcome across the 12 baked clips: **3 emergent hazards, 3 open misses, 6 safe** — 9 of 12
agree with the ground-truth label. The three misses are unsafe clips the blind read could not ground;
they surface as validator warnings, never as silent passes. See the README ledger.

## 3. Repository layout

```
demo/dist/synthsite-kgxai/   the built demo — COMMITTED, offline, do not rebuild
demo/site/                   demo.css + kg.js (hand-rolled force graph), inlined into the page at build
synthsite_kgxai/
├── windows.py               window planning + the agent-spawn math
├── prep_frames.py           sample frames → artifacts/<id>/frames/, frames.json     (deterministic)
├── transcode.py             small web mp4 for the demo                              (deterministic)
├── synthesize_decision.py   blind reports → one comprehensive scene decision        (deterministic)
├── assemble_graph.py        decision.json → graph.json (+ derive_reading)           (deterministic)
├── derive_reading.py        reads the hazard OUT of the graph topology              (pure function)
├── validate_kg.py           the hard gate: invariants I1–I9 (+ warnings)
├── kg_schema.json           the v3.0 scene-graph schema
├── render_demo.py           assembles the self-contained MINT-branded page
└── cli.py                   `python -m synthsite_kgxai.cli <command>`
schemas/                     subagent_report + decision JSON contracts
configs/gallery.yaml         the 12 demo clips
artifacts/<id>/              reports/window_*.json, decision.json, graph.json, frames.json, clip.web.mp4
tests/test_emergence.py      the predicate + I8/I9 faithfulness tests
```

## 4. How detection works (the emergence, not a black box)

```
prep ─▶ (blind Sonnet describers) ─▶ synthesize ─▶ assemble ─▶ derive_reading ─▶ validate ─▶ render
```

- **Blind describe** — the ONE visual judgement in the pipeline. Each subagent sees only frames and a
  "describe what you see" prompt. It reports scenes, entities (each load's neutral `state`:
  *suspended* / *grounded* / *unclear*), per-frame boxes, and geometric relations. **Never tell it the
  label; never use the word "hazard."**
- **Synthesize** (`synthesize_decision.py`) — maps the reads into one scene, pins each load's
  frame-verified suspension state, and asserts geometric `under(worker, load)` edges from the boxes.
- **Derive** (`derive_reading.py`) — the emergence predicate, a pure function of the graph:

  > a worker is `under` a `load` whose `state == "suspended"`, and their time ranges overlap.

  There is **no hazard node and no verdict node.** The reading is stored under `graph.derived`.
- **Validate** (`validate_kg.py`) — enforces I1–I9. The two that make emergence *faithful*:
  **I8** — stored `derived` must equal `derive_reading(graph)`; **I9** — a qualifying subgraph exists
  iff `derived.hazard`. A reading-vs-label disagreement is a *warning*, never a failure.

## 5. The blind describer prompt (verbatim)

To reproduce a real detection run, spawn one subagent per window (`subagent_type: general-purpose`,
`model: sonnet`) with this prompt — fill `{N}`, `{DURATION}`, `{FPS}`, and the `{FRAME TABLE}` (absolute
path + `frame_id` + `t_s` from `artifacts/<id>/frames.json`); keep the rest verbatim. Save each reply to
`artifacts/<id>/reports/window_<k>.json`.

```
You are a meticulous visual scene annotator. You are given {N} still frames sampled from ONE short
construction-site video ({DURATION}s at {FPS} fps). Your ONLY job is to inventory, in structured JSON,
EVERYTHING visible across these frames — the complete scene. You are NOT asked to judge anything.

Read EACH frame with the Read tool (PNGs):
{FRAME TABLE}

Report: (1) scenes — settings/phases (local_id, label, visible_cues, time_range). (2) entities — every
distinct thing: local_id; kind ∈ worker|load|rigging|crane|machinery|structure|material|vehicle|other
("load" = any object being handled/lifted, a neutral inventory kind); canonical_label; visible_attributes;
state — a NEUTRAL visible state, and for any load say whether it is "suspended" (hanging off the ground from
a crane/hook/rigging/sling), "grounded" (resting on a surface/truck/ground) or "unclear"; confidence; regions
— a normalized bbox [x1,y1,x2,y2] (origin top-left, 0..1) with frame_id + t_s for EACH frame you see it in.
(3) spatial_relations — PURELY GEOMETRIC positions (under|over|beside|adjacent|supports|attached_to);
"under" = the subject is within the vertical column beneath the object; never interpret. (4) possession —
hoists|holds|rigs|operates|carries. (5) events — visible actions. (6) overall confidence + notes.

Be literal; invent nothing you cannot see; lower confidence and say so when unsure. Do NOT use the words
hazard, danger, unsafe, safe, risk, or verdict anywhere — you are describing a scene, not assessing it.
Return ONLY a single fenced ```json block matching schemas/subagent_report.schema.json.
```

## 6. Reproduce (needs the external inputs)

The raw SynthSite dataset and the MINT brand kit are read-only inputs and are **not** in this repo. With
them present, everything downstream of the blind reads is deterministic; the committed
`reports/window_*.json` bake one real run.

```bash
make all     # select → prep → transcode → synthesize → assemble → validate → build
make test    # predicate + I8/I9 tests, and the build/data-contract smoke test
```

Environment overrides (defaults point at the lab machine): `PY` (Python interpreter with `cv2`),
`KGXAI_RZENEMBED_ROOT` (dataset root), `KGXAI_MINT_ROOT` (MINT brand kit). Without the dataset/kit you can
still run `make test` and re-`assemble` / `validate` from the committed reports:

```bash
python -m synthsite_kgxai.cli validate --video wan2.2-14b_0004
python -m synthsite_kgxai.cli assemble  --video wan2.2-14b_0004
```

## 7. Hard rules (do not violate)

1. **Never reveal the label or the word "hazard" to a describer subagent.** Detection must be pure scene
   description; the emergence is the whole point.
2. **The demo bundle `demo/dist/synthsite-kgxai/` is committed and ships as-is.** Do not rebuild it to
   "refresh" it for a viewer — rebuilding requires the MINT kit and is unnecessary to open it.
3. **`graph.derived` must equal `derive_reading(graph)`** (invariant I8). Never hand-edit a reading into a
   graph; if you change the topology, re-derive and re-validate.
4. **Do not invent a suspended load over a worker to force a hazard.** If the blind read cannot ground one,
   the honest miss is the correct, intended outcome — surface it, don't hide it.
5. The SynthSite dataset and MINT brand kit are **read-only**; reuse, never modify.
