"""Blast-radius simulator: dry-run the recommendation before approval.

Given the diagnosed failure class and the components already known to be
in the blast radius, predict — deterministically and labelled as a
simulation, never as fact — what should heal if a human applies the
proposal, what must be rechecked afterwards, and what the proposal does
not touch. The human approves with the consequences already spelled out.
"""

from __future__ import annotations

from src.data.schemas import BlastRadiusSimulation, Recommendation, RootCause

_CLASS_RULES = [
    (("schema", "column", "migration", "renamed"),
     "Downstream readers of the renamed/changed column should parse again "
     "once the compatibility alias or query update lands.",
     ["Other consumers of the same table that were not in the evidence",
      "Type-sensitive joins on the changed column (VARCHAR/INT mismatch)",
      "Dashboards that cached the old schema"]),
    (("quota", "limit exceeded", "rate limit", "capacity"),
     "Rejected requests should succeed once quota headroom exists and "
     "backoff stops clients re-hitting the ceiling in sync.",
     ["The next-tightest quota on the same service/region",
      "Cost exposure from the higher ceiling",
      "Retry storms from clients without jitter"]),
    (("credential", "expired", "service account", "unauthorized",
      "permission", "token"),
     "Blocked jobs should authenticate again once the renewed credential "
     "is deployed; queued work can then drain in order.",
     ["Other jobs sharing the same service account",
      "Jobs still pinned to the old credential version",
      "Expiry alerting for the replacement credential"]),
    (("null", "duplicate", "data quality", "malformed"),
     "The corrected partition should load cleanly and downstream reports "
     "should reconcile once refreshed.",
     ["Dashboards/models that already consumed the bad partition",
      "Duplicate keys created by an over-wide backfill",
      "Upstream contract checks so the bad file is rejected next time"]),
]

_GENERIC_HEAL = ("The first affected component should return to its "
                 "pre-incident behaviour for one full cycle.")
_GENERIC_RECHECK = ["Downstream consumers of the affected component",
                    "Freshness/error-rate returning to baseline",
                    "The earliest signal that moved before the failure"]


def simulate_blast_radius(blast_radius: list[str],
                          root_cause: RootCause | None,
                          recommendation: Recommendation | None,
                          first_affected: str = "") -> BlastRadiusSimulation:
    """Predict heal/recheck/untouched sets for the proposed fix."""
    components = [c for c in (blast_radius or [])
                  if c and "/" not in c and not c.endswith((".log", ".json", ".txt"))]
    if first_affected and first_affected not in components:
        components.insert(0, first_affected)

    if root_cause is None:
        return BlastRadiusSimulation(
            heals=[],
            recheck=["The alerting signal over the next window — a false "
                     "alarm verdict is only as good as continued silence"],
            untouched=components,
            note=("No fix proposed (false alarm), so nothing is simulated "
                  "as healing. Simulation only — not applied."),
        )

    statement = root_cause.statement.lower()
    heal_rule, recheck = _GENERIC_HEAL, list(_GENERIC_RECHECK)
    for keywords, heal_text, recheck_items in _CLASS_RULES:
        if any(k in statement for k in keywords):
            heal_rule, recheck = heal_text, list(recheck_items)
            break

    heals = [f"{c}: expected to recover after the approved fix and a "
             f"re-run of the failed work" for c in components[:6]]
    heals.append(heal_rule)
    untouched = []
    if recommendation is not None:
        untouched.append(
            f"Everything outside the proposal target "
            f"({recommendation.target}) — the fix is deliberately scoped")
    untouched.append("Historical data before the incident window")
    return BlastRadiusSimulation(
        heals=heals,
        recheck=recheck,
        untouched=untouched,
        note=("Dry-run simulation derived from the blast radius and "
              "failure class. It predicts consequences for the human "
              "approver; the agent applies nothing (NOT APPLIED)."),
    )
