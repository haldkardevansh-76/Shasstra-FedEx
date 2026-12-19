"""Reasoning trace — records every tool call, evidence, and hypothesis for export."""

from __future__ import annotations
import json
import time
from dataclasses import dataclass, field
from typing import Any

@dataclass
class TraceStep:
    timestamp: str
    stage: str  # observe | investigate | diagnose | recommend | package
    action: str  # tool_call | llm_call | decision | loop_back
    detail: str
    tool_name: str = ""
    tool_args: dict = field(default_factory=dict)
    tool_result_size: int = 0
    evidence_summary: str = ""

@dataclass
class ReasoningTrace:
    incident_id: str
    steps: list[TraceStep] = field(default_factory=list)
    total_tool_calls: int = 0
    total_llm_calls: int = 0
    total_tokens_in: int = 0
    total_tokens_out: int = 0
    start_time: float = field(default_factory=time.time)
    end_time: float = 0.0

    def record(self, stage: str, action: str, detail: str, tool_name: str = "",
               tool_args: dict | None = None, tool_result_size: int = 0,
               evidence_summary: str = "") -> None:
        step = TraceStep(
            timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            stage=stage,
            action=action,
            detail=detail,
            tool_name=tool_name,
            tool_args=tool_args or {},
            tool_result_size=tool_result_size,
            evidence_summary=evidence_summary,
        )
        self.steps.append(step)
        if action == "tool_call":
            self.total_tool_calls += 1
        elif action == "llm_call":
            self.total_llm_calls += 1

    def record_llm_tokens(self, tokens_in: int, tokens_out: int) -> None:
        self.total_tokens_in += tokens_in
        self.total_tokens_out += tokens_out

    def finish(self) -> None:
        self.end_time = time.time()

    @property
    def duration_seconds(self) -> float:
        end = self.end_time or time.time()
        return end - self.start_time

    def to_dict(self) -> dict:
        return {
            "incident_id": self.incident_id,
            "duration_seconds": round(self.duration_seconds, 2),
            "total_tool_calls": self.total_tool_calls,
            "total_llm_calls": self.total_llm_calls,
            "total_tokens_in": self.total_tokens_in,
            "total_tokens_out": self.total_tokens_out,
            "steps": [
                {
                    "ts": s.timestamp,
                    "stage": s.stage,
                    "action": s.action,
                    "detail": s.detail,
                    "tool": s.tool_name or None,
                    "args": s.tool_args or None,
                    "evidence": s.evidence_summary or None,
                }
                for s in self.steps
            ],
        }

    def save(self, path: str) -> None:
        import os
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            json.dump(self.to_dict(), f, indent=2)
