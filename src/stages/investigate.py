"""Stage 2 — Investigate: generate hypotheses, gather evidence, build timeline."""

from __future__ import annotations
from dataclasses import dataclass, field
from src.data.schemas import IncidentBundle, Hypothesis, HypothesisStatus, Evidence
from src.agent.playbooks import Playbook
from src.agent.trace import ReasoningTrace
from src.agent.tools import execute_tool, TOOL_DEFINITIONS
from src.agent.llm import BaseLLM

@dataclass
class InvestigateResult:
    hypotheses: list[Hypothesis] = field(default_factory=list)
    timeline: list[str] = field(default_factory=list)
    blast_radius: list[str] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
    playbook_used: str = ""

def investigate(bundle: IncidentBundle, playbook: Playbook, llm: BaseLLM, trace: ReasoningTrace) -> InvestigateResult:
    """
    Stage 2: Build hypothesis list from playbook, gather evidence to confirm/reject,
    reconstruct timeline, trace upstream/downstream dependencies.
    """
    result = InvestigateResult(playbook_used=playbook.name)

    # ── Start with playbook hypotheses ──
    for h in playbook.hypotheses:
        result.hypotheses.append(Hypothesis(
            statement=h.get("statement", h.get("id", "Unknown")),
            status=HypothesisStatus.OPEN,
        ))

    # ── Gather evidence via read-only tools ──
    # 1. Correlate events around the incident
    trace.record("investigate", "tool_call", "Correlating events across all sources")
    corr_raw = execute_tool("correlate_events", {"window_minutes": 120}, bundle)
    corr = _safe_json(corr_raw)
    events = corr.get("events", [])

    # Build timeline from correlated events
    timeline_entries: list[str] = []
    for ev in events:
        ts = ev.get("ts", "?")
        etype = ev.get("type", "?")
        detail = ev.get("detail", "")
        timeline_entries.append(f"{ts} [{etype}] {detail[:150]}")
    result.timeline = timeline_entries[:50]

    # 2. Read alerts (the abnormal signal itself)
    trace.record("investigate", "tool_call", "Reading alerts")
    alerts_data = _safe_json(execute_tool("read_alerts", {}, bundle))
    for a in alerts_data.get("alerts", [])[:20]:
        result.evidence.append(Evidence(
            source=f"alert:{a.get('source', 'unknown')}",
            summary=f"[{a.get('severity')}] {a.get('message', '')[:200]}",
            raw=str(a), timestamp=a.get("timestamp", ""),
        ))

    # 3. Read error AND fatal logs
    trace.record("investigate", "tool_call", "Reading error/fatal logs")
    logs_data = {"logs": []}
    for level in ("ERROR", "FATAL"):
        part = _safe_json(execute_tool("read_logs", {"level": level, "limit": 50}, bundle))
        logs_data["logs"].extend(part.get("logs", []))
    for log in logs_data.get("logs", [])[:20]:
        result.evidence.append(Evidence(
            source=f"log:{log.get('src', 'unknown')}",
            summary=f"[{log.get('level')}] {log.get('msg', '')[:200]}",
            raw=str(log),
            timestamp=log.get("ts", ""),
        ))

    # 3. Read recent changes
    trace.record("investigate", "tool_call", "Reading recent changes")
    changes_raw = execute_tool("read_changes", {"limit": 10}, bundle)
    changes_data = _safe_json(changes_raw)
    for ch in changes_data.get("changes", []):
        result.evidence.append(Evidence(
            source=f"change:{ch.get('id', 'unknown')}",
            summary=f"[{ch.get('type')}] {ch.get('desc', '')[:200]}",
            raw=str(ch),
            timestamp=ch.get("ts", ""),
        ))

    # 4. Read pipeline runs
    trace.record("investigate", "tool_call", "Reading pipeline execution history")
    pipeline_raw = execute_tool("read_pipeline_runs", {"limit": 20}, bundle)
    pipeline_data = _safe_json(pipeline_raw)
    for run in pipeline_data.get("runs", []):
        if run.get("status") in ("failed", "stalled"):
            result.evidence.append(Evidence(
                source=f"pipeline:{run.get('name', 'unknown')}",
                summary=f"[{run.get('status')}] {run.get('name')}: {str(run.get('error'))[:200]}",
                raw=str(run),
                timestamp=run.get("started", ""),
            ))

    # 5. Search past incidents
    trace.record("investigate", "tool_call", "Searching past incidents for similar patterns")
    past_raw = execute_tool("read_past_incidents", {"limit": 10}, bundle)
    past_data = _safe_json(past_raw)
    for inc in past_data.get("incidents", []):
        result.evidence.append(Evidence(
            source=f"past_incident:{inc.get('id', 'unknown')}",
            summary=f"[{inc.get('title')}] Cause: {inc.get('cause', '')[:150]}",
            raw=str(inc),
            timestamp=inc.get("resolved", ""),
        ))

    # 6. Read metrics — abnormal values are evidence too
    trace.record("investigate", "tool_call", "Reading metrics")
    metrics_data = _safe_json(execute_tool("read_metrics", {}, bundle))
    by_metric: dict[str, list] = {}
    for m in metrics_data.get("metrics", []):
        by_metric.setdefault(m.get("name", "?"), []).append(m)
    for name, pts in by_metric.items():
        values = [pt.get("value", 0) for pt in pts]
        if values:
            peak = max(pts, key=lambda pt: pt.get("value", 0))
            result.evidence.append(Evidence(
                source=f"metric:{name}",
                summary=f"{name}: {len(pts)} points, peak {max(values)} at {peak.get('ts', '')}",
                raw=str(peak), timestamp=peak.get("ts", ""),
            ))

    # ── Update hypothesis status with evidence ──
    _update_hypotheses(result, playbook)

    # ── Blast radius: which components are downstream ──
    result.blast_radius = _assess_blast_radius(bundle, result.evidence)

    trace.record("investigate", "decision",
                 f"{sum(1 for h in result.hypotheses if h.status == HypothesisStatus.CONFIRMED)} confirmed, "
                 f"{sum(1 for h in result.hypotheses if h.status == HypothesisStatus.REJECTED)} rejected, "
                 f"{sum(1 for h in result.hypotheses if h.status == HypothesisStatus.OPEN)} still open")

    return result

# ── Helpers ────────────────────────────────────────────────────────────

def _safe_json(raw: str) -> dict:
    import json
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return {}

_STOPWORDS = {"with", "from", "that", "this", "when", "were", "have", "been",
              "check", "correlate", "recent", "against", "without", "before",
              "after", "during", "their", "there", "which", "while"}

def _update_hypotheses(result: InvestigateResult, pb: Playbook) -> None:
    """Score each hypothesis against the gathered evidence.

    A hypothesis is only CONFIRMED when its own check/statement keywords
    actually appear in cited evidence items — and those items are recorded
    in evidence_for so a reviewer can audit the claim. This is deliberately
    deterministic: same bundle in, same diagnosis out, no API key needed.
    """
    for hyp in result.hypotheses:
        check_text = ""
        for h in pb.hypotheses:
            if hyp.statement == h.get("statement"):
                check_text = h.get("check", "")
                break
        keywords = {w.strip(".,:;()[]'\"").lower()
                    for w in (check_text + " " + hyp.statement).split()}
        keywords = {k for k in keywords if len(k) > 4 and k not in _STOPWORDS}
        matched_evidence = []
        matched_keywords: set[str] = set()
        for ev in result.evidence:
            blob = (ev.summary + " " + ev.source).lower()
            hits = {kw for kw in keywords if kw in blob}
            if hits:
                matched_keywords |= hits
                matched_evidence.append(ev)
        score = len(matched_keywords) / max(len(keywords), 1)
        hyp.evidence_for = [f"[{ev.source}] {ev.summary[:160]}" for ev in matched_evidence[:5]]
        if score >= 0.25 and len(matched_evidence) >= 2:
            hyp.status = HypothesisStatus.CONFIRMED
            hyp.confidence = round(min(0.9, 0.5 + score * 0.6), 2)
        elif score > 0.08 and matched_evidence:
            hyp.status = HypothesisStatus.PENDING
            hyp.confidence = round(score, 2)
        else:
            hyp.status = HypothesisStatus.REJECTED
            hyp.confidence = 0.1
            hyp.evidence_against = ["No gathered evidence matched this hypothesis's check keywords."]

def _assess_blast_radius(bundle: IncidentBundle, evidence: list[Evidence]) -> list[str]:
    """Identify downstream components affected."""
    affected: set[str] = set()
    for run in bundle.pipeline_runs:
        if run.status in ("failed", "stalled"):
            affected.add(run.name)
            for step in run.steps:
                if isinstance(step, dict):
                    affected.add(step.get("name", step.get("step", "")))
    for ev in evidence:
        if "pipeline" in ev.source:
            name = ev.source.split(":")[-1]
            if name:
                affected.add(name)
    return sorted(a for a in affected if a)
