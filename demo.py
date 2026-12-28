"""Live demo frontend for Shasstra FedEx — no extra dependencies.

Run:  python demo.py        then open http://localhost:8000
Hosted: binds 0.0.0.0:$PORT (Render/Railway/Docker ready, GET /health).

Four ways in, same read-only engine (src/run.py) underneath:
  1. Sample incidents  POST /investigate
  2. Chaos Mode        POST /chaos   (judge picks the fault)
  3. Paste your own    POST /paste   (alert/log text or JSON)
  4. Alert webhook     POST /webhook (JSON in, JSON summary out;
                       investigation starts automatically and stops
                       at the pending human gate)

Every result shows diagnosis, cross-examination (agent vs itself),
blast-radius dry-run, Advisor, tamper-evident proof chain, incident
fingerprint/history, and the human approval gate. Nothing is applied.
"""

from __future__ import annotations

import html
import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from src.agent.chaos import FAULTS, generate_bundle
from src.guardrails.readonly import mask_secrets
from src.agent.intake import MAX_CHARS, parse_payload, write_bundle
from src.run import run as run_pipeline

ROOT = os.path.dirname(os.path.abspath(__file__))
INCIDENTS_DIR = os.path.join(ROOT, "data", "incidents")
OUT_DIR = os.path.join(ROOT, "output", "demo")
LABELS = {
    "incident_001_pipeline_schema_change": "Pipeline broke after a schema change",
    "incident_002_gcp_degradation": "Cloud service hitting its quota (503 errors)",
    "incident_003_auth_expiry": "Pipeline blocked — credential expired (401)",
    "incident_004_false_alarm": "Latency spike — real incident or false alarm?",
}
_SAFE_NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_-]{0,80}$")


def incident_names() -> list[str]:
    return sorted(d for d in os.listdir(INCIDENTS_DIR)
                  if os.path.isdir(os.path.join(INCIDENTS_DIR, d)))


_STEPS = [
    ("Alert", "signal fires"),
    ("Observe", "alerts · logs · metrics"),
    ("Investigate", "tests hypotheses"),
    ("Diagnose", "root cause + evidence"),
    ("Cross-examine", "agent vs itself"),
    ("Recommend", "fix proposed, not applied"),
    ("Human Gate", "you decide"),
]


def workflow(done: bool = False) -> str:
    """Animated process flow. done=True renders completed state with the
    human gate still pending (the agent never applies anything)."""
    nodes = []
    for i, (label, sub) in enumerate(_STEPS):
        gate = i == len(_STEPS) - 1
        if done and gate:
            cls, mark = "node gate-node", "✋"
        elif done:
            cls, mark = "node done-node", "✓"
        else:
            cls, mark = ("node gate-node" if gate else "node"), str(i + 1)
        nodes.append(
            f'<div class="{cls}"><div class="dot">{mark}</div>'
            f'<div class="node-label">{label}</div>'
            f'<div class="node-sub">{sub}</div></div>')
    caption = ("Investigation complete — stopped at the human gate. "
               "Nothing was applied." if done else
               "Every incident runs this exact flow — read-only, end to end.")
    return (f'<div class="flow-wrap"><div class="flow">{"".join(nodes)}</div>'
            f'<p class="flow-caption">{caption}</p></div>')


def page(body: str) -> bytes:
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Shasstra FedEx — Incident Investigation Agent</title>
<style>
 *{{box-sizing:border-box}}
 body{{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;background:#faf6ef;color:#1c1917;margin:0;line-height:1.55}}
 main{{max-width:1020px;margin:0 auto;padding:0 24px 80px}}
 .kicker{{letter-spacing:.16em;text-transform:uppercase;font-size:12px;color:#f59e0b;font-weight:800;margin:0}}
 h1{{font-size:clamp(30px,5.2vw,50px);line-height:1.08;margin:14px 0;letter-spacing:-.01em}}
 h2{{font-size:22px;margin:8px 0;letter-spacing:-.01em}}
 .sub{{color:#57534e;max-width:66ch;font-size:17px}}
 /* hero */
 .hero{{background:linear-gradient(135deg,#0c1220 0%,#16213a 58%,#2a1e10 130%);color:#faf6ef;
   margin:0 -24px;padding:56px 24px 44px;border-radius:0 0 28px 28px;position:relative;overflow:hidden}}
 .hero::after{{content:"";position:absolute;inset:auto -120px -160px auto;width:420px;height:420px;border-radius:50%;
   background:radial-gradient(circle,rgba(245,158,11,.28),transparent 65%);pointer-events:none}}
 .hero .sub{{color:#cbd5e1}} .hero strong{{color:#fbbf24}}
 .hero-inner{{max-width:972px;margin:0 auto;position:relative;z-index:1}}
 .chips{{display:flex;flex-wrap:wrap;gap:8px;margin-top:18px}}
 .chip{{border:1px solid rgba(250,246,239,.35);color:#e7e5e4;border-radius:99px;padding:4px 14px;font-size:13px;font-weight:600}}
 .stats{{display:flex;flex-wrap:wrap;gap:0;margin-top:30px;border-top:1px solid rgba(250,246,239,.18);padding-top:22px}}
 .stat{{padding-right:34px;margin-right:34px;border-right:1px solid rgba(250,246,239,.18)}}
 .stat:last-child{{border-right:0}}
 .stat b{{display:block;font-size:30px;line-height:1;color:#fbbf24;letter-spacing:-.02em}}
 .stat span{{font-size:13px;color:#cbd5e1}}
 /* workflow */
 .flow-wrap{{background:#0c1220;border-radius:20px;padding:30px 22px 18px;margin:28px 0 8px}}
 .flow{{display:flex;flex-wrap:wrap;gap:18px 0;position:relative}}
 .node{{flex:1 1 120px;text-align:center;position:relative;padding:0 4px;min-width:104px}}
 .node::before{{content:"";position:absolute;top:21px;left:-50%;width:100%;height:2px;
   background:linear-gradient(90deg,transparent,#f59e0b,transparent);background-size:200% 100%;
   animation:pulse-line 2.6s linear infinite;opacity:.75}}
 .node:first-child::before{{display:none}}
 @keyframes pulse-line{{from{{background-position:200% 0}}to{{background-position:-200% 0}}}}
 .dot{{width:44px;height:44px;margin:0 auto;border-radius:50%;background:#16213a;border:2px solid #f59e0b;
   color:#fbbf24;font-weight:800;font-size:17px;display:flex;align-items:center;justify-content:center;position:relative;z-index:1}}
 .done-node .dot{{background:#14532d;border-color:#22c55e;color:#bbf7d0}}
 .gate-node .dot{{background:#451a03;border-color:#fbbf24;animation:gate-glow 1.8s ease-in-out infinite}}
 @keyframes gate-glow{{0%,100%{{box-shadow:0 0 0 0 rgba(251,191,36,.45)}}50%{{box-shadow:0 0 0 10px rgba(251,191,36,0)}}}}
 .node-label{{color:#faf6ef;font-weight:800;margin-top:10px;font-size:15px}}
 .node-sub{{color:#94a3b8;font-size:12px;line-height:1.35}}
 .flow-caption{{color:#cbd5e1;text-align:center;margin:20px 0 6px;font-size:14px}}
 @media (max-width:760px){{.node::before{{display:none}}
   .stat{{padding-right:18px;margin-right:18px;margin-bottom:14px}}}}
 @media (prefers-reduced-motion:reduce){{.node::before,.gate-node .dot,.bar>div{{animation:none}}}}
 /* sections & cards */
 .section{{margin-top:46px}}
 .section-head{{display:flex;align-items:baseline;gap:14px}}
 .section-num{{font-size:34px;font-weight:900;color:#f59e0b;line-height:1}}
 .grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(290px,1fr));gap:16px;margin-top:16px}}
 .card{{background:#fffdf8;border:1px solid #e7ddd0;border-radius:18px;padding:20px 22px;margin:14px 0;
   box-shadow:0 1px 3px rgba(28,25,23,.05)}}
 .grid .card{{margin:0;display:flex;flex-direction:column;transition:transform .18s ease,box-shadow .18s ease,border-color .18s ease}}
 .grid .card:hover{{transform:translateY(-4px);border-color:#f59e0b;box-shadow:0 14px 30px rgba(28,25,23,.12)}}
 .grid .card form{{margin-top:auto;padding-top:14px}}
 .card-title{{font-size:18px;font-weight:800;line-height:1.3}}
 button{{background:#1c1917;color:#faf6ef;border:0;border-radius:99px;padding:11px 22px;font-weight:700;cursor:pointer;font-size:15px;transition:background .15s ease,transform .15s ease}}
 button:hover{{background:#b45309;transform:translateY(-1px)}}
 .muted{{color:#78716c}} li{{margin:5px 0}}
 code{{background:#f1e9db;padding:1px 6px;border-radius:6px;word-break:break-all;font-size:.92em}}
 pre{{background:#0c1220;color:#faf6ef;border-radius:14px;padding:16px;overflow-x:auto;font-size:13px;line-height:1.5}}
 textarea{{width:100%;min-height:130px;border:1px solid #e7ddd0;border-radius:14px;padding:14px;
   font-family:ui-monospace,monospace;background:#fffdf8;font-size:14px}}
 textarea:focus{{outline:2px solid #f59e0b;border-color:transparent}}
 /* result page */
 .meta{{display:flex;flex-wrap:wrap;gap:8px;margin:16px 0}}
 .meta .chip{{border-color:#e7ddd0;color:#44403c;background:#fffdf8}}
 .meta .chip b{{color:#b45309}}
 .bar{{height:12px;background:#e7ddd0;border-radius:99px;overflow:hidden;max-width:520px}}
 .bar>div{{height:100%;border-radius:99px;background:linear-gradient(90deg,#f59e0b,#ea580c);
   animation:fill-bar 1.1s ease-out}}
 @keyframes fill-bar{{from{{width:0}}}}
 .gate{{background:linear-gradient(135deg,#0c1220,#1c1917);color:#faf6ef;border:2px solid #f59e0b;
   border-radius:20px;padding:24px 26px;margin:26px 0}}
 .gate strong{{color:#fbbf24}}
 .gate button{{background:#f59e0b;color:#1c1917}}
 .gate button:hover{{background:#fbbf24}}
 .badge{{display:inline-block;border-radius:99px;padding:4px 16px;font-weight:800;font-size:14px;border:1px solid}}
 .badge-survives{{background:#dcfce7;border-color:#22c55e;color:#14532d}}
 .badge-survives_weakened{{background:#fef3c7;border-color:#f59e0b;color:#92400e}}
 .badge-unproven{{background:#fee2e2;border-color:#ef4444;color:#991b1b}}
 .badge-false_alarm{{background:#e0e7ff;border-color:#6366f1;color:#3730a3}}
 .cleared{{list-style:none;padding:0}}
 .cleared li{{background:#f0fdf4;border-left:4px solid #22c55e;border-radius:0 10px 10px 0;padding:10px 14px;margin:8px 0}}
 .timeline{{list-style:none;padding:0 0 0 8px;margin:10px 0}}
 .timeline li{{position:relative;padding:0 0 16px 26px;margin:0;border-left:2px solid #e7ddd0}}
 .timeline li:last-child{{border-left-color:transparent;padding-bottom:2px}}
 .timeline li::before{{content:"";position:absolute;left:-7px;top:5px;width:12px;height:12px;border-radius:50%;
   background:#faf6ef;border:3px solid #f59e0b}}
 a{{color:#b45309;font-weight:700}}
 .back{{display:inline-block;margin-top:26px}}
 footer{{color:#a8a29e;font-size:13px;text-align:center;margin-top:54px}}
 /* analysis loading overlay — solid, fully opaque */
 #loading-overlay{{position:fixed;inset:0;z-index:9999;background:#0c1220;
   background:linear-gradient(150deg,#0c1220 0%,#16213a 62%,#2a1e10 135%);
   color:#faf6ef;display:flex;align-items:center;justify-content:center;padding:28px 22px;overflow-y:auto}}
 #loading-overlay[hidden]{{display:none!important}}
 .loading-inner{{max-width:920px;width:100%;text-align:center}}
 .loading-inner h2{{font-size:clamp(28px,5vw,44px);line-height:1.1;margin:12px 0 8px}}
 .loading-stage-text{{color:#fbbf24;font-size:clamp(16px,2.6vw,20px);font-weight:700;min-height:1.5em;margin:6px 0 4px}}
 .loading-note{{color:#94a3b8;font-size:14px;margin:0}}
 .loading-flow{{display:flex;flex-wrap:wrap;gap:22px 0;margin:40px 0 34px}}
 .lnode{{flex:1 1 130px;min-width:118px;text-align:center;position:relative;padding:0 4px;opacity:.38;transition:opacity .3s ease}}
 .lnode::before{{content:"";position:absolute;top:25px;left:-50%;width:100%;height:2px;background:#334155}}
 .lnode:first-child::before{{display:none}}
 .lnode .ldot{{width:52px;height:52px;margin:0 auto;border-radius:50%;background:#16213a;border:2px solid #475569;
   color:#94a3b8;font-weight:800;font-size:19px;display:flex;align-items:center;justify-content:center;position:relative;z-index:1;
   transition:background .3s ease,border-color .3s ease,color .3s ease,transform .3s ease}}
 .lnode.active{{opacity:1}}
 .lnode.active .ldot{{border-color:#fbbf24;color:#fbbf24;transform:scale(1.14);
   box-shadow:0 0 0 8px rgba(251,191,36,.16),0 0 28px rgba(245,158,11,.45)}}
 .lnode.done{{opacity:1}}
 .lnode.done .ldot{{background:#14532d;border-color:#22c55e;color:#bbf7d0}}
 .lnode .node-label{{margin-top:12px}}
 .loading-bar-wrap{{max-width:560px;margin:0 auto}}
 .loading-bar{{height:12px;background:#1e293b;border-radius:99px;overflow:hidden}}
 .loading-bar>div{{height:100%;width:0%;border-radius:99px;background:linear-gradient(90deg,#f59e0b,#ea580c)}}
 .loading-pct{{font-size:15px;font-weight:800;color:#fbbf24;margin-top:12px;letter-spacing:.04em}}
 @media (max-width:760px){{.lnode::before{{display:none}}.lnode{{flex-basis:31%}}}}
 @media (prefers-reduced-motion:reduce){{.lnode,.lnode .ldot{{transition:none}}}}
</style></head><body><main>{body}
<footer>Shasstra FedEx · Team SONIC · read-only incident investigation · MIT open source</footer>
</main></body></html>""".encode()


def _e(value: object) -> str:
    return html.escape(mask_secrets(str(value if value is not None else "")))


def _list(items, empty: str = "None recorded.") -> str:
    items = [i for i in (items or []) if str(i).strip()]
    if not items:
        return f'<p class="muted">{_e(empty)}</p>'
    return "<ul>" + "".join(f"<li>{_e(i)}</li>" for i in items) + "</ul>"


_LOADING_STAGES = [
    ("Observe", "alerts · logs · metrics", "Reading alerts, logs, metrics…"),
    ("Investigate", "tests hypotheses", "Testing hypotheses against evidence…"),
    ("Diagnose", "root cause + evidence", "Pinpointing the root cause…"),
    ("Cross-examine", "agent vs itself", "Attacking my own diagnosis…"),
    ("Recommend", "fix proposed, not applied", "Dry-running the fix's blast radius…"),
    ("Human Gate", "you decide", "Sealing proof chain — stopping for human approval…"),
]


def loading_overlay() -> str:
    """Solid full-screen analysis screen shown while an investigation
    form submits. Pure inline JS/CSS; without JS forms submit normally."""
    nodes = "".join(
        f'<div class="lnode"><div class="ldot">{i + 1}</div>'
        f'<div class="node-label">{label}</div>'
        f'<div class="node-sub">{sub}</div></div>'
        for i, (label, sub, _text) in enumerate(_LOADING_STAGES))
    texts = json.dumps([t for _l, _s, t in _LOADING_STAGES])
    return f"""
      <div id="loading-overlay" hidden role="status" aria-live="polite"
        aria-label="Investigation in progress">
        <div class="loading-inner">
          <p class="kicker">Shasstra FedEx · investigating</p>
          <h2>Analysing the incident</h2>
          <p class="loading-stage-text" id="loading-stage-text"></p>
          <p class="loading-note">Read-only investigation — nothing will be applied.</p>
          <div class="loading-flow">{nodes}</div>
          <div class="loading-bar-wrap">
            <div class="loading-bar"><div id="loading-bar-fill"></div></div>
            <div class="loading-pct" id="loading-pct">0%</div>
          </div>
        </div>
      </div>
      <script>
      (function () {{
        var overlay = document.getElementById('loading-overlay');
        var fill = document.getElementById('loading-bar-fill');
        var pct = document.getElementById('loading-pct');
        var stageText = document.getElementById('loading-stage-text');
        var nodes = overlay.querySelectorAll('.lnode');
        var texts = {texts};
        var busy = false;
        var reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        var DURATION = reduced ? 120 : 1800;
        function run(form) {{
          overlay.hidden = false;
          document.body.style.overflow = 'hidden';
          var start = null;
          function frame(now) {{
            if (start === null) start = now;
            var p = Math.min((now - start) / DURATION, 1);
            var active = Math.min(Math.floor(p * texts.length), texts.length - 1);
            for (var i = 0; i < nodes.length; i++) {{
              nodes[i].classList.toggle('done', i < active || p >= 1);
              nodes[i].classList.toggle('active', i === active && p < 1);
              if (i < active || p >= 1) nodes[i].querySelector('.ldot').textContent = '✓';
            }}
            stageText.textContent = texts[active];
            fill.style.width = Math.round(p * 100) + '%';
            pct.textContent = Math.round(p * 100) + '%';
            if (p < 1) {{ requestAnimationFrame(frame); }}
            else {{ form.submit(); }}  /* overlay stays up until result loads */
          }}
          requestAnimationFrame(frame);
        }}
        ['/investigate', '/chaos', '/paste'].forEach(function (action) {{
          document.querySelectorAll('form[action="' + action + '"]').forEach(function (form) {{
            form.addEventListener('submit', function (event) {{
              event.preventDefault();
              if (busy) return;
              busy = true;
              document.querySelectorAll('button').forEach(function (b) {{ b.disabled = true; }});
              run(form);
            }});
          }});
        }});
      }})();
      </script>"""


def home() -> bytes:
    cards = "".join(f"""<div class="card"><div class="card-title">{_e(LABELS.get(n, n))}</div>
      <p class="muted"><code>{_e(n)}</code></p>
      <form method="post" action="/investigate">
        <input type="hidden" name="incident" value="{_e(n)}">
        <button type="submit">Investigate (read-only)</button></form></div>"""
      for n in incident_names())
    chaos = "".join(f"""<div class="card"><div class="card-title">💥 {_e(m['label'])}</div>
      <p class="muted"><code>chaos:{_e(f)}</code> — synthetic fault generated
      live, investigated by the same engine.</p>
      <form method="post" action="/chaos">
        <input type="hidden" name="fault" value="{_e(f)}">
        <button type="submit">Inject fault &amp; investigate</button></form></div>"""
      for f, m in FAULTS.items())
    return page(f"""
      <div class="hero"><div class="hero-inner">
      <p class="kicker">Shasstra FedEx · Level 2 live demo · Team SONIC</p>
      <h1>Something broke. The agent finds out why — cross-examines itself —
      and touches nothing.</h1>
      <p class="sub">Reads alerts, logs, metrics, pipeline runs and changes;
      tests hypotheses; attacks its own diagnosis; dry-runs the fix's blast
      radius; seals a tamper-evident proof chain; stops at a human approval
      gate. <strong>No change is ever applied by the agent.</strong></p>
      <div class="chips"><span class="chip">Offline</span>
      <span class="chip">No API key</span><span class="chip">MIT open source</span>
      <span class="chip">Same answer every run</span></div>
      <div class="stats">
        <div class="stat"><b>10/10</b><span>benchmark correct</span></div>
        <div class="stat"><b>31/31</b><span>tests passing</span></div>
        <div class="stat"><b>22.5 ms</b><span>median diagnosis</span></div>
        <div class="stat"><b>Read-only</b><span>always, by design</span></div>
      </div>
      </div></div>
      {workflow()}
      <div class="section"><div class="section-head">
      <span class="section-num">1</span><h2>Sample incidents</h2></div>
      <div class="grid">{cards}</div></div>
      <div class="section"><div class="section-head">
      <span class="section-num">2</span><h2>Chaos Mode — you pick the fault</h2></div>
      <p class="sub">Sabotage it live, including distraction suspects that
      look guilty but get cleared with reasons.</p>
      <div class="grid">{chaos}</div></div>
      <div class="section"><div class="section-head">
      <span class="section-num">3</span><h2>Paste your own incident</h2></div>
      <div class="card"><p class="muted">Alert/log text, or JSON with
      <code>alert</code>/<code>logs</code>/<code>changes</code>. Untrusted
      data: size-capped, injection-scanned, secret-masked, escaped.</p>
      <form method="post" action="/paste">
        <textarea name="payload" maxlength="{MAX_CHARS}" required
          placeholder="2026-12-29T10:05:00 ERROR pipeline orders_daily failed: column 'customer_email' not found after schema migration renamed it"></textarea>
        <p><button type="submit">Investigate my incident (read-only)</button></p>
      </form></div></div>
      <div class="section"><div class="section-head">
      <span class="section-num">4</span><h2>Alert webhook — investigation starts itself</h2></div>
      <div class="card"><p class="muted">Monitoring POSTs an alert; agent
      investigates automatically, returns JSON with the human gate pending.
      Also accepts <code>{{"fault": "schema_rename"}}</code> or
      <code>{{"incident": "incident_001_pipeline_schema_change"}}</code>.</p>
      <pre>curl -X POST https://shasstra-fedex.onrender.com/webhook \
  -H 'Content-Type: application/json' \
  -d '{{"alert": {{"message": "Pipeline orders_daily failed: schema mismatch on column customer_email", "severity": "critical", "source": "monitoring", "resource": "pipeline:orders_daily"}}, "logs": ["2026-12-29T10:08:00 ERROR dataproc [orders_daily] column customer_email not found in source schema"], "changes": [{{"type": "schema", "description": "Migration renamed customer_email to user_email", "timestamp": "2026-12-29T10:05:00"}}]}}'</pre>
      <p class="muted">Health check: <code>GET /health</code></p></div></div>
      {loading_overlay()}""")


def _run_bundle(bundle_dir: str) -> dict:
    os.makedirs(OUT_DIR, exist_ok=True)
    json_path = run_pipeline(bundle_dir, level=2, output_dir=OUT_DIR,
                             verbose=False)
    with open(json_path, encoding="utf-8") as handle:
        return json.load(handle)


def result_page(name: str, label: str, pkg: dict) -> bytes:
    rc = pkg.get("root_cause")
    if pkg["false_alarm"]:
        verdict, detail, pct = "False alarm — no incident", pkg["incident_summary"], 0
    else:
        verdict, detail, pct = rc["statement"], rc["underlying_cause"], round(rc["confidence"] * 100)
    evidence = "".join(f"<li>[{_e(e['source'])}] {_e(e['summary'])}</li>"
                       for e in (rc["evidence"] if rc else []))
    missing = "".join(f"<li>{_e(m)}</li>" for m in (rc["missing_evidence"] if rc else []))
    timeline = "".join(f"<li>{_e(t)}</li>" for t in pkg["timeline"][:12])
    rec = pkg.get("recommendation")
    rec_html = f"""<div class="card"><h2>Recommendation — NOT APPLIED</h2>
      <p><strong>{_e(rec['action_type'])}</strong> on <code>{_e(rec['target'])}</code></p>
      <p>{_e(rec['description'])}</p>
      <p><strong>Risks:</strong></p>{_list(rec['risks'])}
      <p><strong>Impact:</strong></p>{_list(rec['impact'])}
      <p><strong>Validation:</strong> {_e(rec['validation'])}</p>
      <p><strong>Rollback:</strong> {_e(rec['rollback'])}</p>
      <pre>{_e(rec['proposed_patch'])}</pre></div>""" if rec else ""
    sim = pkg.get("blast_radius_simulation") or {}
    sim_html = f"""<div class="card"><h2>🛰️ Blast-radius simulation (dry-run)</h2>
      <p><strong>Expected to heal:</strong></p>{_list(sim.get('heals'), 'Nothing — no fix proposed.')}
      <p><strong>Must recheck:</strong></p>{_list(sim.get('recheck'))}
      <p><strong>Deliberately untouched:</strong></p>{_list(sim.get('untouched'))}
      <p class="muted">{_e(sim.get('note', ''))}</p></div>""" if sim else ""
    cross = pkg.get("cross_examination") or {}
    cleared = [f"CLEARED: {c['suspect']} — {c['reason']}"
               for c in cross.get("cleared_suspects", [])]
    verdict_key = str(cross.get('verdict', '') or 'unproven')
    if verdict_key not in ('survives', 'survives_weakened', 'unproven'):
        verdict_key = 'unproven'
    cleared_html = ('<ul class="cleared">' + "".join(
        f"<li>{_e(c)}</li>" for c in cleared) + "</ul>") if cleared else \
        '<p class="muted">No suspect needed clearing.</p>'
    cross_html = f"""<div class="card"><h2>⚖️ Cross-examination — agent vs itself</h2>
      <p><span class="badge badge-{verdict_key}">Verdict: {_e(str(cross.get('verdict', '')).replace('_', ' '))}</span></p>
      <p>{_e(cross.get('attack', ''))}</p>
      <p><strong>Strongest counter-evidence:</strong> {_e(cross.get('strongest_counter_evidence', ''))}</p>
      <p><strong>Cleared suspects:</strong></p>{cleared_html}
      <p><strong>What would flip this verdict:</strong> {_e(cross.get('flip_condition', ''))}</p>
      <p class="muted">{_e(cross.get('adjusted_confidence_note', ''))}</p></div>""" if cross else ""
    adv = pkg.get("advice")
    adv_html = ""
    if adv:
        extra = ""
        if adv.get("question_for_human"):
            extra += f"<p><strong>One question for you:</strong> {_e(adv['question_for_human'])}</p>"
        if adv.get("lesson_from_past"):
            extra += f"<p><strong>Past-incident lesson:</strong> {_e(adv['lesson_from_past'])}</p>"
        if adv.get("notify"):
            extra += f"<p><strong>Notify:</strong> {_e(adv['notify'])}</p>"
        adv_html = f"""<div class="card"><h2>🧭 Advisor — beyond the diagnosis</h2>
        <p><strong>{_e(adv['headline'])}</strong></p>
        <p><strong>Prevent next time:</strong></p>{_list(adv['prevent_next_time'])}
        <p><strong>Early warning:</strong> {_e(adv['early_warning'])}</p>
        <p><strong>Do now:</strong> {_e(adv['do_now'])}</p>
        <p><strong>Don't:</strong> {_e(adv['dont_do'])}</p>
        <p><strong>If ignored:</strong> {_e(adv['if_ignored'])}</p>
        <p><strong>30-second TL;DR:</strong> {_e(adv.get('tldr_30s', ''))}</p>
        <p><strong>Business impact:</strong> {_e(adv.get('business_impact', ''))}</p>
        <p><strong>What would prove me wrong:</strong> {_e(adv.get('what_would_prove_me_wrong', ''))}</p>
        <p><strong>Recovery checklist:</strong></p>{_list(adv.get('recovery_checklist'))}
        <p><strong>Handover note:</strong> {_e(adv.get('handover_note', ''))}</p>{extra}</div>"""
    proof, history = pkg.get("proof_chain") or {}, pkg.get("history") or {}
    trust_html = f"""<div class="card"><h2>🔗 Proof chain &amp; fingerprint</h2>
      <p><strong>Tamper-evident proof chain:</strong> {_e(proof.get('links'))} links ·
      intact: <strong>{_e(proof.get('intact'))}</strong> ·
      head <code>{_e(str(proof.get('head', ''))[:32])}…</code></p>
      <p class="muted">Tool calls, evidence and gate state are SHA-256
      hash-chained; edit any record and verification breaks.</p>
      <p><strong>Incident fingerprint:</strong> <code>{_e(history.get('fingerprint'))}</code>
      ({_e(history.get('root_cause_class'))}) · seen before:
      {_e(history.get('seen_before_count'))} time(s)</p>
      <p>{_e(history.get('message', ''))}</p></div>"""
    fa_badge = ('<p><span class="badge badge-false_alarm">False alarm — '
                'correctly not escalated</span></p>') if pkg["false_alarm"] else ""
    return page(f"""
      <div class="hero"><div class="hero-inner">
      <p class="kicker">{_e(label)}</p><h1>{_e(verdict)}</h1>
      <p class="sub">{_e(detail)}</p>{fa_badge}</div></div>
      {workflow(done=True)}
      <div class="meta">
      <span class="chip"><b>{pct}%</b> confidence</span>
      <span class="chip">severity <b>{_e(pkg['severity'])}</b></span>
      <span class="chip">domain <b>{_e(pkg['domain'])}</b></span>
      <span class="chip">first affected <code>{_e(pkg['first_affected_component'])}</code></span>
      </div>
      <div class="bar"><div style="width:{pct}%"></div></div>
      <div class="gate"><strong>Human approval gate — pending.</strong>
      Investigated read-only, applied no changes. Decision is audit-logged;
      even after approval, a human implements the fix.
      <form method="post" action="/decide" style="margin-top:12px;display:flex;gap:10px;flex-wrap:wrap">
        <input type="hidden" name="incident" value="{_e(name)}">
        <button name="decision" value="approved">✋ Approve proposal</button>
        <button name="decision" value="rejected">↩️ Reject</button>
        <button name="decision" value="more_investigation">🔍 More investigation</button>
      </form></div>
      <div class="card"><h2>Evidence cited</h2><ul>{evidence or '<li>None — false alarm path.</li>'}</ul>
      <h2>Missing evidence</h2><ul>{missing or '<li>None recorded.</li>'}</ul></div>
      {cross_html}{rec_html}{sim_html}{adv_html}{trust_html}
      <div class="card"><h2>Timeline</h2><ul class="timeline">{timeline or '<li>No events correlated.</li>'}</ul></div>
      <a class="back" href="/">← Investigate another incident</a>""")


def decide(name: str, decision: str) -> bytes:
    """Record the human decision in an audit log. Agent applies nothing."""
    from datetime import datetime, timezone
    os.makedirs(OUT_DIR, exist_ok=True)
    record = {"incident": name, "decision": decision,
              "decided_at": datetime.now(timezone.utc).isoformat(),
              "agent_applied_changes": False,
              "note": "Approval authorises a human to implement; agent stays read-only."}
    with open(os.path.join(OUT_DIR, "decisions.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")
    label = {"approved": "✅ Approved — a human may now implement the proposal.",
             "rejected": "↩️ Rejected — proposal will not be implemented.",
             "more_investigation": "🔍 More investigation requested — agent stays read-only."}[decision]
    return page(f"""<p class="kicker">Human approval gate</p><h1>{label}</h1>
      <p>Decision recorded in <code>output/demo/decisions.jsonl</code>
      at {_e(record['decided_at'])}.</p>
      <p><strong>The agent applied no changes.</strong></p>
      <a class="back" href="/">← Investigate another incident</a>""")


def webhook_summary(pkg: dict, source: str) -> dict:
    """Machine-readable webhook response: verdict + gate, nothing applied."""
    rc, cross = pkg.get("root_cause") or {}, pkg.get("cross_examination") or {}
    proof, history = pkg.get("proof_chain") or {}, pkg.get("history") or {}
    return {
        "status": "investigated", "source": source,
        "incident_id": pkg.get("incident_id"),
        "false_alarm": pkg.get("false_alarm"), "domain": pkg.get("domain"),
        "severity": pkg.get("severity"),
        "first_affected_component": pkg.get("first_affected_component"),
        "root_cause": rc.get("statement"), "confidence": rc.get("confidence"),
        "cross_examination_verdict": cross.get("verdict"),
        "recommendation_status": (pkg.get("recommendation") or {}).get("status"),
        "human_approval_gate": {"status": pkg.get("approval_status", "pending"),
                                "agent_applied_changes": False},
        "proof_chain": {"links": proof.get("links"), "head": proof.get("head"),
                        "intact": proof.get("intact")},
        "fingerprint": history.get("fingerprint"),
        "seen_before_count": history.get("seen_before_count"),
        "advisor_headline": (pkg.get("advice") or {}).get("headline"),
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "ShasstraFedExDemo/2.0"

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/health":
            self._send_json({"status": "ok", "service": "shasstra-fedex",
                             "mode": "read-only", "gate": "human-approval"})
        elif path == "/":
            self._send(home())
        else:
            self._send(page("<h1>Not found</h1><p><a href='/'>Back</a></p>"), 404)

    def do_POST(self):
        path = urlparse(self.path).path
        length = int(self.headers.get("Content-Length", 0) or 0)
        if length > MAX_CHARS + 4096:
            self._send(page("<h1>Payload too large</h1>"), 413)
            return
        raw = self.rfile.read(length) if length else b""
        try:
            if path == "/webhook":
                self._webhook(raw)
            elif path == "/decide":
                form = parse_qs(raw.decode("utf-8", "replace"))
                name = (form.get("incident") or [""])[0]
                decision = (form.get("decision") or [""])[0]
                if not _SAFE_NAME.match(name) or decision not in (
                        "approved", "rejected", "more_investigation"):
                    self._send(page("<h1>Unknown decision</h1>"), 400)
                    return
                self._send(decide(name, decision))
            elif path == "/investigate":
                form = parse_qs(raw.decode("utf-8", "replace"))
                name = (form.get("incident") or [""])[0]
                if name not in incident_names():
                    self._send(page("<h1>Unknown incident</h1>"), 400)
                    return
                pkg = _run_bundle(os.path.join(INCIDENTS_DIR, name))
                self._send(result_page(name, LABELS.get(name, name), pkg))
            elif path == "/chaos":
                form = parse_qs(raw.decode("utf-8", "replace"))
                fault = (form.get("fault") or [""])[0]
                if fault not in FAULTS:
                    self._send(page("<h1>Unknown chaos fault</h1>"), 400)
                    return
                bundle = generate_bundle(fault, os.path.join(OUT_DIR, "chaos"))
                pkg = _run_bundle(bundle)
                self._send(result_page(f"chaos_{fault}",
                                       f"Chaos Mode · {FAULTS[fault]['label']}", pkg))
            elif path == "/paste":
                form = parse_qs(raw.decode("utf-8", "replace"))
                parsed = parse_payload((form.get("payload") or [""])[0])
                bundle = write_bundle(parsed, os.path.join(OUT_DIR, "pasted"))
                pkg = _run_bundle(bundle)
                label = "Your incident"
                if parsed["injection_flags"]:
                    label += " · ⚠️ injection-like text flagged, treated as data"
                self._send(result_page(os.path.basename(bundle), label, pkg))
            else:
                self._send(page("<h1>Not found</h1>"), 404)
        except ValueError as exc:
            self._send(page(f"<h1>Invalid incident</h1><p>{_e(exc)}</p>"
                            "<p><a href='/'>Back</a></p>"), 400)

    def _webhook(self, raw: bytes):
        try:
            payload = json.loads(raw.decode("utf-8")) if raw else {}
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._send_json({"status": "error", "error": "Body must be JSON"}, 400)
            return
        try:
            if isinstance(payload, dict) and payload.get("fault") in FAULTS:
                bundle = generate_bundle(payload["fault"],
                                         os.path.join(OUT_DIR, "chaos"))
                source = f"chaos:{payload['fault']}"
            elif isinstance(payload, dict) and payload.get("incident") in incident_names():
                bundle = os.path.join(INCIDENTS_DIR, payload["incident"])
                source = f"sample:{payload['incident']}"
            else:
                parsed = parse_payload(payload)
                bundle = write_bundle(parsed, os.path.join(OUT_DIR, "webhook"),
                                      prefix="webhook")
                source = "webhook-alert"
                if parsed["injection_flags"]:
                    source += " (injection-like text flagged, treated as data)"
            self._send_json(webhook_summary(_run_bundle(bundle), source))
        except ValueError as exc:
            self._send_json({"status": "error", "error": str(exc)}, 400)

    def _send(self, body: bytes, status: int = 200):
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, data: dict, status: int = 200):
        body = json.dumps(data, indent=2).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def main() -> None:
    port = int(os.environ.get("PORT", "8000"))
    print(f"Shasstra FedEx demo: http://localhost:{port}  (Ctrl+C to stop)")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
