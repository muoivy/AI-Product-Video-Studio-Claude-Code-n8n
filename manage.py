"""Foundation deployment helper. Standard library only, no AI API calls.

Use install/start after checking Docker prerequisites. Never imports or publishes
workflows automatically, never changes existing keys or removes data/volumes.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

import client
import setup_env

ROOT = client.ROOT


class SetupError(RuntimeError):
    pass


def compose(*args, capture=False):
    return run('docker', 'compose', *args, capture=capture)


def run(*args, capture=False):
    try:
        p = subprocess.run(args, cwd=ROOT, check=True, text=True,
                           stdout=subprocess.PIPE if capture else None)
        return p.stdout.strip() if capture else None
    except FileNotFoundError:
        raise SetupError('Docker CLI missing. See docs/INSTALLATION.md.') from None
    except subprocess.CalledProcessError:
        raise SetupError('Command failed: ' + ' '.join(args[:3]) + '. Check Docker and permissions.') from None


def docker_ready():
    if not shutil.which('docker'):
        raise SetupError('Install Docker Engine + Compose (Ubuntu) or Docker Desktop + WSL 2 (Windows). See docs/INSTALLATION.md.')
    run('docker', 'compose', 'version')
    if run('docker', 'info', '--format', '{{.OSType}}', capture=True).lower() != 'linux':
        raise SetupError('Linux containers are required. Open Docker Desktop and switch to Linux containers.')


def set_env_value(key, value, root=ROOT):
    """Change one non-secret deployment setting, preserve all other lines."""
    if key not in {'STUDIO_STATUS_WEBHOOK_ID', 'N8N_IMAGE'} or '\n' in value or '\r' in value:
        raise SetupError('Invalid deployment setting.')
    path = Path(root) / '.env'
    if not path.is_file():
        raise SetupError('Run setup_env.py first.')
    lines = path.read_text(encoding='utf-8-sig').splitlines()
    found = False
    result = []
    for line in lines:
        if not line.lstrip().startswith('#') and line.partition('=')[0].strip() == key:
            if not found:
                result.append(f'{key}={value}')
            found = True
        else:
            result.append(line)
    if not found:
        result.append(f'{key}={value}')
    fd, temp = tempfile.mkstemp(prefix='.env.tmp-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write('\n'.join(result) + '\n')
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def parse_status_reference(url):
    """Accept exactly the new static URL or a legacy local production URL."""
    if url == 'static':
        return ''
    try:
        u = urlsplit(url)
        safe = (u.scheme == 'http' and u.hostname in {'localhost', '127.0.0.1'}
                and u.port == 5678 and not u.username and not u.password
                and not u.fragment and not u.query)
    except ValueError:
        safe = False
    if not safe:
        raise SetupError('Copy the local Production URL (http://localhost:5678/webhook/...).')
    if u.path == '/webhook/video-batch-status':
        return ''
    m = re.fullmatch(r'/webhook/([^/]+)/video-batch/:id', u.path)
    if m and client.UUID_RE.fullmatch(m.group(1)):
        return m.group(1)
    raise SetupError('Expected video-batch-status or legacy <UUID>/video-batch/:id. Do not use Test URL.')


def guard_start(env):
    # Foundation installers must not accidentally resume an enabled paid queue.
    if any(env.get(k, 'false').lower() == 'true' or os.environ.get(k, 'false').lower() == 'true'
           for k in ('ENABLE_LLM', 'ENABLE_PAID_MEDIA')):
        raise SetupError('AI flags are enabled in .env. This Foundation launcher is offline-only. '
                         'Finish/reconcile live jobs before changing settings. Use the documented live procedure only when authorized.')


def check_start_environment():
    if sys.version_info < (3, 11):
        raise SetupError('Python 3.11 or newer is required.')
    docker_ready()
    setup_env.initialize(ROOT)
    guard_start(client.config())
    compose('config', '--quiet')


def start(build):
    check_start_environment()
    args = ['up', '-d']
    if build:
        args.append('--build')
    compose(*args)
    compose('ps')
    print('\nOpen http://localhost:5678. First use: create owner, import workflows/product-video-batch.json, Save and Publish.')
    print('Then run the offline test. No Claude login or AI API key required.')


def pin_n8n():
    docker_ready()
    if not (ROOT / '.env').exists():
        raise SetupError('Run setup_env.py first.')
    cid = compose('ps', '-q', 'n8n', capture=True)
    if not cid or '\n' in cid:
        raise SetupError('Expected one running n8n container.')
    version = compose('exec', '-T', 'n8n', 'n8n', '--version', capture=True)
    image = run('docker', 'inspect', '--format', '{{.Image}}', cid, capture=True)
    raw = run('docker', 'image', 'inspect', '--format', '{{json .RepoDigests}}', image, capture=True)
    digests = json.loads(raw) or []
    ref = next((d for d in digests if re.fullmatch(r'(?:docker\.n8n\.io/|docker\.io/)?n8nio/n8n@sha256:[a-f0-9]{64}', d)), None)
    if not ref:
        raise SetupError('No official n8n repository digest found. Keep the current config; see docs/INSTALLATION.md.')
    set_env_value('N8N_IMAGE', ref)
    print(f'Pinned current n8n {version}: {ref}\nNo container restarted. This records your local image, not cross-platform certification.')


def offline_test(batch_id, wait_seconds):
    """Submit the known offline fixture and require a completed technical result."""
    if not client.BATCH_RE.fullmatch(batch_id):
        raise SetupError('Invalid batch ID.')
    body = client.load_input(ROOT / 'examples' / 'wallet.json')
    body.update(batch_id=batch_id, mode='offline', budget_usd=0)
    print('Offline batch:', batch_id, '(same ID is idempotent)', flush=True)
    result = client.request(body=body)
    deadline = time.monotonic() + wait_seconds
    while not result.get('done') and time.monotonic() < deadline:
        jobs = result.get('jobs', [])
        print(' | '.join(str(j.get('stage')) + ': ' + str(j.get('status')) for j in jobs), flush=True)
        time.sleep(min(5, max(0, deadline - time.monotonic())))
        result = client.request(batch_id=batch_id)
    jobs = result.get('jobs', [])
    if not (result.get('done') and result.get('mode') == 'offline'
            and result.get('reserved_estimate_usd') == 0 and len(jobs) == 1
            and jobs[0].get('status') == 'demo_complete'
            and (jobs[0].get('qa') or {}).get('technical_pass') is True):
        raise SetupError('Offline PASS not confirmed. Inspect the SAME batch: python supervisor.py inspect ' + batch_id)
    output = jobs[0].get('output')
    path = (ROOT / 'data' / output).resolve() if isinstance(output, str) else None
    if not path or not path.is_relative_to(ROOT / 'data' / 'assets' / 'products') or not path.is_file():
        raise SetupError('Video missing or outside the expected output folder. Inspect the batch.')
    print('PASS: demo_complete, technical_pass=true, $0 AI estimate.')
    print('Video:', path)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='action', required=True)
    for name in ('install', 'start', 'stop', 'status', 'doctor', 'pin-n8n'):
        sub.add_parser(name)
    c = sub.add_parser('configure-status', help='Save node 04 Production URL, or static for a fresh workflow.')
    c.add_argument('production_url')
    t = sub.add_parser('test-offline')
    t.add_argument('--batch-id', default='wallet-offline-001')
    t.add_argument('--wait-seconds', type=int, default=240)
    a = p.parse_args()
    try:
        if a.action in ('install', 'start'):
            start(build=a.action == 'install')
        elif a.action == 'configure-status':
            set_env_value('STUDIO_STATUS_WEBHOOK_ID', parse_status_reference(a.production_url))
            print('Saved status route. No source edit or Docker restart needed.')
        elif a.action == 'test-offline':
            offline_test(a.batch_id, max(0, a.wait_seconds))
        elif a.action == 'pin-n8n':
            pin_n8n()
        elif a.action == 'doctor':
            import supervisor
            print(json.dumps(supervisor.doctor(), indent=2))
            docker_ready()
            if (ROOT / '.env').exists():
                compose('ps')
        elif a.action == 'status':
            docker_ready(); compose('ps')
        elif a.action == 'stop':
            docker_ready()
            print('Stop requested. Ensure all jobs are terminal; stopping is not provider cancellation.')
            compose('stop')
        return 0
    except (SetupError, client.ClientError, OSError, ValueError) as e:
        print('ERROR:', e, file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
