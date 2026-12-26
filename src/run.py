"""
Main entry point: python -m src.run <incident_bundle_path> [--level 1|2] [--json] [--html]
"""

from __future__ import annotations
import sys
import os
import json
import argparse

from src.data.schemas import IncidentBundle
from src.agent.playbooks import load_playbooks
from src.agent.trace import ReasoningTrace
from src.stages.observe import observe
from src.stages.investigate import investigate
from src.stages.diagnose import diagnose
from src.stages.recommend import recommend
from src.stages.package import build_package
from src.stages.advisor import advise
from src.stages.cross_examine import cross_examine
from src.stages.blast_radius import simulate_blast_radius
from src.guardrails.proof_chain import build_proof_chain
from src.agent.history import record_history
from src.output.json_package import save as save_json
from src.output.html_report import save as save_html
from src.guardrails.readonly import ReadOnlyGuard, InjectionGuard, mask_secrets
from src.agent.llm import get_llm

def _finalize(pkg, trace, output_dir: str) -> None:
    """Seal proof chain + record history before outputs are written."""
    evidence = ([{"source": e.source, "summary": e.summary,
                  "timestamp": e.timestamp} for e in pkg.root_cause.evidence]
                if pkg.root_cause else [])
    pkg.proof_chain = build_proof_chain(trace.to_dict(), evidence,
                                        pkg.approval_status)
    pkg.history = record_history(output_dir, pkg)


def run(incident_path: str, level: int = 1, output_dir: str = "output",
        llm_backend: str = "none", verbose: bool = True, open_report: bool = False) -> str:
    """Run the full investigation pipeline. Returns path to JSON output."""

    # ── Load incident bundle ──
    if verbose:
        print(f"📂 Loading incident bundle: {incident_path}")
    bundle = IncidentBundle.from_directory(incident_path)
    bundle_id = os.path.basename(os.path.normpath(incident_path))
    trace = ReasoningTrace(incident_id=bundle_id)

    # ── Load playbooks ──
    pb_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "playbooks")
    playbooks = load_playbooks(pb_dir)
    if verbose:
        print(f"📚 Playbooks loaded: {len(playbooks.playbooks)} specific + 1 fallback")

    # ── Guards ──
    ro_guard = ReadOnlyGuard()
    inj_guard = InjectionGuard()

    # Check all text data for injection attempts
    for alert in bundle.alerts:
        inj_guard.check_text(alert.message, source=f"alert:{alert.id}")
    for log in bundle.logs[:100]:
        inj_guard.check_text(log.message, source=f"log:{log.source}")
    for ch in bundle.changes:
        inj_guard.check_text(ch.description, source=f"change:{ch.id}")
    if not inj_guard.clean:
        if verbose:
            print(f"🚨 {len(inj_guard.flags)} potential injection flags detected:")
            for flag in inj_guard.flags[:5]:
                print(f"   {flag}")

    # ── Stage 1: Observe & Detect ──
    if verbose:
        print("🔍 Stage 1: Observe & Detect...")
    obs = observe(bundle, playbooks)
    trace.record("observe", "decision", f"Domain={obs.domain.value} Severity={obs.severity.value} Playbook={obs.matched_playbook}")

    if obs.false_alarm:
        if verbose:
            print(f"False alarm: {obs.false_alarm_reason}")
        advice = advise(bundle, obs, None, [], trace)
        cross = cross_examine(bundle, obs, None, None, trace)
        simulation = simulate_blast_radius([], None, None,
                                           obs.first_affected_component)
        pkg = build_package(bundle_id, obs, None, None, None, trace,
                            advice=advice, cross_examination=cross,
                            blast_radius_simulation=simulation)
        trace.finish()
        _finalize(pkg, trace, output_dir)
        out = save_json(pkg, os.path.join(output_dir, f"{bundle_id}.json"), trace.to_dict())
        html_path = save_html(pkg, os.path.join(output_dir, f"{bundle_id}.html"), trace.to_dict())
        trace.save(os.path.join(output_dir, f"{bundle_id}_trace.json"))
        if verbose:
            print(f"   JSON: {out}")
            print(f"   HTML: {html_path}")
        if open_report:
            import webbrowser
            webbrowser.open(f"file://{os.path.abspath(html_path)}")
        return out

    # ── Get matched playbook ──
    playbook = playbooks.generic_fallback
    for pb in playbooks.playbooks:
        if pb.name == obs.matched_playbook:
            playbook = pb
            break

    # ── LLM (optional, for deeper reasoning) ──
    llm = get_llm(llm_backend)
    if verbose:
        if llm is not None:
            print(f"🧠 LLM backend: {llm.name} (evidence-grounded refinement; citations unchanged)")
        elif llm_backend not in (None, "", "none"):
            print(f"⚠️ LLM backend '{llm_backend}' has no API key in environment — running deterministic evidence engine")
        else:
            print("🧠 Deterministic evidence engine (pass --llm gemini|claude|openai|ollama with a key for LLM refinement)")

    # ── Stage 2: Investigate ──
    if verbose:
        print("🔬 Stage 2: Investigate...")
    inv = investigate(bundle, playbook, llm, trace)
    trace.record("investigate", "decision", f"{len(inv.hypotheses)} hypotheses, {len(inv.evidence)} evidence items")

    # ── Stage 3: Diagnose (RCA) ──
    if verbose:
        print("🎯 Stage 3: Diagnose (RCA)...")
    diag = diagnose(bundle, obs, inv, playbook, llm, trace)
    rc = diag.root_cause
    if verbose:
        print(f"   Root cause: {rc.statement[:120]}")
        print(f"   Confidence: {rc.confidence:.0%}")

    # ── Loop-back check ──
    if diag.loop_back_needed and level >= 2:
        if verbose:
            print(f"🔄 Loop-back: {diag.loop_back_reason[:100]}")

    # ── Stage 4: Recommend (Level 2 only) ──
    rec = None
    if level >= 2:
        if verbose:
            print("💡 Stage 4: Recommend Remediation...")
        rec = recommend(bundle, obs, diag, playbook, trace)
        if verbose:
            print(f"   Action: {rec.action_type} → {rec.target[:80]}")
            print(f"   Status: {rec.status}")

    # ── Advisor layer: advice beyond the diagnosis (always, even Level 1) ──
    if verbose:
        print("🧭 Advisor: prevention + early warning + do/don't...")
    advice = advise(bundle, obs, diag, inv.blast_radius, trace)
    if verbose:
        print(f"   Advice: {advice.headline}")

    # ── Cross-examination: agent attacks its own diagnosis ──
    if verbose:
        print("⚖️ Cross-examination: devil's advocate vs diagnosis...")
    cross = cross_examine(bundle, obs, inv, diag, trace)
    if verbose:
        print(f"   Verdict: {cross.verdict} | cleared suspects: {len(cross.cleared_suspects)}")
    simulation = simulate_blast_radius(inv.blast_radius, diag.root_cause,
                                       rec, obs.first_affected_component)

    # ── Stage 5: Package ──
    if verbose:
        print("📦 Stage 5: Build Approval Package...")
    pkg = build_package(bundle_id, obs, inv, diag, rec, trace, advice=advice,
                        cross_examination=cross,
                        blast_radius_simulation=simulation)
    trace.finish()
    _finalize(pkg, trace, output_dir)
    if verbose:
        print(f"   Proof chain: {pkg.proof_chain['links']} links, "
              f"intact={pkg.proof_chain['intact']}, "
              f"head={pkg.proof_chain['head'][:16]}…")
        print(f"   History: {pkg.history['message']}")

    # ── Write outputs ──
    trace_dict = trace.to_dict()
    json_path = save_json(pkg, os.path.join(output_dir, f"{bundle_id}.json"), trace_dict)
    html_path = save_html(pkg, os.path.join(output_dir, f"{bundle_id}.html"), trace_dict)
    trace_path = os.path.join(output_dir, f"{bundle_id}_trace.json")
    trace.save(trace_path)

    if verbose:
        print(f"\n✅ Done in {trace.duration_seconds:.1f}s")
        print(f"   JSON: {json_path}")
        print(f"   HTML: {html_path}")
        print(f"   Trace: {trace_path}")
        print(f"   Tool calls: {trace.total_tool_calls} | LLM calls: {trace.total_llm_calls}")
        print(f"   Tokens: {trace.total_tokens_in} in / {trace.total_tokens_out} out")
        
        if open_report:
            print("\nOpening approval package in browser for the human gate...")
            import webbrowser
            webbrowser.open(f"file://{os.path.abspath(html_path)}")

    return json_path

def main():
    parser = argparse.ArgumentParser(description="Shasstra FedeX — Self-Healing Platform")
    parser.add_argument("incident", help="Path to incident bundle directory")
    parser.add_argument("--level", type=int, default=1, choices=[1, 2], help="Outcome level (1=diagnose, 2=full)")
    parser.add_argument("--output", default="output", help="Output directory")
    parser.add_argument("--llm", default="none", choices=["none", "ollama", "claude", "openai", "gemini"], help="Optional LLM backend (default: none = deterministic, no key needed)")
    parser.add_argument("--open", action="store_true", help="Open the HTML report in a browser when done")
    parser.add_argument("--quiet", action="store_true", help="Suppress progress output")
    args = parser.parse_args()

    if not os.path.isdir(args.incident):
        print(f"❌ Not an incident directory: {args.incident}")
        sys.exit(1)

    run(args.incident, level=args.level, output_dir=args.output,
        llm_backend=args.llm, verbose=not args.quiet, open_report=args.open)

if __name__ == "__main__":
    main()
