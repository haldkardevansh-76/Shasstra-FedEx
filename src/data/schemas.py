"""Data models for incident bundles, alerts, and investigation artifacts."""

from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Any
from datetime import datetime, timezone
import json, uuid


class Severity(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"

class FailureDomain(str, Enum):
    PIPELINE = "pipeline"
    SCHEMA = "schema"
    SQL = "sql"
    GCP = "gcp"
    AUTH = "auth"
    INFRA = "infra"
    API = "api"
    DATA_QUALITY = "data_quality"
    FRAMEWORK = "framework"
    UNKNOWN = "unknown"

class HypothesisStatus(str, Enum):
    OPEN = "open"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"
    PENDING = "pending"


@dataclass
class Alert:
    id: str
    source: str
    severity: str
    message: str
    timestamp: str
    resource: str = ""
    extra: dict = field(default_factory=dict)


@dataclass
class LogEntry:
    timestamp: str
    level: str
    message: str
    source: str = ""
    extra: dict = field(default_factory=dict)


@dataclass
class MetricPoint:
    timestamp: str
    value: float
    metric: str
    labels: dict = field(default_factory=dict)


@dataclass
class PipelineRun:
    id: str
    name: str
    status: str  # success | failed | running | stalled
    started_at: str
    finished_at: str | None
    steps: list[dict] = field(default_factory=list)
    error: str | None = None


@dataclass
class ChangeRecord:
    id: str
    type: str  # deploy | config | infra | schema
    description: str
    timestamp: str
    author: str = ""
    diff: str = ""
    files: list[str] = field(default_factory=list)


@dataclass
class PastIncident:
    id: str
    title: str
    resolved_at: str
    root_cause: str
    resolution: str
    related_components: list[str] = field(default_factory=list)


@dataclass
class IncidentBundle:
    """The input: one abnormal signal + all supporting evidence."""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    alerts: list[Alert] = field(default_factory=list)
    logs: list[LogEntry] = field(default_factory=list)
    metrics: list[MetricPoint] = field(default_factory=list)
    pipeline_runs: list[PipelineRun] = field(default_factory=list)
    changes: list[ChangeRecord] = field(default_factory=list)
    past_incidents: list[PastIncident] = field(default_factory=list)
    raw: dict = field(default_factory=dict)  # everything else, unstructured

    @classmethod
    def from_directory(cls, path: str) -> "IncidentBundle":
        import os
        bundle = cls()
        # Alerts
        alerts_path = os.path.join(path, "alerts.jsonl")
        if os.path.exists(alerts_path):
            with open(alerts_path) as f:
                for line in f:
                    line = line.strip()
                    if line:
                        bundle.alerts.append(Alert(**json.loads(line)))
        # Logs
        logs_dir = os.path.join(path, "logs")
        if os.path.isdir(logs_dir):
            for fn in sorted(os.listdir(logs_dir)):
                if fn.endswith((".log", ".txt", ".json")):
                    bundle.logs.extend(_load_log_file(os.path.join(logs_dir, fn)))
        # Metrics
        metrics_dir = os.path.join(path, "metrics")
        if os.path.isdir(metrics_dir):
            for fn in sorted(os.listdir(metrics_dir)):
                if fn.endswith(".json"):
                    with open(os.path.join(metrics_dir, fn)) as f:
                        data = json.load(f)
                        for m in data.get("metrics", []):
                            bundle.metrics.append(MetricPoint(**m))
        # Pipeline runs
        pipeline_dir = os.path.join(path, "pipeline")
        if os.path.isdir(pipeline_dir):
            for fn in sorted(os.listdir(pipeline_dir)):
                if fn.endswith(".json"):
                    with open(os.path.join(pipeline_dir, fn)) as f:
                        data = json.load(f)
                        # Handle both single dict and list of dicts
                        if isinstance(data, list):
                            for run_data in data:
                                bundle.pipeline_runs.append(PipelineRun(**run_data))
                        else:
                            bundle.pipeline_runs.append(PipelineRun(**data))
        # Changes
        changes_dir = os.path.join(path, "changes")
        if os.path.isdir(changes_dir):
            for fn in sorted(os.listdir(changes_dir)):
                if fn.endswith(".json"):
                    with open(os.path.join(changes_dir, fn)) as f:
                        data = json.load(f)
                        if isinstance(data, list):
                            for change_data in data:
                                bundle.changes.append(ChangeRecord(**change_data))
                        else:
                            bundle.changes.append(ChangeRecord(**data))
        # Past incidents
        past_dir = os.path.join(path, "past_incidents")
        if os.path.isdir(past_dir):
            for fn in sorted(os.listdir(past_dir)):
                if fn.endswith(".json"):
                    with open(os.path.join(past_dir, fn)) as f:
                        data = json.load(f)
                        if isinstance(data, list):
                            for incident_data in data:
                                bundle.past_incidents.append(PastIncident(**incident_data))
                        else:
                            bundle.past_incidents.append(PastIncident(**data))
        return bundle


def _load_log_file(path: str) -> list[LogEntry]:
    entries = []
    with open(path) as f:
        content = f.read().strip()
        if not content:
            return entries
        if content.startswith("[") or content.startswith("{"):
            try:
                data = json.loads(content)
                items = data if isinstance(data, list) else [data]
                for item in items:
                    if isinstance(item, dict):
                        entries.append(LogEntry(**item))
            except json.JSONDecodeError:
                pass
        if not entries:
            for line in content.splitlines():
                line = line.strip()
                if not line:
                    continue
                # Try JSON line
                if line.startswith("{"):
                    try:
                        d = json.loads(line)
                        entries.append(LogEntry(**d))
                        continue
                    except json.JSONDecodeError:
                        pass
                # Plain text: timestamp level message
                parts = line.split(" ", 4)
                if len(parts) >= 3:
                    ts = parts[0] + " " + parts[1] if len(parts[0]) <= 10 else parts[0]
                    level = parts[1] if len(parts) > 2 and parts[1].upper() in ("INFO","WARN","ERROR","DEBUG","FATAL") else "INFO"
                    msg = parts[-1] if len(parts) > 2 else ""
                    entries.append(LogEntry(timestamp=ts, level=level, message=msg, source=path))
                else:
                    entries.append(LogEntry(timestamp="", level="INFO", message=line, source=path))
    return entries


# ── Investigation artifacts ────────────────────────────────────────────

@dataclass
class Hypothesis:
    id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    statement: str = ""
    status: HypothesisStatus = HypothesisStatus.OPEN
    evidence_for: list[str] = field(default_factory=list)
    evidence_against: list[str] = field(default_factory=list)
    confidence: float = 0.0

@dataclass
class Evidence:
    source: str  # "log:service-pipeline.log" or "metric:cpu_usage" or "change:deploy-2026-12-18"
    summary: str
    raw: str = ""
    timestamp: str = ""

@dataclass
class RootCause:
    statement: str
    causal_chain: list[str] = field(default_factory=list)
    confidence: float = 0.0
    symptom: str = ""
    underlying_cause: str = ""
    evidence: list[Evidence] = field(default_factory=list)
    missing_evidence: list[str] = field(default_factory=list)

@dataclass
class Recommendation:
    action_type: str  # code_change | config_change | infra_change | data_correction | wait | escalate
    target: str  # repo/file/config
    description: str
    proposed_patch: str = ""
    risks: list[str] = field(default_factory=list)
    impact: list[str] = field(default_factory=list)
    validation: str = ""
    rollback: str = ""
    status: str = "NOT_APPLIED"  # always NOT_APPLIED

@dataclass
class Advice:
    """Advisor layer: practical guidance beyond the diagnosis (advice only)."""
    headline: str
    prevent_next_time: list[str] = field(default_factory=list)
    early_warning: str = ""
    do_now: str = ""
    dont_do: str = ""
    if_ignored: str = ""
    question_for_human: str = ""
    lesson_from_past: str = ""
    notify: str = ""
    # Relatable extras: manager TL;DR, falsification, recovery, handover
    tldr_30s: str = ""
    business_impact: str = ""
    what_would_prove_me_wrong: str = ""
    recovery_checklist: list[str] = field(default_factory=list)
    handover_note: str = ""

@dataclass
class ClearedSuspect:
    """A suspect formally cleared during cross-examination, with reason."""
    suspect: str
    reason: str

@dataclass
class CrossExamination:
    """Devil's-advocate attack on the agent's own diagnosis."""
    verdict: str  # survives | survives_weakened | unproven
    attack: str = ""
    strongest_counter_evidence: str = ""
    cleared_suspects: list[ClearedSuspect] = field(default_factory=list)
    flip_condition: str = ""
    adjusted_confidence_note: str = ""

@dataclass
class BlastRadiusSimulation:
    """Dry-run prediction of the recommendation's consequences."""
    heals: list[str] = field(default_factory=list)
    recheck: list[str] = field(default_factory=list)
    untouched: list[str] = field(default_factory=list)
    note: str = ""

@dataclass
class ApprovalPackage:
    incident_id: str
    # Stage 1
    incident_summary: str
    domain: FailureDomain
    severity: Severity
    first_affected_component: str
    false_alarm: bool = False
    # Stage 2
    hypotheses: list[Hypothesis] = field(default_factory=list)
    timeline: list[str] = field(default_factory=list)
    blast_radius: list[str] = field(default_factory=list)
    # Stage 3
    root_cause: RootCause | None = None
    # Stage 4
    recommendation: Recommendation | None = None
    # Advisor layer (always included, even for analysis-only Level 1)
    advice: Advice | None = None
    # Level 2 trust layers: self-attack, dry-run, proof, memory
    cross_examination: CrossExamination | None = None
    blast_radius_simulation: BlastRadiusSimulation | None = None
    proof_chain: dict = field(default_factory=dict)
    history: dict = field(default_factory=dict)
    # Stage 5
    approval_status: str = "pending"  # pending | approved | rejected | more_investigation
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_json(self) -> str:
        from dataclasses import asdict
        return json.dumps(asdict(self), indent=2, default=str)
