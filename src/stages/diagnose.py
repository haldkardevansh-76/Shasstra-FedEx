"""Stage 3 — Diagnose (RCA): root cause, causal chain, confidence, evidence citations."""

from __future__ import annotations
from dataclasses import dataclass, field
from src.data.schemas import (
    IncidentBundle, RootCause, Evidence, Hypothesis, HypothesisStatus,
)
from src.stages.observe import ObserveResult
from src.stages.investigate import InvestigateResult
from src.agent.playbooks import Playbook
from src.agent.trace import ReasoningTrace
from src.agent.llm import BaseLLM, LLMResponse

@dataclass
class DiagnoseResult:
    root_cause: RootCause
    hypotheses: list[Hypothesis]
    confidence_justification: str = ""
    loop_back_needed: bool = False
    loop_back_reason: str = ""

def diagnose(bundle: IncidentBundle, observe: ObserveResult, investigate: InvestigateResult,
             playbook: Playbook, llm: BaseLLM, trace: ReasoningTrace) -> DiagnoseResult:
    """
    Stage 3: State what went wrong, where, and why.
    Separate symptom from cause. Give confidence. Cite evidence.
    """
    confirmed = [h for h in investigate.hypotheses if h.status == HypothesisStatus.CONFIRMED]
    pending = [h for h in investigate.hypotheses if h.status == HypothesisStatus.PENDING]
    rejected = [h for h in investigate.hypotheses if h.status == HypothesisStatus.REJECTED]

    # ── Determine primary root cause from confirmed hypotheses ──
    primary = confirmed[0] if confirmed else (pending[0] if pending else None)

    if primary is None:
        # No hypothesis confirmed — honest uncertainty
        trace.record("diagnose", "decision", "No confirmed hypothesis — reporting low confidence with missing evidence list")
        rc = RootCause(
            statement="Insufficient evidence to determine root cause. Multiple hypotheses remain unconfirmed.",
            causal_chain=[investigate.timeline[i] if i < len(investigate.timeline) else "(missing)" for i in range(3)],
            confidence=0.2,
            symptom=observe.incident_summary,
            underlying_cause="Unknown — evidence insufficient",
            evidence=investigate.evidence[:5],
            missing_evidence=[
                "No hypothesis reached ≥40% evidence match",
                f"{len(rejected)} hypotheses rejected, {len(pending)} still pending",
                "Additional investigation needed: check upstream services and full log history",
            ],
        )
        return DiagnoseResult(root_cause=rc, hypotheses=investigate.hypotheses,
                              confidence_justification="Low confidence: no confirmed hypothesis")

    # ── Build causal chain from timeline + evidence ──
    causal_chain = _build_causal_chain(investigate, primary)

    # ── Confidence ──
    confidence = primary.confidence
    if len(confirmed) >= 2:
        confidence = min(0.95, confidence + 0.1)  # multiple confirmations boost
    if len(investigate.evidence) < 3:
        confidence = max(0.3, confidence - 0.15)  # thin evidence lowers
    if pending:
        confidence = max(0.3, confidence - 0.1)  # unresolved hypotheses reduce

    # ── Evidence citations ──
    cited_evidence = _select_evidence(investigate.evidence, primary, causal_chain)

    # ── Missing evidence ──
    missing = _find_missing_evidence(investigate, primary)

    rc = RootCause(
        statement=primary.statement,
        causal_chain=causal_chain,
        confidence=round(confidence, 2),
        symptom=observe.incident_summary,
        underlying_cause=_extract_underlying_cause(primary, investigate.evidence),
        evidence=cited_evidence,
        missing_evidence=missing,
    )

    trace.record("diagnose", "decision",
                 f"Root cause: {rc.statement[:100]} | confidence={rc.confidence} | "
                 f"evidence={len(rc.evidence)} | missing={len(rc.missing_evidence)}")

    # Optional LLM refinement: only when a backend with a key is configured.
    # The LLM may reword/sharpen the statement, but it cannot invent evidence —
    # citations stay exactly the items the read-only tools gathered, and any
    # LLM failure falls back to the deterministic diagnosis above.
    if llm is not None:
        refined = _llm_refine(llm, rc, observe, trace)
        if refined is not None:
            rc = refined

    # ── Check if loop-back needed ──
    loop_back = confidence < 0.4 and len(investigate.evidence) < 5
    reason = ""
    if loop_back:
        reason = f"Confidence {confidence:.2f} below 0.4 threshold with only {len(investigate.evidence)} evidence items. Recommend re-investigation with broader time window."
        trace.record("diagnose", "loop_back", reason)

    return DiagnoseResult(
        root_cause=rc,
        hypotheses=investigate.hypotheses,
        confidence_justification=f"{len(confirmed)} confirmed, {len(pending)} pending, {len(rejected)} rejected. Evidence count: {len(investigate.evidence)}.",
        loop_back_needed=loop_back,
        loop_back_reason=reason,
    )

# ── Helpers ────────────────────────────────────────────────────────────

def _build_causal_chain(inv: InvestigateResult, primary: Hypothesis) -> list[str]:
    """Build a 3-5 step causal chain from timeline + evidence."""
    chain: list[str] = []
    # Start with the trigger (earliest relevant event)
    relevant_timeline = inv.timeline[:10]
    if relevant_timeline:
        chain.append(f"Trigger: {relevant_timeline[0][:150]}")
    # Middle: corroborating evidence
    for ev in inv.evidence[:3]:
        chain.append(f"Evidence: {ev.summary[:150]}")
    # End: the confirmed hypothesis
    chain.append(f"Confirmed: {primary.statement[:150]}")
    return chain[:5]

def _select_evidence(all_evidence: list[Evidence], primary: Hypothesis, chain: list[str]) -> list[Evidence]:
    """Pick the most relevant evidence items for the primary hypothesis."""
    keywords = [w for w in primary.statement.lower().split() if len(w) > 4]
    scored: list[tuple[int, Evidence]] = []
    for ev in all_evidence:
        score = sum(1 for kw in keywords if kw in ev.summary.lower() or kw in ev.source.lower())
        scored.append((score, ev))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [ev for _, ev in scored[:8]]

def _extract_underlying_cause(primary: Hypothesis, evidence: list[Evidence]) -> str:
    """Distinguish symptom from root cause.

    The earliest change record is the best candidate trigger; alerts/logs
    describe the symptom. Say so explicitly instead of blending them.
    """
    changes = [e for e in evidence if e.source.startswith("change:")]
    if changes:
        # Most relevant change wins (keyword overlap with the confirmed
        # hypothesis); earliest breaks ties. Earliest alone would blame an
        # unrelated deploy that happened minutes before the real trigger.
        keywords = {w.strip(".,:;()[]").lower() for w in primary.statement.split() if len(w) > 4}
        def relevance(e):
            hits = sum(1 for kw in keywords if kw in e.summary.lower())
            return (-hits, e.timestamp or "9999")
        trigger = sorted(changes, key=relevance)[0]
        return (f"Likely trigger ({trigger.timestamp}): {trigger.summary[:200]} "
                f"That change precedes the failure symptoms and matches the confirmed hypothesis.")
    if evidence:
        return f"No preceding change found in evidence. Strongest signal: {evidence[0].summary[:200]}"
    return primary.statement


def _llm_refine(llm, rc: RootCause, observe: ObserveResult, trace: ReasoningTrace):
    """Ask the LLM to sharpen the diagnosis using ONLY cited evidence.

    Returns a refined RootCause, or None to keep the deterministic one.
    """
    import json as _json
    from src.guardrails.readonly import mask_secrets
    evidence_text = "\n".join(f"- [{e.source}] {e.summary}" for e in rc.evidence[:8])
    prompt = (
        "You are a read-only incident diagnosis agent. Using ONLY the evidence below, "
        "reply with JSON only: {\"statement\": str, \"confidence\": number 0-1, "
        "\"missing_evidence\": [str]}. Do not invent facts not in the evidence.\n\n"
        f"Observed: {observe.incident_summary}\n"
        f"Current diagnosis: {rc.statement} (confidence {rc.confidence})\n"
        f"Evidence:\n{mask_secrets(evidence_text)}"
    )
    try:
        resp = llm.complete([
            {"role": "system", "content": "Evidence-grounded diagnosis. JSON only. No invented facts."},
            {"role": "user", "content": prompt},
        ])
        trace.record("diagnose", "llm_call", f"LLM refinement via {resp.model}")
        trace.record_llm_tokens(resp.tokens_in, resp.tokens_out)
        text = resp.text.strip().strip("`")
        if text.startswith("json"):
            text = text[4:].strip()
        data = _json.loads(text[text.index("{"):text.rindex("}") + 1])
        statement = str(data.get("statement", "")).strip()
        confidence = float(data.get("confidence", rc.confidence))
        if not statement or not (0.0 <= confidence <= 1.0):
            return None
        missing = [str(m) for m in data.get("missing_evidence", []) if str(m).strip()]
        return RootCause(
            statement=statement,
            causal_chain=rc.causal_chain,
            confidence=round(confidence, 2),
            symptom=rc.symptom,
            underlying_cause=rc.underlying_cause,
            evidence=rc.evidence,  # citations unchanged — LLM cannot invent evidence
            missing_evidence=missing or rc.missing_evidence,
        )
    except Exception as exc:  # any LLM failure -> deterministic diagnosis stands
        trace.record("diagnose", "decision", f"LLM refinement unavailable ({type(exc).__name__}); keeping evidence-based diagnosis")
        return None

def _find_missing_evidence(inv: InvestigateResult, primary: Hypothesis) -> list[str]:
    """List what evidence is missing to fully confirm the hypothesis."""
    missing: list[str] = []
    if not inv.evidence:
        missing.append("No evidence gathered — all tool calls returned empty results")
    confirmed_count = sum(1 for h in inv.hypotheses if h.status == HypothesisStatus.CONFIRMED)
    if confirmed_count == 1:
        missing.append("Only one hypothesis confirmed — cross-validation with alternative causes not performed")
    if len(inv.timeline) < 5:
        missing.append(f"Timeline has only {len(inv.timeline)} entries — may be incomplete")
    pending = [h for h in inv.hypotheses if h.status == HypothesisStatus.PENDING]
    for p in pending:
        missing.append(f"Unresolved: {p.statement[:100]}")
    return missing
