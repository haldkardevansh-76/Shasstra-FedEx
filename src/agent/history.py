"""Investigation history + incident fingerprinting.

Each completed investigation appends one summary line to
``<output_dir>/history.jsonl``. The fingerprint is a hash of
(domain + root-cause class + first affected component), so the same
failure returning weeks later is recognised: "seen before, N times" —
the repeat-offender signal that turns incident response into prevention.

History lives only in the output directory; the agent never writes to
any investigated system.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone

_CLASS_KEYWORDS = [
    ("schema_change", ("schema", "column", "migration", "renamed")),
    ("quota_exceeded", ("quota", "limit exceeded", "rate limit", "capacity")),
    ("credential_expired", ("credential", "expired", "service account",
                             "unauthorized", "token")),
    ("permission_revoked", ("iam", "policy", "permission revoked", "403")),
    ("data_quality", ("null", "duplicate", "data quality", "malformed")),
    ("false_alarm", ("false alarm",)),
]


def root_cause_class(statement: str, false_alarm: bool = False) -> str:
    """Coarse failure class used for fingerprinting (not the full text)."""
    if false_alarm:
        return "false_alarm"
    text = (statement or "").lower()
    for label, keywords in _CLASS_KEYWORDS:
        if any(k in text for k in keywords):
            return label
    return "other"


def fingerprint(domain: str, statement: str, component: str,
                false_alarm: bool = False) -> str:
    material = "|".join([domain or "unknown",
                         root_cause_class(statement, false_alarm),
                         (component or "unknown").strip().lower()])
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:16]


def record_history(output_dir: str, pkg) -> dict:
    """Append this investigation to history; report prior occurrences."""
    statement = pkg.root_cause.statement if pkg.root_cause else "false alarm"
    fp = fingerprint(pkg.domain.value, statement,
                     pkg.first_affected_component, pkg.false_alarm)
    path = os.path.join(output_dir, "history.jsonl")
    prior: list[dict] = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if entry.get("fingerprint") == fp:
                    prior.append(entry)
    entry = {
        "fingerprint": fp,
        "incident_id": pkg.incident_id,
        "domain": pkg.domain.value,
        "root_cause_class": root_cause_class(statement, pkg.false_alarm),
        "component": pkg.first_affected_component,
        "confidence": pkg.root_cause.confidence if pkg.root_cause else 0.0,
        "false_alarm": pkg.false_alarm,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
    }
    os.makedirs(output_dir, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\n")
    seen = len(prior)
    return {
        "fingerprint": fp,
        "root_cause_class": entry["root_cause_class"],
        "seen_before_count": seen,
        "seen_before": seen > 0,
        "message": (f"Seen before: this exact failure fingerprint has "
                    f"occurred {seen} time(s) previously — fix the system, "
                    f"not just the incident." if seen else
                    "First occurrence of this failure fingerprint in "
                    "recorded history."),
        "previous_incidents": [p.get("incident_id") for p in prior[-5:]],
    }
