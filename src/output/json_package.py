"""Machine-readable approval package (JSON).

The package is the Level 1 / Level 2 deliverable a human reviews.
It is always ``approval_status: pending`` and any recommendation is
always ``NOT_APPLIED`` — the agent stops at the human approval gate.
Secrets/PII are masked before anything is written.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict

from src.guardrails.readonly import mask_secrets


def to_dict(pkg, trace: dict | None = None) -> dict:
    data = asdict(pkg)
    # Enums serialise via default=str below, but make the key fields explicit.
    data["domain"] = pkg.domain.value
    data["severity"] = pkg.severity.value
    for hyp in data.get("hypotheses", []):
        status = hyp.get("status")
        hyp["status"] = getattr(status, "value", status)
    data["human_approval_gate"] = {
        "status": pkg.approval_status,
        "agent_applied_changes": False,
        "note": "Read-only investigation. No change has been applied. "
                "A human must approve, reject, or request more investigation.",
    }
    if trace is not None:
        data["reasoning_trace"] = trace
    return data


def to_json(pkg, trace: dict | None = None) -> str:
    return mask_secrets(json.dumps(to_dict(pkg, trace), indent=2, default=str))


def save(pkg, path: str, trace: dict | None = None) -> str:
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(to_json(pkg, trace))
        f.write("\n")
    return path
