# Shasstra FedEx — Read-Only AI Incident Investigation Agent

An agentic workflow that takes an abnormal signal from a data platform and works out
**what went wrong, where, and why** — with a confidence level and cited evidence.
It investigates **read-only**, recommends a fix, and then **stops at a human approval
gate. No change is ever applied by the agent.**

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
and a reasoning trace. A ready-made example is committed in [`examples/`](examples/).

### Live demo (frontend)

```bash
python demo.py        # then open http://localhost:8000
```

Pick an incident, click **Investigate (read-only)**, and the same engine runs
behind a simple page: diagnosis, confidence, cited evidence, recommendation,
and the human approval gate. No extra dependencies — Python standard library only.

Try all four sample incidents:

```bash
for d in data/incidents/*/; do python -m src.run "$d" --level 2; done
python -m unittest discover -s tests -v   # 12 tests, all offline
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
src/agent/            read-only tools, playbook loader, LLM backends, trace
src/guardrails/       read-only enforcement, injection detection, secret masking
src/stages/advisor.py Advisor layer: prevention, early warning, do/don't, TL;DR, handover
src/output/           JSON approval package + HTML report
playbooks/            5 failure-class YAML playbooks
data/incidents/       4 sample incident bundles (alerts/logs/metrics/changes/…)
examples/             committed sample output for incident 001
tests/                12 offline tests (diagnosis, false alarm, guardrails, gate, advisor)
```

## Honest limits

- Sample incidents are synthetic bundles in the format a live platform would emit;
  connecting real GCP/BigQuery APIs is the next step, behind the same read-only tools.
- Confidence is an evidence-match score, not a calibrated probability — which is why
  missing evidence is always reported alongside it.
- The recommendation is a proposal for a human to implement after approval; the
  agent deliberately cannot apply it.

## Team SONIC

- Devansh Haldkar
- Aditya Gupta

## License

MIT — see [LICENSE](LICENSE). Runs fully offline with no API key required.
