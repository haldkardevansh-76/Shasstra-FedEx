"""Tamper-evident proof chain for investigations.

Every stage decision, read-only tool call, cited evidence item and the
pending human-gate state is appended as a SHA-256 hash-chained record:
each record commits to the previous record's hash, so editing, deleting
or reordering any earlier record breaks verification of every later one.

This turns "the agent touched nothing" from a promise into a checkable
artifact: a reviewer can recompute the chain from the JSON package alone
(:func:`verify_chain`) and confirm the investigation record is intact.

The chain proves the *record* was not altered after the fact. It is not
an identity signature and does not prove who ran the agent.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from src.guardrails.readonly import mask_secrets

GENESIS = "0" * 64


def _canonical(payload: Any) -> str:
    """Stable, secret-masked JSON encoding used for hashing."""
    return mask_secrets(json.dumps(payload, sort_keys=True, default=str,
                                   separators=(",", ":")))


def _record_hash(index: int, event: str, payload: Any, prev_hash: str) -> str:
    material = f"{index}\n{event}\n{prev_hash}\n{_canonical(payload)}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


@dataclass
class ProofChain:
    """Append-only hash chain of investigation events."""

    records: list[dict] = field(default_factory=list)

    def append(self, event: str, payload: Any) -> dict:
        """Append one event; returns the sealed record."""
        index = len(self.records)
        prev_hash = self.records[-1]["hash"] if self.records else GENESIS
        record = {
            "index": index,
            "event": str(event),
            "payload": json.loads(_canonical(payload)),
            "prev_hash": prev_hash,
            "hash": _record_hash(index, str(event), payload, prev_hash),
        }
        self.records.append(record)
        return record

    @property
    def head(self) -> str:
        return self.records[-1]["hash"] if self.records else GENESIS

    def summary(self) -> dict:
        return {
            "algorithm": "sha256-hash-chain",
            "links": len(self.records),
            "head": self.head,
            "intact": verify_chain(self.records),
            "records": self.records,
            "note": ("Recompute each record hash from index+event+prev_hash+"
                     "payload to verify. Any edit, deletion or reorder "
                     "breaks the chain."),
        }


def verify_chain(records: list[dict]) -> bool:
    """Return True only if every link recomputes and chains correctly."""
    prev_hash = GENESIS
    for position, record in enumerate(records or []):
        try:
            if record["index"] != position or record["prev_hash"] != prev_hash:
                return False
            expected = _record_hash(position, record["event"],
                                    record["payload"], prev_hash)
            if expected != record["hash"]:
                return False
        except (KeyError, TypeError):
            return False
        prev_hash = record["hash"]
    return True


def build_proof_chain(trace: dict, evidence: list[dict],
                      approval_status: str = "pending") -> dict:
    """Seal a finished investigation: trace steps, evidence, gate state."""
    chain = ProofChain()
    chain.append("investigation_started",
                 {"incident_id": trace.get("incident_id", "")})
    for step in trace.get("steps", []):
        chain.append(f"stage:{step.get('stage', '?')}:{step.get('action', '?')}",
                     {"detail": step.get("detail", ""),
                      "tool": step.get("tool"),
                      "evidence": step.get("evidence")})
    for item in evidence or []:
        chain.append("evidence_cited",
                     {"source": item.get("source", ""),
                      "summary": item.get("summary", ""),
                      "timestamp": item.get("timestamp", "")})
    chain.append("human_approval_gate",
                 {"status": approval_status, "agent_applied_changes": False})
    return chain.summary()
