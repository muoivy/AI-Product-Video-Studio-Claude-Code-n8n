"""Deployment-only regression tests; no Docker daemon or external APIs needed."""
import json
import sys
from pathlib import Path
from unittest.mock import Mock
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import client
import manage
import setup_env

LEGACY = '01234567-89ab-cdef-0123-456789abcdef'


def test_new_static_status_route_matches_workflow():
    wf = json.loads((ROOT/'workflows/product-video-batch.json').read_text(encoding='utf-8'))
    n = {x['name'][:2]: x for x in wf['nodes'] if x['name'][:2].isdigit()}
    assert wf['active'] is False and len(wf['nodes']) == 19
    assert n['01']['parameters']['path'] == 'video-batch'
    assert n['04']['parameters']['httpMethod'] == 'GET'
    assert n['04']['parameters']['path'] == 'video-batch-status'
    assert '$json.query.id' in n['05']['parameters']['url']
    assert client.status_url('wallet-offline-001', {}) == 'http://127.0.0.1:5678/webhook/video-batch-status?id=wallet-offline-001'


def test_existing_workflow_can_use_legacy_id():
    url = f'http://localhost:5678/webhook/{LEGACY}/video-batch/:id'
    assert manage.parse_status_reference(url) == LEGACY
    assert client.status_url('b_1', {'STUDIO_STATUS_WEBHOOK_ID':LEGACY}) == f'http://127.0.0.1:5678/webhook/{LEGACY}/video-batch/b_1'
    assert manage.parse_status_reference('http://localhost:5678/webhook/video-batch-status') == ''
    assert manage.parse_status_reference('static') == ''


@pytest.mark.parametrize('bad', ['https://example.com/webhook/video-batch-status','http://localhost.evil:5678/webhook/video-batch-status','http://localhost:5678/webhook-test/video-batch-status','http://localhost:5679/webhook/video-batch-status','http://localhost:5678/webhook/video-batch-status?token=x','http://a@localhost:5678/webhook/video-batch-status'])
def test_unsafe_status_url_rejected(bad):
    with pytest.raises(manage.SetupError):
        manage.parse_status_reference(bad)


@pytest.mark.parametrize('bid,env',[('../secrets',{}),('x/y',{}),('valid',{'STUDIO_STATUS_WEBHOOK_ID':'https://evil.example/'}),('valid',{'STUDIO_STATUS_WEBHOOK_ID':'../'})])
def test_status_url_path_validation(bid,env):
    with pytest.raises(client.ClientError):
        client.status_url(bid,env)


def test_setup_env_is_idempotent_and_disabled(tmp_path):
    (tmp_path/'.env.example').write_bytes((ROOT/'.env.example').read_bytes())
    assert setup_env.initialize(tmp_path)
    p=tmp_path/'.env'; before=p.read_bytes()
    assert b'ENABLE_LLM=false' in before and b'ENABLE_PAID_MEDIA=false' in before
    assert b'STUDIO_STATUS_WEBHOOK_ID=\n' in before
    assert len(next(line for line in before.splitlines() if line.startswith(b'STUDIO_TOKEN=')).split(b'=',1)[1])==48
    assert not setup_env.initialize(tmp_path) and p.read_bytes()==before


def test_configure_status_preserves_secret_and_settings(tmp_path):
    p=tmp_path/'.env';p.write_text('STUDIO_TOKEN=private\n# retain\nENABLE_LLM=false\nSTUDIO_STATUS_WEBHOOK_ID=old\nSTUDIO_STATUS_WEBHOOK_ID=duplicate\n')
    manage.set_env_value('STUDIO_STATUS_WEBHOOK_ID',LEGACY,tmp_path)
    assert p.read_text() == f'STUDIO_TOKEN=private\n# retain\nENABLE_LLM=false\nSTUDIO_STATUS_WEBHOOK_ID={LEGACY}\n'
    with pytest.raises(manage.SetupError):manage.set_env_value('STUDIO_TOKEN','replacement',tmp_path)


def test_paid_start_guard(monkeypatch):
    monkeypatch.delenv('ENABLE_LLM',raising=False);monkeypatch.delenv('ENABLE_PAID_MEDIA',raising=False)
    manage.guard_start({})
    with pytest.raises(manage.SetupError):manage.guard_start({'ENABLE_LLM':'true'})
    monkeypatch.setenv('ENABLE_PAID_MEDIA','true')
    with pytest.raises(manage.SetupError):manage.guard_start({'ENABLE_PAID_MEDIA':'false'})


def test_cli_request_keeps_token_local(monkeypatch):
    monkeypatch.setattr(client,'config',lambda:{'STUDIO_TOKEN':'local-test-token-012345'})
    opener=Mock(); opener.open.side_effect=lambda *a,**k:__import__('io').StringIO('{"done":true}')
    monkeypatch.setattr(client.urllib.request,'build_opener',lambda *args:opener)
    assert client.request(batch_id='demo')['done']
    req=opener.open.call_args.args[0]
    assert req.full_url=='http://127.0.0.1:5678/webhook/video-batch-status?id=demo'
    assert req.get_method()=='GET' and req.get_header('X-studio-token')=='local-test-token-012345'
    client.request(body={'items':[]}); assert opener.open.call_args.args[0].full_url==client.BASE
    assert opener.open.call_args.args[0].get_method()=='POST'


def test_offline_runner_requires_real_terminal_output(monkeypatch,tmp_path):
    monkeypatch.setattr(manage,'ROOT',tmp_path)
    (tmp_path/'examples').mkdir();(tmp_path/'examples'/'wallet.json').write_bytes((ROOT/'examples'/'wallet.json').read_bytes())
    output='assets/products/demo/output/video.mp4'; p=tmp_path/'data'/output;p.parent.mkdir(parents=True);p.write_bytes(b'fixture')
    result={'done':True,'mode':'offline','reserved_estimate_usd':0,'jobs':[{'status':'demo_complete','qa':{'technical_pass':True},'output':output}]}
    r=Mock(return_value=result);monkeypatch.setattr(client,'request',r)
    manage.offline_test('demo',0)
    assert r.call_args.kwargs['body']['mode']=='offline' and r.call_args.kwargs['body']['budget_usd']==0
    result['jobs'][0]['status']='failed'
    with pytest.raises(manage.SetupError):manage.offline_test('demo',0)
    result['jobs'][0]['status']='demo_complete';p.unlink()
    with pytest.raises(manage.SetupError):manage.offline_test('demo',0)


def test_n8n_pin_uses_running_image(monkeypatch,tmp_path):
    ref='docker.n8n.io/n8nio/n8n@sha256:'+'a'*64
    (tmp_path/'.env').write_text('N8N_IMAGE=docker.n8n.io/n8nio/n8n:latest\n')
    monkeypatch.setattr(manage,'ROOT',tmp_path);monkeypatch.setattr(manage,'docker_ready',lambda:None)
    monkeypatch.setattr(manage,'compose',Mock(side_effect=['container-id','2.x.test']))
    monkeypatch.setattr(manage,'run',Mock(side_effect=['sha256:image',json.dumps([ref])]))
    setter=Mock();monkeypatch.setattr(manage,'set_env_value',setter)
    manage.pin_n8n();setter.assert_called_once_with('N8N_IMAGE',ref)
