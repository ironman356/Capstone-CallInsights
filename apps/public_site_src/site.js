/* CallInsights public page: every section is drawn from window.CI_DATA (real totals only, see data.js). */
(function () {
  const D = window.CI_DATA;
  const GOOD = "#2f6fd8", BAD = "#c2417f", NEUTRAL = "#9aa3c7", INK = "#1d2659";
  const $ = (id) => document.getElementById(id);
  const pct = (v, d = 0) => (v === null || v === undefined ? "–" : `${(v * 100).toFixed(d)}%`);
  const pts = (v) => (v === null || v === undefined ? "–" : `${v > 0 ? "+" : ""}${(v * 100).toFixed(1)} pts`);
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  const fmt = (n) => Number(n).toLocaleString();

  /* tooltip */
  const tip = document.createElement("div");
  tip.className = "tip";
  document.body.appendChild(tip);
  document.addEventListener("mousemove", (e) => {
    const t = e.target.closest && e.target.closest("[data-tip]");
    if (!t) { tip.style.display = "none"; return; }
    tip.innerHTML = t.getAttribute("data-tip");
    tip.style.display = "block";
    tip.style.left = `${Math.min(e.clientX + 14, window.innerWidth - 300)}px`;
    tip.style.top = `${e.clientY + 14}px`;
  });

  const svg = (w, h, body, label) => `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(label)}">${body}</svg>`;
  const tile = (label, value, note) => `<div class="tile"><span>${esc(label)}</span><strong>${value}</strong><small>${esc(note)}</small></div>`;

  /* ---------------------------------------------------------------- overview */
  const O = D.overview;
  $("hero-calls").textContent = `${fmt(O.calls)}`;
  const months = Object.keys(O.months);
  $("kpis").innerHTML = [
    tile("Real calls analysed", fmt(O.calls), `${months[0] ?? ""} to ${months[months.length - 1] ?? ""}`),
    tile("Resolved", pct(O.resolved_rate), "in-call, no repeat call in 7 days"),
    tile("Issues discovered", O.issues, "from the customers' words"),
    tile("Agent behaviors", O.behaviors, "discovered from agent sentences"),
    tile("Coach gain", pts(D.policy.coach_gain), "estimated, on unseen March calls"),
  ].join("");
  $("outcome-def").textContent = O.outcome_definition;
  {
    const order = ["resolved", "follow-up needed", "callback requested", "escalated", "unresolved"];
    const rows = order.filter((k) => O.outcomes[k]).map((k) => [k, O.outcomes[k]]);
    const max = Math.max(...rows.map((r) => r[1]));
    const W = 760, rowH = 30, L = 160;
    let body = "";
    rows.forEach(([k, v], i) => {
      const w = ((W - L - 90) * v) / max, y = i * rowH;
      body += `<text x="${L - 10}" y="${y + 19}" text-anchor="end" font-size="13">${esc(k)}</text>`;
      body += `<rect x="${L}" y="${y + 6}" width="${w}" height="18" rx="4" fill="${k === "resolved" ? GOOD : NEUTRAL}" data-tip="${esc(k)}: ${fmt(v)} calls (${pct(v / O.calls, 1)})"/>`;
      body += `<text x="${L + w + 8}" y="${y + 19}" font-size="13" font-weight="700">${fmt(v)} · ${pct(v / O.calls)}</text>`;
    });
    $("outcomes").innerHTML = svg(W, rows.length * rowH + 4, body, "Calls by outcome");
  }

  /* ---------------------------------------------------------------- issues */
  $("issue-count").textContent = D.issues.length;
  {
    const W = 560, rowH = 30, L = 210, maxC = Math.max(...D.issues.map((i) => i.calls));
    let body = `<text x="${L}" y="12" class="axis">calls</text><text x="${W - 120}" y="12" class="axis">share resolved</text>`;
    D.issues.forEach((it, i) => {
      const y = 20 + i * rowH, w = ((W - L - 150) * it.calls) / maxC;
      body += `<text x="${L - 10}" y="${y + 16}" text-anchor="end" font-size="12.5">${esc(it.name)}</text>`;
      body += `<rect x="${L}" y="${y + 5}" width="${w}" height="16" rx="4" fill="#c8d3fb" data-tip="${esc(it.name)}: ${fmt(it.calls)} calls"/>`;
      body += `<text x="${L + w + 6}" y="${y + 17}" font-size="11.5" class="axis">${fmt(it.calls)}</text>`;
      body += `<rect x="${W - 120}" y="${y + 7}" width="100" height="12" rx="4" fill="#eceff8"/><rect x="${W - 120}" y="${y + 7}" width="${100 * it.resolved_rate}" height="12" rx="4" fill="${GOOD}" data-tip="${esc(it.name)}: ${pct(it.resolved_rate, 1)} resolved"/>`;
      body += `<text x="${W}" y="${y + 17}" text-anchor="end" font-size="12" font-weight="700">${pct(it.resolved_rate)}</text>`;
    });
    $("issue-chart").innerHTML = svg(W, 24 + D.issues.length * rowH, body, "Calls and resolution rate by issue");
  }
  {
    const box = $("issue-detail");
    const render = (idx) => {
      const it = D.issues[idx];
      box.innerHTML = `<div class="chips">${D.issues.map((x, i) => `<button class="chip ${i === idx ? "on" : ""}" data-i="${i}">${esc(x.name)}</button>`).join("")}</div>` +
        it.top_behaviors.map((b) => `<div class="bar-row"><div class="lbl"><span>${esc(b.name)}</span><span>${pct(b.share)}</span></div><div class="bar"><i style="width:${b.share * 100}%;background:${GOOD}"></i></div></div>`).join("") +
        `<p class="note">Share of ${esc(it.name)} calls where the agent did this.</p>`;
      box.querySelectorAll(".chip").forEach((c) => c.addEventListener("click", () => render(+c.dataset.i)));
    };
    render(0);
  }

  /* ---------------------------------------------------------------- matrix (sequential blue) */
  {
    const M = D.matrix, cw = 64, ch = 30, L = 270, T = 150;
    const vals = M.cells.flat().filter(Boolean).map((c) => c.rate);
    const lo = Math.min(...vals), hi = Math.max(...vals);
    const shade = (r) => {
      const t = hi > lo ? (r - lo) / (hi - lo) : 0.5;
      const a = [228, 234, 255], b = [29, 79, 168];
      return `rgb(${a.map((x, i) => Math.round(x + (b[i] - x) * t)).join(",")})`;
    };
    let body = "";
    M.behaviors.forEach((b, j) => {
      const x = L + j * cw + cw / 2;
      body += `<text transform="translate(${x},${T - 8}) rotate(-40)" font-size="11.5">${esc(b)}</text>`;
    });
    M.issues.forEach((iss, i) => {
      const y = T + i * ch;
      body += `<text x="${L - 10}" y="${y + 19}" text-anchor="end" font-size="12.5">${esc(iss)}</text>`;
      M.cells[i].forEach((c, j) => {
        const x = L + j * cw;
        if (!c) { body += `<rect x="${x + 1}" y="${y + 1}" width="${cw - 2}" height="${ch - 2}" rx="4" fill="#f4f6fb"/>`; return; }
        const dark = hi > lo && (c.rate - lo) / (hi - lo) > 0.55;
        body += `<rect x="${x + 1}" y="${y + 1}" width="${cw - 2}" height="${ch - 2}" rx="4" fill="${shade(c.rate)}" data-tip="${esc(iss)} · ${esc(M.behaviors[j])}<br>${pct(c.rate, 1)} resolved across ${fmt(c.calls)} calls"/>`;
        body += `<text x="${x + cw / 2}" y="${y + 19}" text-anchor="middle" font-size="11.5" font-weight="700" fill="${dark ? "#fff" : INK}" pointer-events="none">${pct(c.rate)}</text>`;
      });
    });
    $("matrix-chart").innerHTML = svg(L + M.behaviors.length * cw + 20, T + M.issues.length * ch + 10, body, "Resolution rate by issue and behavior") +
      `<div class="legend"><span><i style="background:${shade(lo)}"></i>${pct(lo)} resolved</span><span><i style="background:${shade(hi)}"></i>${pct(hi)} resolved</span><span><i style="background:#f4f6fb"></i>fewer than 50 calls</span></div>`;
  }

  /* ---------------------------------------------------------------- portfolio scatter */
  {
    const B = D.behaviors.filter((b) => b.effect !== null && b.actionable);
    const W = 900, H = 440, L = 60, R = 20, T = 20, Bm = 46;
    const ymax = Math.max(...B.map((b) => Math.abs(b.effect))) * 1.15;
    const x = (v) => L + v * (W - L - R), y = (v) => T + (1 - (v + ymax) / (2 * ymax)) * (H - T - Bm);
    const color = (v) => (v === "supported_positive" ? GOOD : v === "supported_negative" ? BAD : NEUTRAL);
    let body = `<line x1="${L}" x2="${W - R}" y1="${y(0)}" y2="${y(0)}" stroke="#cfd6ec"/>`;
    [0, 0.25, 0.5, 0.75, 1].forEach((g) => { body += `<text x="${x(g)}" y="${H - 22}" text-anchor="middle" class="axis">${g * 100}%</text>`; });
    body += `<text x="${(L + W) / 2}" y="${H - 4}" text-anchor="middle" class="axis">share of calls where agents do it</text>`;
    [-ymax, -ymax / 2, 0, ymax / 2, ymax].forEach((g) => { body += `<text x="${L - 8}" y="${y(g) + 4}" text-anchor="end" class="axis">${g > 0 ? "+" : ""}${(g * 100).toFixed(0)}</text>`; });
    body += `<text transform="translate(14,${(T + H - Bm) / 2}) rotate(-90)" text-anchor="middle" class="axis">effect on resolution (pts)</text>`;
    B.forEach((b) => {
      const strong = b.verdict === "supported_positive" || b.verdict === "supported_negative";
      body += `<circle cx="${x(b.coverage)}" cy="${y(b.effect)}" r="${strong ? 7 : 5}" fill="${color(b.verdict)}" stroke="#fff" stroke-width="2" data-tip="${esc(b.name)}<br>used in ${pct(b.coverage)} of calls · effect ${pts(b.effect)} (March ${pts(b.replication)})"/>`;
    });
    const labelled = B.filter((b) => b.verdict === "supported_positive" || b.verdict === "supported_negative")
      .map((b) => ({ b, ly: y(b.effect) + 4 })).sort((p, q) => p.ly - q.ly);
    labelled.forEach((p, i) => { if (i && p.ly - labelled[i - 1].ly < 16) p.ly = labelled[i - 1].ly + 16; });
    labelled.forEach(({ b, ly }) => {
      const px = x(b.coverage), right = px < W * 0.62;
      if (Math.abs(ly - 4 - y(b.effect)) > 2) body += `<line x1="${px}" y1="${y(b.effect)}" x2="${right ? px + 8 : px - 8}" y2="${ly - 4}" stroke="#9aa3c7"/>`;
      body += `<text x="${right ? px + 10 : px - 10}" y="${ly}" text-anchor="${right ? "start" : "end"}" font-size="12" font-weight="600">${esc(b.name)}</text>`;
    });
    $("portfolio-chart").innerHTML = svg(W, H, body, "Behavior usage against causal effect") +
      `<div class="legend"><span><i style="background:${GOOD}"></i>Raises resolution (supported)</span><span><i style="background:${BAD}"></i>Lowers resolution (supported)</span><span><i style="background:${NEUTRAL}"></i>Suggestive or no reliable effect</span></div>`;
  }

  /* ---------------------------------------------------------------- knowledge graph (bipartite) */
  {
    const issues = [...new Set(D.links.map((l) => l.issue))];
    const behs = [...new Set(D.links.map((l) => l.behavior))];
    const rowI = 34, rowB = Math.max(28, (issues.length * rowI) / Math.max(behs.length, 1));
    const H = Math.max(issues.length * rowI, behs.length * rowB) + 20, W = 900, xi = 250, xb = 640;
    const yi = (i) => 20 + i * rowI + (H - 20 - issues.length * rowI) / 2, yb = (j) => 20 + j * rowB + (H - 20 - behs.length * rowB) / 2;
    let body = "";
    D.links.forEach((l) => {
      const a = yi(issues.indexOf(l.issue)), b = yb(behs.indexOf(l.behavior));
      body += `<path class="edge" data-i="${esc(l.issue)}" data-b="${esc(l.behavior)}" d="M${xi},${a} C${(xi + xb) / 2},${a} ${(xi + xb) / 2},${b} ${xb},${b}" fill="none" stroke="${GOOD}" stroke-opacity=".35" stroke-width="${Math.min(8, 1 + (l.lift - 1) * 5)}" data-tip="${esc(l.issue)} → ${esc(l.behavior)}<br>${l.lift}× the usual rate · ${fmt(l.calls)} calls"/>`;
    });
    issues.forEach((n, i) => { body += `<circle cx="${xi}" cy="${yi(i)}" r="6" fill="#11999f"/><text x="${xi - 12}" y="${yi(i) + 4}" text-anchor="end" font-size="12.5" class="node" data-n="${esc(n)}">${esc(n)}</text>`; });
    behs.forEach((n, j) => { body += `<circle cx="${xb}" cy="${yb(j)}" r="6" fill="#7b55d9"/><text x="${xb + 12}" y="${yb(j) + 4}" font-size="12.5" class="node" data-n="${esc(n)}">${esc(n)}</text>`; });
    $("graph-chart").innerHTML = svg(W, H, body, "Issue to behavior links") +
      `<div class="legend"><span><i style="background:#11999f"></i>Issue</span><span><i style="background:#7b55d9"></i>Behavior</span><span>Hover a name to highlight its links</span></div>`;
    const edges = [...document.querySelectorAll("#graph-chart .edge")];
    document.querySelectorAll("#graph-chart .node").forEach((t) => {
      t.style.cursor = "pointer";
      t.addEventListener("mouseenter", () => edges.forEach((e) => {
        const on = e.dataset.i === t.dataset.n || e.dataset.b === t.dataset.n;
        e.setAttribute("stroke-opacity", on ? ".9" : ".08");
      }));
      t.addEventListener("mouseleave", () => edges.forEach((e) => e.setAttribute("stroke-opacity", ".35")));
    });
  }

  /* ---------------------------------------------------------------- causal effects (dot + CI, replication ring) */
  {
    const B = D.behaviors.filter((b) => b.verdict && b.verdict !== "no_reliable_effect").sort((a, b) => b.effect - a.effect);
    const W = 640, rowH = 30, L = 300, R = 20, T = 10;
    const lo = Math.min(...B.map((b) => Math.min(b.ci[0], b.replication))), hi = Math.max(...B.map((b) => Math.max(b.ci[1], b.replication)));
    const m = Math.max(Math.abs(lo), Math.abs(hi)) * 1.1;
    const x = (v) => L + ((v + m) / (2 * m)) * (W - L - R);
    let body = `<line x1="${x(0)}" x2="${x(0)}" y1="0" y2="${T + B.length * rowH}" stroke="#cfd6ec"/>`;
    B.forEach((b, i) => {
      const y = T + i * rowH + 15, c = b.effect > 0 ? GOOD : BAD;
      body += `<text x="${L - 10}" y="${y + 4}" text-anchor="end" font-size="12.5">${esc(b.name)}</text>`;
      body += `<line x1="${x(b.ci[0])}" x2="${x(b.ci[1])}" y1="${y}" y2="${y}" stroke="${c}" stroke-width="2" stroke-opacity=".5"/>`;
      body += `<circle cx="${x(b.replication)}" cy="${y}" r="6" fill="#fff" stroke="${c}" stroke-width="2" data-tip="${esc(b.name)}: March replication ${pts(b.replication)}"/>`;
      body += `<circle cx="${x(b.effect)}" cy="${y}" r="6" fill="${c}" data-tip="${esc(b.name)}: ${pts(b.effect)} (95% CI ${pts(b.ci[0])} to ${pts(b.ci[1])})"/>`;
    });
    [-m, 0, m].forEach((g) => { body += `<text x="${x(g)}" y="${T + B.length * rowH + 16}" text-anchor="middle" class="axis">${g > 0 ? "+" : ""}${(g * 100).toFixed(0)}</text>`; });
    $("effects-chart").innerHTML = svg(W, T + B.length * rowH + 24, body, "Causal effect of each behavior on resolution") +
      `<div class="legend"><span><i style="background:${GOOD}"></i>Jan–Feb estimate (line = 95% CI)</span><span><i style="background:#fff;border:2px solid ${GOOD}"></i>March replication</span></div>`;
  }
  {
    const P = D.policy;
    $("policy").innerHTML = `<div class="tiles">${[
      tile("Follow the coach", pts(P.coach_gain), `95% CI ${pts(P.coach_ci[0])} to ${pts(P.coach_ci[1])}`),
      tile("Best single behavior", pts(P.best_single_gain), P.best_single_behavior || ""),
      tile("Random behavior (control)", pts(P.random_gain), "no gain, as expected"),
    ].join("")}</div><p>Estimated change in resolution rate on March calls the models never saw, if agents did what the coach recommends.</p>
    <p class="note">Placebo test: ${P.placebo ? `${P.placebo.ci_excludes_zero} of ${P.placebo.behaviors_tested} fake behaviors showed an effect (should be 0)` : "–"}. These are adjusted observational estimates; a live A/B pilot is the next step.</p>`;
  }

  /* ---------------------------------------------------------------- risk model */
  {
    const R = D.risk_model, M = R.metrics;
    $("risk-kpis").innerHTML = [
      tile("Accuracy", pct(M.accuracy, 1), `${fmt(M.test_calls)} unseen March calls`),
      tile("AUC", `${M.auc_by_progress["25%"].toFixed(2)} → ${M.auc_by_progress["100%"].toFixed(2)}`, "after 25% of the call → at the end"),
      tile("Flagged right", pct(M.precision_unresolved), "of calls flagged 'won't resolve'"),
      tile("Calibration gap", pct(M.mean_calibration_gap, 1), `average (largest ${pct(M.max_calibration_gap, 1)})`),
    ].join("");
    // calibration
    const S = 260, P = 34, band = R.acm.acm_max_gap, s = (v) => P + v * (S - 2 * P);
    let c = `<polygon points="${s(0)},${S - s(band)} ${s(1 - band)},${S - s(1)} ${s(1)},${S - s(1)} ${s(1)},${S - s(1 - band)} ${s(band)},${S - s(0)} ${s(0)},${S - s(0)}" fill="#ddf5f3"/>`;
    c += `<line x1="${s(0)}" y1="${S - s(0)}" x2="${s(1)}" y2="${S - s(1)}" stroke="#9aa3c7" stroke-dasharray="4 4"/>`;
    const within = R.calibration.filter((b) => Math.abs(b.actual - b.predicted) <= band).length;
    R.calibration.forEach((b, i) => { c += `<circle cx="${s(b.predicted)}" cy="${S - s(b.actual)}" r="6" fill="${Math.abs(b.actual - b.predicted) <= band ? GOOD : BAD}" stroke="#fff" stroke-width="1.5" data-tip="Group ${i + 1}: predicted ${pct(b.predicted, 1)}, actual ${pct(b.actual, 1)} (${fmt(b.calls)} calls)"/>`; });
    c += `<text x="${S / 2}" y="${S - 6}" text-anchor="middle" class="axis">predicted</text><text transform="translate(12,${S / 2}) rotate(-90)" text-anchor="middle" class="axis">actual</text>`;
    $("calib").innerHTML = `<div style="display:grid;grid-template-columns:260px 1fr;gap:14px;align-items:center">${svg(S, S, c, "Calibration")}<p><b>${within} of ${R.calibration.length}</b> groups of March calls land inside the ±${band * 100}% band the ACM model allows (green band). ${esc(R.acm.note)}</p></div>`;
    // validation
    const V = R.validation;
    $("validation").innerHTML = `<p class="note" style="margin-top:0">${esc(V.rule)}. Compared at the same starting risk:</p><table><thead><tr><th>Starting chance</th><th class="num">Unresolved if derailed</th><th class="num">Otherwise</th></tr></thead><tbody>${
      V.by_starting_risk.map((r) => `<tr><td>${pct(r.start_from)}–${pct(r.start_to)}</td><td class="num" style="color:${BAD};font-weight:700">${pct(r.unresolved_if_derailed)}</td><td class="num">${pct(r.unresolved_if_not)}</td></tr>`).join("")}</tbody></table>`;
    // histogram (mirrored)
    const W = 520, H = 200, L = 10, Rr = 10, T = 16, Bt = 24, n = R.histogram.bins;
    const max = Math.max(...R.histogram.resolved, ...R.histogram.unresolved), bw = (W - L - Rr) / n, mid = T + (H - T - Bt) / 2, half = (H - T - Bt) / 2 - 4;
    let h = "";
    R.histogram.resolved.forEach((v, i) => { h += `<rect x="${L + i * bw + 1}" width="${bw - 2}" y="${mid - (v / max) * half - 1}" height="${(v / max) * half}" rx="2" fill="${GOOD}" data-tip="${v} resolved calls scored ${i * 5}–${i * 5 + 5}%"/>`; });
    R.histogram.unresolved.forEach((v, i) => { h += `<rect x="${L + i * bw + 1}" width="${bw - 2}" y="${mid + 1}" height="${(v / max) * half}" rx="2" fill="${BAD}" data-tip="${v} unresolved calls scored ${i * 5}–${i * 5 + 5}%"/>`; });
    const xt = L + M.threshold * (W - L - Rr);
    h += `<line x1="${L}" x2="${W - Rr}" y1="${mid}" y2="${mid}" stroke="#c9cfe3"/><line x1="${xt}" x2="${xt}" y1="${T}" y2="${H - Bt}" stroke="#8b93b8" stroke-dasharray="5 4" stroke-width="1.5"/>`;
    h += `<text x="${L}" y="${H - 6}" class="axis">0%</text><text x="${W - Rr}" y="${H - 6}" text-anchor="end" class="axis">100% chance of resolution</text><text x="${xt + 4}" y="${T + 8}" class="axis">threshold ${pct(M.threshold)}</text>`;
    $("hist").innerHTML = svg(W, H, h, "Distribution of end-of-call scores") + `<div class="legend"><span><i style="background:${GOOD}"></i>Resolved (above)</span><span><i style="background:${BAD}"></i>Not resolved (below)</span></div>`;
    // warning signs
    const ws = [...R.warning_signs].sort((a, b) => a.log_odds - b.log_odds);
    const pick = [...ws.slice(0, 6), ...ws.slice(-3)];
    const W2 = 520, rh = 26, L2 = 300, m2 = Math.max(...pick.map((w) => Math.abs(w.log_odds)));
    let wb = "";
    const cx = L2 + (W2 - L2) / 2;
    pick.forEach((w, i) => {
      const y = i * rh, len = (Math.abs(w.log_odds) / m2) * ((W2 - L2) / 2 - 6);
      wb += `<text x="${L2 - 10}" y="${y + 17}" text-anchor="end" font-size="12.5">${esc(w.label)}</text>`;
      wb += `<rect x="${w.log_odds < 0 ? cx - len : cx}" y="${y + 6}" width="${len}" height="14" rx="3" fill="${w.log_odds < 0 ? BAD : GOOD}" data-tip="${esc(w.label)}: ${w.log_odds < 0 ? "lowers" : "raises"} the chance of resolution"/>`;
    });
    wb += `<line x1="${cx}" x2="${cx}" y1="0" y2="${pick.length * rh}" stroke="#cfd6ec"/>`;
    $("warnings").innerHTML = svg(W2, pick.length * rh + 4, wb, "Signals that move the chance of resolution") + `<div class="legend"><span><i style="background:${BAD}"></i>Lowers the chance</span><span><i style="background:${GOOD}"></i>Raises it</span></div>`;
    $("flags").textContent = fmt(R.compliance_flags);
  }

  /* ---------------------------------------------------------------- coach */
  {
    const mixes = D.mixes;
    const box = $("coach-picker"), out = $("coach-out");
    const label = (m) => m.issues.join(" + ");
    const show = (i) => {
      const m = mixes[i];
      box.querySelectorAll(".chip").forEach((c) => c.classList.toggle("on", +c.dataset.i === i));
      const li = (x) => `<li><b>${esc(x.name)}</b><br><small>${pct(x.rate_with)} resolved when done · ${pct(x.rate_without)} when not</small></li>`;
      out.innerHTML = `<p><b>${esc(label(m))}</b>: ${fmt(m.calls)} calls, ${pct(m.resolved_rate)} resolved.</p>
        <div class="dolist"><div class="do"><h4>Do</h4><ol>${m.do.map(li).join("") || "<li>No reliable lever for this mix</li>"}</ol></div>
        <div class="avoid"><h4>Avoid</h4><ol>${m.avoid.map(li).join("") || "<li>Nothing flagged</li>"}</ol></div></div>`;
    };
    box.innerHTML = mixes.map((m, i) => `<button class="chip" data-i="${i}">${esc(label(m))}</button>`).join("");
    box.querySelectorAll(".chip").forEach((c) => c.addEventListener("click", () => show(+c.dataset.i)));
    if (mixes.length) show(0);
  }

  /* ---------------------------------------------------------------- talk to Alex (static: answers from the mixes) */
  {
    const singles = D.mixes.filter((m) => m.issues.length === 1);
    const SYN = { payoff: ["payoff", "pay off", "pay-off", "closing", "refinanc", "sell"], insurance: ["insurance", "homeowner", "policy", "hazard"],
      tax: ["tax", "1098", "form", "irs"], late: ["late", "fee", "penalt", "behind"], schedule: ["schedule", "autopay", "set up", "draft"],
      confirmation: ["confirm", "posted", "went through", "received my", "showing"], assistance: ["assist", "modif", "hardship", "application", "forbear", "help paying"],
      transfer: ["transfer", "new servicer", "select portfolio", "sold"], account: ["account", "balance", "statement", "login", "online"],
      payment: ["payment", "pay ", "pay my"], make: ["make a payment", "pay now", "pay today"] };
    const keywords = (name) => {
      const n = name.toLowerCase(), words = n.split(/[^a-z0-9]+/).filter((w) => w.length > 3 && !["issues", "request", "mortgage", "select"].includes(w));
      Object.entries(SYN).forEach(([k, v]) => { if (n.includes(k)) words.push(...v); });
      return words;
    };
    const pickMix = (q) => {
      let best = null, score = 0;
      singles.forEach((m) => { const s = keywords(m.issues[0]).filter((k) => q.includes(k)).length; if (s > score) { score = s; best = m; } });
      return best;
    };
    const say = (text) => {
      if (!("speechSynthesis" in window)) return;
      speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text);
      const prism = document.querySelector(".prism");
      u.onstart = () => { prism.classList.add("speaking"); $("alex-state").textContent = "Speaking"; };
      u.onend = () => { prism.classList.remove("speaking"); $("alex-state").textContent = "Ask me another one."; };
      speechSynthesis.speak(u);
    };
    const answer = (raw) => {
      const q = ` ${raw.toLowerCase()} `;
      if (!raw.trim()) return;
      if (/^\s*(stop|pause)\b/.test(raw.toLowerCase())) { speechSynthesis.cancel(); return; }
      let text, bars = "";
      if (/supervisor|manager|real person|human|representative/.test(q)) {
        text = "I hear that you'd like a person. I'll hand you to a specialist and pass along what you've told me, so you won't have to repeat it.";
      } else if (/foreclos|notice of (default|sale)|sale date|got a letter|received a letter/.test(q)) {
        text = /help|options|assist|what can i do|keep my home|modif/.test(q)
          ? "You asked for help, so here are your options: loan modification, a repayment plan, forbearance, or cash for keys. I can walk you through any of them."
          : "This sounds like a foreclosure notice. I'll explain what the notice means first, and I won't push assistance options unless you ask for them.";
      } else {
        const m = pickMix(q);
        if (!m || !m.do.length) {
          text = "I don't have enough similar calls to answer that one. Try asking about payoff, insurance, tax forms, late fees, scheduling or confirming a payment.";
        } else {
          const a = m.do[0], b = m.avoid[0];
          text = `For ${m.issues[0].toLowerCase()} calls, what works best is to ${a.name.toLowerCase()}: those calls resolved ${pct(a.rate_with)} of the time, versus ${pct(a.rate_without)} when agents didn't.${b ? ` I'd avoid: ${b.name.toLowerCase()}.` : ""} That's from ${fmt(m.calls)} real calls.`;
          const row = (x, c, tag) => `<div class="bar-row"><div class="lbl"><span>${tag} · ${esc(x.name)}</span><span style="color:${c}">${pct(x.rate_with)}</span></div><div class="bar"><i style="width:${(x.rate_with || 0) * 100}%;background:${c}"></i></div></div>`;
          bars = row(a, GOOD, "A · Do") + (b ? row(b, BAD, "B · Avoid") : "") + `<p class="note">Evidence: ${fmt(m.calls)} real ${esc(m.issues[0])} calls · share resolved when the agent did it.</p>`;
        }
      }
      $("answer").hidden = false;
      $("answer-text").textContent = text;
      $("answer-bars").innerHTML = bars;
      say(text);
    };
    const examples = ["What works best for payoff questions?", "My insurance changed, what should the agent do?", "I got a foreclosure notice letter.", "I want to talk to a supervisor."];
    $("examples").innerHTML = examples.map((e) => `<button type="button" class="chip">${esc(e)}</button>`).join("");
    $("examples").querySelectorAll(".chip").forEach((c) => c.addEventListener("click", () => { $("q").value = c.textContent; answer(c.textContent); }));
    $("ask").addEventListener("submit", (e) => { e.preventDefault(); answer($("q").value); });
    const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Rec) $("speak").hidden = true;
    else $("speak").addEventListener("click", () => {
      const r = new Rec();
      r.lang = "en-US";
      r.interimResults = false;
      $("alex-state").textContent = "Listening…";
      r.onresult = (e) => { const t = e.results[0][0].transcript; $("q").value = t; answer(t); };
      r.onend = () => { if ($("alex-state").textContent === "Listening…") $("alex-state").textContent = "Ask me about a type of call."; };
      r.start();
    });
  }

  /* ---------------------------------------------------------------- models */
  {
    const NAMES = { taxonomy_rules: "SPS issue rules", hybrid_llm: "Hybrid: SVM + Qwen3-32B", char_word_lr: "Char + word LR", char_svm: "Character SVM",
      word_ridge: "Word ridge", lsa_lr: "LSA + LR", word_centroid: "TF-IDF centroid", minilm_lr: "MiniLM + LR", char_sgd: "Character SGD",
      complement_nb: "Complement NB", legacy_keywords: "Original keyword rules", word_tfidf_lr: "Word TF-IDF + LR" };
    const bars = (rows, key, max, fmtV, el, label) => {
      const W = 520, rh = 26, L = 190;
      let b = "";
      rows.forEach((r, i) => {
        const w = ((W - L - 60) * r[key]) / max, y = i * rh, best = i === 0;
        b += `<text x="${L - 10}" y="${y + 17}" text-anchor="end" font-size="12.5"${best ? ' font-weight="700"' : ""}>${esc(NAMES[r.id] || r.id)}</text>`;
        b += `<rect x="${L}" y="${y + 6}" width="${w}" height="14" rx="3" fill="${best ? GOOD : "#c8d3fb"}" data-tip="${esc(NAMES[r.id] || r.id)} (${esc(r.family)}): ${fmtV(r[key])}"/>`;
        b += `<text x="${L + w + 6}" y="${y + 17}" font-size="12">${fmtV(r[key])}</text>`;
      });
      $(el).innerHTML = svg(W, rows.length * rh + 4, b, label);
    };
    const topic = [...D.models.topic].sort((a, b) => b.macro_f1 - a.macro_f1);
    bars(topic, "macro_f1", Math.max(...topic.map((t) => t.macro_f1)), (v) => pct(v, 1), "topic-chart", "Issue mapping macro-F1");
    const res = [...D.models.resolved].sort((a, b) => b.auc - a.auc);
    bars(res, "auc", 1, (v) => v.toFixed(3), "resolved-chart", "Resolution prediction AUC");
  }

  /* ---------------------------------------------------------------- privacy */
  {
    const labels = { NAME: "Names", SPELLED: "Spelled-out names", NUM: "Account, loan and card numbers", PHONE: "Phone numbers", ADDRESS: "Street addresses", DATE: "Birth-year dates", DOB: "Dates of birth", EMAIL: "Email addresses" };
    $("masking").innerHTML = `<table><thead><tr><th>Removed</th><th class="num">Times</th></tr></thead><tbody>${
      Object.entries(D.masking).sort((a, b) => b[1] - a[1]).map(([k, v]) => `<tr><td>${labels[k] || k}</td><td class="num">${fmt(v)}</td></tr>`).join("")}</tbody></table>`;
    $("privacy-note").textContent = D.privacy;
    $("generated").textContent = `Figures generated ${D.generated} from the SPS study (Jan–Mar 2026).`;
  }

  /* ---------------------------------------------------------------- active nav link */
  const links = [...document.querySelectorAll("#nav a")];
  const obs = new IntersectionObserver((entries) => entries.forEach((e) => {
    if (e.isIntersecting) links.forEach((a) => a.classList.toggle("active", a.getAttribute("href") === `#${e.target.id}`));
  }), { rootMargin: "-45% 0px -50% 0px" });
  document.querySelectorAll("main section[id]").forEach((s) => obs.observe(s));
})();
