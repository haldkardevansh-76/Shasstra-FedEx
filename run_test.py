import sys, os

# Add project directories to path
sys.path.insert(0, 'D:\\\\Hackathons\\\\Shasstra FedeX')
sys.path.insert(0, 'D:\\\\Hackathons\\\\Shasstra FedeX\\\\src/stages/observe')
sys.path.insert(0, 'D:\\\\Hackathons\\\\Shasstra FedeX\\\\src/stages/investigate')
sys.path.insert(0, 'D:\\\\Hackathons\\\\Shasstra FedeX\\\\src/stages/diagnose')
sys.path.insert(0, 'D:\\\\Hackathons\\\\Shasstra FedeX\\\\src/stages/recommend')
sys.path.insert(0, 'D:\\\\Hackathons\\\\Shasstra FedeX\\\\src/stages/package')
sys.path.insert(0, 'D:\\\\Hackathons\\\\Shasstra FedeX\\\\src/output')
sys.path.insert(0, 'D:\\\\Hackathons\\\\Shasstra FedeX\\\\src/agent')

# Verify paths are in sys.path
print('sys.path contains:')
for p in sys.path:
    print('  ', p)

# Now try the imports
from src.data.schemas import IncidentBundle
from scripts.generate_test_data import incident_001

bundle = IncidentBundle.from_directory('data/incidents/incident_001_pipeline_schema_change')
print('Bundle loaded: %d alerts, %d logs, %d pipeline runs, %d changes, %d past incidents' % (len(bundle.alerts), len(bundle.logs), len(bundle.pipeline_runs), len(bundle.changes), len(bundle.past_incidents)))

# Try direct module import from file
import importlib.util

# observe
spec = importlib.util.spec_from_file_location('observe', 'D:\\Hackathons\\Shasstra FedeX\\src/stages/observe/observe.py')
observe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(observe)

# investigate
spec2 = importlib.util.spec_from_file_location('investigate', 'D:\\Hackathons\\Shasstra FedeX\\src/stages/investigate/investigate.py')
investigate = importlib.util.module_from_spec(spec2)
spec2.loader.exec_module(investigate)

# diagnose
spec3 = importlib.util.spec_from_file_location('diagnose', 'D:\\Hackathons\\Shasstra FedeX\\src/stages/diagnose/diagnose.py')
diagnose = importlib.util.module_from_spec(spec3)
spec3.loader.exec_module(diagnose)

# recommend
spec4 = importlib.util.spec_from_file_location('recommend', 'D:\\Hackathons\\Shasstra FedeX\\src/stages/recommend/recommend.py')
recommend = importlib.util.module_from_spec(spec4)
spec4.loader.exec_module(recommend)

# build_package
spec5 = importlib.util.spec_from_file_location('build_package', 'D:\\Hackathons\\Shasstra FedeX\\src/stages/package/build_package.py')
build_package = importlib.util.module_from_spec(spec5)
spec5.loader.exec_module(build_package)

from src.output.json_package import to_json, save
from src.output.html_report import to_html
from agent.trace import ReasoningTrace

obs = observe.observe(bundle, type('PB', (), {'playbooks': [], 'generic_fallback': type('PB', (), {'name': 'generic-fallback', 'domain': 'unknown', 'trigger_keywords': [], 'hypotheses': []})()} )  )
print('Observe: domain=%s, severity=%s, false_alarm=%s' % (obs.domain.value, obs.severity.value, obs.false_alarm))

inv = investigate.investigate(bundle, type('PB', (), {'hypotheses': []})(), None, type('PB', (), {'name': 'generic-fallback'})())
print('Investigate: %d hypotheses, %d evidence items' % (len(inv.hypotheses), len(inv.evidence)))

diag = diagnose.diagnose(bundle, obs, inv, type('PB', (), {'hypotheses': []})(), None, type('object', (), {'total_tool_calls': 0, 'total_llm_calls': 0})())
print('Diagnose: confidence=%.0f%%' % (diag.root_cause.confidence * 100))

rec = recommend.recommend(bundle, obs, diag, type('PB', (), {'hypotheses': []})(), type('object', (), {'total_tool_calls': 0, 'total_llm_calls': 0})())
print('Recommend: action=%s, target=%s' % (rec.action_type, rec.target[:60]))

trace = ReasoningTrace(incident_id='test1')
pkg = build_package.build_package('test1', obs, inv, diag, rec, trace)
json_path = 'output/test1.json'
html_path = 'output/test1.html'
os.makedirs('output', exist_ok=True)
with open(json_path, 'w') as f: f.write(to_json(pkg, trace.to_dict()))
with open(html_path, 'w') as f: f.write(to_html(pkg, trace.to_dict()))
print('Package: JSON=%s, HTML=%s' % (json_path, html_path))
print('Full pipeline test passed!')
"