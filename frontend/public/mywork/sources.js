/* Data sources explorer on /mywork: OpenTelemetry (R7), the four change sources (R10)
   and the real Git config history (R11), read live from the API. */
(function () {
  "use strict";
  const API = "/api";
  const SCEN = ["I", "J", "K", "L", "M", "N", "O", "P", "Q"];
  const SRC = {
    git: { c: "#3ccf7e", label: "Git", icon: "⎇" },
    gitops: { c: "#6cb4ff", label: "GitOps", icon: "⟳" },
    k8s_audit: { c: "#b48cff", label: "Kubernetes audit", icon: "☸" },
    feature_flag: { c: "#f0b429", label: "Feature flag", icon: "⚑" },
  };
  let token = null;
  async function call(method, path) {
    if (!token) {
      const r = await fetch(`${API}/auth/login`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username: "admin", password: "admin123" }) });
      token = (await r.json()).token;
    }
    const r = await fetch(API + path, { method, headers: { Authorization: `Bearer ${token}` } });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(`${method} ${path} → ${r.status} ${JSON.stringify(d).slice(0, 140)}`);
    return d;
  }
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const bst = (iso) => {
    if (!iso) return "";
    const d = new Date(iso);
    return d.toLocaleString("en-GB", { timeZone: "Asia/Dhaka", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
  };
  const explore = (ds, q) => {
    const queries = ds === "tempo"
      ? [{ refId: "A", queryType: "traceql", query: q, datasource: { type: "tempo", uid: "tempo" } }]
      : [{ refId: "A", expr: q, datasource: { type: "loki", uid: "loki" } }];
    return "/grafana/explore?schemaVersion=1&orgId=1&panes=" + encodeURIComponent(JSON.stringify({ a: { datasource: ds, queries, range: { from: "now-6h", to: "now" } } }));
  };

  function mount() {
    const host = document.getElementById("datasrc");
    if (!host) return;
    host.innerHTML = `
      <div class="ds-top">
        <div class="fs-tabs" role="tablist">
          <button class="fs-tab" data-p="otel" role="tab">OpenTelemetry <span class="n">R7</span></button>
          <button class="fs-tab" data-p="chg" role="tab">Change history · Git · GitOps · K8s · flags <span class="n">R10</span></button>
          <button class="fs-tab" data-p="git" role="tab">Git config history <span class="n">R11</span></button>
        </div>
        <div class="ds-scen"><span>scenario</span>${SCEN.map((s) => `<button data-s="${s}">${s}</button>`).join("")}</div>
      </div>
      <div class="ds-panel" id="ds-body"></div>`;
    const st = { p: "chg", s: "I" };
    const body = host.querySelector("#ds-body");
    const sync = () => {
      host.querySelectorAll("[data-p]").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.p === st.p)));
      host.querySelectorAll("[data-s]").forEach((b) => b.classList.toggle("on", b.dataset.s === st.s));
    };
    const show = async () => {
      sync();
      body.innerHTML = `<div class="ds-loading">loading ${st.p === "otel" ? "OTLP payload" : st.p === "chg" ? "change events" : "git history"} for scenario ${st.s}…</div>`;
      try { body.innerHTML = await ({ otel: renderOtel, chg: renderChanges, git: renderGit }[st.p])(st.s, show); }
      catch (e) { body.innerHTML = `<div class="live show err">✗ ${esc(e.message)}</div>`; }
      body.querySelectorAll("[data-act]").forEach((b) => b.addEventListener("click", () => act(b, st, show)));
      body.querySelectorAll("[data-f]").forEach((b) => b.addEventListener("click", () => {
        b.classList.toggle("off");
        const off = [...body.querySelectorAll("[data-f].off")].map((x) => x.dataset.f);
        body.querySelectorAll(".ds-ev").forEach((r) => (r.hidden = off.includes(r.dataset.src)));
      }));
    };
    host.addEventListener("click", (ev) => {
      const b = ev.target.closest("[data-p],[data-s]"); if (!b || !host.querySelector(".ds-top").contains(b)) return;
      if (b.dataset.p) st.p = b.dataset.p; else st.s = b.dataset.s;
      show();
    });
    // load when the section first comes into view
    const io = new IntersectionObserver((e) => { if (e.some((x) => x.isIntersecting)) { io.disconnect(); show(); } }, { rootMargin: "200px" });
    io.observe(host);
    sync();
  }

  async function act(b, st, show) {
    const out = b.parentElement.querySelector(".ds-actout") || b.parentElement.appendChild(Object.assign(document.createElement("div"), { className: "ds-actout" }));
    b.disabled = true; out.textContent = "running…";
    try {
      if (b.dataset.act === "replay") {
        const r = await call("POST", `/collect/replay/${st.s}`);
        out.innerHTML = `✓ sent through the Collector: traces ${r.forwarded_to_collector?.traces}, logs ${r.forwarded_to_collector?.logs} (HTTP) · ${r.signals?.traces} spans · ${r.error_traces_kept_by_tail_sampling} error traces kept by tail sampling. Now open them in Grafana ↓`;
      } else if (b.dataset.act === "saga") {
        const r = await call("POST", `/remediate-saga/${st.s}/run`);
        out.textContent = r.ok === false ? `✗ ${r.detail}` : "✓ repo built and saga run";
        setTimeout(show, 600);
      }
    } catch (e) { out.textContent = "✗ " + e.message; }
    b.disabled = false;
  }

  async function renderOtel(s) {
    const d = await call("GET", `/otel/${s}`);
    const c = d.counts;
    const tile = (k, v, cls = "") => `<div class="ds-tile ${cls}"><b>${v}</b><span>${k}</span></div>`;
    return `
      <div class="ds-h"><b>Scenario ${s} · ${esc(d.title)}</b> — the OTLP payload this scenario sends through the Collector</div>
      <div class="ds-pipe">${["mesh services", ...d.pipeline.map((p) => p.replace(/^(receiver|processor|exporters): /, ""))].map((p, k) => `<span class="ds-stage" style="--d:${k * 0.35}s">${esc(p)}</span>`).join('<i class="ds-arrow"></i>')}</div>
      <div class="ds-tiles">${tile("spans", c.spans)}${tile("traces", c.traces)}${tile("error spans", c.error_spans, "bad")}${tile("log records", c.logs)}${tile("orphan spans", c.orphan_spans)}${tile("services", Object.entries(c.services).map(([k, v]) => `${k} ${v}`).join(" · "), "wide")}</div>
      <div class="ds-actions">
        <button class="btn primary" data-act="replay">▶ Send scenario ${s} through the Collector now</button>
        <a class="chip o" href="${explore("tempo", "{ status = error }")}" target="_blank"><span class="k">tempo</span>error traces in Grafana</a>
        <a class="chip o" href="${explore("loki", '{service_name=~".+"}')}" target="_blank"><span class="k">loki</span>logs in Grafana</a>
        <a class="chip a" href="/api/docs#/collect/otel_view_otel__scenario__get" target="_blank"><span class="k">api</span>GET /otel/${s}</a>
        <a class="chip c" href="/#collect" target="_blank"><span class="k">console</span>Collect</a>
      </div>
      <div class="ds-cols">
        <div><div class="label">sample spans (errors first)</div>
          <table class="ds-tab"><tr><th>service</th><th>span</th><th>kind</th><th>status</th><th>ms</th><th>trace</th></tr>
          ${d.sample_spans.map((x) => `<tr><td>${esc(x.service)}</td><td><code>${esc(x.name)}</code>${x.attributes["http.response.status_code"] ? ` <span class="dim">${esc(x.attributes["http.response.status_code"])}</span>` : ""}${x.parent ? ` <span class="dim">child</span>` : ""}</td><td>${x.kind}</td><td class="${x.error ? "bad" : "ok"}">${x.error ? "ERROR" : "OK"}</td><td>${x.ms}</td>
            <td><a href="${explore("tempo", `{ trace:id = "${x.trace_id}" }`)}" target="_blank" title="open this trace in Tempo (after sending it through the Collector)">${x.trace_id.slice(0, 8)}…</a></td></tr>`).join("")}</table></div>
        <div><div class="label">sample log records</div>
          ${d.sample_logs.map((l) => `<div class="ds-log"><span class="sev ${String(l.severity).toLowerCase()}">${esc(l.severity)}</span> <span class="dim">${bst(l.time)} · ${esc(l.service)}</span><div>${esc(l.body)}</div>${l.trace_id ? `<span class="dim">trace ${l.trace_id.slice(0, 8)}…</span>` : ""}</div>`).join("") || '<div class="dim">no log records</div>'}</div>
      </div>`;
  }

  async function renderChanges(s) {
    const d = await call("GET", `/changes/${s}`);
    const kindCls = (k) => ({ human: "h", controller: "ctl", "service account": "sa", team: "team", bot: "ctl" }[k] || "h");
    return `
      <div class="ds-h"><b>Scenario ${s} · ${esc(d.title)}</b> — ${d.events.length} change events from ${Object.keys(d.counts).length} sources, in time order (BST)</div>
      <div class="ds-verdict"><span class="chip ${d.attribution.verdict === "attributed" ? "c" : "o"}">verdict: ${esc(d.attribution.verdict)}</span> ${esc(d.attribution.mechanism || "")}
        <div class="dim">${esc(d.attribution.note)}</div></div>
      <div class="ds-filters">${Object.entries(SRC).map(([k, v]) => `<button class="ds-f" data-f="${k}" style="--c:${v.c}"><i></i>${v.icon} ${v.label} <b>${d.counts[k] || 0}</b></button>`).join("")}
        <span class="dim">click a source to hide or show it</span></div>
      <div class="ds-timeline">
        ${d.events.map((e) => `
          <div class="ds-ev ${e.attribution_rank === 1 ? "top" : ""}" data-src="${e.source}" style="--c:${SRC[e.source].c}">
            <div class="ds-when">${bst(e.at)}</div>
            <div class="ds-dot">${SRC[e.source].icon}</div>
            <div class="ds-card">
              <div class="ds-row1"><span class="ds-src">${SRC[e.source].label}</span>
                ${e.attribution_rank ? `<span class="ds-rank ${e.attribution_rank === 1 ? "one" : ""}">${e.attribution_rank === 1 ? "#1 · attributed cause" : "candidate #" + e.attribution_rank}</span>` : ""}
                ${e.ref ? `<code>${esc(e.ref)}</code>` : ""}</div>
              <div class="ds-what">${esc(e.what)}</div>
              ${e.message ? `<div class="dim">“${esc(e.message)}”</div>` : ""}
              <div class="ds-who"><span class="who ${kindCls(e.who.kind)}">${esc(e.who.kind)}</span> ${esc(e.who.actor || "")}${e.who.merged_by && e.who.merged_by !== e.who.actor ? ` · merged by ${esc(e.who.merged_by)}` : ""}${e.who.signed ? ` · <span class="ok">signed</span>` : ""}</div>
              ${e.why && e.why.length ? `<div class="ds-why">${e.why.map(esc).join(" · ")}</div>` : ""}
            </div>
          </div>`).join("")}
      </div>
      <div class="ds-actions">
        <a class="chip a" href="/api/docs#/analysis/change_history_changes__scenario__get" target="_blank"><span class="k">api</span>GET /changes/${s}</a>
        <a class="chip a" href="/api/docs#/analysis/attribute_advanced_attribute_advanced__scenario__get" target="_blank"><span class="k">api</span>attribution (R10)</a>
        <a class="chip c" href="/#analysis" target="_blank"><span class="k">console</span>Analysis → R10</a>
      </div>`;
  }

  async function renderGit(s) {
    const [g, ch] = await Promise.all([call("GET", `/git/history/${s}`), call("GET", `/changes/${s}`)]);
    const gits = ch.events.filter((e) => e.source === "git");
    const diff = (lines) => lines.map((l) => l.startsWith("diff --git") ? `<div class="df-f">${esc(l.replace(/^diff --git a\/(\S+) b\/\S+$/, "$1"))}</div>`
      : `<div class="${l[0] === "+" ? "df-a" : "df-d"}">${esc(l)}</div>`).join("");
    return `
      <div class="ds-h"><b>Scenario ${s}</b> — ${gits.length} Git config change(s) in <code>infra/mesh</code>, replayed as real commits; the R11 saga then reverts only the attributed field</div>
      <div class="ds-actions">
        <button class="btn primary" data-act="saga">▶ ${g.commits.length ? "Rebuild" : "Build"} the repo and run the saga</button>
        ${g.branches.map((b) => `<span class="chip v">⎇ ${esc(b)}</span>`).join("")}
        <a class="chip a" href="/api/docs#/analysis/git_history_git_history__scenario__get" target="_blank"><span class="k">api</span>GET /git/history/${s}</a>
        <a class="chip a" href="/api/docs#/analysis/remediate_saga_run_remediate_saga__scenario__run_post" target="_blank"><span class="k">api</span>run the saga</a>
      </div>
      ${g.commits.length ? `<div class="ds-git">${g.commits.map((c) => `
        <div class="ds-commit ${c.merge ? "merge" : ""} ${/fixture/.test(c.subject) ? "fx" : ""}">
          <div class="ds-graph"><i></i></div>
          <div class="ds-cbody">
            <div class="ds-row1"><code>${c.sha}</code> ${c.refs ? `<span class="ds-refs">${esc(c.refs)}</span>` : ""} ${c.merge ? '<span class="ds-rank">merge commit</span>' : ""}</div>
            <div class="ds-what">${esc(c.subject)}</div>
            <div class="dim">${esc(c.author)} · ${bst(c.time)}</div>
            ${c.diff.length ? `<div class="ds-diff">${diff(c.diff)}</div>` : ""}
          </div></div>`).join("")}</div>`
        : `<div class="ds-empty">The repo for scenario ${s} has not been built on this server yet. Press <b>Build the repo and run the saga</b>: it replays the ${gits.length} Git change(s) below as real commits, then runs the field-level revert saga.</div>
           <div class="ds-git">${gits.map((e) => `<div class="ds-commit fx"><div class="ds-graph"><i></i></div><div class="ds-cbody">
             <div class="ds-row1"><code>${esc(e.ref)}</code></div><div class="ds-what">${esc(e.message || "")}</div><div class="dim">${esc(e.who.actor)} · ${bst(e.at)}</div>
             <div class="ds-diff"><div class="df-f">${esc(e.raw.path)}</div><div class="df-d">-${esc(e.raw.field)}: ${esc(e.raw.previous)}</div><div class="df-a">+${esc(e.raw.field)}: ${esc(e.raw.current)}</div></div></div></div>`).join("")}</div>`}`;
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount); else mount();
})();
