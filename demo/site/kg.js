/* synthsite-kgxai — interactive comprehensive scene graph, two-pane app. Dependency-free,
   inlined into the page by render_demo.py. Reads window.VSX (one v3.0 scene graph + one
   web-mp4 + a poster per clip). Left rail lists the clips; the right pane plays the selected
   clip and shows a FORCE-DIRECTED graph of the whole scene (scenes + entities + events, wired
   by the relations layer). No hazard node exists: the danger is EMERGENT — the graph's
   `derived` block names it and the trigger subgraph (worker —under→ suspended load) glows red.
   Click a node/edge and the video seeks to when it happened and boxes where. Vanilla SVG +
   a hand-rolled physics sim (Coulomb repulsion + Hooke springs + mass-weighted gravity):
   co-occurring nodes attract, recurring/heavier nodes pull central. No network, no libraries. */
(function () {
  "use strict";
  var VSX = window.VSX || { videos: {}, order: [] };
  var SVGNS = "http://www.w3.org/2000/svg";
  var COLORS = { scene: "#64748b", worker: "#0033a0", load: "#b8860b",
                 machine: "#6b7280", struct: "#94a3b8", event: "#7b5ea7" };
  var DANGER = "#c0392b";
  // entity.kind -> visual class (people / the liftable object / machinery / everything else)
  var KIND2CLS = { worker: "worker", load: "load", crane: "machine", machinery: "machine",
                   vehicle: "machine", rigging: "struct", structure: "struct", material: "struct", other: "struct" };
  var CATS = [
    { key: "scene", label: "Scenes", cls: ["scene"] },
    { key: "worker", label: "People", cls: ["worker"] },
    { key: "object", label: "Objects", cls: ["load", "machine", "struct"] },
    { key: "event", label: "Events", cls: ["event"] },
    { key: "rel", label: "Relations", edges: true },
  ];

  var state = {
    id: null, g: null, derived: null, ent: {}, frameT: {},
    video: null, overlay: null,
    model: null, view: { k: 1, x: 0, y: 0 }, raf: 0,
    toggles: { scene: true, worker: true, object: true, event: true, rel: true },
    nodeEls: {}, edgeEls: [], svg: null, gWorld: null, sel: null,
  };

  function el(tag, attrs, kids) {
    var e = document.createElement(tag);
    for (var k in (attrs || {})) {
      if (k === "class") e.className = attrs[k];
      else if (k === "html") e.innerHTML = attrs[k];
      else e.setAttribute(k, attrs[k]);
    }
    (kids || []).forEach(function (c) { e.appendChild(typeof c === "string" ? document.createTextNode(c) : c); });
    return e;
  }
  function S(tag, attrs, kids) {
    var e = document.createElementNS(SVGNS, tag);
    for (var k in (attrs || {})) e.setAttribute(k, attrs[k]);
    (kids || []).forEach(function (c) { e.appendChild(c); });
    return e;
  }
  function by(id, root) { return (root || document).querySelector(id); }
  function pct(x) { return Number(x) * 100; }
  function clip(s, n) { return s && s.length > n ? s.slice(0, n - 1) + "…" : (s || ""); }

  // ── left rail: the clip list ─────────────────────────────────────────────────
  function renderClipList() {
    var rail = by("#vsx-rail");
    if (!rail) return;
    rail.innerHTML = "";
    var groups = [{ key: "haz", title: "Hazard-profile", ids: [] }, { key: "safe", title: "Safe", ids: [] }];
    VSX.order.forEach(function (id) {
      (VSX.videos[id].meta.label === "unsafe" ? groups[0] : groups[1]).ids.push(id);
    });
    groups.forEach(function (grp) {
      if (!grp.ids.length) return;
      rail.appendChild(el("div", { "class": "vsx-rail-group" }, [grp.title + " (" + grp.ids.length + ")"]));
      grp.ids.forEach(function (id) {
        var v = VSX.videos[id], m = v.meta, haz = v.graph.derived.hazard;
        var img = el("img", { alt: "" });
        if (v.poster) img.setAttribute("src", v.poster.src);
        var btn = el("button", { "class": "vsx-clip", "data-id": id }, [
          img,
          el("div", { "class": "cn" }, [
            el("div", { "class": "cid" }, [id]),
            el("div", { "class": "csub" }, [
              el("span", { "class": "vsx-dot " + (haz ? "haz" : "safe") }), m.generator,
            ]),
          ]),
        ]);
        btn.addEventListener("click", function () { selectVideo(id); });
        rail.appendChild(btn);
      });
    });
  }

  function selectVideo(id) {
    Array.prototype.forEach.call(document.querySelectorAll(".vsx-clip"), function (c) {
      c.classList.toggle("active", c.getAttribute("data-id") === id);
    });
    renderPane(id);
  }

  // ── right pane: video + reading chip + force graph ───────────────────────────
  function renderPane(id) {
    var v = VSX.videos[id], m = v.meta, g = v.graph;
    state.id = id; state.g = g; state.derived = g.derived;
    state.ent = {}; g.nodes.entities.forEach(function (e) { state.ent[e.id] = e; });
    state.frameT = {};
    g.nodes.entities.forEach(function (e) { (e.regions || []).forEach(function (r) { state.frameT[r.frame_id] = r.t_s; }); });

    by("#vsx-dd-title").textContent = id;
    by("#vsx-dd-sub").textContent = m.generator + "  ·  " + m.duration_s + "s  ·  " + m.note;

    var video = by("#vsx-video");
    video.setAttribute("poster", v.poster ? v.poster.src : "");
    video.setAttribute("src", v.video.src);
    video.load();
    state.video = video;
    state.overlay = by("#vsx-overlay");
    if (!video._wired) {
      video.addEventListener("timeupdate", onTime);
      video.addEventListener("seeked", onTime);
      video.addEventListener("play", clearOverlay);
      video._wired = true;
    }
    clearOverlay();

    renderReading(g, m);
    renderTags();
    buildForceModel(g);
    renderForce();
  }

  // ── explainability tags: Counterfactual · Faithful · Grounded ────────────────
  function heaviestEntity() {
    return state.g.nodes.entities.slice().sort(function (a, b) { return (b.regions || []).length - (a.regions || []).length; })[0];
  }
  function counterfactualText() {
    var d = state.derived, g = state.g;
    if (d.hazard && d.trigger) {
      return "Counterfactual — if " + clip(entLbl(d.trigger.worker), 42) + " stepped clear of the load's column, or the load were set down, no hazard would emerge.";
    }
    var anySusp = g.nodes.entities.some(function (e) { return e.kind === "load" && /suspend/i.test(e.state || ""); });
    if (anySusp) return "Counterfactual — a load IS suspended here; if a worker stepped into the column beneath it, the hazard would emerge.";
    return "Counterfactual — if a load were hoisted into a worker's column, the hazard would emerge — none is here.";
  }
  function renderTags() {
    var tb = by("#vsx-tags"), note = by("#vsx-tag-note");
    if (!tb) return;
    tb.innerHTML = "";
    var specs = [
      { k: "counterfactual", label: "Counterfactual", run: function () { clearOverlay(); return counterfactualText(); } },
      { k: "faithful", label: "Faithful", run: function () {
          return "Faithful — this verdict is computed only from the graph on the right (a pure function of it); the validator refuses any graph whose reading disagrees. What you see IS the reasoning."; } },
      { k: "grounded", label: "Grounded", run: function () {
          var d = state.derived;
          if (d.hazard && d.trigger) {
            showTrigger(d.trigger);
            var t = state.frameT[d.trigger.where.frame_id];
            return "Grounded — every claim ties to a moment and a boxed frame. The worker is boxed on the video now" + (t != null ? " at t=" + t + "s." : ".");
          }
          var e = heaviestEntity();
          if (e) boxEntity(e);
          return "Grounded — every claim ties to a moment and a boxed frame" + (e ? "; " + clip(e.canonical_label, 40) + " is boxed on the video now." : "."); } },
    ];
    specs.forEach(function (s) {
      var b = el("button", { "class": "vsx-tag", type: "button", "data-x": s.k }, [s.label]);
      b.addEventListener("click", function () {
        Array.prototype.forEach.call(tb.children, function (c) { c.classList.remove("active"); });
        b.classList.add("active");
        if (note) note.textContent = s.run();
      });
      tb.appendChild(b);
    });
    if (note) note.textContent = "Three ways this explanation earns trust — click a tag.";
  }

  // ── the emergent reading chip ────────────────────────────────────────────────
  function renderReading(g, m) {
    var d = g.derived, box = by("#vsx-reading");
    box.className = "vsx-reading " + (d.hazard ? "haz" : "safe");
    var agree = (m.label === "unsafe") === d.hazard;
    box.innerHTML = "";
    box.appendChild(el("div", { "class": "rv" }, [el("span", { "class": "d" }),
      d.hazard ? "HAZARD emerges" : "No hazard emerges"]));
    box.appendChild(el("div", { "class": "rnote" }, [d.note]));
    box.appendChild(el("div", { "class": "rrow" }, [
      el("span", { "class": "vsx-chip" }, ["confidence " + Math.round(d.confidence * 100) + "%"]),
      el("span", { "class": "vsx-chip" }, ["ground truth: " + m.label]),
      el("span", { "class": "vsx-chip " + (agree ? "ok" : "bad") }, [agree ? "✓ agrees with label" : "≠ disagrees with label"]),
    ]));

    var jump = by("#vsx-jump");
    if (d.hazard && d.trigger) {
      jump.textContent = "▶ Jump to the emergent hazard";
      jump.disabled = false;
      jump.onclick = function () { showTrigger(d.trigger); };
      by("#vsx-caption").textContent = "The red subgraph is the hazard read out of the scene — click it, or “Jump”.";
    } else {
      jump.textContent = "No hazard emerges";
      jump.disabled = true;
      jump.onclick = null;
      by("#vsx-caption").textContent = d.note;
    }
  }

  // ── force model ──────────────────────────────────────────────────────────────
  function areaSize() {
    var a = by("#vsx-graph-area");
    var r = a ? a.getBoundingClientRect() : { width: 900, height: 460 };
    return { w: Math.max(320, r.width), h: Math.max(240, r.height) };
  }

  function buildForceModel(g) {
    var sz = areaSize(), cx = sz.w / 2, cy = sz.h / 2;
    var nodes = [], byId = {};
    function add(id, cls, label, ref, persist) {
      var n = { id: id, cls: cls, label: label, ref: ref, deg: 0, persist: persist || 0,
                x: 0, y: 0, vx: 0, vy: 0, pinned: false, hidden: false };
      nodes.push(n); byId[id] = n; return n;
    }
    g.nodes.scenes.forEach(function (s) { add(s.id, "scene", s.label, s, (s.time_range_s[1] - s.time_range_s[0])); });
    g.nodes.entities.forEach(function (e) {
      add(e.id, KIND2CLS[e.kind] || "struct", e.canonical_label, e, (e.regions || []).length);
    });
    g.nodes.events.forEach(function (v) { add(v.id, "event", v.label || v.summary, v, 1); });

    var trig = g.derived.trigger, tset = {};
    if (trig) { tset[trig.worker] = tset[trig.load] = 1; }

    var edges = [];
    function link(a, b, weight, kind, ref, isTrig) {
      if (!byId[a] || !byId[b] || a === b) return;
      edges.push({ a: a, b: b, w: weight, kind: kind, ref: ref, trigger: !!isTrig });
      byId[a].deg++; byId[b].deg++;
    }
    // placement: each entity/event sits in its scene(s) — weak, keeps scenes near their content
    g.nodes.entities.forEach(function (e) { (e.scene_ids || []).forEach(function (s) { link(e.id, s, 0.5, "placement"); }); });
    g.nodes.events.forEach(function (v) { (v.scene_ids || []).forEach(function (s) { link(v.id, s, 0.5, "placement"); }); });
    // participation: an event and each entity it involves co-occur
    g.nodes.events.forEach(function (v) { (v.participants || []).forEach(function (p) { link(v.id, p.entity_id, 1.1, "participation"); }); });
    // spatial: geometric co-location (the trigger edge is flagged)
    g.relations.spatial.forEach(function (s) {
      link(s.subject, s.object, 1.6, "spatial", s, trig && s.id === trig.spatial_id);
    });
    // possession: crane hoists load, worker operates machine …
    g.relations.possession.forEach(function (p) { link(p.controller, p.controlled, 1.3, "possession", p); });
    // causal: event -> event
    g.relations.causal.forEach(function (c) { link(c.cause, c.effect, 1.0, "causal", c); });

    // mass ∝ 1 + degree + temporal persistence (recurring/connected nodes are heavier → central)
    nodes.forEach(function (n, i) {
      n.mass = 1 + 0.5 * n.deg + 0.35 * Math.min(n.persist, 9);
      n.trigger = !!tset[n.id];
      var ga = i * 2.399963229728653;                       // golden-angle spread (deterministic, no RNG)
      var rr = 40 + 34 * Math.sqrt(i + 1);
      n.x = cx + rr * Math.cos(ga); n.y = cy + rr * Math.sin(ga);
    });

    state.model = { nodes: nodes, byId: byId, edges: edges, w: sz.w, h: sz.h, cx: cx, cy: cy, alpha: 1 };
    applyToggles();
    for (var s = 0; s < 60; s++) stepForce();               // pre-warm so the first paint is already spread
    state.model.alpha = 0.6;                                 // leave some energy for a visible live settle
    fitView();
  }

  function applyToggles() {
    var m = state.model; if (!m) return;
    m.nodes.forEach(function (n) {
      var on = true;
      CATS.forEach(function (c) { if (!c.edges && c.cls.indexOf(n.cls) >= 0 && !state.toggles[c.key]) on = false; });
      n.hidden = !on;
    });
    m.edges.forEach(function (e) {
      e.hidden = !state.toggles.rel || m.byId[e.a].hidden || m.byId[e.b].hidden;
    });
  }

  function stepForce() {
    var m = state.model; if (!m) return;
    var vis = m.nodes.filter(function (n) { return !n.hidden; });
    var i, j, a, b, dx, dy, d2, d, f;
    // Coulomb repulsion (O(n^2), trivial at n<=~30)
    for (i = 0; i < vis.length; i++) {
      a = vis[i];
      for (j = i + 1; j < vis.length; j++) {
        b = vis[j];
        dx = a.x - b.x; dy = a.y - b.y; d2 = dx * dx + dy * dy || 0.01; d = Math.sqrt(d2);
        f = (3600 * m.alpha) / d2;
        var ux = dx / d, uy = dy / d;
        a.vx += (f * ux) / a.mass; a.vy += (f * uy) / a.mass;
        b.vx -= (f * ux) / b.mass; b.vy -= (f * uy) / b.mass;
      }
    }
    // Hooke springs along visible edges (rest length shorter for stronger co-occurrence → closer)
    m.edges.forEach(function (e) {
      if (e.hidden) return;
      a = m.byId[e.a]; b = m.byId[e.b];
      dx = b.x - a.x; dy = b.y - a.y; d = Math.sqrt(dx * dx + dy * dy) || 0.01;
      var rest = 205 / Math.sqrt(e.w);
      f = 0.02 * m.alpha * (d - rest);
      var ux = dx / d, uy = dy / d;
      a.vx += (f * ux) / a.mass; a.vy += (f * uy) / a.mass;
      b.vx -= (f * ux) / b.mass; b.vy -= (f * uy) / b.mass;
    });
    // centering gravity ∝ mass (heavier = more central)
    vis.forEach(function (n) {
      n.vx += 0.0013 * m.alpha * n.mass * (m.cx - n.x);
      n.vy += 0.0013 * m.alpha * n.mass * (m.cy - n.y);
      if (n.pinned) { n.vx = n.vy = 0; return; }
      n.vx *= 0.86; n.vy *= 0.86;
      var sp = Math.sqrt(n.vx * n.vx + n.vy * n.vy);
      if (sp > 12) { n.vx *= 12 / sp; n.vy *= 12 / sp; }     // clamp runaway velocity
      n.x += n.vx; n.y += n.vy;
    });
    if (m.alpha > 0.03) m.alpha *= 0.985;                    // cool down
  }

  // ── render + animate ─────────────────────────────────────────────────────────
  function renderForce() {
    var mount = by("#vsx-kg"); if (!mount || !state.model) return;
    if (state.raf) { cancelAnimationFrame(state.raf); state.raf = 0; }
    mount.innerHTML = "";
    var m = state.model;
    var gWorld = S("g", {});
    var edgeL = S("g", {}), nodeL = S("g", {});
    gWorld.appendChild(edgeL); gWorld.appendChild(nodeL);
    var svg = S("svg", { viewBox: "0 0 " + m.w + " " + m.h, role: "img", "aria-label": "scene knowledge graph" }, [gWorld]);
    mount.appendChild(svg);
    state.svg = svg; state.gWorld = gWorld; state.nodeEls = {}; state.edgeEls = [];

    m.edges.forEach(function (e) {
      var line = S("line", { "class": "edge" + (e.trigger ? " trigger" : ""),
        "stroke-width": e.trigger ? 3 : (0.7 + e.w * 0.5), opacity: e.trigger ? 0.95 : 0.55 });
      if (e.kind === "spatial" || e.kind === "causal" || e.trigger) {
        line.style.cursor = "pointer";
        line.addEventListener("click", function (ev) { ev.stopPropagation(); onEdge(e); });
      }
      edgeL.appendChild(line); e._el = line; state.edgeEls.push(e);
    });

    m.nodes.forEach(function (n) {
      var col = n.cls === "event" ? COLORS.event : (COLORS[n.cls] || "#888");
      var r = 7 + 2.4 * Math.sqrt(n.mass);
      var grp = S("g", { "class": "node" + (n.trigger ? " trigger" : ""), tabindex: 0 });
      grp.appendChild(S("circle", { "class": "halo", r: r + 5, cx: 0, cy: 0 }));
      grp.appendChild(S("circle", { "class": "ring", r: r, cx: 0, cy: 0, fill: col,
        stroke: n.trigger ? DANGER : "#fff", "stroke-width": n.trigger ? 3 : 1.5 }));
      grp.appendChild(S("text", { x: r + 3, y: 4, "font-size": 10.5, "font-weight": 700, fill: "#1a1a1a",
        stroke: "#fff", "stroke-width": 3, "stroke-linejoin": "round", "paint-order": "stroke" },
        [document.createTextNode(clip(n.label, 18))]));
      grp.addEventListener("click", function (ev) { ev.stopPropagation(); selectNode(n); });
      grp.addEventListener("keypress", function (ev) { if (ev.key === "Enter") selectNode(n); });
      wireDrag(grp, n);
      nodeL.appendChild(grp); n._el = grp; n._r = r; state.nodeEls[n.id] = n;
    });

    wirePanZoom(svg);
    applyView();
    paint();
    var live = 240;                                          // ~4s of live settling, then idle
    function tick() {
      stepForce(); paint();
      if (--live > 0 && state.model && state.model.alpha > 0.03) state.raf = requestAnimationFrame(tick);
      else state.raf = 0;
    }
    if (typeof requestAnimationFrame === "function") state.raf = requestAnimationFrame(tick);
    selectNode(defaultNode());
  }

  function paint() {
    var m = state.model; if (!m) return;
    m.edges.forEach(function (e) {
      var a = m.byId[e.a], b = m.byId[e.b];
      e._el.setAttribute("x1", a.x); e._el.setAttribute("y1", a.y);
      e._el.setAttribute("x2", b.x); e._el.setAttribute("y2", b.y);
      e._el.style.display = e.hidden ? "none" : "";
    });
    m.nodes.forEach(function (n) {
      n._el.setAttribute("transform", "translate(" + n.x + "," + n.y + ")");
      n._el.style.display = n.hidden ? "none" : "";
    });
  }

  function reheat() { if (state.model) { state.model.alpha = 0.6; if (!state.raf) renderLoopKick(); } }
  function renderLoopKick() {
    var live = 200;
    function tick() { stepForce(); paint(); if (--live > 0 && state.model.alpha > 0.03) state.raf = requestAnimationFrame(tick); else state.raf = 0; }
    if (typeof requestAnimationFrame === "function") state.raf = requestAnimationFrame(tick);
    else { for (var i = 0; i < 60; i++) stepForce(); paint(); }
  }

  // ── view transform (zoom / pan / fit) ────────────────────────────────────────
  function applyView() { if (state.gWorld) state.gWorld.setAttribute("transform",
    "translate(" + state.view.x + "," + state.view.y + ") scale(" + state.view.k + ")"); }
  function fitView() {
    var m = state.model; if (!m) return;
    var vis = m.nodes.filter(function (n) { return !n.hidden; });
    if (!vis.length) return;
    var xs = vis.map(function (n) { return n.x; }), ys = vis.map(function (n) { return n.y; });
    var minx = Math.min.apply(null, xs) - 50, maxx = Math.max.apply(null, xs) + 170;  // right pad for labels
    var miny = Math.min.apply(null, ys) - 45, maxy = Math.max.apply(null, ys) + 45;
    var k = Math.min(m.w / (maxx - minx), m.h / (maxy - miny), 1.6);
    state.view = { k: k, x: (m.w - k * (minx + maxx)) / 2, y: (m.h - k * (miny + maxy)) / 2 };
    applyView();
  }
  function zoomBy(f) {
    var m = state.model; if (!m) return;
    var k1 = Math.max(0.3, Math.min(4, state.view.k * f));
    state.view.x = m.w / 2 - (m.w / 2 - state.view.x) * (k1 / state.view.k);
    state.view.y = m.h / 2 - (m.h / 2 - state.view.y) * (k1 / state.view.k);
    state.view.k = k1; applyView();
  }
  function wirePanZoom(svg) {
    svg.addEventListener("wheel", function (e) {
      e.preventDefault();
      var rect = svg.getBoundingClientRect(), sc = state.model.w / rect.width;
      var mx = (e.clientX - rect.left) * sc, my = (e.clientY - rect.top) * sc;
      var k0 = state.view.k, k1 = Math.max(0.3, Math.min(4, k0 * (e.deltaY < 0 ? 1.12 : 0.89)));
      state.view.x = mx - (mx - state.view.x) * (k1 / k0);
      state.view.y = my - (my - state.view.y) * (k1 / k0);
      state.view.k = k1; applyView();
    }, { passive: false });
    var pan = null;
    svg.addEventListener("pointerdown", function (e) {
      if (e.target.closest && e.target.closest(".node")) return;
      pan = { x: e.clientX, y: e.clientY, vx: state.view.x, vy: state.view.y, sc: state.model.w / svg.getBoundingClientRect().width };
      svg.classList.add("grabbing");
    });
    window.addEventListener("pointermove", function (e) {
      if (!pan) return;
      state.view.x = pan.vx + (e.clientX - pan.x) * pan.sc;
      state.view.y = pan.vy + (e.clientY - pan.y) * pan.sc;
      applyView();
    });
    window.addEventListener("pointerup", function () { pan = null; svg.classList.remove("grabbing"); });
  }
  function wireDrag(grp, n) {
    var drag = null;
    grp.addEventListener("pointerdown", function (e) {
      e.stopPropagation();
      var svg = state.svg, rect = svg.getBoundingClientRect(), sc = state.model.w / rect.width;
      drag = { sc: sc, rect: rect };
      n.pinned = true;
      try { grp.setPointerCapture(e.pointerId); } catch (err) {}
    });
    grp.addEventListener("pointermove", function (e) {
      if (!drag) return;
      var mx = (e.clientX - drag.rect.left) * drag.sc, my = (e.clientY - drag.rect.top) * drag.sc;
      n.x = (mx - state.view.x) / state.view.k; n.y = (my - state.view.y) / state.view.k;
      n.vx = n.vy = 0; reheat(); paint();
    });
    grp.addEventListener("pointerup", function (e) { drag = null; try { grp.releasePointerCapture(e.pointerId); } catch (err) {} });
  }

  // ── toolbar (toggles + zoom) ─────────────────────────────────────────────────
  function renderToolbar() {
    var tb = by("#vsx-toolbar"); if (!tb) return;
    tb.innerHTML = "";
    CATS.forEach(function (c) {
      var b = el("button", { "class": "vsx-toggle on", "data-cat": c.key },
        [el("span", { "class": "sw" }), c.label]);
      b.addEventListener("click", function () {
        state.toggles[c.key] = !state.toggles[c.key];
        b.classList.toggle("on", state.toggles[c.key]);
        b.classList.toggle("off", !state.toggles[c.key]);
        applyToggles(); reheat(); paint();
      });
      tb.appendChild(b);
    });
    var zoom = el("div", { "class": "vsx-zoom" });
    [["−", function () { zoomBy(0.83); }], ["＋", function () { zoomBy(1.2); }], ["⤢", fitView]].forEach(function (z) {
      var zb = el("button", { type: "button", title: "zoom" }, [z[0]]); zb.addEventListener("click", z[1]); zoom.appendChild(zb);
    });
    tb.appendChild(zoom);
  }

  function defaultNode() {
    var m = state.model;
    if (state.derived.trigger) return m.byId[state.derived.trigger.worker];
    // else the heaviest visible node (the most central actor)
    var vis = m.nodes.filter(function (n) { return !n.hidden; });
    return vis.sort(function (a, b) { return b.mass - a.mass; })[0] || m.nodes[0];
  }

  // ── selection → detail panel + drive the video ───────────────────────────────
  function selectNode(n) {
    if (!n) return;
    state.sel = n.id;
    Object.keys(state.nodeEls).forEach(function (id) { state.nodeEls[id]._el.classList.toggle("sel", id === n.id); });
    var detail = by("#vsx-kg-detail"); detail.innerHTML = "";
    var rows = [];
    function kv(k, val) { rows.push(el("div", { "class": "kv", html: "<b>" + k + ":</b> " + val })); }

    if (n.cls === "scene") {
      var s = n.ref;
      detail.appendChild(el("h4", {}, ["Scene — " + s.label]));
      if (s.visible_cues) rows.push(el("div", { "class": "kv" }, [s.visible_cues]));
      kv("when", fmtRange(s.time_range_s));
      seekTo(s.time_range_s[0], []);
    } else if (n.cls === "event") {
      var v = n.ref;
      detail.appendChild(el("h4", {}, ["Event — " + (v.label || "action")]));
      rows.push(el("div", { "class": "kv" }, [v.summary]));
      kv("when", fmtRange(v.time_range_s));
      seekTo(v.time_range_s[0], (v.participants || []).map(function (p) { return p.entity_id; }));
    } else {
      var e = n.ref;
      detail.appendChild(el("h4", {}, [e.kind + " — " + clip(e.canonical_label, 40)]));
      if (e.visible_attributes) kv("attributes", e.visible_attributes);
      if (e.state) kv("state", e.state);
      kv("seen on", (e.regions || []).length + " sampled moment(s)");
      if (n.trigger && state.derived.trigger) { showTrigger(state.derived.trigger); }
      else { boxEntity(e); }
    }
    rows.forEach(function (r) { detail.appendChild(r); });
  }

  function onEdge(e) {
    var detail = by("#vsx-kg-detail"); detail.innerHTML = "";
    if (e.trigger && state.derived.trigger) {
      detail.appendChild(el("h4", {}, ["Emergent hazard"]));
      detail.appendChild(el("div", { "class": "kv" }, [state.derived.note]));
      detail.appendChild(el("div", { "class": "cf", html:
        "<b>counterfactual — </b><span class='cft'>if the worker stepped out of the column beneath the suspended load, no hazard would emerge.</span>" }));
      showTrigger(state.derived.trigger);
      return;
    }
    var a = state.ent[e.a], b = state.ent[e.b], r = e.ref || {};
    detail.appendChild(el("h4", {}, [e.kind === "possession" ? "Handling" : (e.kind === "causal" ? "Cause → effect" : "Spatial relation")]));
    if (e.kind === "spatial") {
      detail.appendChild(el("div", { "class": "kv" }, [entLbl(e.a) + " " + (r.relation || "near") + " " + entLbl(e.b)]));
      if (r.note) detail.appendChild(el("div", { "class": "kv" }, [r.note]));
      seekTo(r.time_range_s ? r.time_range_s[0] : 0, [e.a, e.b]);
    } else if (e.kind === "causal") {
      detail.appendChild(el("div", { "class": "kv", html: "<b>" + (r.type || "causes") + ":</b> " + (r.evidence || "") }));
      if (r.counterfactual) detail.appendChild(el("div", { "class": "cf", html: "<span class='cft'>counterfactual — " + r.counterfactual + "</span>" }));
    } else {
      detail.appendChild(el("div", { "class": "kv" }, [entLbl(e.a) + " " + (r.type || "handles") + " " + entLbl(e.b)]));
      seekTo(r.time_range_s ? r.time_range_s[0] : 0, [e.a, e.b]);
    }
  }
  function entLbl(id) { var e = state.ent[id]; return e ? clip(e.canonical_label, 24) : id; }
  function fmtRange(r) { return (r && r.length === 2) ? (r[0] + "–" + r[1] + "s") : "—"; }

  // ── video overlay ─────────────────────────────────────────────────────────────
  function regionOnFrame(entId, fid) {
    var e = state.ent[entId]; if (!e) return null;
    var hit = (e.regions || []).filter(function (r) { return r.frame_id === fid; })[0];
    return hit || (e.regions || [])[0] || null;
  }
  function nearest(entId, t) {
    var e = state.ent[entId]; if (!e || !e.regions.length) return null;
    return e.regions.slice().sort(function (a, b) { return Math.abs(a.t_s - t) - Math.abs(b.t_s - t); })[0];
  }
  function boxEntity(e) {
    var r = (e.regions || [])[0]; if (!r) { clearOverlay(); return; }
    state.video.pause(); state.video.currentTime = r.t_s;
    drawOverlay([{ bbox: r.bbox, cls: KIND2CLS[e.kind] || "struct", label: e.canonical_label }]);
    by("#vsx-caption").textContent = "Boxed: " + clip(e.canonical_label, 40);
  }
  function seekTo(t, entIds) {
    if (!state.video) return;
    state.video.pause(); state.video.currentTime = t || 0;
    var boxes = [];
    (entIds || []).forEach(function (id) {
      var r = nearest(id, t || 0); var e = state.ent[id];
      if (r && e) boxes.push({ bbox: r.bbox, cls: KIND2CLS[e.kind] || "struct", label: e.canonical_label });
    });
    drawOverlay(boxes);
  }
  function showTrigger(trig) {
    if (!state.video) return;
    var kf = trig.where.frame_id, t = state.frameT[kf] != null ? state.frameT[kf] : trig.when[0];
    state.video.pause(); state.video.currentTime = t;
    var boxes = [{ bbox: trig.where.bbox, cls: "worker", label: entLbl(trig.worker) }];
    var lr = regionOnFrame(trig.load, kf);
    if (lr) boxes.push({ bbox: lr.bbox, cls: "load", label: entLbl(trig.load), emphasis: true });
    drawOverlay(boxes);
    by("#vsx-caption").textContent = "Paused on the emergent hazard — the worker is boxed inside the suspended load's fall zone (shaded).";
  }
  function clearOverlay() { if (state.overlay) state.overlay.innerHTML = ""; }
  function drawOverlay(boxes) {
    var ov = state.overlay; if (!ov) return;
    ov.innerHTML = "";
    boxes.forEach(function (b) {
      var color = b.cls === "worker" ? COLORS.worker : b.cls === "load" ? COLORS.load : (COLORS[b.cls] || "#555");
      var x = pct(b.bbox[0]), y = pct(b.bbox[1]), w = pct(b.bbox[2] - b.bbox[0]), h = pct(b.bbox[3] - b.bbox[1]);
      if (b.emphasis) ov.appendChild(S("rect", { x: x, y: y, width: w, height: (100 - y),
        fill: "rgba(192,57,43,0.16)", stroke: "none" }));   // the fall zone: column dropping from the load
      ov.appendChild(S("rect", { x: x, y: y, width: w, height: h, fill: "none", stroke: color, "stroke-width": 0.9, rx: 1 }));
      ov.appendChild(S("text", { x: x + 0.6, y: Math.max(y - 0.8, 2.6), fill: color, "font-size": 3.4, "font-weight": 700 },
        [document.createTextNode(clip(b.label, 22))]));
    });
  }
  function onTime() {
    if (!state.video || !state.g || state.video.paused) return;  // keep intentional (jump/click) overlays clean
    var t = state.video.currentTime, seen = {}, boxes = [];
    state.g.nodes.entities.forEach(function (e) {
      if (seen[e.id]) return;
      var r = (e.regions || []).filter(function (x) { return Math.abs(x.t_s - t) <= 0.4; })[0];
      if (r) { seen[e.id] = 1; boxes.push({ bbox: r.bbox, cls: KIND2CLS[e.kind] || "struct", label: e.canonical_label }); }
    });
    drawOverlay(boxes);
  }

  // ── responsive sizing: the app fills the viewport under the band (no page scroll) ──
  function sizeApp() {
    var app = by("#vsx-app"); if (!app) return;
    var top = app.getBoundingClientRect().top;
    var h = window.innerHeight - top;
    if (h > 260) app.style.height = h + "px";
  }

  function init() {
    if (!VSX.order || !VSX.order.length) return;
    renderClipList();
    renderToolbar();
    sizeApp();
    window.addEventListener("resize", function () {
      sizeApp();
      if (state.id) { buildForceModel(state.g); renderForce(); }
    });
    var hero = VSX.order.filter(function (id) { return VSX.videos[id].meta.hero; })[0] || VSX.order[0];
    selectVideo(hero);
  }

  // expose a tiny hook for the headless smoke test (no effect on the UI)
  window.VSXAPP = { selectVideo: selectVideo, state: state, stepForce: stepForce, toggle: function (k) {
    state.toggles[k] = !state.toggles[k]; applyToggles(); paint(); }, showTrigger: showTrigger };

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
