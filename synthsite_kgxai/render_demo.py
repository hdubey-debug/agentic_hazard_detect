"""Render the self-contained MINT-branded demo from baked artifacts — a two-pane app.

Design: take the pristine brand ``page.html``, keep ALL gold-band chrome byte for byte,
and replace only the title/meta, the band centre, the action buttons, and the ``<main>``
content — the sanctioned edit surface. The interactive layer lives entirely inside that
content block as inline ``<style>`` (demo.css), an inline ``<script>`` (kg.js), and one JSON
island. There is no marketing prose: the page is a plain, non-scrolling app — a clip rail on
the left, and on the right the selected clip plus an interactive force-directed scene graph.
Each clip's web-mp4 and its poster frame are embedded as ``data:`` URIs, so the page needs no
network and no asset vendoring beyond the brand logos/fonts/QR — which the kit's own
``build.mjs`` vendors, giving us its self-containment proof for free.
"""

from __future__ import annotations

import base64
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Dict, List

from . import config, paths

PROJECT = "synthsite-kgxai"
STAGE_HTML = "synthsite_kgxai.html"


# ── data bundle per video ────────────────────────────────────────────────────────

def _data_uri(path: Path, mime: str) -> str:
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def _frame_index(frames_meta: dict) -> Dict[int, str]:
    idx = {}
    for w in frames_meta["windows"]:
        for fr in w["frames"]:
            idx[fr["frame_id"]] = fr["path"]
    return idx


def _poster_frame(graph: dict, frames_idx: Dict[int, str]) -> int:
    """The frame to show on the rail thumb + as the video poster: the emergent trigger's
    frame if a hazard emerged, else the first grounded region, else the earliest sample."""
    trig = graph.get("derived", {}).get("trigger")
    if trig and trig["where"]["frame_id"] in frames_idx:
        return trig["where"]["frame_id"]
    for e in graph["nodes"]["entities"]:
        for r in e.get("regions", []):
            if r["frame_id"] in frames_idx:
                return r["frame_id"]
    return sorted(frames_idx)[0]


def _video_bundle(v: dict) -> dict:
    art = paths.artifact_dir(v["video_id"])
    graph = json.loads((art / "graph.json").read_text())
    frames_meta = json.loads((art / "frames.json").read_text())
    mp4 = art / "clip.web.mp4"
    if not mp4.is_file():
        raise FileNotFoundError(f"{v['video_id']}: clip.web.mp4 missing — run `transcode` first ({mp4})")

    fidx = _frame_index(frames_meta)
    pfid = _poster_frame(graph, fidx)
    poster_path = art / fidx[pfid]

    return {
        "meta": {
            "video_id": v["video_id"], "generator": v["generator"], "label": v["label"],
            "resolved_label": v.get("resolved_label", ""), "duration_s": v["duration_s"],
            "native_fps": v["native_fps"], "hero": v["hero"], "note": v["note"],
        },
        "graph": graph,
        "video": {"src": _data_uri(mp4, "video/mp4"), "duration": v["duration_s"]},
        "poster": {"src": _data_uri(poster_path, "image/png"), "frame_id": pfid},
    }


# ── content block (the app) ───────────────────────────────────────────────────────

def _content_html(demo_css: str, kg_js: str, data_json: str) -> str:
    return f"""
  <style>
{demo_css}
  </style>

  <section class="vsx" id="explore">
    <div class="vsx-app" id="vsx-app">
      <aside class="vsx-rail" id="vsx-rail" aria-label="clips"></aside>
      <div class="vsx-pane">
        <div class="vsx-side" id="vsx-side">
          <div class="vsx-title" id="vsx-dd-title">—</div>
          <div class="vsx-sub" id="vsx-dd-sub"></div>
          <div class="vsx-stage">
            <video id="vsx-video" controls playsinline preload="metadata" muted></video>
            <svg id="vsx-overlay" class="vsx-overlay" viewBox="0 0 100 100" preserveAspectRatio="none"></svg>
          </div>
          <div class="vsx-tags" id="vsx-tags" aria-label="explainability criteria"></div>
          <div class="vsx-tag-note" id="vsx-tag-note"></div>
          <div class="vsx-reading" id="vsx-reading"></div>
          <div class="vsx-controls">
            <button class="vsx-jump" id="vsx-jump" type="button">Jump to the emergent hazard</button>
          </div>
          <div class="vsx-caption" id="vsx-caption"></div>
        </div>
        <div class="vsx-graph-area" id="vsx-graph-area">
          <div class="vsx-toolbar" id="vsx-toolbar"></div>
          <div class="vsx-legend" id="vsx-legend">
            <span class="l-scene">scene</span><span class="l-worker">worker</span><span class="l-load">load</span>
            <span class="l-machine">machinery</span><span class="l-event">event</span><span class="l-trigger">emergent hazard</span>
          </div>
          <div class="vsx-kg" id="vsx-kg"></div>
          <div class="vsx-kg-detail" id="vsx-kg-detail">Click a node or edge to inspect it — the video seeks and boxes where it happens.</div>
        </div>
      </div>
    </div>
  </section>

  <script type="application/json" id="vsx-data">{data_json}</script>
  <script>window.VSX = JSON.parse(document.getElementById("vsx-data").textContent);
  window.VSX.order = [];</script>
  <script>
{kg_js}
  </script>
"""


# ── page assembly (chrome preserved) ─────────────────────────────────────────────

def _fill_template(page_html: str, content: str) -> str:
    html = page_html
    html = html.replace("<title>Paper Title — Project Page</title>",
                        "<title>Hazard Detection — MINT Lab</title>")
    html = re.sub(r'<meta name="description"[^>]*>',
                  '<meta name="description" content="Agentic construction-safety hazard detection where the '
                  'hazard is an emergent property of a comprehensive scene knowledge graph. MINT Lab, SDSU.">',
                  html, count=1)
    html = html.replace("<body>", '<body class="accent-green">', 1)

    band = ('<div class="band-center">\n'
            '    <h1 class="band-title"><b>Hazard Detection</b></h1>\n'
            '    <p class="band-authors">Multimodal Intelligence Lab</p>\n'
            '    <p class="band-affil">South Dakota State University &middot; Dept. of Electrical Engineering '
            '&amp; Computer Science &middot; Multimodal Intelligence Lab</p>\n'
            '  </div>')
    html = re.sub(r'<div class="band-center">.*?</div>', lambda m: band, html, count=1, flags=re.DOTALL)

    # No marketing sections to jump to — drop the action buttons but keep the nav element.
    actions = '<nav class="band-actions" aria-label="Project links"></nav>'
    html = re.sub(r'<nav class="band-actions".*?</nav>', lambda m: actions, html, count=1, flags=re.DOTALL)

    html = re.sub(r'<main>.*?</main>', lambda m: "<main>\n" + content + "\n</main>", html, count=1, flags=re.DOTALL)
    return html


# ── build ────────────────────────────────────────────────────────────────────────

def build(run_bundle: bool = True) -> Path:
    gallery = config.gallery_config()["videos"]
    order = [v["video_id"] for v in gallery]

    bundles = {}
    for v in gallery:
        gpath = paths.artifact_dir(v["video_id"]) / "graph.json"
        if not gpath.is_file():
            raise FileNotFoundError(f"{v['video_id']}: graph.json missing — assemble it first ({gpath})")
        bundles[v["video_id"]] = _video_bundle(v)

    # Neutralize '=' -> = and '</' -> '<\/' inside the JSON island so the kit's build.mjs
    # asset scanner (which greps the whole HTML for src=/href=) can never match base64 padding.
    # JSON.parse restores them transparently in the browser.
    data_json = (json.dumps({"videos": bundles}, ensure_ascii=False)
                 .replace("</", "<\\/").replace("=", "\\u003d"))
    demo_css = (paths.DEMO_SITE_DIR / "demo.css").read_text()
    kg_js = (paths.DEMO_SITE_DIR / "kg.js").read_text()
    content = _content_html(demo_css, kg_js, data_json)
    # inject the real clip order after the '[]' placeholder so ids stay a JS array literal
    content = content.replace("window.VSX.order = [];", "window.VSX.order = " + json.dumps(order) + ";")

    page_html = (paths.MINT_DEMO_PAGES / "page.html").read_text()
    final = _fill_template(page_html, content)

    (paths.DEMO_SITE_DIR / STAGE_HTML).write_text(final)  # committed source copy
    if not run_bundle:
        return paths.DEMO_SITE_DIR / STAGE_HTML

    # stage inside the MINT kit so build.mjs vendors ../brand/ relative to itself, then copy
    # the self-contained dist into this project and clean the kit back up.
    stage = paths.MINT_DEMO_PAGES / STAGE_HTML
    stage.write_text(final)
    try:
        proc = subprocess.run(["node", "build.mjs", STAGE_HTML, PROJECT],
                              cwd=str(paths.MINT_DEMO_PAGES), capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"build.mjs failed:\n{proc.stdout}\n{proc.stderr}")
        print(proc.stdout.strip())
        src_dist = paths.MINT_DEMO_PAGES / "dist" / PROJECT
        out_dist = paths.DEMO_DIST_DIR / PROJECT
        if out_dist.exists():
            shutil.rmtree(out_dist)
        out_dist.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src_dist, out_dist)
        shutil.rmtree(src_dist, ignore_errors=True)
    finally:
        stage.unlink(missing_ok=True)
    return paths.DEMO_DIST_DIR / PROJECT


def main() -> int:
    out = build(run_bundle=True)
    print(f"demo written to {out}")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
