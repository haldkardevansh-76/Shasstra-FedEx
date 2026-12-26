"""Safe intake for judge-supplied incidents (paste box + alert webhook).

Accepts either a JSON payload::

    {"alert": {"message": "...", "severity": "critical",
               "source": "monitoring", "resource": "pipeline:orders"},
     "logs": ["2026-12-29T10:05:00 ERROR ...", ...],
     "changes": [{"type": "schema", "description": "...",
                  "timestamp": "2026-12-29T10:03:00"}]}

or plain pasted alert/log text. Everything is treated as untrusted data:
size-capped, count-capped, severity-whitelisted, secret-masked on output,
HTML-escaped on render, and scanned by the injection guard. Bundles are
written only under the caller's output directory with a fixed layout —
no user-controlled paths, ever.
"""

from __future__ import annotations

import hashlib
import json
import os
import re

from src.guardrails.readonly import InjectionGuard

MAX_CHARS = 65_536
MAX_ALERTS = 20
MAX_LOGS = 200
MAX_CHANGES = 20
MAX_FIELD = 500
SEVERITIES = {"critical", "high", "medium", "low"}
CHANGE_TYPES = {"deploy", "config", "infra", "schema", "auth", "data"}
_DEFAULT_TS = "2026-12-29T10:00:00"


def _clean(value: object, limit: int = MAX_FIELD) -> str:
    return str(value or "").strip()[:limit]


def _alert(raw: dict, index: int) -> dict:
    severity = _clean(raw.get("severity"), 20).lower()
    return {
        "id": f"u{index:03d}",
        "source": _clean(raw.get("source"), 60) or "user-paste",
        "severity": severity if severity in SEVERITIES else "high",
        "message": _clean(raw.get("message")) or "User-reported incident",
        "timestamp": _clean(raw.get("timestamp"), 40) or _DEFAULT_TS,
        "resource": _clean(raw.get("resource"), 80),
    }


def _change(raw: dict, index: int) -> dict:
    change_type = _clean(raw.get("type"), 20).lower()
    return {
        "id": f"uc{index:03d}",
        "type": change_type if change_type in CHANGE_TYPES else "config",
        "description": _clean(raw.get("description")),
        "timestamp": _clean(raw.get("timestamp"), 40) or _DEFAULT_TS,
        "author": "user-paste",
        "diff": "",
        "files": [],
    }


def parse_payload(payload: object) -> dict:
    """Normalise a dict/JSON-string/plain-text payload into bundle data.

    Returns ``{alerts, logs, changes, injection_flags}``. Raises
    ``ValueError`` for empty or oversized input.
    """
    if isinstance(payload, (dict, list)):
        text = json.dumps(payload)
        data: object = payload
    else:
        text = str(payload or "")
        data = None
        stripped = text.strip()
        if stripped.startswith(("{", "[")):
            try:
                data = json.loads(stripped)
            except json.JSONDecodeError:
                data = None
    if not text.strip():
        raise ValueError("Empty incident payload")
    if len(text) > MAX_CHARS:
        raise ValueError(f"Payload too large (max {MAX_CHARS} characters)")

    alerts: list[dict] = []
    logs: list[str] = []
    changes: list[dict] = []

    if isinstance(data, dict):
        raw_alerts = data.get("alerts") or ([data["alert"]] if data.get("alert") else [])
        if isinstance(raw_alerts, dict):
            raw_alerts = [raw_alerts]
        for i, raw in enumerate(raw_alerts[:MAX_ALERTS]):
            if isinstance(raw, dict):
                alerts.append(_alert(raw, i))
            elif str(raw).strip():
                alerts.append(_alert({"message": raw}, i))
        for raw in (data.get("logs") or [])[:MAX_LOGS]:
            if isinstance(raw, dict):
                line = (f"{_clean(raw.get('timestamp'), 40) or _DEFAULT_TS} "
                        f"{_clean(raw.get('level'), 10).upper() or 'INFO'} "
                        f"{_clean(raw.get('message'))}")
            else:
                line = _clean(raw, 1000)
            if line.strip():
                logs.append(line)
        for i, raw in enumerate((data.get("changes") or [])[:MAX_CHANGES]):
            if isinstance(raw, dict) and _clean(raw.get("description")):
                changes.append(_change(raw, i))
    else:
        lines = [ln.strip()[:1000] for ln in text.splitlines() if ln.strip()]
        logs = lines[:MAX_LOGS]
        error_lines = [ln for ln in lines
                       if re.search(r"\b(ERROR|FATAL|CRITICAL|failed)\b", ln, re.I)]
        headline = error_lines[0] if error_lines else (lines[0] if lines else "")
        alerts.append(_alert({
            "message": headline,
            "severity": "critical" if error_lines else "medium",
            "source": "user-paste",
        }, 0))

    if not alerts:
        raise ValueError("Payload contained no alert")
    if not logs:
        logs = [f"{alerts[0]['timestamp']} ERROR user-paste {alerts[0]['message']}"]

    guard = InjectionGuard()
    for alert in alerts:
        guard.check_text(alert["message"], source="paste:alert")
    for line in logs[:100]:
        guard.check_text(line, source="paste:log")
    for change in changes:
        guard.check_text(change["description"], source="paste:change")

    return {"alerts": alerts, "logs": logs, "changes": changes,
            "injection_flags": guard.flags}


def write_bundle(parsed: dict, base_dir: str, prefix: str = "pasted") -> str:
    """Write parsed intake data as a bundle under ``base_dir`` only."""
    digest = hashlib.sha256(
        json.dumps(parsed, sort_keys=True).encode("utf-8")).hexdigest()[:10]
    safe_prefix = re.sub(r"[^a-z0-9_]", "", prefix.lower()) or "pasted"
    bundle_dir = os.path.join(base_dir, f"{safe_prefix}_{digest}")
    for sub in ("logs", "metrics", "changes", "pipeline", "past_incidents"):
        os.makedirs(os.path.join(bundle_dir, sub), exist_ok=True)
    with open(os.path.join(bundle_dir, "alerts.jsonl"), "w",
              encoding="utf-8") as handle:
        for alert in parsed["alerts"]:
            handle.write(json.dumps(alert) + "\n")
    with open(os.path.join(bundle_dir, "logs", "service.log"), "w",
              encoding="utf-8") as handle:
        handle.write("\n".join(parsed["logs"]) + "\n")
    with open(os.path.join(bundle_dir, "metrics", "service_metrics.json"),
              "w", encoding="utf-8") as handle:
        json.dump({"metrics": []}, handle)
    with open(os.path.join(bundle_dir, "changes", "changes.json"), "w",
              encoding="utf-8") as handle:
        json.dump(parsed["changes"], handle, indent=2)
    with open(os.path.join(bundle_dir, "pipeline", "runs.json"), "w",
              encoding="utf-8") as handle:
        json.dump([], handle)
    with open(os.path.join(bundle_dir, "past_incidents", "history.json"),
              "w", encoding="utf-8") as handle:
        json.dump([], handle)
    return bundle_dir
