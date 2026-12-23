"""Stage 4 — Recommend Remediation (Level 2): proposed fix, risks, validation, rollback."""

from __future__ import annotations
from dataclasses import dataclass, field
from src.data.schemas import IncidentBundle, Recommendation
from src.stages.diagnose import DiagnoseResult
from src.stages.observe import ObserveResult
from src.agent.playbooks import Playbook
from src.agent.trace import ReasoningTrace

def recommend(bundle: IncidentBundle, observe: ObserveResult, diagnose: DiagnoseResult,
              playbook: Playbook, trace: ReasoningTrace) -> Recommendation:
    """
    Stage 4: Identify the exact fix. Label NOT APPLIED.
    Include risks, impact, validation, rollback.
    """
    rc = diagnose.root_cause
    action_type = _pick_action_type(rc, playbook)

    # ── Target ──
    target = _find_target(bundle, rc, observe)

    # ── Description ──
    description = f"Proposed {action_type} to address: {rc.statement[:200]}"

    # ── Risks ──
    risks = _assess_risks(bundle, rc, action_type)

    # ── Impact ──
    impact = _assess_impact(bundle, rc)

    # ── Validation ──
    validation = _build_validation_plan(rc, action_type)

    # ── Rollback ──
    rollback = _build_rollback(action_type, target)

    rec = Recommendation(
        action_type=action_type,
        target=target,
        description=description,
        proposed_patch=_generate_patch_stub(action_type, rc),
        risks=risks,
        impact=impact,
        validation=validation,
        rollback=rollback,
        status="NOT_APPLIED",
    )

    trace.record("recommend", "decision",
                 f"Recommended {action_type} on {target[:80]} | risks={len(risks)} | NOT_APPLIED")
    return rec

# ── Helpers ────────────────────────────────────────────────────────────

def _pick_action_type(rc, pb: Playbook) -> str:
    # The matched playbook knows its failure class best.
    if pb.remediation_types:
        return pb.remediation_types[0]
    if "config" in rc.statement.lower() or "threshold" in rc.statement.lower():
        return "config_change"
    if "code" in rc.statement.lower() or "bug" in rc.statement.lower() or "defect" in rc.statement.lower():
        return "code_change"
    if "permission" in rc.statement.lower() or "iam" in rc.statement.lower() or "auth" in rc.statement.lower():
        return "infra_change"
    if "data" in rc.statement.lower() or "quality" in rc.statement.lower():
        return "data_correction"
    if "wait" in rc.statement.lower() or "transient" in rc.statement.lower():
        return "wait"
    if "escalate" in rc.statement.lower() or "unknown" in rc.statement.lower():
        return "escalate"
    return "config_change"

def _find_target(bundle: IncidentBundle, rc, observe=None) -> str:
    # Prefer the file touched by the change most relevant to the root cause.
    keywords = {w.strip(".,:;()[]").lower() for w in rc.statement.split() if len(w) > 4}
    scored = sorted(
        bundle.changes,
        key=lambda c: (-sum(1 for kw in keywords if kw in c.description.lower()), c.timestamp),
    )
    for c in scored:
        if c.files:
            return c.files[0]
    if observe is not None and observe.first_affected_component not in ("", "unknown"):
        return observe.first_affected_component
    return "unknown — human to confirm target before applying"

def _assess_risks(bundle: IncidentBundle, rc, action_type: str) -> list[str]:
    risks = [f"Change targets: {len(rc.evidence)} evidence items"] if rc.evidence else []
    if action_type == "code_change":
        risks.append("Code change may introduce regressions in downstream consumers")
        risks.append("Requires testing in staging before production deployment")
    elif action_type == "config_change":
        risks.append("Config change affects all environments unless scoped")
        risks.append("Rollback requires previous config value (backup first)")
    elif action_type == "data_correction":
        risks.append("Data modification is irreversible without backup")
        risks.append("Affected row count may be larger than initially estimated")
    if len(bundle.pipeline_runs) > 5:
        risks.append(f"{len(bundle.pipeline_runs)} pipeline runs in window — change may affect running jobs")
    return risks[:5]

def _assess_impact(bundle: IncidentBundle, rc) -> list[str]:
    impacted = []
    if rc.evidence:
        for ev in rc.evidence[:3]:
            if "pipeline" in ev.source:
                impacted.append(f"Pipeline: {ev.summary[:100]}")
            elif "log" in ev.source:
                impacted.append(f"Service: {ev.source}")
    if not impacted:
        impacted.append("Impact scope undetermined — evidence insufficient")
    return impacted

def _build_validation_plan(rc, action_type: str) -> str:
    base = f"Validate by: "
    if action_type == "code_change":
        return base + "run unit tests + integration tests in staging, monitor error rate for 30 min post-deploy"
    if action_type == "config_change":
        return base + "apply in canary environment, verify metrics return to baseline within 15 min"
    if action_type == "data_correction":
        return base + "run validation queries on affected partition, confirm row counts and checksums match expected"
    return base + f"monitor {rc.statement[:80]} for 30 min to confirm resolution"

def _build_rollback(action_type: str, target: str) -> str:
    if action_type in ("code_change", "config_change"):
        return f"Rollback: revert {target} to previous version (git revert / config snapshot)"
    if action_type == "data_correction":
        return "Rollback: restore from pre-correction snapshot (if available)"
    return "Rollback: not applicable — no state change to revert"

def _generate_patch_stub(action_type: str, rc) -> str:
    if action_type == "code_change":
        return f"# PROPOSED PATCH (NOT APPLIED)\n# Target: {rc.statement[:100]}\n# Action: {action_type}\n# Risk: see risks list\n# Validation: see validation plan\n# Rollback: see rollback plan\n\ndef proposed_fix():\n    # Implement fix based on root cause: {rc.statement[:80]}\n    raise NotImplementedError('Agent proposes, human approves and implements')\n"
    return f"# PROPOSED {action_type.upper()} (NOT APPLIED)\n# Root cause: {rc.statement[:200]}\n# Target: {rc.underlying_cause[:150]}\n# This is a PROPOSAL — a human must review, approve, and apply.\n"
