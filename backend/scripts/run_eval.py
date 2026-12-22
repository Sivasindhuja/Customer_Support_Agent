import json, subprocess, sys, os, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
cmd = [sys.executable, '-m', 'pytest', 'tests/test_agent_eval_golden.py', 'tests/test_knowledge_evaluation.py', '-q']
env = os.environ.copy()
env.setdefault('PYTHONPATH', '.')
p = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True)
out = {
    'timestamp': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'command': ' '.join(cmd),
    'exit_code': p.returncode,
    'passed': p.returncode == 0,
    'stdout_tail': '\n'.join(p.stdout.splitlines()[-20:]),
    'stderr_tail': '\n'.join(p.stderr.splitlines()[-10:]),
}
path = os.path.join(os.path.dirname(ROOT), 'docs', 'eval_results.local.json')
with open(path, 'w', encoding='utf-8') as f:
    json.dump(out, f, indent=2)
print(json.dumps(out, indent=2))
sys.exit(p.returncode)
