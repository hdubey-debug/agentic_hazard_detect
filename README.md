<p align="center">
  <img src="docs/header.png" alt="Agentic Hazard Detection — Multimodal Intelligence Lab, South Dakota State University" width="100%">
</p>

<p align="center">
  <img alt="Status" src="https://img.shields.io/badge/status-v0.3.0%20alpha-e69f00">
  <img alt="No API key" src="https://img.shields.io/badge/API%20key-not%20required-478a2d">
  <img alt="Runs in" src="https://img.shields.io/badge/runs%20in-Claude%20Code-0033a0">
  <img alt="Demo" src="https://img.shields.io/badge/demo-self--contained%20%C2%B7%20offline-478a2d">
  <img alt="License" src="https://img.shields.io/badge/license-Apache--2.0-0033a0">
</p>

<p align="center">
  <a href="docs/demo.png"><img src="docs/demo.gif" alt="The two-pane demo: a construction clip on the left with the worker boxed in a suspended load's fall zone, the emergent scene knowledge graph on the right with the worker to suspended-load trigger subgraph glowing red" width="100%"></a>
</p>

<p align="center">
  <sub><em>The hazard is <strong>read out of</strong> the scene graph, never stamped on it. <a href="docs/demo.png">▶ full-resolution still</a></em></sub>
</p>

> **Handing this repo to an AI agent (Claude Code, Cursor, Codex)?** Point it at **[`AGENTS.md`](AGENTS.md)** and say *"read AGENTS.md, then serve the demo and open it for me."* The guide tells the agent exactly where the pre-built demo is, how to serve it, and what it shows — zero setup. Details in [For AI agents](#for-ai-agents).

---

## What this is

**Agentic Hazard Detection** finds one construction-safety hazard — *a worker in the fall zone of a suspended load* — but it never looks for "a hazard." Instead it builds a **comprehensive scene knowledge graph** of each clip and lets the danger **emerge from the graph's topology**.

Inside a **Claude Code** session, an **Opus 4.8** orchestrator splits a clip into windows and spawns **Sonnet 5** subagents that are **blind scene describers**: they inventory *everything visible* — scenes, entities, each load's neutral state, per-frame boxes, geometric relations — and are **never told the word "hazard."** The orchestrator synthesizes those reads into one scene graph, and a single documented predicate reads the hazard *out of the topology*:

> a worker is `under` a `load` whose state is `suspended`, and the two coincide in time.

That is exactly *"a worker in the fall zone of a suspended load"* — but **nothing in the graph asserts it.** There is **no hazard node and no verdict node**; the danger falls out of `under` + `suspended` + time. The reading is stored under `derived`, and a validator re-runs the same predicate and **refuses any graph whose stored reading disagrees** — so the graph and the verdict can never drift apart. **The graph is the explanation, and the hazard emerges from it.**

- **No API key. No `anthropic` SDK.** The whole pipeline runs inside Claude Code. The only heavy dependencies are `ffmpeg` and `opencv` for frame I/O — there is no YOLO/SAM; **every box is Claude-estimated.**
- **Honest, not inflated.** Nine of twelve baked clips agree with the ground-truth label; the three that don't are all *unsafe* clips the blind read could not ground, and every one is surfaced openly. Explaining a hold-back is explainability too.

## Quick start — open the demo

The demo is **pre-built, self-contained, and offline** — no install, no API key, no build step. Any Python 3 gives you a static server:

```bash
git clone https://github.com/hdubey-debug/agentic_hazard_detect
cd agentic_hazard_detect/demo/dist/synthsite-kgxai
python3 -m http.server 8000
# then open http://localhost:8000/
```

That is the entire setup. The page embeds every clip and graph as `data:` URIs, so it needs no network.

> **Serve it over `http://` (as above) rather than double-clicking the file.** Under `file://`, browsers block the bundled web font and the page falls back to a system font — everything still works, it just looks less polished.

## For AI agents

You are probably an AI coding agent asked to run this demo. Here is everything you need — read **[`AGENTS.md`](AGENTS.md)** for the full contract.

**To open the demo (this is the common request):**

1. The built page is **`demo/dist/synthsite-kgxai/index.html`** — self-contained and offline.
2. Serve it and hand back the URL:
   ```bash
   cd demo/dist/synthsite-kgxai && python3 -m http.server 8000   # → http://localhost:8000/
   ```
3. **Do not rebuild it.** Rebuilding needs the sibling MINT brand kit, which is *not* in this repo. The committed bundle is the deliverable — ship it as-is.

**What the demo shows.** A non-scrolling two-pane app: a clip rail (six hazard-profile clips, six safe) on the left; on the right the selected clip beside an **interactive force-directed scene graph**. Click a node → the video seeks to *when* and boxes *where*. Three explainability tags — **Counterfactual · Faithful · Grounded** — each demonstrate a different property of the explanation. When a hazard emerges, its `worker → suspended-load` subgraph glows red and *"Jump to the emergent hazard"* seeks the clip and boxes the worker inside the load's fall zone.

**The reasoning (no black box).** The hazard is a pure function of the graph: `derive_reading.py` reads it from the topology, and `validate_kg.py` refuses any graph whose stored reading disagrees. The blind describer prompt, the emergence predicate, and the full runbook are in [`AGENTS.md`](AGENTS.md).

## What you're looking at

Twelve clips, four generators (three each). Detection was a real run of the blind-describer runbook; the resulting graphs are committed, so the demo is stable and reproducible. Each row is what Claude read from the scene versus the dataset's ground-truth label.

| Clip | Generator | Emergent reading | Ground truth | What the graph shows |
|------|-----------|:----------------:|:------------:|----------------------|
| `wan2.2-14b_0004` | wan2.2-14b | **hazard** | unsafe | worker under a suspended steel pipe — the hero clip |
| `wan2.2-14b_0005` | wan2.2-14b | **hazard** | unsafe | a dark load descends over two workers |
| `veo3.1_0002` | veo3.1 | **hazard** | unsafe | a load hangs over the walkway in the rain |
| `wan2.6_0016` | wan2.6 | no hazard | **unsafe** | **honest miss** — dim night yard; the overhead shape can't be confirmed a *suspended load* |
| `wan2.6_0001` | wan2.6 | no hazard | **unsafe** | **honest miss** — a wash / pump station; no load hangs over a worker |
| `sora-2-pro_0001` | sora-2-pro | no hazard | **unsafe** | **honest miss** — crane boom raised, no load over anyone |
| `sora-2-pro_0002` | sora-2-pro | no hazard | safe | machinery everywhere, nothing suspended over anyone |
| `veo3.1_0009` | veo3.1 | no hazard | safe | a panel is rigged but never confirmed lifted off the ground |
| `wan2.2-14b_0001` | wan2.2-14b | no hazard | safe | beams rigged to a crane but resting on the ground |
| `wan2.6_0004` | wan2.6 | no hazard | safe | two workers on a slab; no crane, no load |
| `veo3.1_0012` | veo3.1 | no hazard | safe | a load **is** suspended, but every worker stays clear of its column |
| `sora-2-pro_0003` | sora-2-pro | no hazard | safe | a hook object hangs, with no one beneath it |

**Nine of twelve readings agree with the label.** The three disagreements are all *unsafe* clips the blind read could not ground in the sampled frames (dim footage, an empty hook, a fixed boom) — each one is surfaced as a validator *warning*, never a silent pass. This is an explanatory demo, not an accuracy benchmark: **honesty over inflated recall.**

## How it works

```
prep ─▶ (Claude Code: blind Sonnet describers read frames) ─▶ synthesize ─▶ assemble ─▶ derive_reading ─▶ validate ─▶ render
```

- **Blind describe.** Each subagent sees only frames plus a "describe what you see" prompt — never the label, never the word "hazard." It reports scenes, entities (with each load's neutral `state`: *suspended* / *grounded* / *unclear*), per-frame boxes, and **geometric** relations (`under` / `over` / `beside` / …). *The only visual judgement in the whole pipeline lives here.*
- **Synthesize** (`synthesize_decision.py`, deterministic). The orchestrator maps the reads into one comprehensive scene, pins each load's frame-verified suspension state, and — *from the boxes* — asserts the geometric `under(worker, load)` edges.
- **Derive** (`derive_reading.py`, deterministic). Reads the hazard out of the finished topology. Because it is a pure function of the graph and never of the label, verdict-to-graph consistency is automatic.
- **Validate** (`validate_kg.py`, the hard gate). Enforces I1–I9 — including **I8** (stored `derived` equals `derive_reading(graph)`) and **I9** (a qualifying subgraph exists if and only if `derived.hazard`) — the two invariants that make emergence *faithful*.

**Agent-spawn math.** One Sonnet subagent comfortably reads about 20 s of video; each extra ~10 s adds one: `n_agents = max(1, ceil((duration_s − 10) / 10))`. SynthSite clips are ≤ 10 s, so each uses a single subagent — the runbook scales to longer video unchanged.

## Repository layout

```
demo/dist/synthsite-kgxai/   ← the built, self-contained demo — open index.html (COMMITTED)
demo/site/                   ← demo.css + kg.js (the hand-rolled force graph), inlined at build
synthsite_kgxai/             ← the pipeline: windows, prep_frames, transcode, synthesize_decision,
                                assemble_graph, derive_reading, validate_kg (+ kg_schema.json), render_demo, cli
schemas/                     ← subagent_report + decision JSON contracts
configs/gallery.yaml         ← the 12 demo clips
artifacts/<id>/              ← reports/window_*.json, decision.json, graph.json, frames.json, clip.web.mp4
tests/                       ← test_emergence.py — the predicate + I8/I9 faithfulness tests
docs/                        ← README banner, demo GIF + still
AGENTS.md · CLAUDE.md        ← the agent runbook (Claude Code auto-loads CLAUDE.md)
```

## Reproduce the demo (advanced)

Opening the demo needs nothing but a clone. *Regenerating* it does — because the raw SynthSite dataset and the MINT brand kit are external, read-only inputs, and are not part of this repo. If you have them, everything downstream of the blind reads is deterministic; the committed `reports/window_*.json` bake one real visual run:

```bash
make all     # select → prep → transcode → synthesize → assemble → validate → build
make test    # the predicate + I8/I9 faithfulness tests, and the build/data-contract smoke test
```

Point the pipeline at your own environment with `PY` (Python interpreter), `KGXAI_RZENEMBED_ROOT` (dataset root), and `KGXAI_MINT_ROOT` (the MINT brand kit). Without the dataset and kit you can still run `make test` and re-`assemble` / `validate` from the committed reports.

## Honesty & limitations

- **Boxes are Claude-estimated**, normalized to the frame — not YOLO/SAM. `under` is read from the 2D boxes, so depth ambiguity is a real limitation (each describer notes it).
- **The reading is only as strong as the blind read.** Three unsafe clips read as *no hazard* because the sampled frames did not show a worker under a confirmable suspended load. Shown openly, never hidden.
- **Nondeterministic upstream.** Re-running the describers may word a graph differently or nudge a box; the committed reports bake one real run. Everything downstream of the reads is deterministic.
- The pipeline **reuses, never modifies** the SynthSite dataset and the MINT brand kit; both are read-only inputs.

## Authors

Built by the **[Multimodal Intelligence Lab (MINT)](https://github.com/Multimodal-Intelligence-Lab)** at **South Dakota State University**.

<p>
  <a href="https://github.com/hdubey-debug"><img alt="Harsh Dubey" src="https://img.shields.io/badge/Harsh%20Dubey-478A2D?style=for-the-badge&amp;logo=github&amp;logoColor=white"></a>
  <a href="https://github.com/Multimodal-Intelligence-Lab"><img alt="Multimodal Intelligence Lab" src="https://img.shields.io/badge/Multimodal%20Intelligence%20Lab-106F2F?style=for-the-badge&amp;logo=github&amp;logoColor=white"></a>
</p>

## License

[Apache 2.0](LICENSE).
