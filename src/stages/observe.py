"""Stage 1 — Observe & Detect: ingest signals, classify, group, assess severity."""

from __future__ import annotations
from dataclasses import dataclass, field
from src.data.schemas import IncidentBundle, Alert, FailureDomain, Severity
from src.agent.playbooks import Playbook, PlaybookSet

@dataclass
class ObserveResult:
    incident_summary: str
    domain: FailureDomain
    severity: Severity
    severity_justification: str
    first_affected_component: str
    false_alarm: bool
    false_alarm_reason: str = ""
    grouped_alerts: list[str] = field(default_factory=list)
    matched_playbook: str = ""
    signals: dict = field(default_factory=dict)

def observe(bundle: IncidentBundle, playbooks: PlaybookSet) -> ObserveResult:
    """
    Stage 1: Ingest all signals, decide real-incident vs false-alarm,
    group related alerts, classify failure domain + severity.
    """
    # ── Collect key signals ──
    failed_pipelines = [r for r in bundle.pipeline_runs if r.status in ("failed", "stalled")]
    error_logs = [l for l in bundle.logs if l.level.upper() in ("ERROR", "FATAL")]
    critical_alerts = [a for a in bundle.alerts if a.severity.lower() in ("critical", "high")]
    recent_changes = sorted(bundle.changes, key=lambda c: c.timestamp, reverse=True)[:5]

    # ── False alarm check ──
    false_alarm = False
    false_alarm_reason = ""
    if not bundle.alerts and not failed_pipelines and not error_logs:
        false_alarm = True
        false_alarm_reason = "No alerts, no failed pipelines, no error logs — signal may be a false alarm or transient spike."
    elif len(bundle.alerts) == 1 and len(error_logs) == 0 and len(failed_pipelines) == 0:
        # Single low-severity alert with no corroborating evidence
        if bundle.alerts[0].severity.lower() == "low":
            false_alarm = True
            false_alarm_reason = "Single low-severity alert with no corroborating errors or failed runs."

    # ── Group related alerts ──
    grouped = _group_alerts(bundle.alerts)

    # ── Build signal summary for playbook matching ──
    signals: dict = {
        "alert_messages": [a.message for a in bundle.alerts],
        "alert_sources": [a.source for a in bundle.alerts],
        "failed_pipelines": [r.name for r in failed_pipelines],
        "pipeline_errors": [r.error for r in failed_pipelines if r.error],
        "error_log_samples": [l.message[:200] for l in error_logs[:10]],
        "change_types": [c.type for c in recent_changes],
        "change_descriptions": [c.description for c in recent_changes],
        "metric_names": list({m.metric for m in bundle.metrics}),
    }

    # ── Match playbook ──
    pb = playbooks.match(signals)

    # ── Classify domain ──
    domain = _classify_domain(pb, signals)

    # ── Assess severity ──
    severity, justification = _assess_severity(bundle, domain, pb.severity_bias)

    # ── First affected component ──
    first_component = _find_first_component(bundle, failed_pipelines, critical_alerts)

    # ── Summary ──
    summary_parts = [f"{len(bundle.alerts)} alerts, {len(error_logs)} error logs, {len(failed_pipelines)} failed pipelines"]
    if recent_changes:
        summary_parts.append(f"last change: {recent_changes[0].description[:80]}")
    incident_summary = "; ".join(summary_parts)

    return ObserveResult(
        incident_summary=incident_summary,
        domain=domain,
        severity=severity,
        severity_justification=justification,
        first_affected_component=first_component,
        false_alarm=false_alarm,
        false_alarm_reason=false_alarm_reason,
        grouped_alerts=grouped,
        matched_playbook=pb.name,
        signals=signals,
    )

# ── Helpers ────────────────────────────────────────────────────────────

def _group_alerts(alerts: list[Alert]) -> list[str]:
    """Group alerts by shared resource or source into incident clusters."""
    if not alerts:
        return []
    groups: dict[str, list[str]] = {}
    for a in alerts:
        key = a.resource or a.source or "unknown"
        groups.setdefault(key, []).append(a.message[:80])
    return [f"{len(msgs)} alert(s) on {res}: {' | '.join(msgs[:3])}" for res, msgs in groups.items()]

def _classify_domain(pb: Playbook, signals: dict) -> FailureDomain:
    mapping = {
        "pipeline": FailureDomain.PIPELINE,
        "schema": FailureDomain.SCHEMA,
        "sql": FailureDomain.SQL,
        "gcp": FailureDomain.GCP,
        "auth": FailureDomain.AUTH,
        "infra": FailureDomain.INFRA,
        "api": FailureDomain.API,
        "data_quality": FailureDomain.DATA_QUALITY,
        "framework": FailureDomain.FRAMEWORK,
    }
    return mapping.get(pb.domain, FailureDomain.UNKNOWN)

def _assess_severity(bundle: IncidentBundle, domain: FailureDomain, bias: str) -> tuple[Severity, str]:
    critical_alerts = [a for a in bundle.alerts if a.severity.lower() == "critical"]
    failed = [r for r in bundle.pipeline_runs if r.status == "failed"]
    error_logs = [l for l in bundle.logs if l.level.upper() == "FATAL"]

    if critical_alerts or len(error_logs) > 3:
        return Severity.CRITICAL, f"{len(critical_alerts)} critical alerts, {len(error_logs)} fatal logs — production impact."
    if failed or len(error_logs) > 0:
        return Severity.HIGH, f"{len(failed)} failed pipeline(s), {len(error_logs)} error logs."
    if bias == "elevated":
        return Severity.HIGH, f"Playbook '{domain.value}' suggests elevated severity."
    return Severity.MEDIUM, "No critical alerts or fatal logs; likely degraded but not down."

def _find_first_component(bundle: IncidentBundle, failed_pipelines: list, critical_alerts: list) -> str:
    if critical_alerts:
        earliest = min(critical_alerts, key=lambda a: a.timestamp or "9999")
        return earliest.resource or earliest.source
    if failed_pipelines:
        earliest = min(failed_pipelines, key=lambda r: r.started_at or "9999")
        return earliest.name
    if bundle.alerts:
        earliest = min(bundle.alerts, key=lambda a: a.timestamp or "9999")
        return earliest.resource or earliest.source
    return "unknown"
