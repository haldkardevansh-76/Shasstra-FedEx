"""Cross-examination: the agent argues against its own diagnosis.

Most incident agents present one answer. This stage plays devil's
advocate before the human ever sees the package:

- the strongest counter-evidence and alternative explanation,
- innocent suspects formally *cleared* with reasons (a deploy that
  happened minutes before the failure is a suspect until evidence
  clears it — timing alone is not proof),
- the single fact that would flip the verdict,
- whether the diagnosis survives the attack, survives weakened, or
  should be treated as unproven, with an adjusted confidence note.

Deterministic and evidence-grounded: every claim below is derived from
the bundle, the hypotheses' evidence_for/evidence_against, and the
missing-evidence list. Nothing is invented.
"""

from __future__ import annotations

from src.data.schemas import (ClearedSuspect, CrossExamination,
                              HypothesisStatus, IncidentBundle)
from src.stages.diagnose import DiagnoseResult
from src.stages.investigate import InvestigateResult
from src.stages.observe import ObserveResult
from src.agent.trace import ReasoningTrace


def _keywords(text: str) -> set[str]:
    return {w.strip(".,:;()[]'\"").lower() for w in text.split() if len(w) > 4}


def _cleared_changes(bundle: IncidentBundle, statement: str,
                     underlying: str) -> list[ClearedSuspect]:
    """Changes that look guilty by timing but do not match the diagnosis."""
    cleared: list[ClearedSuspect] = []
    statement_kw = _keywords(statement)
    for change in sorted(bundle.changes, key=lambda c: c.timestamp):
        blob = f"{change.type} {change.description}".lower()
        hits = {kw for kw in statement_kw if kw in blob}
        is_trigger = change.description[:60] in underlying
        if is_trigger:
            continue
        if len(hits) <= 1:
            cleared.append(ClearedSuspect(
                suspect=f"[{change.type}] {change.description[:140]}",
                reason=(f"At {change.timestamp} it precedes the failure, but its "
                        "content does not match the confirmed failure mechanism "
                        f"(keyword overlap: {sorted(hits) or 'none'}). "
                        "Timing alone is not proof — cleared unless new "
                        "evidence links it to the error signature."),
            ))
    return cleared[:4]


def _cleared_hypotheses(investigate: InvestigateResult | None) -> list[ClearedSuspect]:
    cleared: list[ClearedSuspect] = []
    if not investigate:
        return cleared
    for hyp in investigate.hypotheses:
        if hyp.status == HypothesisStatus.REJECTED:
            reason = (hyp.evidence_against[0] if hyp.evidence_against
                      else "No gathered evidence supported it.")
            cleared.append(ClearedSuspect(
                suspect=f"Hypothesis: {hyp.statement[:140]}",
                reason=f"Rejected during investigation. {reason}"))
    return cleared[:4]


def cross_examine(bundle: IncidentBundle, observe: ObserveResult,
                  investigate: InvestigateResult | None,
                  diagnose: DiagnoseResult | None,
                  trace: ReasoningTrace) -> CrossExamination:
    """Attack the diagnosis (or the false-alarm verdict) before packaging."""
    if observe.false_alarm or diagnose is None:
        result = CrossExamination(
            verdict="survives",
            attack=("Devil's advocate: a single low alert can be the first "
                    "symptom of a real degradation that simply has not "
                    "corroborated yet — calling it a false alarm could "
                    "dismiss the earliest warning."),
            strongest_counter_evidence=(
                f"The alert itself: {bundle.alerts[0].message[:180]}"
                if bundle.alerts else "No alert text available."),
            cleared_suspects=_cleared_changes(bundle, "false alarm latency",
                                              "") + _cleared_hypotheses(investigate),
            flip_condition=("Any failed pipeline run, ERROR/FATAL log, or a "
                            "second corroborating alert in the same window "
                            "flips this from false alarm to real incident."),
            adjusted_confidence_note=(
                "False-alarm verdict stands on absence of corroboration, "
                "not on proof of health — keep watching the signal."),
        )
        trace.record("cross_examine", "decision",
                     "False-alarm verdict cross-examined: survives, flip "
                     "condition recorded")
        return result

    rc = diagnose.root_cause
    pending = [h for h in (investigate.hypotheses if investigate else [])
               if h.status == HypothesisStatus.PENDING]
    confirmed = [h for h in (investigate.hypotheses if investigate else [])
                 if h.status == HypothesisStatus.CONFIRMED]

    counter_parts: list[str] = []
    for hyp in pending:
        counter_parts.append(
            f"Unresolved alternative: {hyp.statement} "
            f"({hyp.confidence:.0%} evidence match, neither confirmed nor rejected).")
    for hyp in confirmed[1:]:
        counter_parts.append(
            f"Second confirmed hypothesis competes for the same evidence: "
            f"{hyp.statement} ({hyp.confidence:.0%}).")
    if rc.missing_evidence:
        counter_parts.append(f"Missing evidence: {rc.missing_evidence[0]}")
    strongest_counter = (counter_parts[0] if counter_parts else
                         "No unresolved alternative hypothesis and no missing "
                         "evidence recorded — the attack found nothing material.")

    attack = (
        f"Devil's advocate: \"{rc.statement}\" rests on "
        f"{len(rc.evidence)} cited evidence item(s) and keyword-level "
        "matching, not on reproducing the failure. Correlation in the "
        "timeline could still be coincidence, and "
        + (f"{len(pending)} alternative(s) remain unresolved."
           if pending else "no alternative was fully excluded by a direct test."))

    if rc.confidence >= 0.75 and len(rc.evidence) >= 3:
        verdict = "survives"
        note = (f"Diagnosis survives cross-examination at {rc.confidence:.0%}: "
                "multiple independent evidence items agree and cleared "
                "suspects are named. Confidence unchanged.")
    elif rc.confidence >= 0.5:
        verdict = "survives_weakened"
        note = (f"Diagnosis survives but weakened: {rc.confidence:.0%} is an "
                "evidence score, not certainty. Treat the recommendation as "
                "a proposal to verify, and answer the open question before "
                "applying anything.")
    else:
        verdict = "unproven"
        note = (f"At {rc.confidence:.0%} the diagnosis is unproven under "
                "cross-examination. Do not apply the recommendation until "
                "the flip-condition evidence is checked.")

    flip = ("This verdict flips if the cited trigger is shown to have "
            "landed after the first failure, if a healthy component shows "
            "the identical error with no shared dependency"
            + (f", or if this resolves in favour of the alternative: "
               f"{pending[0].statement}" if pending else
               ", or if the missing evidence contradicts the causal chain")
            + ".")

    result = CrossExamination(
        verdict=verdict,
        attack=attack,
        strongest_counter_evidence=strongest_counter,
        cleared_suspects=(_cleared_changes(bundle, rc.statement,
                                           rc.underlying_cause)
                          + _cleared_hypotheses(investigate))[:6],
        flip_condition=flip,
        adjusted_confidence_note=note,
    )
    trace.record("cross_examine", "decision",
                 f"Cross-examination verdict={verdict} | "
                 f"cleared_suspects={len(result.cleared_suspects)} | "
                 f"pending_alternatives={len(pending)}")
    return result
