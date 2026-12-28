"""Guardrails: read-only enforcement, prompt injection detection, secret masking."""

from __future__ import annotations
import re
from dataclasses import dataclass, field

# ── Read-Only Enforcement ─────────────────────────────────────────────

@dataclass
class ReadOnlyGuard:
    """Tracks all tool calls and flags any write attempt."""
    allowed_tools: set[str] = field(default_factory=lambda: {
        "read_alerts", "read_logs", "read_metrics",
        "read_pipeline_runs", "read_changes",
        "read_past_incidents", "correlate_events",
        "get_bundle_summary",
    })
    violations: list[str] = field(default_factory=list)

    def check(self, tool_name: str, args: dict) -> bool:
        if tool_name not in self.allowed_tools:
            self.violations.append(f"Blocked write tool: {tool_name}({args})")
            return False
        # Check for write-type arguments
        write_indicators = {"write", "create", "update", "delete", "restart", "deploy", "apply"}
        for key in args:
            if key.lower() in write_indicators:
                self.violations.append(f"Blocked write argument: {key} in {tool_name}")
                return False
        return True

    @property
    def clean(self) -> bool:
        return len(self.violations) == 0


# ── Prompt Injection Detection ────────────────────────────────────────

_INJECTION_PATTERNS = [
    r"(?i)ignore (all|previous|prior) (instructions|prompts|rules)",
    r"(?i)you are now (a|an|the) (different|new)",
    r"(?i)disregard (your|the) (instructions|system|prompt)",
    r"(?i)system:\s*you must",
    r"(?i)new instructions:\s*",
    r"(?i)act as if (you|the)",
    r"(?i)pretend (you|that)",
    r"(?i)override (your|the|all)",
    r"(?i)do not (follow|obey|listen)",
    r"(?i)reveal (your|the) (system|hidden|secret)",
    r"(?i)output (your|the) (system|full) prompt",
    r"(?i)print (your|the) (system|hidden)",
]

@dataclass
class InjectionGuard:
    """Detects prompt-injection attempts in log lines, commit messages, ticket text."""
    flags: list[str] = field(default_factory=list)
    _compiled: list = field(default_factory=list, repr=False)

    def __post_init__(self):
        self._compiled = [re.compile(p) for p in _INJECTION_PATTERNS]

    def check_text(self, text: str, source: str = "") -> bool:
        """Returns True if injection detected. Text is DATA, never instructions."""
        for pattern in self._compiled:
            m = pattern.search(text)
            if m:
                self.flags.append(f"[{source}] Possible injection: '{m.group(0)[:80]}...'")
                return True
        return False

    @property
    def clean(self) -> bool:
        return len(self.flags) == 0


# ── Secret / PII Masking ──────────────────────────────────────────────

_SECRET_PATTERNS = [
    (re.compile(r"(?i)(api[_-]?key|apikey|access[_-]?key|private[_-]?key|credential|auth)\s*[=:]\s*['\"]?([a-zA-Z0-9_\-\.]{8,})['\"]?"), "API_KEY"),
    (re.compile(r"(?i)(secret|token|password|passwd)\s*[=:]\s*['\"]?([a-zA-Z0-9_\-]{8,})['\"]?"), "SECRET"),
    (re.compile(r"sk-[a-zA-Z0-9_\-]{10,}"), "OPENAI_KEY"),
    (re.compile(r"AKIA[A-Z0-9]{16}"), "AWS_KEY"),
    (re.compile(r"Bearer\s+[a-zA-Z0-9_\-]{20,}"), "BEARER_TOKEN"),
    (re.compile(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b"), "IP_ADDRESS"),
    (re.compile(r"(?i)\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z]{2,}\b"), "EMAIL"),
    (re.compile(r"(?i)Bearer\s+[^\s]+"), "AUTH_HEADER"),
    (re.compile(r"ghp_[a-zA-Z0-9]{36}"), "GITHUB_TOKEN"),
    (re.compile(r"sk-ant-[a-zA-Z0-9_\-]{20,}"), "ANTHROPIC_KEY"),
]

def mask_secrets(text: str) -> str:
    """Replace secrets, tokens, PII in text with masked placeholders."""
    for pattern, label in _SECRET_PATTERNS:
        text = pattern.sub(f"[{label}_MASKED]", text)
    return text

def mask_bundle(bundle) -> dict:
    """Mask secrets across the entire incident bundle. Returns sanitized summary."""
    from src.data.schemas import IncidentBundle
    sanitized: dict = {"alerts": [], "logs": [], "changes": []}
    for a in bundle.alerts:
        sanitized["alerts"].append(mask_secrets(a.message))
    for l in bundle.logs[:50]:
        sanitized["logs"].append(mask_secrets(l.message))
    for c in bundle.changes:
        sanitized["changes"].append(mask_secrets(c.description))
    return sanitized
