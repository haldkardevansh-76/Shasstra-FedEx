"""Stage 5 — Prepare Approval Package (Level 2): assemble everything, JSON + human-readable."""

from __future__ import annotations
import json
from src.data.schemas import (Advice, ApprovalPackage, BlastRadiusSimulation,
                              CrossExamination, FailureDomain, Severity)
from src.stages.observe import ObserveResult
from src.stages.investigate import InvestigateResult
from src.stages.diagnose import DiagnoseResult
from src.stages.recommend import Recommendation
from src.agent.trace import ReasoningTrace

def build_package(incident_id: str, observe: ObserveResult, investigate: InvestigateResult | None,
                  diagnose: DiagnoseResult | None, recommendation: Recommendation | None,
                  trace: ReasoningTrace, advice: Advice | None = None,
                  cross_examination: CrossExamination | None = None,
                  blast_radius_simulation: BlastRadiusSimulation | None = None) -> ApprovalPackage:
    """
    Stage 5: Assemble one decision-ready package.
    Human approves / rejects / requests more investigation. Agent stops.
    """
    if diagnose is not None:
        rc = diagnose.root_cause
        confidence = rc.confidence
    else:
        # False alarm case — no root cause needed
        rc = None
        confidence = 0.0
    
    hypotheses = investigate.hypotheses if investigate else []
    timeline = investigate.timeline if investigate else []
    blast_radius = investigate.blast_radius if investigate else []
    
    pkg = ApprovalPackage(
        incident_id=incident_id,
        incident_summary=observe.incident_summary,
        domain=observe.domain,
        severity=observe.severity,
        first_affected_component=observe.first_affected_component,
        false_alarm=observe.false_alarm,
        hypotheses=hypotheses,
        timeline=timeline,
        blast_radius=blast_radius,
        root_cause=rc,
        recommendation=recommendation,
        advice=advice,
        cross_examination=cross_examination,
        blast_radius_simulation=blast_radius_simulation,
        approval_status="pending",
    )
    if diagnose is not None:
        trace.record("package", "decision",
                     f"Approval package built | domain={pkg.domain.value} | severity={pkg.severity.value} | "
                     f"confidence={rc.confidence} | status=pending | NOT APPLIED")
    else:
        trace.record("package", "decision",
                     f"False alarm: {observe.false_alarm_reason} | domain={pkg.domain.value} | severity={pkg.severity.value} | status=pending")
    return pkg
