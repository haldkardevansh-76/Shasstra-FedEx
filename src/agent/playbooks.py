"""Playbooks: per-failure-class investigation templates + generic fallback.

Each playbook defines:
- trigger keywords / signals
- hypotheses to check
- evidence sources to gather
- diagnosis patterns
- remediation templates
"""

from __future__ import annotations
import json, os
from dataclasses import dataclass, field
from typing import Any

@dataclass
class Playbook:
    name: str
    domain: str
    trigger_keywords: list[str]
    hypotheses: list[dict]
    evidence_sources: list[str]
    diagnosis_patterns: list[str]
    remediation_types: list[str]
    notes: str = ""
    severity_bias: str = "normal"  # normal | elevated | critical

@dataclass
class PlaybookSet:
    playbooks: list[Playbook] = field(default_factory=list)
    generic_fallback: Playbook = field(default_factory=Playbook, repr=False)

    def match(self, signals: dict) -> Playbook:
        """Find the best-matching playbook based on incident signals."""
        text = json.dumps(signals, default=str).lower()
        best, best_score = self.generic_fallback, 0
        for pb in self.playbooks:
            score = sum(1 for kw in pb.trigger_keywords if kw.lower() in text)
            if score > best_score:
                best, best_score = pb, score
        return best

def load_playbooks(playbooks_dir: str = "playbooks") -> PlaybookSet:
    """Load all YAML playbooks from a directory + generic fallback."""
    import yaml
    pbs: list[Playbook] = []
    generic = None
    if os.path.isdir(playbooks_dir):
        for fn in sorted(os.listdir(playbooks_dir)):
            if not fn.endswith((".yaml", ".yml")):
                continue
            with open(os.path.join(playbooks_dir, fn)) as f:
                data = yaml.safe_load(f) or {}
            pb = Playbook(
                name=data.get("name", fn.replace(".yaml", "").replace(".yml", "")),
                domain=data.get("domain", "unknown"),
                trigger_keywords=data.get("trigger_keywords", []),
                hypotheses=data.get("hypotheses", []),
                evidence_sources=data.get("evidence_sources", []),
                diagnosis_patterns=data.get("diagnosis_patterns", []),
                remediation_types=data.get("remediation_types", []),
                notes=data.get("notes", ""),
                severity_bias=data.get("severity_bias", "normal"),
            )
            if data.get("is_fallback"):
                generic = pb
            else:
                pbs.append(pb)
    if generic is None:
        generic = _build_generic_fallback()
    return PlaybookSet(playbooks=pbs, generic_fallback=generic)

def _build_generic_fallback() -> Playbook:
    return Playbook(
        name="generic-fallback",
        domain="unknown",
        trigger_keywords=[],
        hypotheses=[
            {"id": "H1", "statement": "Configuration change caused the failure", "check": "correlate recent config changes with failure timestamp"},
            {"id": "H2", "statement": "Upstream dependency failure", "check": "check upstream service health and recent API errors"},
            {"id": "H3", "statement": "Resource exhaustion (CPU/memory/disk)", "check": "check metrics for resource saturation"},
            {"id": "H4", "statement": "Data quality issue in source", "check": "check source data for anomalies, nulls, duplicates"},
        ],
        evidence_sources=["logs", "metrics", "changes", "pipeline_runs", "past_incidents"],
        diagnosis_patterns=[
            "Correlate failure timestamp with most recent change",
            "Check if same component failed in past incidents",
            "Verify resource metrics around failure window",
            "Trace upstream dependencies for cascading failure",
        ],
        remediation_types=["config_change", "code_change", "escalate", "wait"],
        notes="Use when no specific playbook matches. Gather evidence broadly, form hypotheses, and be explicit about uncertainty.",
    )
