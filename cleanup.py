import os, shutil

project = r'D:\Hackathons\Shasstra FedeX'

# List of subdirectories to remove (they shadow real .py files)
dirs_to_remove = [
    'src/agent/tools',
    'src/agent/llm',
    'src/agent/playbooks',
    'src/stages/observe',
    'src/stages/investigate',
    'src/stages/diagnose',
    'src/stages/recommend',
    'src/stages/package',
    'src/guardrails/readonly',
]

removed = []
for d in dirs_to_remove:
    full = os.path.join(project, d)
    if os.path.isdir(full):
        shutil.rmtree(full)
        removed.append(d)
        print(f"Removed: {d}")
    else:
        print(f"Not found (skipping): {d}")

# Also remove __pycache__ dirs
cleared = []
for root, dirs, files in os.walk(project):
    for d in list(dirs):
        if d == '__pycache__':
            pth = os.path.join(root, d)
            shutil.rmtree(pth)
            cleared.append(pth)
            print(f"Cleared __pycache__: {pth}")

if not removed and not cleared:
    print("No directories to remove - already clean.")

print("\nCleanup complete.")
