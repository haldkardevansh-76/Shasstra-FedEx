"""Human-readable incident report (single self-contained HTML file).

No external assets, no JavaScript required. Everything from the incident
bundle is HTML-escaped and secret-masked before rendering, because log
lines and alert text are untrusted input.
"""

from __future__ import annotations

import html
import os

from src.guardrails.readonly import mask_secrets


def _e(value) -> str:
    return html.escape(mask_secrets(str(value if value is not None else "")), quote=True)


def _list(items, empty="None recorded.") -> str:
    items = [i for i in (items or []) if str(i).strip()]
    if not items:
        return f'<p class="muted">{_e(empty)}</p>'
    return "<ul>" + "".join(f"<li>{_e(i)}</li>" for i in items) + "</ul>"


def to_html(pkg, trace: dict | None = None) -> str:
    rc = pkg.root_cause
    confidence = rc.confidence if rc else 0.0
    pct = round(confidence * 100)

    if pkg.false_alarm:
        verdict = "False alarm — no incident confirmed"
        verdict_detail = ("The signal had no corroborating errors or failed runs. "
                          "No root cause is claimed.")
    elif rc:
        verdict = rc.statement
        verdict_detail = rc.underlying_cause
    else:
        verdict = "Diagnosis incomplete"
        verdict_detail = pkg.incident_summary

    hypotheses_rows = ""
    for h in pkg.hypotheses:
        status = getattr(h.status, "value", h.status)
        hypotheses_rows += (
            f"<tr><td>{_e(h.statement)}</td>"
            f'<td><span class="badge {_e(status)}">{_e(status)}</span></td>'
            f"<td>{round(h.confidence * 100)}%</td>"
            f"<td>{_e('; '.join(h.evidence_for[:3]))}</td></tr>"
        )
    if not hypotheses_rows:
        hypotheses_rows = '<tr><td colspan="4" class="muted">No hypotheses — false alarm path.</td></tr>'

    evidence_items = []
    if rc:
        for ev in rc.evidence:
            evidence_items.append(f"[{ev.source}] {ev.summary}" + (f" ({ev.timestamp})" if ev.timestamp else ""))

    rec_html = ""
    if pkg.recommendation:
        r = pkg.recommendation
        rec_html = f"""
        <section>
          <h2>Recommendation — NOT APPLIED</h2>
          <p><strong>{_e(r.action_type)}</strong> on <code>{_e(r.target)}</code></p>
          <p>{_e(r.description)}</p>
          <h3>Risks</h3>{_list(r.risks)}
          <h3>Impact</h3>{_list(r.impact)}
          <h3>Validation</h3><p>{_e(r.validation)}</p>
          <h3>Rollback</h3><p>{_e(r.rollback)}</p>
          <h3>Proposed change (proposal only)</h3><pre>{_e(r.proposed_patch)}</pre>
        </section>"""

    advice_html = ""
    if getattr(pkg, "advice", None):
        a = pkg.advice
        extra = ""
        if a.question_for_human:
            extra += f"<h3>One question for you</h3><p>{_e(a.question_for_human)}</p>"
        if a.lesson_from_past:
            extra += f"<h3>Lesson from a similar past incident</h3><p>{_e(a.lesson_from_past)}</p>"
        if a.notify:
            extra += f"<h3>Who to notify</h3><p>{_e(a.notify)}</p>"
        advice_html = f"""
        <section>
          <h2>Advisor — beyond the diagnosis</h2>
          <p><strong>{_e(a.headline)}</strong></p>
          <h3>Prevent this next time</h3>{_list(a.prevent_next_time)}
          <h3>Early warning that would have caught it sooner</h3><p>{_e(a.early_warning)}</p>
          <h3>Do now</h3><p>{_e(a.do_now)}</p>
          <h3>Don't do this</h3><p>{_e(a.dont_do)}</p>
          <h3>If ignored</h3><p>{_e(a.if_ignored)}</p>
          <h3>30-second TL;DR (for managers / next shift)</h3><p>{_e(a.tldr_30s)}</p>
          <h3>Business impact, in plain words</h3><p>{_e(a.business_impact)}</p>
          <h3>What would prove this diagnosis wrong</h3><p>{_e(a.what_would_prove_me_wrong)}</p>
          <h3>Recovery checklist</h3>{_list(a.recovery_checklist)}
          <h3>Shift handover note</h3><p>{_e(a.handover_note)}</p>
          {extra}
        </section>"""

    cross_html = ""
    if getattr(pkg, "cross_examination", None):
        c = pkg.cross_examination
        cleared = [f"CLEARED: {x.suspect} — {x.reason}"
                   for x in c.cleared_suspects]
        cross_html = f"""
        <section>
          <h2>Cross-examination — agent vs its own diagnosis</h2>
          <p><strong>Verdict: {_e(c.verdict.replace('_', ' '))}</strong></p>
          <p>{_e(c.attack)}</p>
          <h3>Strongest counter-evidence</h3><p>{_e(c.strongest_counter_evidence)}</p>
          <h3>Cleared suspects</h3>{_list(cleared, "No suspect needed clearing.")}
          <h3>What would flip this verdict</h3><p>{_e(c.flip_condition)}</p>
          <p class="muted">{_e(c.adjusted_confidence_note)}</p>
        </section>"""

    sim_html = ""
    if getattr(pkg, "blast_radius_simulation", None):
        sim = pkg.blast_radius_simulation
        sim_html = f"""
        <section>
          <h2>Blast-radius simulation (dry-run, not applied)</h2>
          <h3>Expected to heal after approved fix</h3>{_list(sim.heals, "Nothing — no fix proposed.")}
          <h3>Must recheck afterwards</h3>{_list(sim.recheck)}
          <h3>Deliberately untouched</h3>{_list(sim.untouched)}
          <p class="muted">{_e(sim.note)}</p>
        </section>"""

    proof_html = ""
    if getattr(pkg, "proof_chain", None):
        pc = pkg.proof_chain
        proof_html = f"""
        <section>
          <h2>Tamper-evident proof chain</h2>
          <p><strong>{_e(pc.get('links'))} links · intact: {_e(pc.get('intact'))}</strong></p>
          <p>Head hash: <code>{_e(str(pc.get('head', ''))[:32])}…</code></p>
          <p class="muted">{_e(pc.get('note', ''))} Read-only is provable,
          not just promised.</p>
        </section>"""

    history_html = ""
    if getattr(pkg, "history", None):
        h = pkg.history
        history_html = f"""
        <section>
          <h2>Incident fingerprint &amp; history</h2>
          <p>Fingerprint <code>{_e(h.get('fingerprint'))}</code> ·
          class {_e(h.get('root_cause_class'))} ·
          seen before: {_e(h.get('seen_before_count'))} time(s)</p>
          <p>{_e(h.get('message', ''))}</p>
        </section>"""


    trace_rows = ""
    if trace:
        for step in trace.get("steps", []):
            trace_rows += (f"<tr><td>{_e(step.get('stage'))}</td><td>{_e(step.get('action'))}</td>"
                           f"<td>{_e(step.get('detail'))}</td></tr>")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Shasstra FedEx — {_e(pkg.incident_id)}</title>
<style>
  :root {{ color-scheme: light; }}
  body {{ font-family: system-ui, -apple-system, "Segoe UI", sans-serif; margin: 0;
         background: #faf6ef; color: #1c1917; line-height: 1.55; }}
  main {{ max-width: 880px; margin: 0 auto; padding: 40px 24px 72px; }}
  .kicker {{ letter-spacing: .14em; text-transform: uppercase; font-size: 12px; color: #b45309; font-weight: 700; }}
  h1 {{ font-size: clamp(26px, 4.5vw, 40px); line-height: 1.15; margin: 10px 0 12px; }}
  h2 {{ font-size: 20px; margin: 40px 0 10px; border-top: 1px solid #e7ddd0; padding-top: 24px; }}
  h3 {{ font-size: 15px; margin: 18px 0 6px; }}
  .gate {{ background: #1c1917; color: #faf6ef; border-radius: 12px; padding: 16px 20px; margin: 24px 0; }}
  .gate strong {{ color: #fbbf24; }}
  .meta {{ display: flex; flex-wrap: wrap; gap: 8px 22px; color: #57534e; font-size: 14px; }}
  .bar {{ height: 10px; background: #e7ddd0; border-radius: 99px; overflow: hidden; max-width: 420px; }}
  .bar > div {{ height: 100%; background: #d97706; width: {pct}%; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 14px; }}
  th, td {{ text-align: left; padding: 8px 10px; border-bottom: 1px solid #e7ddd0; vertical-align: top; }}
  .badge {{ padding: 2px 9px; border-radius: 99px; font-size: 12px; font-weight: 700; background: #e7ddd0; }}
  .badge.confirmed {{ background: #bbf7d0; }} .badge.rejected {{ background: #fecaca; }}
  .badge.pending {{ background: #fde68a; }}
  .muted {{ color: #78716c; }} code, pre {{ background: #f1e9db; border-radius: 6px; }}
  code {{ padding: 1px 6px; }} pre {{ padding: 14px; overflow-x: auto; white-space: pre-wrap; }}
  footer {{ margin-top: 48px; color: #78716c; font-size: 13px; }}
</style>
</head>
<body>
<main>
  <p class="kicker">Shasstra FedEx · Read-only incident investigation</p>
  <h1>{_e(verdict)}</h1>
  <p>{_e(verdict_detail)}</p>
  <div class="meta">
    <span>Incident: <strong>{_e(pkg.incident_id)}</strong></span>
    <span>Domain: <strong>{_e(pkg.domain.value)}</strong></span>
    <span>Severity: <strong>{_e(pkg.severity.value)}</strong></span>
    <span>First affected: <strong>{_e(pkg.first_affected_component)}</strong></span>
  </div>

  <div class="gate">
    <strong>Human approval gate — pending.</strong>
    This agent investigated read-only and applied no changes.
    A human must approve, reject, or request more investigation.
  </div>

  <section>
    <h2>What was observed</h2>
    <p>{_e(pkg.incident_summary)}</p>
    <h3>Blast radius</h3>{_list(pkg.blast_radius, "No downstream components identified.")}
  </section>

  <section>
    <h2>Root cause &amp; confidence</h2>
    <p><strong>{pct}% confidence</strong></p>
    <div class="bar" role="img" aria-label="Confidence {pct} percent"><div></div></div>
    <h3>Causal chain</h3>{_list(rc.causal_chain if rc else [], "No causal chain — false alarm or insufficient evidence.")}
    <h3>Supporting evidence (cited)</h3>{_list(evidence_items, "No evidence cited.")}
    <h3>Missing evidence — what would raise confidence</h3>{_list(rc.missing_evidence if rc else [])}
  </section>

  <section>
    <h2>Hypotheses tested</h2>
    <table>
      <thead><tr><th>Hypothesis</th><th>Status</th><th>Confidence</th><th>Evidence for</th></tr></thead>
      <tbody>{hypotheses_rows}</tbody>
    </table>
  </section>

  <section>
    <h2>Timeline</h2>
    {_list(pkg.timeline, "No timeline events correlated.")}
  </section>

  {rec_html}

  {sim_html}

  {cross_html}

  {advice_html}

  {proof_html}

  {history_html}

  <section>
    <h2>Reasoning trace</h2>
    <table>
      <thead><tr><th>Stage</th><th>Action</th><th>Detail</th></tr></thead>
      <tbody>{trace_rows or '<tr><td colspan="3" class="muted">No trace recorded.</td></tr>'}</tbody>
    </table>
  </section>

  <footer>Generated by Shasstra FedEx. Read-only tools only; secrets masked in this report.
  Approval status: {_e(pkg.approval_status)}.</footer>
</main>
</body>
</html>
"""


def save(pkg, path: str, trace: dict | None = None) -> str:
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(to_html(pkg, trace))
    return path
