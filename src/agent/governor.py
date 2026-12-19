"""Fable Token Discipline Governor — reduces token consumption and prevents waste."""

from __future__ import annotations
import json
from dataclasses import dataclass

@dataclass
class TokenGovernor:
    max_tokens_per_turn: int = 4000
    current_usage: int = 0

    def compress_context(self, raw_data: str, max_chars: int = 1500) -> str:
        """Strip conversational fluff and json noise to preserve precious tokens."""
        if len(raw_data) <= max_chars:
            return raw_data
        # Keep head and tail, compress middle
        return raw_data[:max_chars // 2] + "\n... [TRUNCATED FOR TOKEN EFFICIENCY] ...\n" + raw_data[-max_chars // 2:]

    def format_prompt(self, system_role: str, prompt: str) -> list[dict]:
        """Apply 10-80-10 discipline: direct instruction, no conversational padding."""
        return [
            {"role": "system", "content": f"{system_role} [TOKEN DISCIPLINE: Be direct. State results in the first sentence. Zero fluff.]"},
            {"role": "user", "content": prompt}
        ]
