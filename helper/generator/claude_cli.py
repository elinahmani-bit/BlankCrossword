"""Run Claude Code (`claude -p`) once, with no tools and a JSON schema for the reply.

Uses this machine's Claude Code login. Nothing is saved as a session.
"""

import json
import os
import shutil
import subprocess

MODEL = os.environ.get('HINT_MODEL', 'opus')


def run_claude(system, user, schema, model=MODEL, timeout=240):
    """Return (data, cost_usd): the reply as a dict matching schema, and the call's cost."""
    claude = shutil.which('claude')
    if not claude:
        raise RuntimeError('claude command not found')
    proc = subprocess.run(
        [claude, '-p', '--model', model, '--tools', '', '--no-session-persistence',
         '--output-format', 'json', '--system-prompt', system,
         '--json-schema', json.dumps(schema), user],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError(f'claude exited with {proc.returncode}: {proc.stderr.strip()[:300]}')
    out = json.loads(proc.stdout)
    if out.get('is_error'):
        raise RuntimeError(str(out.get('result'))[:300])
    data = out.get('structured_output') or json.loads(out.get('result') or '{}')
    return data, out.get('total_cost_usd')
