"""Local n8n client. The only credential destination is loopback:5678.

New installs use a static status webhook with a query parameter. A legacy
imported workflow can retain its generated webhook UUID in .env; no source edit.
"""
from pathlib import Path
import json
import re
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parent
ORIGIN = 'http://127.0.0.1:5678'
BASE = ORIGIN + '/webhook/video-batch'
STATUS_BASE = ORIGIN + '/webhook/video-batch-status'
BATCH_RE = re.compile(r'[A-Za-z0-9_-]{1,80}')
UUID_RE = re.compile(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}')


class ClientError(RuntimeError):
    pass


def config():
    p = ROOT / '.env'
    if not p.is_file():
        return {}
    return {
        k.strip(): v.strip().strip('"\'')
        for line in p.read_text(encoding='utf-8-sig').splitlines()
        if '=' in line and not line.lstrip().startswith('#')
        for k, v in [line.split('=', 1)]
    }


def status_url(batch_id, env):
    if not isinstance(batch_id, str) or not BATCH_RE.fullmatch(batch_id):
        raise ClientError('Invalid batch ID.')
    legacy_id = env.get('STUDIO_STATUS_WEBHOOK_ID', '').strip()
    if legacy_id:
        if not UUID_RE.fullmatch(legacy_id):
            raise ClientError('STUDIO_STATUS_WEBHOOK_ID must be a webhook UUID, not a URL.')
        return ORIGIN + '/webhook/' + legacy_id + '/video-batch/' + batch_id
    return STATUS_BASE + '?' + urllib.parse.urlencode({'id': batch_id})


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request(batch_id=None, body=None):
    env = config()
    url = BASE if batch_id is None else status_url(batch_id, env)
    token = env.get('STUDIO_TOKEN', '')
    if len(token) < 16:
        raise ClientError('Run setup_env.py first.')
    req = urllib.request.Request(
        url,
        data=json.dumps(body, ensure_ascii=False).encode() if body is not None else None,
        headers={'Content-Type': 'application/json', 'X-Studio-Token': token},
    )
    # Do not inherit external proxies or follow redirects carrying a local token.
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    try:
        with op.open(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        detail = f'HTTP {e.code}: ' + e.read(1200).decode(errors='replace')
        if e.code == 404 and batch_id is not None:
            detail += ('\nCheck node 04 Production URL and publish the workflow. '
                       'Old workflow? Run manage.py configure-status with the copied Production URL. '
                       'Inspect the SAME batch with supervisor.py; do not resubmit.')
        raise ClientError(detail) from None
    except (OSError, ValueError):
        raise ClientError('Cannot reach published n8n webhook; check Docker and workflow. '
                          'Check status with the SAME batch ID before resubmission.') from None


def load_input(path):
    p = Path(path)
    if not p.is_file() or p.stat().st_size > 2 * 1024 * 1024:
        raise ClientError('Input missing or exceeds 2 MB.')
    raw = p.read_text(encoding='utf-8-sig')
    data = ([x.strip() for x in raw.splitlines() if x.strip() and not x.lstrip().startswith('#')]
            if p.suffix.lower() == '.txt' else json.loads(raw))
    b = {'items': data} if isinstance(data, list) else data
    if not isinstance(b, dict) or not isinstance(b.get('items'), list) or not b['items']:
        raise ClientError('Expected JSON batch, array or TXT list with at least one product.')
    return b
