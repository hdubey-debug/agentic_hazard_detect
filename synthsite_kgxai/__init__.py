"""synthsite_kgxai — agentic scene-graph explainability where the hazard is EMERGENT.

Runs entirely inside Claude Code (no API key, no `anthropic` SDK). An Opus 4.8
orchestrator splits a SynthSite construction clip into windows and spawns Sonnet 5
subagents that are BLIND scene describers — they inventory everything visible (scenes,
entities with a neutral suspension state, per-frame boxes, geometric relations) and are
never told "hazard". The CEO synthesizes those reads into one comprehensive scene graph;
a single documented predicate (`derive_reading`) then reads the hazard OUT of the
topology — a worker under a suspended load — as an emergent property. There is no hazard
or verdict node: `validate_kg` re-runs the predicate and refuses any graph whose stored
reading disagrees, so the graph and the verdict can never drift apart. The graph IS the
explanation, and the danger emerges from it.

This package holds the deterministic stages (`prep_frames`, `synthesize_decision`,
`assemble_graph`, `derive_reading`, `validate_kg`, `transcode`, `render_demo`, `select`,
`windows`); the blind visual read is performed by Claude Code following the README runbook.
"""

__version__ = "0.3.0"
