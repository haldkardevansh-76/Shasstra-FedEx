"""Simple demo frontend for Shasstra FedEx — no extra dependencies.

Run:  python demo.py        then open http://localhost:8000

Pick a sample incident, press Investigate, and the agent runs the full
read-only pipeline and shows the diagnosis, evidence, recommendation,
and the human approval gate. This is the Level 2 live-demo surface;
the engine underneath is exactly src/run.py.
"""

from __future__ import annotations

import html
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

from src.run import run as run_pipeline

ROOT = os.path.dirname(os.path.abspath(__file__))
INCIDENTS_DIR = os.path.join(ROOT, "data", "incidents")

LABELS = {
    "incident_001_pipeline_schema_change": "Pipeline broke after a schema change",
    "incident_002_gcp_degradation": "Cloud service hitting its quota (503 errors)",
    "incident_003_auth_expiry": "Pipeline blocked — credential expired (401)",
    "incident_004_false_alarm": "Latency spike — real incident or false alarm?",
}


def incident_names() -> list[str]:
    return sorted(d for d in os.listdir(INCIDENTS_DIR)
                  if os.path.isdir(os.path.join(INCIDENTS_DIR, d)))


def page(body: str) -> bytes:
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Shasstra FedEx — Incident Investigation Agent</title>
<style>
 body{{font-family:system-ui,sans-serif;background:#faf6ef;color:#1c1917;margin:0}}
 main{{max-width:860px;margin:0 auto;padding:40px 24px 72px}}
 .kicker{{letter-spacing:.14em;text-transform:uppercase;font-size:12px;color:#b45309;font-weight:700}}
 h1{{font-size:clamp(28px,5vw,42px);line-height:1.12;margin:10px 0}}
 .sub{{color:#57534e;max-width:62ch}}
 .card{{background:#fffdf8;border:1px solid #e7ddd0;border-radius:14px;padding:18px 20px;margin:14px 0}}
 button{{background:#1c1917;color:#faf6ef;border:0;border-radius:99px;padding:10px 20px;
        font-weight:700;cursor:pointer}} button:hover{{background:#b45309}}
 .gate{{background:#1c1917;color:#faf6ef;border-radius:12px;padding:16px 20px;margin:22px 0}}
 .gate strong{{color:#fbbf24}} .muted{{color:#78716c}} li{{margin:5px 0}}
 .bar{{height:10px;background:#e7ddd0;border-radius:99px;overflow:hidden;max-width:420px}}
 .bar>div{{height:100%;background:#d97706}}
 code{{background:#f1e9db;padding:1px 6px;border-radius:6px}}
</style></head><body><main>{body}</main></body></html>""".encode()


def home() -> bytes:
    cards = ""
    for name in incident_names():
        cards += f"""<div class="card"><strong>{html.escape(LABELS.get(name, name))}</strong>
        <p class="muted"><code>{html.escape(name)}</code></p>
        <form method="post" action="/investigate">
          <input type="hidden" name="incident" value="{html.escape(name)}">
          <button type="submit">Investigate (read-only)</button>
        </form></div>"""
    return page(f"""
      <p class="kicker">Shasstra FedEx · Live demo</p>
      <h1>Something broke. The agent finds out why — and touches nothing.</h1>
      <p class="sub">Pick an incident. The agent reads alerts, logs, metrics, pipeline
      runs and recent changes, tests hypotheses against the evidence, and reports the
      root cause with confidence. It then stops at a human approval gate:
      <strong>no change is ever applied by the agent.</strong></p>
      {cards}""")


def result(name: str) -> bytes:
    out_dir = os.path.join(ROOT, "output", "demo")
    json_path = run_pipeline(os.path.join(INCIDENTS_DIR, name), level=2,
                             output_dir=out_dir, verbose=False)
    pkg = json.load(open(json_path, encoding="utf-8"))
    rc = pkg.get("root_cause")
    if pkg["false_alarm"]:
        verdict, detail, pct = "False alarm — no incident", pkg["incident_summary"], 0
    else:
        verdict = rc["statement"]
        detail = rc["underlying_cause"]
        pct = round(rc["confidence"] * 100)
    evidence = "".join(f"<li>[{html.escape(e['source'])}] {html.escape(e['summary'])}</li>"
                       for e in (rc["evidence"] if rc else []))
    missing = "".join(f"<li>{html.escape(m)}</li>" for m in (rc["missing_evidence"] if rc else []))
    timeline = "".join(f"<li>{html.escape(t)}</li>" for t in pkg["timeline"][:12])
    rec = pkg.get("recommendation")
    rec_html = ""
    if rec:
        rec_html = f"""<div class="card"><h2>Recommendation — NOT APPLIED</h2>
        <p><strong>{html.escape(rec['action_type'])}</strong> on <code>{html.escape(rec['target'])}</code></p>
        <p>{html.escape(rec['description'])}</p>
        <p><strong>Validation:</strong> {html.escape(rec['validation'])}</p>
        <p><strong>Rollback:</strong> {html.escape(rec['rollback'])}</p></div>"""
    adv = pkg.get("advice")
    adv_html = ""
    if adv:
        prevent = "".join(f"<li>{html.escape(x)}</li>" for x in adv["prevent_next_time"])
        extra = ""
        if adv.get("question_for_human"):
            extra += f"<p><strong>One question for you:</strong> {html.escape(adv['question_for_human'])}</p>"
        if adv.get("lesson_from_past"):
            extra += f"<p><strong>Past-incident lesson:</strong> {html.escape(adv['lesson_from_past'])}</p>"
        if adv.get("notify"):
            extra += f"<p><strong>Notify:</strong> {html.escape(adv['notify'])}</p>"
        adv_html = f"""<div class="card"><h2>🧭 Advisor — beyond the diagnosis</h2>
        <p><strong>{html.escape(adv['headline'])}</strong></p>
        <p><strong>Prevent next time:</strong></p><ul>{prevent}</ul>
        <p><strong>Early warning:</strong> {html.escape(adv['early_warning'])}</p>
        <p><strong>Do now:</strong> {html.escape(adv['do_now'])}</p>
        <p><strong>Don't:</strong> {html.escape(adv['dont_do'])}</p>
        <p><strong>If ignored:</strong> {html.escape(adv['if_ignored'])}</p>
        <p><strong>30-second TL;DR:</strong> {html.escape(adv.get('tldr_30s',''))}</p>
        <p><strong>Business impact:</strong> {html.escape(adv.get('business_impact',''))}</p>
        <p><strong>What would prove me wrong:</strong> {html.escape(adv.get('what_would_prove_me_wrong',''))}</p>
        <p><strong>Handover note:</strong> {html.escape(adv.get('handover_note',''))}</p>{extra}</div>"""
    return page(f"""
      <p class="kicker">{html.escape(LABELS.get(name, name))}</p>
      <h1>{html.escape(verdict)}</h1>
      <p>{html.escape(detail)}</p>
      <p><strong>{pct}% confidence</strong> · severity {html.escape(pkg['severity'])} ·
         first affected <code>{html.escape(pkg['first_affected_component'])}</code></p>
      <div class="bar"><div style="width:{pct}%"></div></div>
      <div class="gate"><strong>Human approval gate — pending.</strong>
      The agent investigated read-only and applied no changes. Your decision is
      recorded in an audit log; even after approval, a human implements the fix.
      <form method="post" action="/decide" style="margin-top:12px;display:flex;gap:10px;flex-wrap:wrap">
        <input type="hidden" name="incident" value="{html.escape(name)}">
        <button name="decision" value="approved">✋ Approve proposal</button>
        <button name="decision" value="rejected">↩️ Reject</button>
        <button name="decision" value="more_investigation">🔍 More investigation</button>
      </form></div>
      <div class="card"><h2>Evidence cited</h2><ul>{evidence or '<li>None — false alarm path.</li>'}</ul>
      <h2>Missing evidence</h2><ul>{missing or '<li>None recorded.</li>'}</ul></div>
      {rec_html}
      {adv_html}
      <div class="card"><h2>Timeline</h2><ul>{timeline or '<li>No events correlated.</li>'}</ul></div>
      <p><a href="/">← Investigate another incident</a></p>""")


def decide(name: str, decision: str) -> bytes:
    """Record the human decision in an audit log. Agent still applies nothing."""
    from datetime import datetime, timezone
    out_dir = os.path.join(ROOT, "output", "demo")
    os.makedirs(out_dir, exist_ok=True)
    record = {"incident": name, "decision": decision,
              "decided_at": datetime.now(timezone.utc).isoformat(),
              "agent_applied_changes": False,
              "note": "Approval authorises a human to implement; the agent remains read-only."}
    with open(os.path.join(out_dir, "decisions.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
    label = {"approved": "✅ Approved — a human may now implement the proposal.",
             "rejected": "↩️ Rejected — proposal will not be implemented.",
             "more_investigation": "🔍 More investigation requested — agent stays read-only."}[decision]
    return page(f"""
      <p class="kicker">Human approval gate</p>
      <h1>{label}</h1>
      <p>Decision recorded in the audit log (<code>output/demo/decisions.jsonl</code>)
      at {html.escape(record['decided_at'])}.</p>
      <p><strong>The agent applied no changes.</strong> Approval is permission for a
      human to implement, never for the agent to act on production.</p>
      <p><a href="/">← Investigate another incident</a></p>""")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = home() if urlparse(self.path).path == "/" else page("<h1>Not found</h1>")
        self._send(body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        form = parse_qs(self.rfile.read(length).decode())
        name = (form.get("incident") or [""])[0]
        if name not in incident_names():  # whitelist only — no path traversal
            self._send(page("<h1>Unknown incident</h1><p><a href='/'>Back</a></p>"), 400)
            return
        if urlparse(self.path).path == "/decide":
            decision = (form.get("decision") or [""])[0]
            if decision not in ("approved", "rejected", "more_investigation"):
                self._send(page("<h1>Unknown decision</h1><p><a href='/'>Back</a></p>"), 400)
                return
            self._send(decide(name, decision))
            return
        self._send(result(name))

    def _send(self, body: bytes, status: int = 200):
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # keep the demo terminal clean
        pass


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    print(f"Shasstra FedEx demo: http://localhost:{port}  (Ctrl+C to stop)")
    HTTPServer(("0.0.0.0", port), Handler).serve_forever()
