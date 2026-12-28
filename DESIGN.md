# Shasstra FedEx — Design Document (Level 2)

Team SONIC: Devansh Haldkar, Aditya Gupta · IITM FedEx SMART Center Hackathon
Live demo: https://shasstra-fedex.onrender.com/ · MIT, fully offline, no API key

## Problem
Data platforms chain pipelines, cloud services and application code. When one
abnormal signal appears, an engineer manually digs through alerts, logs,
metrics and recent changes to find what broke, where, and why. Our agent does
that investigation read-only and stops at a human approval gate.

## Architecture
`Observe & Detect → Investigate → Diagnose → Recommend → Cross-examine → Advisor → Package`

- **Observe** — ingests alerts/logs/metrics/pipeline runs/changes from an
  incident bundle; classifies failure domain + severity; false-alarm check;
  matches one of 5 failure-class playbooks (schema, pipeline, GCP, auth,
  data quality) or a generic fallback.
- **Investigate** — playbook hypotheses; evidence gathered only through 8
  allow-listed read-only tools; evidence for/against recorded per hypothesis.
- **Diagnose** — root cause + causal chain + confidence (evidence score) +
  cited evidence + explicitly missing evidence. Weak evidence lowers
  confidence; it is never inflated.
- **Recommend** — remediation proposal with target, risks, impact, validation
  plan and rollback. Status always `NOT_APPLIED`.
- **Cross-examine** — the agent attacks its own diagnosis: strongest
  counter-evidence, innocent suspects formally cleared with reasons, the fact
  that would flip the verdict, verdict survives / survives_weakened / unproven.
- **Advisor** — prevention, early-warning signal, do-now/don't-do, if-ignored,
  30-second TL;DR, business impact, recovery checklist, handover note, and one
  sharp question for the human when confidence is below 75%.
- **Package** — JSON approval package + human-readable HTML report + reasoning
  trace (see `examples/` for all four sample incidents), blast-radius dry-run,
  incident fingerprint/history, and a SHA-256 tamper-evident proof chain over
  stage decisions, tool calls, cited evidence and gate state.

## Safety by construction
- `ReadOnlyGuard` sits in the execution path: non-allow-listed tools and
  write-type arguments are blocked and logged (test-proven). The agent has no
  code path that mutates an investigated system.
- Log/alert/ticket text is data, never instructions: injection patterns are
  flagged, secrets/PII masked before any output, HTML escaped, paste/webhook
  input size- and count-capped with whitelists and no user-controlled paths.
- Human approval gate is mandatory: approve / reject / more-investigation is
  audit-logged; even after approval, a human implements the fix.

## Entry points (same engine)
Sample incidents · Chaos Mode (judge injects one of 6 faults live, including
distraction suspects) · paste-your-own incident · alert webhook
(`POST /webhook`, investigation starts automatically, gate stays pending) ·
CLI (`python -m src.run <bundle> --level 2`) · `GET /health`.

## Verification
31/31 offline tests. Benchmark (`benchmarks/BENCHMARK.md`): 4 samples + 6
chaos faults, 10/10 correct, median 22.5 ms, proof chains intact 10/10.
Diagnoses: schema 80%, GCP quota 85%, credential expired 64%, false alarm
correctly cleared; the innocent deploy in incident 001 is formally cleared.

## Honest limits
Sample/chaos/paste bundles are synthetic or judge-supplied evidence in the
format a live platform emits — no real GCP/BigQuery integration is claimed;
connecting real APIs behind the same read-only tools is the next step.
Confidence is an evidence-match score, not a calibrated probability. The
proof chain proves record integrity, not identity. Optional LLM refinement
exists behind an env key (untested with a real key); the default deterministic
engine needs no key and gives the same answer every run.
