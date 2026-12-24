"""Advisor layer — the part other agents skip.

Every incident agent stops at "here is the root cause". This stage goes
one step further and gives the human genuinely usable advice:

- how to prevent this exact failure next time,
- the early-warning signal that would have caught it sooner,
- what to do now and what NOT to do (common wrong first moves),
- what happens if the problem is ignored,
- one sharp question for the human when confidence is not high,
- the lesson from a similar past incident, when one exists.

Advice is deterministic and grounded in the diagnosed root cause, the
missing-evidence list, and the blast radius — never invented numbers.
It is advice only: the agent still changes nothing.
"""

from __future__ import annotations

from src.data.schemas import Advice, IncidentBundle
from src.stages.observe import ObserveResult
from src.stages.diagnose import DiagnoseResult
from src.agent.trace import ReasoningTrace


_RULES = [
    {
        "match": ("schema", "column", "migration", "renamed"),
        "headline": "Treat every schema change like a public API change.",
        "prevent": [
            "Add a contract test: fail the migration in CI if any downstream query still references the old column name.",
            "Use expand-and-contract: add the new column first, migrate readers, drop the old column only in a later release.",
            "Announce schema changes to downstream owners before merging, not after the pipeline breaks.",
        ],
        "early_warning": "A schema-diff check on the migration PR would have flagged the rename before it reached production.",
        "do_now": "Update the downstream query to the new column name (or restore the old name as a view alias) and re-run the failed partition only.",
        "dont_do": "Do not just restart the pipeline — it will fail identically until the name mismatch is fixed.",
        "if_ignored": "Every scheduled run keeps failing and downstream reports silently go stale.",
    },
    {
        "match": ("quota", "limit exceeded", "rate limit", "capacity"),
        "headline": "Quotas should page you at 70%, not surprise you at 100%.",
        "prevent": [
            "Alert on quota usage at 70% and 85% so the limit is a planned increase, not an outage.",
            "Add retry with exponential backoff and jitter so a quota wall degrades service instead of cascading.",
            "Review the top quota consumers monthly; one runaway job usually eats the shared budget.",
        ],
        "early_warning": "A usage-trend alert (quota burn rate) would have predicted hitting the ceiling hours earlier.",
        "do_now": "Request a quota increase for the affected service and temporarily throttle the heaviest caller.",
        "dont_do": "Do not blindly retry in a tight loop — it burns the remaining quota faster and can trigger stricter limits.",
        "if_ignored": "Requests keep being rejected and retries from every client make the congestion worse.",
    },
    {
        "match": ("credential", "expired", "service account", "unauthorized", "permission", "token"),
        "headline": "Credentials expire on a calendar — put them on yours.",
        "prevent": [
            "Track every credential's expiry date in one place and alert 14 days and 3 days before expiry.",
            "Prefer short-lived, auto-rotating credentials over long-lived keys that expire silently.",
            "Give each pipeline its own service account so one expiry cannot block unrelated work.",
        ],
        "early_warning": "An expiry countdown alert would have warned the team days before the first 401.",
        "do_now": "Rotate/renew the expired credential, then re-run only the blocked jobs in order.",
        "dont_do": "Do not widen permissions 'just to make it work' — fix the credential, not the security boundary.",
        "if_ignored": "All downstream jobs stay blocked and data freshness SLAs keep breaching.",
    },
    {
        "match": ("null", "duplicate", "data quality", "malformed"),
        "headline": "Validate data at the door, not after it is inside.",
        "prevent": [
            "Add source-side checks for null ratio, duplicate keys and row-count swings before ingestion.",
            "Quarantine bad partitions instead of loading them, so one bad file cannot poison downstream tables.",
            "Publish a data contract with the upstream team: schema, freshness and quality expectations.",
        ],
        "early_warning": "A row-count / null-ratio anomaly check on the source would have caught this before loading.",
        "do_now": "Quarantine the bad partition, ask upstream to resend, and backfill only the affected range.",
        "dont_do": "Do not silently drop bad rows and move on — the missing data will surface later as wrong reports.",
        "if_ignored": "Bad data spreads to dashboards and models, and cleaning it later costs far more than stopping it now.",
    },
]

_GENERIC = {
    "headline": "Fix the cause, then add the check that would have caught it.",
    "prevent": [
        "Write this incident into a runbook: symptom, root cause, fix, and the first check to run next time.",
        "Add one alert on the earliest signal that moved before this failure, not just on the failure itself.",
        "Review recent changes to the affected component before the next release.",
    ],
    "early_warning": "An alert on the first abnormal signal (not the final failure) would have started investigation earlier.",
    "do_now": "Apply the proposed fix through the approval gate, then watch the affected component for one full cycle.",
    "dont_do": "Do not restart everything at once — you lose the evidence and may mask the real cause.",
    "if_ignored": "The same failure will recur, usually at a worse time, with the same manual investigation cost.",
}

_FALSE_ALARM = {
    "headline": "A false alarm is free information — tune the alert, don't ignore it.",
    "prevent": [
        "Raise the alert threshold or require two corroborating signals before paging a human.",
        "Record why this was a false alarm so the next on-call does not re-investigate from zero.",
        "Check whether the noisy signal correlates with deploys or batch windows and scope the alert accordingly.",
    ],
    "early_warning": "Corroboration (errors + failed runs) distinguishes real incidents from noise before paging.",
    "do_now": "Close the alert with the false-alarm reason attached and adjust the alert rule.",
    "dont_do": "Do not mute the alert entirely — the next signal from it may be real.",
    "if_ignored": "Alert fatigue grows, and a real incident gets ignored like the false ones.",
}


def advise(bundle: IncidentBundle, observe: ObserveResult,
           diagnose: DiagnoseResult | None, blast_radius: list[str],
           trace: ReasoningTrace) -> Advice:
    """Stage 6 (advisory): practical advice beyond the diagnosis."""
    if observe.false_alarm or diagnose is None:
        rule = _FALSE_ALARM
        confidence = 0.0
        missing: list[str] = []
    else:
        statement = diagnose.root_cause.statement.lower()
        rule = next((r for r in _RULES if any(k in statement for k in r["match"])), _GENERIC)
        confidence = diagnose.root_cause.confidence
        missing = diagnose.root_cause.missing_evidence

    # One sharp question when the agent is not sure — better than guessing.
    question = ""
    if diagnose is not None and confidence < 0.75:
        if missing:
            question = (f"Confidence is {confidence:.0%}. Can you confirm: {missing[0]} "
                        "That single answer would settle the diagnosis.")
        else:
            question = (f"Confidence is {confidence:.0%}. Do you recognise a recent change "
                        f"to {observe.first_affected_component} that is not in the change log?")

    # Lesson from a similar past incident, if the bundle has one.
    lesson = ""
    if bundle.past_incidents:
        past = bundle.past_incidents[0]
        lesson = (f"Similar past incident '{past.title}' was resolved by: {past.resolution} "
                  "Check whether that fix was ever made permanent.")

    notify = ""
    components = [c for c in blast_radius if "/" not in c and not c.endswith((".log", ".json", ".txt"))]
    if components:
        notify = ("Notify the owners of: " + ", ".join(components[:5]) +
                  " — they are in the blast radius and may see stale or missing data.")

    # ── Relatable extras every on-call human actually needs ──
    component = observe.first_affected_component
    if observe.false_alarm or diagnose is None:
        tldr = (f"30-second version: the alert on {component} was a false alarm. "
                "No data is broken, nobody needs to wake up. Tune the alert so it "
                "does not page for noise again.")
        impact = "No business impact confirmed — this was alert noise, not a data failure."
        prove_wrong = ("If failed pipeline runs or error logs appear for the same window, "
                       "this false-alarm verdict is wrong and it must be re-investigated.")
        checklist = [
            "Close the alert with the false-alarm reason attached.",
            "Adjust the alert rule: higher threshold or two corroborating signals.",
            "Tell the team channel it was noise, so nobody re-investigates.",
        ]
        handover = (f"Handover: false alarm on {component}, no root cause claimed, "
                    "alert tuning advised. Nothing applied by the agent.")
    else:
        rc = diagnose.root_cause
        tldr = (f"30-second version: {component} broke because — {rc.statement} "
                f"Agent is {rc.confidence:.0%} sure, with cited evidence. "
                "A fix is proposed but NOT applied; a human approves first.")
        affected = ", ".join(components[:3]) if components else component
        impact = (f"In plain terms: data through {affected} may be stale or missing until "
                  "the fix is approved and the failed work is re-run. Decisions taken from "
                  "those reports right now should be treated with caution.")
        if missing:
            prove_wrong = ("This diagnosis would be wrong if: " + missing[0] +
                           " The agent lists missing evidence instead of hiding uncertainty.")
        else:
            prove_wrong = ("This diagnosis would be wrong if the cited change is shown to "
                           "have landed after the first failure, or if a healthier component "
                           "shows the identical error with no shared dependency.")
        checklist = [
            "Human approves or rejects the proposed fix at the approval gate.",
            f"Apply the fix to {component} only — not a blanket restart.",
            "Re-run only the failed partition/job range, not the whole history.",
            "Verify row counts / freshness return to normal for one full cycle.",
            "Confirm downstream reports refresh, then close with this report attached.",
        ]
        handover = (f"Handover: {component} — {rc.statement} ({rc.confidence:.0%} confidence). "
                    f"Next step: {rule['do_now']} Agent applied nothing; approval pending.")

    advice = Advice(
        headline=rule["headline"],
        prevent_next_time=list(rule["prevent"]),
        early_warning=rule["early_warning"],
        do_now=rule["do_now"],
        dont_do=rule["dont_do"],
        if_ignored=rule["if_ignored"],
        question_for_human=question,
        lesson_from_past=lesson,
        notify=notify,
        tldr_30s=tldr,
        business_impact=impact,
        what_would_prove_me_wrong=prove_wrong,
        recovery_checklist=checklist,
        handover_note=handover,
    )
    trace.record("advise", "decision",
                 f"Advisor: {advice.headline} | question={'yes' if question else 'no'} "
                 f"| past_lesson={'yes' if lesson else 'no'}")
    return advice
