"""Stage 4 — Recommend Remediation (Level 2).

Concrete, failure-class-specific proposal: exact target, proposed change
text a human can review, real risks, impact, validation and rollback.
Status is always NOT_APPLIED — the agent stops at the human gate.
"""

from __future__ import annotations
from src.data.schemas import IncidentBundle, Recommendation
from src.stages.diagnose import DiagnoseResult
from src.stages.observe import ObserveResult
from src.agent.playbooks import Playbook
from src.agent.trace import ReasoningTrace

_PLANS = [
    {
        "match": ("schema", "column", "migration", "renamed"),
        "description": ("Restore compatibility between the renamed column and downstream "
                        "consumers, then migrate readers properly (expand-and-contract)."),
        "patch": ("-- PROPOSED (NOT APPLIED) — human reviews and runs\n"
                  "-- Option A (fast unblock): compatibility view alias\n"
                  "CREATE OR REPLACE VIEW <table>_compat AS\n"
                  "SELECT *, user_email AS customer_email FROM <table>;\n"
                  "-- Option B (proper fix): update downstream query\n"
                  "--   customer_email  ->  user_email  (and fix the type change)\n"
                  "-- Then add a CI contract test that fails if any consumer\n"
                  "-- still references a dropped/renamed column."),
        "risks": [
            "Alias view can mask the type change (VARCHAR -> INT) and corrupt downstream joins if applied blindly.",
            "Updating only one consumer leaves other readers of the old column broken.",
            "Re-running the full history instead of the failed partition wastes compute and can duplicate rows.",
        ],
        "validation": ("Run the downstream query in staging against the new schema; "
                       "re-run only the failed partition; confirm row counts and null "
                       "ratio match the previous successful run; watch one full schedule cycle."),
        "rollback": ("Drop the compatibility view / git-revert the query change; "
                     "the source table itself is untouched, so rollback is instant."),
    },
    {
        "match": ("quota", "limit exceeded", "rate limit", "capacity"),
        "description": ("Raise the exceeded service quota and add backoff so the ceiling "
                        "degrades gracefully instead of cascading."),
        "patch": ("# PROPOSED (NOT APPLIED) — human reviews and applies\n"
                  "# 1) Request quota increase for the affected service/region\n"
                  "#    (justify with the usage graph from the evidence).\n"
                  "# 2) Temporarily throttle the heaviest caller.\n"
                  "# 3) Client retry policy:\n"
                  "#    max_retries=5, backoff=exponential with jitter,\n"
                  "#    retry only on 429/RESOURCE_EXHAUSTED.\n"
                  "# 4) Alert at 70% and 85% of the new quota."),
        "risks": [
            "Quota increase may need provider approval and can take hours — throttling is the interim mitigation.",
            "Higher quota raises cost exposure if a runaway job is the real consumer.",
            "Aggressive retries without jitter will re-hit the ceiling in sync (thundering herd).",
        ],
        "validation": ("Watch quota utilisation and 429 rate for 30 minutes after the "
                       "increase; confirm error rate returns to baseline and no new "
                       "service starts hitting its own limit."),
        "rollback": ("Remove the throttle / restore the previous retry policy; quota "
                     "increase itself is harmless to keep, or can be lowered back in console."),
    },
    {
        "match": ("credential", "expired", "service account", "unauthorized", "permission", "token"),
        "description": ("Rotate/renew the expired credential for the affected service "
                        "account and add expiry alerting so it never surprises again."),
        "patch": ("# PROPOSED (NOT APPLIED) — human reviews and applies\n"
                  "# 1) Create a NEW key/credential for the service account\n"
                  "#    (do not delete the old one until the new one works).\n"
                  "# 2) Deploy the new credential to the blocked jobs.\n"
                  "# 3) Verify one job succeeds, then revoke the expired key.\n"
                  "# 4) Register the new expiry date with alerts at T-14d and T-3d.\n"
                  "# Never paste the secret itself into tickets or reports."),
        "risks": [
            "Revoking the old key before the new one is verified extends the outage.",
            "Widening IAM permissions as a shortcut would fix the symptom by weakening security — not proposed.",
            "Other jobs sharing this service account will also be affected by rotation timing.",
        ],
        "validation": ("Run one blocked job manually and confirm auth succeeds; then "
                       "release queued jobs in order and watch for 401/403 in logs "
                       "for one full cycle."),
        "rollback": ("Re-point jobs to the previous credential version if the new one "
                     "fails verification (old key is kept until verification passes)."),
    },
    {
        "match": ("null", "duplicate", "data quality", "malformed"),
        "description": ("Quarantine the bad partition, get a clean resend from upstream, "
                        "and backfill only the affected range."),
        "patch": ("-- PROPOSED (NOT APPLIED) — human reviews and runs\n"
                  "-- 1) Quarantine: move the bad partition out of the serving table.\n"
                  "-- 2) Upstream resends the corrected file/partition.\n"
                  "-- 3) Validate: null ratio, duplicate keys, row count vs baseline.\n"
                  "-- 4) Backfill only the affected date range, then refresh reports."),
        "risks": [
            "Deleting bad rows without quarantine destroys the evidence needed to fix upstream.",
            "Backfilling too wide a range can overwrite good data and duplicate rows.",
            "Downstream dashboards may already have consumed the bad data — they need refresh too.",
        ],
        "validation": ("Validation queries on the corrected partition: row count, null "
                       "ratio and duplicate-key count within normal range; downstream "
                       "report totals reconcile with source."),
        "rollback": ("Restore the quarantined partition from snapshot if the resend "
                     "proves worse; no serving data is deleted before validation."),
    },
]

_GENERIC = {
    "description": "Apply the smallest change that addresses the diagnosed root cause, through the approval gate.",
    "patch": ("# PROPOSED (NOT APPLIED) — human reviews and applies\n"
              "# Smallest targeted change on the diagnosed component only.\n"
              "# No blanket restart: it destroys evidence and masks the cause."),
    "risks": [
        "Diagnosis confidence is limited — verify the missing evidence before applying.",
        "Change may affect downstream consumers of the same component.",
    ],
    "validation": ("Apply in staging/canary first; confirm error rate and freshness "
                   "return to baseline for one full cycle before closing."),
    "rollback": "Revert the single targeted change (git revert / config snapshot).",
}


def recommend(bundle: IncidentBundle, observe: ObserveResult, diagnose: DiagnoseResult,
              playbook: Playbook, trace: ReasoningTrace) -> Recommendation:
    rc = diagnose.root_cause
    action_type = playbook.remediation_types[0] if playbook.remediation_types else "config_change"
    target = _find_target(bundle, rc, observe)
    statement = rc.statement.lower()
    plan = next((p for p in _PLANS if any(k in statement for k in p["match"])), _GENERIC)

    risks = list(plan["risks"])
    if rc.confidence < 0.75:
        risks.insert(0, f"Diagnosis confidence is {rc.confidence:.0%} — confirm the "
                        "missing evidence with a human before applying anything.")
    if len(bundle.pipeline_runs) > 5:
        risks.append(f"{len(bundle.pipeline_runs)} pipeline runs in the window — "
                     "time the change so it does not collide with running jobs.")

    impact = _assess_impact(bundle, observe)

    rec = Recommendation(
        action_type=action_type,
        target=target,
        description=plan["description"],
        proposed_patch=plan["patch"],
        risks=risks[:5],
        impact=impact,
        validation=plan["validation"],
        rollback=plan["rollback"],
        status="NOT_APPLIED",
    )
    trace.record("recommend", "decision",
                 f"Recommended {action_type} on {target[:80]} | risks={len(rec.risks)} | NOT_APPLIED")
    return rec


def _find_target(bundle: IncidentBundle, rc, observe=None) -> str:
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


def _assess_impact(bundle: IncidentBundle, observe: ObserveResult) -> list[str]:
    impact = [f"First affected: {observe.first_affected_component} "
              f"(severity {observe.severity.value})"]
    failed = [r for r in bundle.pipeline_runs
              if str(getattr(r, "status", "")).lower() in ("failed", "failure", "error")]
    if failed:
        names = ", ".join(sorted({str(getattr(r, "pipeline", getattr(r, "name", "pipeline")))
                                  for r in failed})[:4])
        impact.append(f"{len(failed)} failed pipeline run(s) in window: {names}")
    impact.append("Downstream reports through the affected component may be stale "
                  "until the fix is approved and failed work is re-run.")
    return impact
