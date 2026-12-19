import os, sys
sys.path.insert(0, 'D:\\Hackathons\\Shasstra FedeX')
import scripts.generate_test_data as g
base = os.path.join(os.getcwd(), 'data', 'incidents')
os.makedirs(base, exist_ok=True)
g.incident_001(base)
g.incident_002(base)
g.incident_003(base)
g.incident_004(base)
print('Incidents generated')
print('Checking:')
for d in sorted(os.listdir(base)):
    full = os.path.join(base, d)
    if os.path.exists(full):
        print(f'  {d}: {len(os.listdir(full))} files')
    else:
        print(f'  {d}: does not exist')