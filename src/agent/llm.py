"""Pluggable LLM interface — swap backends without touching agent logic."""

from __future__ import annotations
import json
from dataclasses import dataclass, field
from typing import Any

@dataclass
class LLMResponse:
    text: str
    model: str
    tokens_in: int = 0
    tokens_out: int = 0
    tool_calls: list[dict] = field(default_factory=list)

class BaseLLM:
    name = "base"
    def complete(self, messages: list[dict], tools: list[dict] | None = None, **kwargs) -> LLMResponse:
        raise NotImplementedError

# ── Ollama (local, free) ──────────────────────────────────────────────

class OllamaLLM(BaseLLM):
    name = "ollama"
    def __init__(self, model: str = "llama3", base_url: str = "http://localhost:11434"):
        self.model = model
        self.base_url = base_url

    def complete(self, messages: list[dict], tools: list[dict] | None = None, **kwargs) -> LLMResponse:
        import urllib.request
        body = json.dumps({"model": self.model, "messages": messages, "stream": False})
        if tools:
            body_data = json.loads(body)
            body_data["tools"] = tools
        req = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=json.dumps({"model": self.model, "messages": messages, "stream": False,
                              **({"tools": tools} if tools else {})}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=300) as resp:
            data = json.loads(resp.read())
        msg = data.get("message", {})
        return LLMResponse(
            text=msg.get("content", ""),
            model=self.model,
            tokens_in=data.get("prompt_tokens", 0),
            tokens_out=data.get("completion_tokens", 0),
        )

# ── Claude API ─────────────────────────────────────────────────────────

class ClaudeLLM(BaseLLM):
    name = "claude"
    def __init__(self, api_key: str = "", model: str = "claude-sonnet-4-20250514"):
        self.api_key = api_key
        self.model = model

    def complete(self, messages: list[dict], tools: list[dict] | None = None, **kwargs) -> LLMResponse:
        import urllib.request
        payload: dict = {
            "model": self.model,
            "max_tokens": 4096,
            "messages": _to_anthropic_format(messages),
        }
        if tools:
            payload["tools"] = _to_anthropic_tools(tools)
        req = urllib.request.Request(
            "https://api.anthropic.com/v1/messages",
            data=json.dumps(payload).encode(),
            headers={
                "Content-Type": "application/json",
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
            },
        )
        with urllib.request.urlopen(req, timeout=300) as resp:
            data = json.loads(resp.read())
        text = ""
        tool_calls = []
        for block in data.get("content", []):
            if block.get("type") == "text":
                text += block.get("text", "")
            elif block.get("type") == "tool_use":
                tool_calls.append({"name": block.get("name"), "input": block.get("input")})
        return LLMResponse(
            text=text,
            model=self.model,
            tokens_in=data.get("usage", {}).get("input_tokens", 0),
            tokens_out=data.get("usage", {}).get("output_tokens", 0),
            tool_calls=tool_calls,
        )

# ── OpenAI / GPT ───────────────────────────────────────────────────────

class OpenAILLM(BaseLLM):
    name = "openai"
    def __init__(self, api_key: str = "", model: str = "gpt-4o", base_url: str = "https://api.openai.com/v1"):
        self.api_key = api_key
        self.model = model
        self.base_url = base_url

    def complete(self, messages: list[dict], tools: list[dict] | None = None, **kwargs) -> LLMResponse:
        import urllib.request
        payload: dict = {"model": self.model, "messages": messages, "max_tokens": 4096}
        if tools:
            payload["tools"] = tools
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"},
        )
        with urllib.request.urlopen(req, timeout=300) as resp:
            data = json.loads(resp.read())
        choice = data.get("choices", [{}])[0]
        msg = choice.get("message", {})
        tool_calls = []
        for tc in msg.get("tool_calls", []):
            fn = tc.get("function", {})
            tool_calls.append({"name": fn.get("name"), "input": json.loads(fn.get("arguments", "{}"))})
        return LLMResponse(
            text=msg.get("content") or "",
            model=self.model,
            tokens_in=data.get("usage", {}).get("prompt_tokens", 0),
            tokens_out=data.get("usage", {}).get("completion_tokens", 0),
            tool_calls=tool_calls,
        )

# ── Gemini (Google API) ────────────────────────────────────────────────

class GeminiLLM(BaseLLM):
    name = "gemini"
    def __init__(self, api_key: str = "", model: str = "gemini-1.5-pro"):
        self.api_key = api_key
        self.model = model

    def complete(self, messages: list[dict], tools: list[dict] | None = None, **kwargs) -> LLMResponse:
        import urllib.request
        # Gemini uses a different API format. 
        # Simplified mapping from OpenAI format to Gemini
        contents = []
        for m in messages:
            role = "user" if m["role"] in ["user", "system"] else "model"
            content = m["content"]
            contents.append({"role": role, "parts": [{"text": content}]})
            
        payload = {"contents": contents}
        
        # NOTE: Tool implementation for Gemini requires specific schema mapping
        
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent?key={self.api_key}"
        req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
        
        with urllib.request.urlopen(req, timeout=300) as resp:
            data = json.loads(resp.read())
            
        text = data.get("candidates", [{}])[0].get("content", {}).get("parts", [{}])[0].get("text", "")
        usage = data.get("usageMetadata", {})
        
        return LLMResponse(
            text=text,
            model=self.model,
            tokens_in=usage.get("promptTokenCount", 0),
            tokens_out=usage.get("candidatesTokenCount", 0),
        )

# ── Factory ────────────────────────────────────────────────────────────

def get_llm(backend: str = "none", **kwargs):
    """Return an LLM backend, or None for the deterministic engine.

    Keys come from the environment only — never hardcode or commit a key.
    A backend requested without its key returns None so the pipeline still
    completes with the evidence-based diagnosis instead of crashing.
    """
    import os
    if backend in (None, "", "none"):
        return None
    model = kwargs.get("model") or os.environ.get("LLM_MODEL", "")
    if backend == "claude":
        key = kwargs.get("api_key") or os.environ.get("ANTHROPIC_API_KEY", "")
        return ClaudeLLM(api_key=key, model=model or "claude-sonnet-4-20250514") if key else None
    if backend == "openai":
        key = kwargs.get("api_key") or os.environ.get("OPENAI_API_KEY", "")
        return OpenAILLM(api_key=key, model=model or "gpt-4o") if key else None
    if backend == "gemini":
        key = kwargs.get("api_key") or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY", "")
        return GeminiLLM(api_key=key, model=model or "gemini-2.0-flash") if key else None
    if backend == "ollama":
        return OllamaLLM(model=model or "llama3",
                         base_url=kwargs.get("base_url") or os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434"))
    return None


def _to_anthropic_format(messages: list[dict]) -> list[dict]:
    """Convert OpenAI-style messages to Anthropic format."""
    if not messages:
        return []
    # System message first
    system_msgs = [m for m in messages if m.get("role") == "system"]
    user_msgs = [m for m in messages if m.get("role") != "system"]
    result = []
    if system_msgs:
        result.append({"role": "user", "content": "\n".join(m.get("content", "") for m in system_msgs)})
    for m in user_msgs:
        role = "assistant" if m.get("role") == "assistant" else "user"
        content = m.get("content", "")
        result.append({"role": role, "content": content})
    # Fix alternating user/assistant (Anthropic requires strict alternation)
    fixed = []
    for i, m in enumerate(result):
        if i > 0 and m["role"] == result[i - 1]["role"]:
            prev = fixed.pop()
            if isinstance(prev["content"], str) and isinstance(m["content"], str):
                fixed.append({"role": m["role"], "content": prev["content"] + "\n" + m["content"]})
            else:
                fixed.append(prev)
                fixed.append(m)
        else:
            fixed.append(m)
    return fixed

def _to_anthropic_tools(tools: list[dict]) -> list[dict]:
    """Convert OpenAI-style tools to Anthropic format."""
    result = []
    for t in tools:
        fn = t.get("function", t)
        result.append({
            "name": fn.get("name"),
            "description": fn.get("description", ""),
            "input_schema": fn.get("parameters", {}),
        })
    return result
