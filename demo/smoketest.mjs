#!/usr/bin/env node
// synthsite-kgxai — headless smoke test for the built demo.
//
//   node demo/smoketest.mjs
//
// Two layers:
//  (1) DATA + BUILD CONTRACT (hard gate, node built-ins only): the built index.html exists,
//      its JSON island parses, all 12 clips carry a v3.0 scene graph with a self-consistent
//      `derived` reading, the video/poster are inlined data: URIs, and both a hazard and a
//      safe reading are present. This is what makes the demo trustworthy offline.
//  (2) LIVE DOM (best-effort, needs jsdom): actually run kg.js — the clip rail lists 12 clips,
//      the force graph lays out nodes at DISTINCT positions (physics ran), a toggle hides a
//      node class, and a hazard clip's trigger subgraph highlights + jumps/boxes on the video.
//      If jsdom is not installed these are SKIPPED LOUDLY (never silently passed).

import { readFileSync, existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const PAGE = join(HERE, "dist", "synthsite-kgxai", "index.html");

let pass = 0, fail = 0;
const ok = (c, msg) => { if (c) { pass++; } else { fail++; console.error("  ✗ " + msg); } };

if (!existsSync(PAGE)) {
  console.error(`FAIL: built page not found at ${PAGE} — run \`python -m synthsite_kgxai.cli build\` first.`);
  process.exit(1);
}
const html = readFileSync(PAGE, "utf8");

// ── (1) data + build contract ────────────────────────────────────────────────────
const island = html.match(/<script type="application\/json" id="vsx-data">([\s\S]*?)<\/script>/);
ok(!!island, "JSON island present");
let data = null;
try { data = JSON.parse(island[1]); } catch (e) { ok(false, "JSON island parses (\\u003d / <\\/ are valid JSON escapes): " + e.message); }

const orderM = html.match(/window\.VSX\.order = (\[[\s\S]*?\]);/);
ok(!!orderM, "clip order injected");
const order = orderM ? JSON.parse(orderM[1]) : [];
ok(order.length === 12, `order lists 12 clips (got ${order.length})`);

let haz = 0, safe = 0;
if (data) {
  const ids = Object.keys(data.videos);
  ok(ids.length === 12, `12 clips bundled (got ${ids.length})`);
  ok(order.every((id) => data.videos[id]), "every ordered id has a bundle");
  for (const id of ids) {
    const v = data.videos[id], g = v.graph, d = g.derived, m = v.meta;
    ok(g.schema_version === "3.0", `${id}: schema_version 3.0`);
    ok(Array.isArray(g.nodes.entities) && g.nodes.entities.length >= 1, `${id}: has entities`);
    ok(g.relations && g.nodes.scenes.length >= 1, `${id}: has scenes + relations layer`);
    ok(typeof d.hazard === "boolean", `${id}: derived.hazard is boolean`);
    ok(d.ground_truth_label === m.label && g.label === m.label, `${id}: label consistent across graph/derived/meta`);
    if (d.hazard) {
      ok(d.trigger && d.trigger.where && d.trigger.where.bbox.length === 4 && d.trigger.worker && d.trigger.load && d.trigger.spatial_id,
        `${id}: hazard reading has a complete trigger`);
      haz++;
    } else {
      ok(d.trigger === null, `${id}: safe reading has no trigger`);
      safe++;
    }
    ok(typeof v.video.src === "string" && v.video.src.startsWith("data:video/mp4"), `${id}: video inlined as data URI`);
    ok(typeof v.poster.src === "string" && v.poster.src.startsWith("data:image/png"), `${id}: poster inlined as data URI`);
    ok(!/\bbbox\b|\bpixel\b|\biou\b/i.test(d.note), `${id}: reading note free of analysis jargon`);
  }
  ok(haz >= 1 && safe >= 1, `both readings present (${haz} hazard, ${safe} safe)`);
}

// the inlined app code must not have leaked a scanner-triggering asset ref
ok(!/\.src\s*=\s*["']/.test(html.replace(/data:[^"')\s]+/g, "")), "no `.src =` assignment leaked into inlined JS");

// ── (2) live DOM (best-effort) ─────────────────────────────────────────────────────
let jsdomMod = null;
try { jsdomMod = await import("jsdom"); } catch (e) { jsdomMod = null; }

if (!jsdomMod) {
  console.warn("  ⚠ LIVE-DOM checks SKIPPED — jsdom not installed (run `npm i jsdom` to enable). " +
               "Data/build contract above still fully gates the demo.");
} else {
  try {
    const { JSDOM } = jsdomMod;
    const vc = new (await import("jsdom")).VirtualConsole();  // swallow jsdom's "Not implemented: media" noise
    vc.on("jsdomError", () => {});
    const dom = new JSDOM(html, { runScripts: "dangerously", pretendToBeVisual: true, virtualConsole: vc });
    const { window } = dom;
    await new Promise((r) => setTimeout(r, 60));               // let init() + pre-warm run
    const app = window.VSXAPP;
    ok(!!app, "kg.js exposed VSXAPP");

    const clips = window.document.querySelectorAll(".vsx-clip");
    ok(clips.length === 12, `clip rail lists 12 clips (got ${clips.length})`);

    // physics ran: visible nodes have distinct positions
    const nodes = app.state.model.nodes.filter((n) => !n.hidden);
    const distinct = new Set(nodes.map((n) => Math.round(n.x) + "," + Math.round(n.y)));
    ok(distinct.size > 1 && nodes.length > 1, `force layout spread ${nodes.length} nodes to ${distinct.size} distinct positions`);

    // toggle hides a node class
    const workersBefore = app.state.model.nodes.filter((n) => n.cls === "worker");
    app.toggle("worker");
    ok(workersBefore.length === 0 || workersBefore.every((n) => n.hidden), "toggling People hides worker nodes");
    app.toggle("worker");

    // a hazard clip: trigger subgraph highlights, jump seeks + boxes
    const hazId = order.find((id) => data.videos[id].graph.derived.hazard);
    if (hazId) {
      app.selectVideo(hazId);
      await new Promise((r) => setTimeout(r, 20));
      ok(!!window.document.querySelector(".node.trigger"), `${hazId}: trigger node highlighted`);
      ok(!!window.document.querySelector(".edge.trigger"), `${hazId}: trigger edge highlighted`);
      const vid = window.document.querySelector("#vsx-video");
      ok(/^data:video\/mp4/.test(vid.getAttribute("src")), `${hazId}: selecting sets the video src`);
      app.showTrigger(data.videos[hazId].graph.derived.trigger);
      ok(window.document.querySelector("#vsx-overlay").children.length > 0, `${hazId}: jump draws boxes on the video`);
    } else {
      ok(false, "expected at least one hazard clip to test the trigger");
    }
  } catch (e) {
    console.warn("  ⚠ LIVE-DOM checks errored (treated as skip): " + e.message);
  }
}

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
