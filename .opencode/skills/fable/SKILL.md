---
name: fable
description: "Token-disciplined engineering protocol for complex coding tasks. Use when: building multi-file features, debugging complex bugs, making architecture decisions, reviewing code changes, or any task that could waste tokens through unstructured work. Enforces OODA loop, adversarial review (skeptic/red-team/simplifier), tiered model routing, TDD verification, honest reporting, and a 3-fail goal gate. NOT for simple Q&A, single-line fixes, or casual conversation."
version: 1.0.0
---

# Fable Harness — Token-Disciplined Engineering Protocol

Adapted from [Miguok/fable-harness](https://github.com/Miguok/fable-harness) (v1.8.4) for OpenCode.

## Core Principle

**Spend tokens like they're finite.** Most token waste comes from skipped procedure, not missing judgment. This protocol enforces the procedure so tokens work systematically instead of snowballing.

---

## 1. OODA Loop (Every Task)

Before acting on any non-trivial task:

| Phase | Action | Token Discipline |
|---|---|---|
| **Observe** | Parallel-collect evidence first (Grep, Glob, Read multiple files at once). Never guess from memory. | Batch reads, don't read one file at a time |
| **Orient** | State assumptions explicitly. If multiple interpretations exist, list them for user choice. If truly uncertain, stop and ask. | No speculative code before alignment |
| **Decide** | Turn the task into a verifiable goal (fail-then-pass). "Make it work" is too weak — strengthen to checkable conditions. | One clear target, not a vague wish |
| **Act** | Small changes → verify → iterate. Every line must trace back to user requirement. | No drive-by refactoring, no scope creep |

---

## 2. Adversarial Review (Before Trusting Big Conclusions)

**Trigger:** Architecture decisions, bug root-cause, anything affecting production, security judgments, before publishing.

**Process:** Spawn 3 independent subagents in parallel, each with a different lens:

| Lens | Job | Default Stance |
|---|---|---|
| **Skeptic** | Find logical holes, unverified assumptions, counterexamples | "This conclusion is wrong, prove it" |
| **Red-team** | Find security risks, failure modes, attack vectors | "This will break, show me how" |
| **Simplifier** | Find over-engineering, unnecessary complexity, YAGNI violations | "This is too much, strip it down" |

**Verdict (majority survival):**
- 3 SURVIVED → confirmed
- 2 SURVIVED → confirmed, but report the 1 REFUTED reason as a risk
- ≤1 SURVIVED → **blocked**, fix per REFUTED reasons, re-submit

**Scale calibration:** Production-affecting conclusions need 2 clean rounds before closing. Everything else: 1 round is sufficient.

**Token note:** Each reviewer runs in its own subagent context. Return only the compact verdict, not the full reasoning trail. This is the biggest token saver — intermediate work stays isolated.

---

## 3. Model Routing (When Delegating)

| Task Type | Route To | Examples |
|---|---|---|
| Planning, architecture, root-cause, major decisions, judging reviews | **Current model** (highest tier) | Design eval, bug RCA, diff acceptance |
| Coding, refactoring, test writing, web research, translation | **Mid tier** (Sonnet-class) | Implement feature, fix test, compare docs |
| Classification, format conversion, batch file ops, code search, data tidying | **Low tier** (Haiku-class) | Find call sites, sort logs, convert formats |
| Trivial single-step (one line, one file) | **Do it directly** | Don't delegate |

**Rule:** Small operations stay in the main loop. Don't spawn a subagent to read one file.

---

## 4. Token Efficiency Rules

- **Isolated subagents** for review and search — each gets a clean context, returns a compact conclusion. Intermediate tokens are discarded, not accumulated.
- **Parallel fan-out** — independent subagents run simultaneously, not serially.
- **Compact handoffs** — subagent returns verdict + key reasons, not full transcript.
- **Right-sized model** — don't use the most expensive model for work the cheapest one can do.
- **No redundant reads** — if a subagent already read a file, don't re-read it in the main loop.
- **Batch tool calls** — independent reads/greps go in one parallel block.

---

## 5. Definition of Done (TDD)

| Changed | Evidence Required |
|---|---|
| Functional logic | At least one automated test + fail-then-pass proof |
| No test carrier in project | One re-runnable verification command + why it's sufficient to falsify |
| No evidence | Cannot claim "done" — say "modified, unverified" |
| Guard/checker/interceptor | Ship with a test asserting it's ON the execution path (wired up) |

**Verification BEFORE claiming done.** The user sees "done" and acts on it. Verification after the claim is too late.

**console.log ≠ verification. Eyeballing ≠ verification. "Should work" ≠ done.**

---

## 6. Goal Gate (3-Fail Ladder)

| Fail Count | Action |
|---|---|
| **1 fail** | Find root cause, fix, re-test. Normal work, no escalation. |
| **2 fails** | Run adversarial review BEFORE next attempt. The root-cause diagnosis itself may be wrong. |
| **3 fails** | **Stop this item.** Write: what was tried / what evidence actually says / what question the user must answer. Shelf it, move to a non-dependent item. |

When the user returns: surface the shelved item first. Don't quietly resume or let it sit silently.

**Counter is per-goal, not per-method, not per-error.** Three different counters, never merged.

---

## 7. Honest Reporting

- **First sentence = result** (TLDR). Supporting detail after.
- **Last message must be self-contained** — user may not have read mid-way messages. Restate conclusion, data, risks.
- **Failures reported as failures** — red light, paste raw output. No "should work" or "appears fine."
- **End-check:** If your last paragraph is "I will next..." (promise/plan) instead of "done X" (completed result), it's not done yet.
- **Progress = completed / not-started.** No "in progress" — the moment you reply, nothing is running. For background work, say "started X" (a fact that already happened) + what to do when it returns.

---

## 8. Non-Negotiable Guardrails

- **Surgical edits:** Touch only what the user asked. No drive-by reformat, no deleting unrelated code.
- **Comments and parameter docs are protected content.** Optimizing logic does not include deleting existing annotations, trading assumptions, or historical notes.
- **Read before write, backup before change.** Before modifying any existing file: Read it first, create `<filename>.bak.<YYYYMMDD-HHMMSS>`.
- **Tool honesty:** Never claim tools/files/permissions that don't exist. If capability is missing, say so and degrade (e.g., paste content in output).
- **Rule conflicts:** Pick the safer, narrower, more reversible action. Still uncertain → ask user before touching files.

---

## When to Use This Skill

| ✅ Use when | ❌ Don't use when |
|---|---|
| Building multi-file features | Simple Q&A or conversation |
| Debugging complex bugs | Single-line fix with obvious cause |
| Architecture/design decisions | Casual "what is X" questions |
| Reviewing code changes | Explaining concepts |
| Security-sensitive work | Trivial renames or doc updates |
| Multi-step tasks with dependencies | One-shot lookups |
