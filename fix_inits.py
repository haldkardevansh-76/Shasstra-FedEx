init_contents = {
    'src/agent/__init__.py': 'from src.agent.tools import execute_tool, TOOL_DEFINITIONS\nfrom src.agent.trace import ReasoningTrace\nfrom src.agent.playbooks import load_playbooks\n',
    'src/agent/tools/__init__.py': 'from src.agent.tools import execute_tool, TOOL_DEFINITIONS\n',
    'src/agent/playbooks/__init__.py': 'from src.agent.playbooks.playbooks import load_playbooks, Playbook, PlaybookSet\n',
    'src/agent/llm/__init__.py': 'from src.agent.llm import get_llm, OllamaLLM, ClaudeLLM, OpenAILLM\n',
    'src/stages/__init__.py': 'from src.stages.observe import observe\nfrom src.stages.investigate import investigate\nfrom src.stages.diagnose import diagnose\nfrom src.stages.recommend import recommend\nfrom src.stages.package import build_package\n',
    'src/guardrails/__init__.py': 'from src.guardrails.readonly import ReadOnlyGuard, InjectionGuard, mask_secrets\n',
    'src/output/__init__.py': 'from src.output.json_package import to_json, save\nfrom src.output.html_report import to_html, save\n',
}

import os
for path, content in init_contents.items():
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.write(content)
    print(f'Wrote: {path}')
PYEOF