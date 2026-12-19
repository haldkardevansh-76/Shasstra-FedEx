import sys
sys.path.insert(0, 'D:\\Hackathons\\Shasstra FedeX')
sys.path.insert(0, '.')
from src.data.schemas import IncidentBundle
from scripts.generate_test_data import incident_001
import os

bundle = IncidentBundle.from_directory('data/incidents/incident_001_pipeline_schema_change')
print(f'Bundle loaded: {len(bundle.alerts)} alerts, {len(bundle.logs)} logs, {len(bundle.pipeline_runs)} pipeline runs, {len(bundle.changes)} changes, {len(bundle.past_incidents)} past incidents')

alerts = bundle.alerts
logs = bundle.logs
pipelines = bundle.pipeline_runs
changes = bundle.changes
past = bundle.past_incidents

failed_pipelines = [r for r in pipelines if r.status in ('failed', 'stalled')]
critical_alerts = [a for a in alerts if a.severity.lower() == 'critical']
error_logs = [l for l in logs if l.level.upper() in ('ERROR', 'FATAL')]

alert_msgs = [a.message[:100] for a in alerts]
print(f'Alerts: {alert_msgs}')
print(f'Failed pipelines: {[r.name for r in failed_pipelines]}')
print(f'Error logs: {[l.message[:80] for l in error_logs]}')
print(f'Critical alerts: {[a.message[:80] for a in critical_alerts]}')
print(f'Changes: {[c.description[:80] for c in changes]}')
print(f'Past incidents: {[p.title for p in past]}')
print('Bundle loaded successfully!')
PYEOF