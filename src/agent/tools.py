"""Read-only tool definitions for the investigation agent."""

from __future__ import annotations
import json
from typing import Any
from src.data.schemas import IncidentBundle
from src.guardrails.readonly import ReadOnlyGuard

_GUARD = ReadOnlyGuard()

# Tool schemas in OpenAI function-calling format
TOOL_DEFINITIONS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "read_alerts",
            "description": "Read all alerts from the incident bundle. Returns structured alert list.",
            "parameters": {
                "type": "object",
                "properties": {
                    "severity_filter": {"type": "string", "description": "Filter by severity: critical|high|medium|low|all"},
                    "source_filter": {"type": "string", "description": "Filter by alert source (e.g. 'gcp', 'dataproc')"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_logs",
            "description": "Read log entries, optionally filtered by time range, level, or source.",
            "parameters": {
                "type": "object",
                "properties": {
                    "level": {"type": "string", "description": "INFO|WARN|ERROR|FATAL"},
                    "source": {"type": "string", "description": "Log source / service name"},
                    "after": {"type": "string", "description": "Only logs after this ISO timestamp"},
                    "before": {"type": "string", "description": "Only logs before this ISO timestamp"},
                    "limit": {"type": "integer", "description": "Max entries to return (default 100)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_metrics",
            "description": "Read time-series metric data. Returns metric points with labels.",
            "parameters": {
                "type": "object",
                "properties": {
                    "metric_name": {"type": "string", "description": "Metric name (e.g. 'cpu_usage', 'latency_ms')"},
                    "labels": {"type": "object", "description": "Label filters (key-value)"},
                    "after": {"type": "string"},
                    "before": {"type": "string"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_pipeline_runs",
            "description": "Read pipeline execution history: status, steps, errors, durations.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pipeline_name": {"type": "string"},
                    "status": {"type": "string", "description": "success|failed|running|stalled"},
                    "limit": {"type": "integer"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_changes",
            "description": "Read recent deployments, config changes, and infrastructure changes.",
            "parameters": {
                "type": "object",
                "properties": {
                    "change_type": {"type": "string", "description": "deploy|config|infra|schema"},
                    "after": {"type": "string"},
                    "limit": {"type": "integer"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_past_incidents",
            "description": "Search past incident records for similar patterns.",
            "parameters": {
                "type": "object",
                "properties": {
                    "keyword": {"type": "string", "description": "Search term to match against title/root_cause"},
                    "component": {"type": "string"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "correlate_events",
            "description": "Cross-correlate events across all sources (alerts, logs, changes, pipeline) within a time window. Returns a merged timeline.",
            "parameters": {
                "type": "object",
                "properties": {
                    "center_time": {"type": "string", "description": "ISO timestamp to center the window on"},
                    "window_minutes": {"type": "integer", "description": "± minutes to look (default 60)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_bundle_summary",
            "description": "Get a quick summary of the entire incident bundle: counts, time ranges, key resources.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]

def execute_tool(tool_name: str, args: dict, bundle: IncidentBundle) -> str:
    """Execute a read-only tool against the incident bundle. Returns JSON string."""
    # Read-only is enforced here, in the execution path — not just documented.
    # Any tool outside the allow-list, or carrying a write-type argument, is blocked.
    if not _GUARD.check(tool_name, args or {}):
        return json.dumps({"error": f"BLOCKED by ReadOnlyGuard: {tool_name} is not a read-only tool",
                           "violations": _GUARD.violations[-1:]})
    handler = _HANDLERS.get(tool_name)
    if not handler:
        return json.dumps({"error": f"Unknown tool: {tool_name}"})
    result = handler(bundle, args)
    return json.dumps(result, indent=2, default=str)

# ── Tool handlers ──────────────────────────────────────────────────────

def _read_alerts(b: IncidentBundle, args: dict) -> Any:
    severity = args.get("severity_filter", "all")
    source = args.get("source_filter", "").lower()
    alerts = b.alerts
    if severity != "all":
        alerts = [a for a in alerts if a.severity.lower() == severity]
    if source:
        alerts = [a for a in alerts if source in a.source.lower() or source in a.resource.lower()]
    return {"count": len(alerts), "alerts": [{"id": a.id, "source": a.source, "severity": a.severity, "message": a.message, "timestamp": a.timestamp, "resource": a.resource} for a in alerts]}

def _read_logs(b: IncidentBundle, args: dict) -> Any:
    level = args.get("level", "").upper()
    source = args.get("source", "").lower()
    after = args.get("after", "")
    before = args.get("before", "")
    limit = args.get("limit", 100)
    logs = b.logs
    if level:
        logs = [l for l in logs if l.level.upper() == level]
    if source:
        logs = [l for l in logs if source in l.source.lower() or source in l.message.lower()]
    if after:
        logs = [l for l in logs if l.timestamp >= after]
    if before:
        logs = [l for l in logs if l.timestamp <= before]
    return {"count": len(logs), "logs": [{"ts": l.timestamp, "level": l.level, "msg": l.message, "src": l.source} for l in logs[:limit]]}

def _read_metrics(b: IncidentBundle, args: dict) -> Any:
    name = args.get("metric_name", "").lower()
    after = args.get("after", "")
    before = args.get("before", "")
    labels = args.get("labels") or {}
    pts = b.metrics
    if name:
        pts = [m for m in pts if name in m.metric.lower()]
    if after:
        pts = [m for m in pts if m.timestamp >= after]
    if before:
        pts = [m for m in pts if m.timestamp <= before]
    if labels:
        pts = [m for m in pts if all(m.labels.get(k) == v for k, v in labels.items())]
    return {"count": len(pts), "metrics": [{"ts": m.timestamp, "name": m.metric, "value": m.value, "labels": m.labels} for m in pts[:200]]}

def _read_pipeline(b: IncidentBundle, args: dict) -> Any:
    name = args.get("pipeline_name", "").lower()
    status = args.get("status", "").lower()
    limit = args.get("limit", 20)
    runs = b.pipeline_runs
    if name:
        runs = [r for r in runs if name in r.name.lower()]
    if status:
        runs = [r for r in runs if r.status.lower() == status]
    return {"count": len(runs), "runs": [{"id": r.id, "name": r.name, "status": r.status, "started": r.started_at, "finished": r.finished_at, "error": r.error, "steps": r.steps[:10]} for r in runs[:limit]]}

def _read_changes(b: IncidentBundle, args: dict) -> Any:
    ctype = args.get("change_type", "").lower()
    after = args.get("after", "")
    limit = args.get("limit", 20)
    changes = b.changes
    if ctype:
        changes = [c for c in changes if c.type.lower() == ctype]
    if after:
        changes = [c for c in changes if c.timestamp >= after]
    return {"count": len(changes), "changes": [{"id": c.id, "type": c.type, "desc": c.description, "ts": c.timestamp, "author": c.author, "files": c.files} for c in changes[:limit]]}

def _read_past(b: IncidentBundle, args: dict) -> Any:
    keyword = args.get("keyword", "").lower()
    component = args.get("component", "").lower()
    incidents = b.past_incidents
    if keyword:
        incidents = [i for i in incidents if keyword in i.title.lower() or keyword in i.root_cause.lower()]
    if component:
        incidents = [i for i in incidents if any(component in c.lower() for c in i.related_components)]
    return {"count": len(incidents), "incidents": [{"id": i.id, "title": i.title, "resolved": i.resolved_at, "cause": i.root_cause, "resolution": i.resolution, "components": i.related_components} for i in incidents[:20]]}

def _correlate(b: IncidentBundle, args: dict) -> Any:
    from datetime import datetime, timedelta
    center_str = args.get("center_time", "")
    window = args.get("window_minutes", 60)
    events: list[dict] = []
    for a in b.alerts:
        events.append({"ts": a.timestamp, "type": "alert", "detail": f"[{a.severity}] {a.message} ({a.source})"})
    for l in b.logs:
        if l.level.upper() in ("ERROR", "FATAL", "WARN"):
            events.append({"ts": l.timestamp, "type": "log", "detail": f"[{l.level}] {l.message}"})
    for c in b.changes:
        events.append({"ts": c.timestamp, "type": "change", "detail": f"[{c.type}] {c.description}"})
    for r in b.pipeline_runs:
        if r.status in ("failed", "stalled"):
            events.append({"ts": r.started_at, "type": "pipeline", "detail": f"[{r.status}] {r.name}: {r.error or ''}"})
    # Filter to window
    if center_str:
        try:
            center = datetime.fromisoformat(center_str.replace("Z", "+00:00"))
            lo = (center - timedelta(minutes=window)).isoformat()
            hi = (center + timedelta(minutes=window)).isoformat()
            events = [e for e in events if lo <= e.get("ts", "") <= hi]
        except ValueError:
            pass
    events.sort(key=lambda e: e.get("ts", ""))
    return {"events": events[:100], "total": len(events)}

def _summary(b: IncidentBundle) -> Any:
    ts_all = []
    for a in b.alerts: ts_all.append(a.timestamp)
    for l in b.logs: ts_all.append(l.timestamp)
    for c in b.changes: ts_all.append(c.timestamp)
    ts_all = [t for t in ts_all if t]
    return {
        "alerts": len(b.alerts),
        "logs": len(b.logs),
        "metrics": len(b.metrics),
        "pipeline_runs": len(b.pipeline_runs),
        "changes": len(b.changes),
        "past_incidents": len(b.past_incidents),
        "time_range": {"from": min(ts_all) if ts_all else "unknown", "to": max(ts_all) if ts_all else "unknown"},
        "failed_pipelines": [r.name for r in b.pipeline_runs if r.status == "failed"],
        "error_logs_count": sum(1 for l in b.logs if l.level.upper() in ("ERROR", "FATAL")),
    }

_HANDLERS = {
    "read_alerts": _read_alerts,
    "read_logs": _read_logs,
    "read_metrics": _read_metrics,
    "read_pipeline_runs": _read_pipeline,
    "read_changes": _read_changes,
    "read_past_incidents": _read_past,
    "correlate_events": _correlate,
    "get_bundle_summary": _summary,
}
