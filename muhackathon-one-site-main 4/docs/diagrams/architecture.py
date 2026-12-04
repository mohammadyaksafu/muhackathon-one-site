"""Renders docs/diagrams/architecture.png:  python docs/diagrams/architecture.py"""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Polygon, FancyArrowPatch

OUT = Path(__file__).with_name("architecture.png")
INK, MUTED = "#1f2937", "#4b5563"
C = {  # fill, edge
    "client": ("#e0f2fe", "#0369a1"), "edge": ("#ede9fe", "#6d28d9"),
    "drive": ("#dbeafe", "#1d4ed8"), "core": ("#dcfce7", "#15803d"),
    "ai": ("#fef3c7", "#b45309"), "port": ("#fce7f3", "#be185d"),
    "data": ("#f1f5f9", "#334155"), "obs": ("#ffedd5", "#c2410c"),
    "ext": ("#fee2e2", "#b91c1c"),
}

fig, ax = plt.subplots(figsize=(22, 14.5))
ax.set_xlim(0, 100); ax.set_ylim(0, 66); ax.axis("off")
fig.patch.set_facecolor("white")


def box(x0, y0, x1, y1, kind, title=None, body=None, ts=10.5, bs=8.8, r=0.6, lw=1.6, dash=False, fill=True):
    f, e = C[kind]
    ax.add_patch(FancyBboxPatch((x0, y0), x1 - x0, y1 - y0, boxstyle=f"round,pad=0,rounding_size={r}",
                                fc=f if fill else "none", ec=e, lw=lw, ls="--" if dash else "-", zorder=2))
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    if title and body:
        ax.text(cx, cy + (y1 - y0) * 0.17, title, ha="center", va="center", fontsize=ts, weight="bold", color=e, zorder=5)
        ax.text(cx, cy - (y1 - y0) * 0.14, body, ha="center", va="center", fontsize=bs, color=INK, zorder=5, linespacing=1.3)
    elif title:
        ax.text(cx, cy, title, ha="center", va="center", fontsize=ts, weight="bold", color=e, zorder=5)


def group(x0, y0, x1, y1, kind, label):
    f, e = C[kind]
    ax.add_patch(FancyBboxPatch((x0, y0), x1 - x0, y1 - y0, boxstyle="round,pad=0,rounding_size=0.9",
                                fc=f, ec=e, lw=2, alpha=0.45, zorder=1))
    ax.add_patch(FancyBboxPatch((x0, y0), x1 - x0, y1 - y0, boxstyle="round,pad=0,rounding_size=0.9",
                                fc="none", ec=e, lw=2, zorder=1))
    ax.text(x0 + 0.8, y1 - 1.0, label, ha="left", va="center", fontsize=11, weight="bold", color=e, zorder=5)


def arrow(pts, color=INK, label=None, lpos=None, dash=False, both=False, lw=1.8, rad=0.0, lha="center"):
    style = "<|-|>" if both else "-|>"
    for i in range(len(pts) - 1):
        last = i == len(pts) - 2
        a = FancyArrowPatch(pts[i], pts[i + 1], arrowstyle=(style if last else "-") if not (both and i == 0 and not last) else "<|-",
                            mutation_scale=16, color=color, lw=lw, ls="--" if dash else "-",
                            connectionstyle=f"arc3,rad={rad}", zorder=6, shrinkA=0, shrinkB=0)
        ax.add_patch(a)
    if label:
        x, y = lpos
        ax.text(x, y, label, ha=lha, va="center", fontsize=8.6, color=color, zorder=7, style="italic",
                bbox=dict(fc="white", ec="none", pad=1.2, alpha=0.95))


# ---------- title + legend ----------
ax.text(1, 64.6, "CHA-BAGAN OPS AI — System Architecture", fontsize=20, weight="bold", color=INK, va="center")
ax.text(1, 62.6, "Agentic AI incident commander for a service mesh · hexagonal core · deterministic decisions, AI explains, humans approve",
        fontsize=11, color=MUTED, va="center")
lx = 70
for i, (lbl, col, d) in enumerate([("request / control flow", INK, False), ("telemetry & data", "#c2410c", False),
                                    ("async outbox / remediation", "#6d28d9", False), ("fallback / feedback", "#15803d", True)]):
    yy = 64.6 - i * 1.15 if i < 2 else 64.6 - (i - 2) * 1.15
    xx = lx if i < 2 else lx + 15
    ax.plot([xx, xx + 3], [yy, yy], color=col, lw=2, ls="--" if d else "-")
    ax.text(xx + 3.6, yy, lbl, fontsize=9, va="center", color=MUTED)

# ---------- row 1: clients ----------
box(1, 54, 16, 60, "client", "Users (browser)", "Operator · Approver\nViewer · Admin (RBAC)")
box(21, 54, 40, 60, "client", "Operator Console", "React 18 · Vite · Tailwind\nnginx  :4000")
box(45, 54, 62, 60, "edge", "Load balancer (R17)", "nginx  :8080\nround-robin, failover")
box(76, 54, 99, 60, "ext", "External LLM  (optional)", "OpenAI  /  Anthropic\n(LLM_PROVIDER)", dash=True)
arrow([(16, 57), (21, 57)], label="HTTPS", lpos=(18.5, 58.2))
arrow([(40, 57), (45, 57)], label="/api", lpos=(42.5, 58.2))
arrow([(53.5, 54), (53.5, 51)], label="api-1 | api-2", lpos=(58, 52.5))

# ---------- API instances (hexagon) ----------
group(1, 16.5, 72, 51, "drive", "API instances  api-1 | api-2   ·   FastAPI, stateless   ·   Hexagonal (ports & adapters)")

# driving adapters
ax.text(10.5, 48.1, "Driving adapters", ha="center", fontsize=10, weight="bold", color=C["drive"][1])
dr = [("REST API + auth", "/incidents /approvals /actions\n/verification /closure"),
      ("Bounded Agent (R15)", "Observe→Plan→Act→Reflect\ntyped tools · budgets · kill switch"),
      ("Guardrails as code (R16)", "Input · Tool · Output\nPolicy · Budget"),
      ("Ask CHA-BAGAN chat", "answers from incident record\nno tools, cannot act"),
      ("Log Analyzer", "parse → measure →\ndetect → explain")]
y = 47.0
for t, b in dr:
    box(2.5, y - 5.6, 18.5, y, "drive", t, b, ts=9.6, bs=8.0)
    y -= 6.0

# pipeline chevrons
stages = [("Collect", "R7"), ("Observe", "R8"), ("Correlate", "R9"), ("Attribute", "R2·R10"),
          ("Decide", "R3·R4"), ("Remediate", "R5·R11"), ("Verify", "R6·R12"), ("Learn", "R14")]
ax.text(22, 48.1, "Pipes & Filters — the eight-stage incident chain", ha="left", fontsize=10, weight="bold", color=INK)
px, w, gap, py0, py1 = 22.0, 5.75, 0.25, 41.5, 46.5
pcol = ["#0ea5e9", "#0284c7", "#2563eb", "#4f46e5", "#7c3aed", "#9333ea", "#c026d3", "#16a34a"]
centers = []
for i, (s, r) in enumerate(stages):
    x0 = px + i * (w + gap); x1 = x0 + w; tip = 0.9
    pts = [(x0, py0), (x1 - tip, py0), (x1, (py0 + py1) / 2), (x1 - tip, py1), (x0, py1)]
    if i:
        pts.append((x0 + tip, (py0 + py1) / 2))
    ax.add_patch(Polygon(pts, closed=True, fc=pcol[i], ec="white", lw=1.5, zorder=4))
    cx = x0 + w / 2 + (0.3 if i else 0)
    centers.append(cx)
    ax.text(cx, 44.6, s, ha="center", va="center", fontsize=9.2, weight="bold", color="white", zorder=5)
    ax.text(cx, 43.0, r, ha="center", va="center", fontsize=8, color="white", zorder=5)
arrow([(18.5, 44), (22, 44)])
# learn -> decide feedback loop
arrow([(centers[7], 46.5), (centers[4] + 0.4, 46.5)], color="#15803d", dash=True, rad=0.3,
      label="human decisions = reward (RL bandit)", lpos=(centers[6], 49.0))

# domain core
group(22, 17.5, 46, 37.8, "core", "Domain core  (pure, no framework imports)")
core = [("SLO & exclusions", "user-visible error rate\nburn rate · error budget"),
        ("Attribution engine", "object → field → change\nevidence IDs, may decline"),
        ("Blast radius & severity", "routes, users, amplification"),
        ("Safety chain (CoR)", "8 guards: human-recency →\nemergency → self-heal → …"),
        ("Remediation ladder", "Command + Saga\nidempotency key · undo"),
        ("Lifecycle state machine", "DETECTED → … → VERIFYING\n→ RESOLVED (human closes)")]
for i, (t, b) in enumerate(core):
    cx0 = 23 if i % 2 == 0 else 34.5
    cy1 = 35.6 - (i // 2) * 6.0
    box(cx0, cy1 - 5.4, cx0 + 10.5, cy1, "core", t, b, ts=9.0, bs=7.8)

# AI layer
group(47.5, 17.5, 71, 37.8, "ai", "AI layer — ML proposes, rules verify")
ai = [("M1 embeddings", "MiniLM-L6 ONNX (local)\nsemantic cosine"),
      ("M2 log classifier", "MLP on M1 vectors\nunmatched lines → mechanism"),
      ("M3 change intent", "LLM / keyword fallback\nmay only add caution"),
      ("Rule verifier", "score ≥ 0.5 · ≥ 3 lines\nML-only ≤ medium conf."),
      ("Scores & trace", "SLI · burn · phi / Pearson\ndecision trace"),
      ("Learning (R14)", "Q ← Q + α(r − Q)\nnever raises autonomy")]
for i, (t, b) in enumerate(ai):
    cx0 = 48.5 if i % 2 == 0 else 59.9
    cy1 = 35.6 - (i // 2) * 6.0
    box(cx0, cy1 - 5.4, cx0 + 10.6, cy1, "ai", t, b, ts=9.0, bs=7.8)

arrow([(34, 41.5), (34, 37.8)], label="decides", lpos=(36.3, 39.6))
arrow([(59, 41.5), (59, 37.8)], color="#b45309", label="ML assists", lpos=(61.6, 39.6))

# ---------- driven ports ----------
group(74.5, 16.5, 99, 51, "port", "Driven ports & adapters")
ax.text(86.75, 48.4, "swap live from the console · no restart", ha="center", fontsize=8.6, color=MUTED, style="italic")
ports = [("Reasoning port", "LLM  |  rules  |  fault (Scenario R)\nJSON schema · fails closed → rules"),
         ("Remediation port", "simulated cluster  |  Git-PR Saga\ncompensate in reverse on failure"),
         ("Telemetry port", "fixture replay  |  live OTel\nmetrics · logs · traces · changes"),
         ("Store / Audit port", "event log · outbox · projections\nfail closed if unreachable"),
         ("Self-observability (R13)", "span per stage / tool / LLM call\n/metrics · dead-man's switch")]
py = 47.2
pc = {}
for t, b in ports:
    box(75.5, py - 5.6, 98, py, "port", t, b, ts=9.6, bs=8.0)
    pc[t] = (py - 2.8)
    py -= 6.1
arrow([(71, 30), (75.5, 30)], both=True, label="ports", lpos=(73.2, 31.3))
arrow([(96, 47.2), (96, 54)], color="#b91c1c", label="prompt = computed facts\n+ <untrusted> data", lpos=(90.5, 52.4))

# ---------- bottom row ----------
box(1, 2, 17, 12.5, "data", "Fixtures & samples", "Scenarios A–H · I–Q\nLLM faults (R) · sample logs\nfrozen clock replay")
box(20.5, 2, 35, 12.5, "obs", "OTel Collector", "OTLP :4318\ntail-sampling · dedupe\nDEGRADED if down")
box(38.5, 2, 54, 12.5, "obs", "Prometheus · Loki · Tempo", "→ Grafana dashboards\nR13 alerts fire & clear")
box(57.5, 2, 72, 12.5, "edge", "Outbox worker (R17)", "claim + lease · idempotent\napplies via Remediation port\nheartbeat → stall alert")
box(75.5, 2, 99, 12.5, "data", "Shared store (SQLite volume)", "incidents · event log / audit · outbox\nrl_q · spans · adapter choice (kv)\nshared by api-1, api-2, worker")

O, P = "#c2410c", "#6d28d9"
arrow([(17, 7.2), (20.5, 7.2)], color=O, label="OTLP", lpos=(18.75, 8.6))
arrow([(35, 7.2), (38.5, 7.2)], color=O)
# collector -> Collect stage (routed through the gap)
arrow([(27.75, 12.5), (27.75, 14.5), (20.3, 14.5), (20.3, 39.8), (centers[0], 39.8), (centers[0], 41.5)], color=O,
      label="ingest (R7)", lpos=(24.2, 15.4))
# fixtures direct replay (backup path)
arrow([(9, 12.5), (9, 16.5)], color=O, dash=True)
ax.text(9.6, 14.5, "direct replay when\nCollector is down", fontsize=8, color=O, style="italic", va="center")
# self spans + scrape
arrow([(32, 17.5), (32, 12.5)], color=O, dash=True, label="own spans", lpos=(32, 15.0))
arrow([(46.25, 12.5), (46.25, 17.5)], color=O, dash=True, label="scrape /metrics", lpos=(46.25, 15.0))
# store
arrow([(87, 16.5), (87, 12.5)], both=True, label="incident change + outbox row\nin one transaction", lpos=(92.8, 14.5))
arrow([(72, 7.2), (75.5, 7.2)], color=P, both=True, label="claim", lpos=(73.75, 8.6))
arrow([(66, 12.5), (66, 15.2), (73.5, 15.2), (73.5, pc["Remediation port"]), (75.5, pc["Remediation port"])], color=P,
      label="apply action", lpos=(69.6, 13.8))

# footer
ax.text(1, 0.6, "Safety: the model cannot override the safety chain or raise the autonomy level (L0–L3) · "
        "RESOLVED only after verified recovery + human closure · every step is an audited event",
        fontsize=9.4, color=MUTED, va="center")

fig.savefig(OUT, dpi=170, bbox_inches="tight", facecolor="white")
print(OUT)
