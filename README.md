# Shasstra FedEx — Read-Only AI Incident Investigation Agent

An agentic workflow that takes an abnormal signal from a data platform and works out
**what went wrong, where, and why** — with a confidence level and cited evidence.
It investigates **read-only**, recommends a fix, and then **stops at a human approval
gate. No change is ever applied by the agent.**

**▶ Live demo: https://shasstra-fedex.onrender.com/** (free tier sleeps when idle — first click may take 30–60 s to wake)

Built for the Shaastra hackathon (FedEx problem statement):
Level 1 = detection + root-cause diagnosis · Level 2 = full solution with
remediation recommendation, approval package, and live demo.

## Run it (no API key needed)

```bash
pip install -r requirements.txt

# Level 1 — detect, investigate, diagnose
python -m src.run data/incidents/incident_001_pipeline_schema_change --level 1

# Level 2 — also produce the remediation + approval package
python -m src.run data/incidents/incident_001_pipeline_schema_change --level 2 --open
```

Outputs land in `output/`: a JSON approval package, a self-contained HTML report,
and a reasoning trace. Ready-made approval packages (JSON + HTML + reasoning trace) for all four sample incidents are committed in [`examples/`](examples/). Design document: [`DESIGN.md`](DESIGN.md) · Usage declaration: [`USAGE-DECLARATION.md`](USAGE-DECLARATION.md).

### Live demo (frontend)

```bash
python demo.py        # then open http://localhost:8000
```

Four ways in, same engine: **sample incidents**, **Chaos Mode** (you pick
the fault, it is generated live), **paste your own incident**, and an
**alert webhook** that starts investigation automatically. Every result
shows diagnosis, cross-examination, blast-radius dry-run, Advisor layer,
tamper-evident proof chain, incident fingerprint, and the human approval
gate. No extra dependencies — Python standard library only. Binds
`0.0.0.0:$PORT`; `Dockerfile`, `render.yaml` and `Procfile` are included
for one-click hosting, with `GET /health` for health checks.

Try all four sample incidents:

```bash
for d in data/incidents/*/; do python -m src.run "$d" --level 2; done
python -m unittest discover -s tests -v   # 31 tests, all offline
```

### Optional LLM refinement

The default engine is deterministic and evidence-based, so judges get the same
diagnosis every run with no key. With a key, an LLM may sharpen the diagnosis
wording — but it **cannot invent evidence**: citations remain exactly what the
read-only tools gathered, and any LLM failure falls back to the deterministic result.

```bash
export GEMINI_API_KEY=...        # or ANTHROPIC_API_KEY / OPENAI_API_KEY
python -m src.run data/incidents/incident_001_pipeline_schema_change --level 2 --llm gemini
```

## Verified results on the sample incidents

| Incident | Agent diagnosis | Confidence |
|---|---|---|
| 001 Pipeline schema change | Schema migration changed column name/type without updating downstream consumers | 80% |
| 002 GCP degradation | GCP service quota or limit exceeded | 85% |
| 003 Auth expiry | Service account / API credential expired | 64% |
| 004 Latency spike | **False alarm** — single low alert, no corroborating errors | — |

## How it works

```
Observe & Detect → Investigate → Diagnose (RCA) → Recommend → Approval Package
   classify          hypotheses     root cause +     fix proposal    JSON + HTML
   domain/severity   + evidence     confidence       NOT APPLIED     human gate
   false-alarm       via 8 read-    + citations      risks/impact/
   check             only tools     + missing        validation/
                                    evidence         rollback
```

- **Observe** — ingests alerts, logs, metrics, pipeline runs, and recent changes;
  classifies failure domain and severity; detects false alarms; matches a playbook.
- **Investigate** — builds hypotheses from the matched playbook (5 failure classes:
  schema, pipeline, GCP, auth, data quality, plus a generic fallback) and gathers
  evidence through 8 read-only tools. Each hypothesis records the evidence for/against it.
- **Diagnose** — separates symptom from cause, names the likely trigger change,
  builds a causal chain, and reports confidence with the evidence that is *missing*.
- **Recommend** (Level 2) — proposes the fix with target, risks, impact, validation
  plan, and rollback. Status is always `NOT_APPLIED`.
- **Package** — one decision-ready JSON + HTML report with the full reasoning trace.
  Approval status is always `pending` until a human decides.
- **Advisor** — the layer other agents skip. Even when the user asks only for
  analysis (Level 1), the agent also gives genuinely usable advice: how to prevent
  this exact failure next time, the early-warning signal that would have caught it
  sooner, do-now vs don't-do (common wrong first moves), what happens if ignored,
  a 30-second TL;DR for managers/next shift, business impact in plain words,
  *what would prove this diagnosis wrong*, a recovery checklist, a shift handover
  note, who to notify, the lesson from a similar past incident, and — when
  confidence is below 75% — one sharp question for the human instead of guessing.

## Read-only, enforced — not just promised

- Every tool call passes through `ReadOnlyGuard` in the execution path: any tool
  outside the 8-tool read-only allow-list, or carrying a write-type argument
  (`delete`, `deploy`, `apply`, …), is blocked and logged. Tests prove both blocks.
- Log/alert text is treated as data, never instructions: `InjectionGuard` flags
  prompt-injection patterns in bundle text.
- Secrets and PII are masked before anything is written to JSON or HTML.
- The agent has no code path that mutates an investigated system.

## Repository layout

```
demo.py               live-demo frontend (python demo.py → localhost:8000)
src/run.py            CLI entry point (--level 1|2, --llm, --open)
src/stages/           observe · investigate · diagnose · recommend · package · advisor
                      cross_examine (agent vs itself) · blast_radius (dry-run)
src/agent/            read-only tools, playbooks, LLM backends, trace,
                      chaos (fault injection) · intake (paste/webhook) · history
src/guardrails/       read-only enforcement, injection detection, secret masking,
                      proof_chain (tamper-evident hash chain)
benchmarks/           run_benchmark.py → BENCHMARK.md + benchmark.json
Dockerfile/render.yaml/Procfile   hosted-demo deployment (GET /health)
src/stages/advisor.py Advisor layer: prevention, early warning, do/don't, TL;DR, handover
src/output/           JSON approval package + HTML report
playbooks/            5 failure-class YAML playbooks
data/incidents/       4 sample incident bundles (alerts/logs/metrics/changes/…)
examples/             committed sample output for incident 001
tests/                31 offline tests (diagnosis, false alarm, guardrails, gate, advisor)
```

## Level 2 — the trust layers other agents skip

Qualified Level 1, then built the parts that make an incident agent
*believable* in production, not just correct on samples:

- **⚖️ Cross-examination** (`src/stages/cross_examine.py`) — before the
  human sees anything, the agent attacks its own diagnosis: strongest
  counter-evidence, innocent suspects formally **cleared with reasons**
  (the 14:03 deploy is cleared; timing alone is not proof), the single
  fact that would flip the verdict, and a verdict of
  `survives` / `survives_weakened` / `unproven`. Low confidence is
  weakened, never overclaimed.
- **🔗 Tamper-evident proof chain** (`src/guardrails/proof_chain.py`) —
  every stage decision, read-only tool call, cited evidence item and the
  pending gate state are SHA-256 hash-chained into the JSON package.
  Edit, delete or reorder any record and `verify_chain()` breaks.
  "Touched nothing" becomes checkable, not just promised. (It proves the
  record is intact, not who ran the agent.)
- **💥 Chaos Mode** (`src/agent/chaos.py`) — judges inject a fault live:
  schema rename, credential expiry, quota ceiling, latency false alarm,
  plus two novel combos (IAM revoked with a guilty-looking deploy,
  data-quality null spike). A fresh synthetic bundle is generated under
  `output/` and investigated by the same pipeline.
- **🛰️ Blast-radius simulator** (`src/stages/blast_radius.py`) — dry-run
  of the proposal before approval: what should heal, what must be
  rechecked, what is deliberately untouched. Labelled simulation.
- **📥 Paste-your-own + alert webhook** (`src/agent/intake.py`,
  `POST /paste`, `POST /webhook`) — judge-supplied alert/log text or
  JSON, or a monitoring webhook, starts investigation automatically and
  returns a JSON summary with the gate pending. Untrusted-input safe:
  size/count caps, severity whitelist, injection scan (text is data,
  never instructions), secret masking, HTML escaping, no user paths.
- **🧬 Incident fingerprint + history** (`src/agent/history.py`) — each
  investigation is fingerprinted (domain + root-cause class + component)
  into `output/history.jsonl`; a repeat failure is recognised:
  "seen before — fix the system, not just the incident."
- **📊 Benchmark** (`benchmarks/run_benchmark.py` →
  [BENCHMARK.md](benchmarks/BENCHMARK.md)) — 4 samples + 6 chaos faults
  through the full Level 2 pipeline: **10/10 correct diagnoses, median
  ~23 ms** per investigation on the recorded run, proof chains intact
  10/10. Real measured numbers, synthetic-bundle scope stated honestly.

```bash
# Alert webhook: investigation starts itself, gate stays pending
curl -X POST http://localhost:8000/webhook \
  -H 'Content-Type: application/json' \
  -d '{"alert": {"message": "Pipeline orders_daily failed: schema mismatch on column customer_email", "severity": "critical", "source": "monitoring", "resource": "pipeline:orders_daily"}, "logs": ["2026-12-29T10:08:00 ERROR dataproc [orders_daily] column customer_email not found in source schema"], "changes": [{"type": "schema", "description": "Migration renamed customer_email to user_email", "timestamp": "2026-12-29T10:05:00"}]}'

# Chaos via webhook, health check, benchmark
curl -X POST http://localhost:8000/webhook -H 'Content-Type: application/json' -d '{"fault": "iam_revoked_deploy_distraction"}'
curl http://localhost:8000/health
python benchmarks/run_benchmark.py
```

Architecture: `Observe → Investigate → Diagnose → Recommend →
Cross-examine → Advisor → Package`, wrapped by read-only guardrails,
injection detection, secret masking, proof chain and history. The
recommendation always carries risks, impact, validation and rollback,
status `NOT_APPLIED`, approval `pending` until a human decides.

## Honest limits

- Sample incidents are synthetic bundles in the format a live platform would emit;
  connecting real GCP/BigQuery APIs is the next step, behind the same read-only tools.
- Confidence is an evidence-match score, not a calibrated probability — which is why
  missing evidence is always reported alongside it.
- The recommendation is a proposal for a human to implement after approval; the
  agent deliberately cannot apply it.
- Chaos Mode, paste and webhook bundles are synthetic/judge-supplied evidence
  investigated by the same engine — not faults injected into a real system.
- The proof chain proves the investigation record was not altered; it is not
  an identity signature. History is local to the output directory.

## Team SONIC

- Devansh Haldkar
- Aditya Gupta

## License

MIT — see [LICENSE](LICENSE). Runs fully offline with no API key required.
