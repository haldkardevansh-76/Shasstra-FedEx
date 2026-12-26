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


def page(body: str) -> bytes:
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Shasstra FedEx — Incident Investigation Agent</title>
<style>
 body{{font-family:system-ui,sans-serif;background:#faf6ef;color:#1c1917;margin:0}}
 main{{max-width:860px;margin:0 auto;padding:40px 24px 72px}}
 .kicker{{letter-spacing:.14em;text-transform:uppercase;font-size:12px;color:#b45309;font-weight:700}}
 h1{{font-size:clamp(28px,5vw,42px);line-height:1.12;margin:10px 0}}
 h2{{font-size:20px;margin:8px 0}}
 .sub{{color:#57534e;max-width:62ch}}
 .card{{background:#fffdf8;border:1px solid #e7ddd0;border-radius:14px;padding:18px 20px;margin:14px 0}}
 button{{background:#1c1917;color:#faf6ef;border:0;border-radius:99px;padding:10px 20px;font-weight:700;cursor:pointer}}
 button:hover{{background:#b45309}}
 .gate{{background:#1c1917;color:#faf6ef;border-radius:12px;padding:16px 20px;margin:22px 0}}
 .gate strong{{color:#fbbf24}} .muted{{color:#78716c}} li{{margin:5px 0}}
 .bar{{height:10px;background:#e7ddd0;border-radius:99px;overflow:hidden;max-width:420px}}
 .bar>div{{height:100%;background:#d97706}}
 code{{background:#f1e9db;padding:1px 6px;border-radius:6px;word-break:break-all}}
 pre{{background:#1c1917;color:#faf6ef;border-radius:12px;padding:14px;overflow-x:auto}}
 textarea{{width:100%;min-height:130px;border:1px solid #e7ddd0;border-radius:12px;padding:12px;font-family:ui-monospace,monospace;background:#fffdf8}}
 .badge{{display:inline-block;background:#fef3c7;border:1px solid #f59e0b;border-radius:99px;padding:2px 12px;font-weight:700;font-size:13px}}
</style></head><body><main>{body}</main></body></html>""".encode()


def _e(value: object) -> str:
    return html.escape(str(value if value is not None else ""))


def _list(items, empty: str = "None recorded.") -> str:
    items = [i for i in (items or []) if str(i).strip()]
    if not items:
        return f'<p class="muted">{_e(empty)}</p>'
    return "<ul>" + "".join(f"<li>{_e(i)}</li>" for i in items) + "</ul>"


def home() -> bytes:
    cards = "".join(f"""<div class="card"><strong>{_e(LABELS.get(n, n))}</strong>
      <p class="muted"><code>{_e(n)}</code></p>
      <form method="post" action="/investigate">
        <input type="hidden" name="incident" value="{_e(n)}">
        <button type="submit">Investigate (read-only)</button></form></div>"""
      for n in incident_names())
    chaos = "".join(f"""<div class="card"><strong>💥 {_e(m['label'])}</strong>
      <p class="muted"><code>chaos:{_e(f)}</code> — synthetic fault generated
      live, investigated by the same engine.</p>
      <form method="post" action="/chaos">
        <input type="hidden" name="fault" value="{_e(f)}">
        <button type="submit">Inject fault &amp; investigate</button></form></div>"""
      for f, m in FAULTS.items())
    return page(f"""
      <p class="kicker">Shasstra FedEx · Level 2 live demo · Team SONIC</p>
      <h1>Something broke. The agent finds out why — cross-examines itself —
      and touches nothing.</h1>
      <p class="sub">Reads alerts, logs, metrics, pipeline runs and changes;
      tests hypotheses; attacks its own diagnosis; dry-runs the fix's blast
      radius; seals a tamper-evident proof chain; stops at a human approval
      gate. <strong>No change is ever applied by the agent.</strong>
      Offline, no API key, MIT open source.</p>
      <h2>1 · Sample incidents</h2>{cards}
      <h2>2 · Chaos Mode — you pick the fault</h2>
      <p class="sub">Sabotage it live, including distraction suspects that
      look guilty but get cleared with reasons.</p>{chaos}
      <h2>3 · Paste your own incident</h2>
      <div class="card"><p class="muted">Alert/log text, or JSON with
      <code>alert</code>/<code>logs</code>/<code>changes</code>. Untrusted
      data: size-capped, injection-scanned, secret-masked, escaped.</p>
      <form method="post" action="/paste">
        <textarea name="payload" maxlength="{MAX_CHARS}" required
          placeholder="2026-12-29T10:05:00 ERROR pipeline orders_daily failed: column 'customer_email' not found after schema migration renamed it"></textarea>
        <p><button type="submit">Investigate my incident (read-only)</button></p>
      </form></div>
      <h2>4 · Alert webhook — investigation starts itself</h2>
      <div class="card"><p class="muted">Monitoring POSTs an alert; agent
      investigates automatically, returns JSON with the human gate pending.
      Also accepts <code>{{"fault": "schema_rename"}}</code> or
      <code>{{"incident": "incident_001_pipeline_schema_change"}}</code>.</p>
      <pre>curl -X POST http://localhost:8000/webhook \\
  -H 'Content-Type: application/json' \\
  -d '{{"alert": {{"message": "Pipeline orders_daily failed: schema mismatch on column customer_email", "severity": "critical", "source": "monitoring", "resource": "pipeline:orders_daily"}}, "logs": ["2026-12-29T10:08:00 ERROR dataproc [orders_daily] column customer_email not found in source schema"], "changes": [{{"type": "schema", "description": "Migration renamed customer_email to user_email", "timestamp": "2026-12-29T10:05:00"}}]}}'</pre>
      <p class="muted">Health check: <code>GET /health</code></p></div>""")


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
    cross_html = f"""<div class="card"><h2>⚖️ Cross-examination — agent vs itself</h2>
      <p><span class="badge">Verdict: {_e(str(cross.get('verdict', '')).replace('_', ' '))}</span></p>
      <p>{_e(cross.get('attack', ''))}</p>
      <p><strong>Strongest counter-evidence:</strong> {_e(cross.get('strongest_counter_evidence', ''))}</p>
      <p><strong>Cleared suspects:</strong></p>{_list(cleared, 'No suspect needed clearing.')}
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
    return page(f"""
      <p class="kicker">{_e(label)}</p><h1>{_e(verdict)}</h1><p>{_e(detail)}</p>
      <p><strong>{pct}% confidence</strong> · severity {_e(pkg['severity'])} ·
      domain {_e(pkg['domain'])} · first affected
      <code>{_e(pkg['first_affected_component'])}</code></p>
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
      <div class="card"><h2>Timeline</h2><ul>{timeline or '<li>No events correlated.</li>'}</ul></div>
      <p><a href="/">← Investigate another incident</a></p>""")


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
      <p><a href="/">← Investigate another incident</a></p>""")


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
