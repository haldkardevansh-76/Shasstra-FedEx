lines = [
    'from src.agent.llm.ollama import OllamaLLM',
    'from src.agent.llm.claude import ClaudeLLM',
    'from src.agent.llm.openai import OpenAILLM',
    'from src.agent.llm.base import BaseLLM',
    '',
    'def get_llm(backend="ollama", **kwargs):',
    '    if backend == "claude":',
    '        return ClaudeLLM(api_key=kwargs.get("api_key", ""), model=kwargs.get("model", "claude-sonnet-4-20250514"))',
    '    if backend == "openai":',
    '        return OpenAILLM(api_key=kwargs.get("api_key", ""), model=kwargs.get("model", "gpt-4o"))',
    '    return OllamaLLM(model=kwargs.get("model", "llama3"), base_url=kwargs.get("base_url", "http://localhost:11434"))',
]
with open('src/agent/llm/__init__.py', 'w') as f:
    f.write('\n'.join(lines))
print('Fixed: src/agent/llm/__init__.py')