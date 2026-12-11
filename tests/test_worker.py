import os,sys,json,shutil,time,subprocess,uuid
from pathlib import Path
from unittest.mock import Mock
import pytest
ROOT=Path(__file__).resolve().parents[1]
# Set an isolated data directory before importing worker modules.
import tempfile
TEMP=tempfile.TemporaryDirectory(prefix='pvs-test-')
os.environ['PVS_DATA_DIR']=TEMP.name
os.environ['STUDIO_TOKEN']='test-only-secret-token-123'
os.environ['TOTAL_ESTIMATE_CAP_USD']='10'
os.environ['MAX_BATCH_PRODUCTS']='10'
os.environ['AI_PROVIDER']='gemini';os.environ['ENABLE_LLM']='false';os.environ['ENABLE_PAID_MEDIA']='false'
sys.path.insert(0,str(ROOT/'worker'))
import app,director,sources,fal_api,renderer
from fastapi.testclient import TestClient
from PIL import Image
client=TestClient(app.APP); headers={'X-Studio-Token':os.environ['STUDIO_TOKEN']}
shutil.copytree(ROOT/'data'/'inbox'/'wallet',app.INBOX/'wallet')

def batch(mode='offline',budget=0,seconds=4,**kw):
    data=json.loads((ROOT/'examples'/'wallet.json').read_text());data.update(batch_id=uuid.uuid4().hex,mode=mode,budget_usd=budget,ai_seconds=seconds);data.update(kw);return data

def enqueue(data):
    r=client.post('/batches',json=data,headers=headers);assert r.status_code==200,r.text;return r.json()
def runstep(job_id,stage):
    r=client.post('/step/'+stage,json={'job_id':job_id});assert r.status_code==200,r.text;return r.json()
def due(jid):
    with app.conn() as c:c.execute('UPDATE jobs SET due=0 WHERE id=?',(jid,))
def allsteps(bid):
    for _ in range(30):
        b=app.public_batch(bid)
        if b['done']:return b
        for j in b['jobs']:
            if j['status']=='queued':due(j['job_id']);runstep(j['job_id'],j['stage'])
    raise AssertionError('not complete')

def plan(*_,seconds=4,**__):
    return {'category':'Accessories','audience':'Adults','concept':'UGC Presentation','product_identity':'Brown vertical bifold wallet','features':[{'text':'ID window','evidence':'Visible on left','image_index':2}],'hook':'Organize your everyday carry','script':'Cards, cash and ID in one wallet.','image_prompt':'Adult male showing exact original open wallet','motion_prompt':'Hold the wallet open; speak naturally','hero_index':1,'detail_index':2,'use_actor':True}

def enable(monkeypatch):
    monkeypatch.setenv('ENABLE_LLM','true');monkeypatch.setenv('GEMINI_API_KEY','mock-key');monkeypatch.setenv('ENABLE_PAID_MEDIA','true');monkeypatch.setenv('FAL_KEY','mock-fal-key')
    monkeypatch.setattr(director,'analyze',lambda *a,**k:(plan(),{'totalTokenCount':1000}))
    monkeypatch.setattr(director,'review',lambda *a,**k:({'pass_check':True,'confidence':.95,'issues':[]},{}))

@pytest.mark.parametrize('url',['http://127.0.0.1/a','https://www.amazon.com/','https://example.com/product/1','http://169.254.169.254/x'])
def test_invalid_url(url):
    b=batch(items=[url]);assert client.post('/batches',json=b,headers=headers).status_code==422

def test_auth_and_rights():
    b=batch();assert client.post('/batches',json=b).status_code==401
    b['rights_confirmed']=False;assert client.post('/batches',json=b,headers=headers).status_code==400

def test_dedup_and_idempotency():
    b=batch();b['items']*=2;a=enqueue(b);assert len(a['jobs'])==1
    assert enqueue(b)['jobs'][0]['job_id']==a['jobs'][0]['job_id']
    b['budget_usd']=1;assert client.post('/batches',json=b,headers=headers).status_code==409
    j=a['jobs'][0];runstep(j['job_id'],'collect');assert runstep(j['job_id'],'collect')['ignored']

def test_offline_render():
    b=enqueue(batch());result=allsteps(b['batch_id']);j=result['jobs'][0];assert j['status']=='demo_complete',j
    assert result['reserved_estimate_usd']==0
    path=app.DATA/j['output'];m=renderer.probe(path);assert (m['width'],m['height'])==(720,1280) and abs(m['duration']-15)<.16
    assert j['qa']['ai_review']=='not performed'
    # Keep an actual sample for packaging in this test environment only.
    if os.getenv('DEMO_OUT'):shutil.copyfile(path,os.environ['DEMO_OUT'])

def test_hybrid_disabled():
    assert client.post('/batches',json=batch('hybrid',1),headers=headers).status_code==400

def test_source_identity_and_parse():
    url='https://www.etsy.com/listing/123456789/blue-item';raw=b'<html><head><title>Item</title><script type="application/ld+json">{"@type":"Product","url":"https://www.etsy.com/listing/123456789/blue-item","name":"Blue Item","image":"https://i.etsystatic.com/a.jpg","description":"Blue"}</script></head></html>'
    p=sources.parse_product(raw,url,url);assert p['identifier']=='123456789' and p['title']=='Blue Item'
    with pytest.raises(sources.ResearchError):sources.parse_product(raw,url,'https://www.etsy.com/listing/123456780/other')

def test_blocked_source_continues(monkeypatch):
    monkeypatch.setattr(sources,'discover',Mock(side_effect=sources.ResearchError('Source blocked')))
    b=batch();b['items'].insert(0,'https://www.amazon.com/dp/B07SVPD6PX');r=enqueue(b);j0,j1=r['jobs'];a=runstep(j0['job_id'],'collect');assert a['status']=='failed';assert runstep(j1['job_id'],'collect')['stage']=='analyze'

def test_invalid_path():
    b=batch();b['items'][0]['images']=['../../etc/passwd'];r=enqueue(b);j=runstep(r['jobs'][0]['job_id'],'collect');assert j['status']=='failed'

def test_risky_claim():
    p=plan();p['script']='This wallet is RFID certified.'
    with pytest.raises(director.DirectorError):director.validate_plan(p,{'verified_features':[]},3,4)

def test_budget_prevents_paid_calls(monkeypatch):
    enable(monkeypatch);m=Mock();monkeypatch.setattr(fal_api,'submit',m)
    r=enqueue(batch('hybrid',.04));jid=r['jobs'][0]['job_id'];runstep(jid,'collect');j=runstep(jid,'analyze');assert j['stage']=='render' and j['production']=='local';m.assert_not_called()

def test_ambiguous_submission_no_repeat(monkeypatch):
    enable(monkeypatch);m=Mock(side_effect=fal_api.AIError('Network uncertain',True));monkeypatch.setattr(fal_api,'submit',m)
    r=enqueue(batch('hybrid',1));jid=r['jobs'][0]['job_id'];runstep(jid,'collect');runstep(jid,'analyze');j=runstep(jid,'image_submit');assert j['status']=='needs_review';assert j['reserved_estimate_usd']==.060;assert runstep(jid,'image_submit')['ignored'];assert m.call_count==1

def test_image_rejection_no_video_charge(monkeypatch):
    enable(monkeypatch)
    monkeypatch.setattr(director,'review',lambda *a,**kw:({'pass_check':False,'confidence':.6,'issues':['Wrong shape']},{}))
    calls=[];monkeypatch.setattr(fal_api,'submit',lambda endpoint,body,key:calls.append(endpoint) or {'request_id':'mock'})
    monkeypatch.setattr(fal_api,'result',lambda *a:{'images':[{'url':'mock'}]});monkeypatch.setattr(fal_api,'download',lambda u,p:shutil.copyfile(app.INBOX/'wallet'/'inside.png',p))
    r=enqueue(batch('hybrid',1));jid=r['jobs'][0]['job_id']
    for stage in ('collect','analyze','image_submit','image_poll','image_qa'):
        due(jid);j=runstep(jid,stage)
    assert j['stage']=='render' and j['production']=='local';assert calls==[fal_api.IMAGE_MODEL]
    assert j['reserved_estimate_usd']==.080

def test_full_mocked_hybrid(monkeypatch,tmp_path):
    enable(monkeypatch);calls=[]
    def submit(endpoint,body,key):calls.append((endpoint,body));return {'request_id':endpoint}
    monkeypatch.setattr(fal_api,'submit',submit)
    monkeypatch.setattr(fal_api,'result',lambda remote,key:{'images':[{'url':'image'}]} if remote['request_id']==fal_api.IMAGE_MODEL else {'video':{'url':'video'}})
    clip=tmp_path/'clip.mp4'
    # Actual encoded media, but simulated provider output and simulated AI QC.
    subprocess.run(['ffmpeg','-loglevel','error','-y','-loop','1','-i',str(app.INBOX/'wallet'/'inside.png'),'-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-t','4','-vf','scale=360:640:force_original_aspect_ratio=decrease,pad=360:640:(ow-iw)/2:(oh-ih)/2','-r','24','-c:v','libx264','-threads','2','-pix_fmt','yuv420p','-c:a','aac',str(clip)],check=True,timeout=60)
    monkeypatch.setattr(fal_api,'download',lambda u,p:shutil.copyfile(clip if u=='video' else app.INBOX/'wallet'/'inside.png',p))
    r=enqueue(batch('hybrid',1));b=allsteps(r['batch_id']);j=b['jobs'][0];assert j['status']=='completed',j;assert j['reserved_estimate_usd']==.300
    assert len(calls)==2 and calls[1][1]['duration']=='4s' and calls[1][1]['auto_fix'] is False
    m=renderer.probe(app.DATA/j['output']);assert abs(m['duration']-15)<.16

def test_workflow_links():
    wf=json.loads((ROOT/'workflows'/'product-video-batch.json').read_text());names={n['name'] for n in wf['nodes']};assert len(names)==19
    for a,v in wf['connections'].items():
        assert a in names
        for outputs in v['main']:
            for o in outputs:assert o['node'] in names
    router=next(n for n in wf['nodes'] if n['type'].endswith('.switch'));assert {x['outputKey'] for x in router['parameters']['rules']['values']}==set(app.STAGES)

def test_amazon_parent_canonical():
    url='https://www.amazon.com/dp/B07SVPD6PX'
    html=b'<html><head><title>Wallet</title><link rel="canonical" href="https://www.amazon.com/dp/B000000001"></head><body><span id="productTitle">Brown Wallet</span><input id="ASIN" value="B07SVPD6PX"><img id="landingImage" src="https://m.media-amazon.com/images/I/wallet.jpg"></body></html>'
    assert sources.parse_product(html,url,url)['title']=='Brown Wallet'
    with pytest.raises(sources.ResearchError):sources.parse_product(html.replace(b'value="B07SVPD6PX"',b'value="B000000001"'),url,url)

def test_source_without_identity_evidence_rejected():
    url='https://www.etsy.com/listing/123456789/item';html=b'<html><head><script type="application/ld+json">{"@type":"Product","name":"Unknown variant","image":"https://i.etsystatic.com/a.jpg"}</script></head></html>'
    with pytest.raises(sources.ResearchError):sources.parse_product(html,url,url)

def test_failed_final_qa_does_not_export_as_approved(monkeypatch):
    enable(monkeypatch)
    monkeypatch.setattr(director,'review',lambda *a,**kw:({'pass_check':False,'confidence':.5,'issues':['Cannot verify']},{}))
    r=enqueue(batch('local_ai',.04));j=allsteps(r['batch_id'])['jobs'][0]
    assert j['status']=='needs_review' and not j['output'] and j['candidate_output']
    assert j['reserved_estimate_usd']==.04
