"""New provider and supervisor tests; network mocked, real FFmpeg for media paths."""
from pathlib import Path
import json, os, subprocess, sys, shutil, sqlite3
from unittest.mock import Mock
import httpx, pytest
from test_worker import app,director,client,headers,enqueue,batch,runstep,due,allsteps,plan,enable,renderer,fal_api,ROOT
import openai_provider as oa
sys.path.insert(0,str(ROOT))
import supervisor, pricing

def use_openai(monkeypatch):
    monkeypatch.setenv('AI_PROVIDER','openai');monkeypatch.setenv('OPENAI_API_KEY','test-not-real-openai-key')
    monkeypatch.setenv('ENABLE_LLM','true');monkeypatch.setenv('ENABLE_PAID_MEDIA','true');monkeypatch.setenv('FAL_KEY','test-not-real-fal-key')

def fake_http(monkeypatch,handler):
    real=httpx.Client
    monkeypatch.setattr(oa.httpx,'Client',lambda **kwargs:real(transport=httpx.MockTransport(handler),**kwargs))

def response(request,value):
    return httpx.Response(200,json={'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':json.dumps(value)}]}],'usage':{'input_tokens':1000,'output_tokens':300}},request=request)

def test_schema_strict():
    s=oa.schema_strict(director.Plan)
    assert s['additionalProperties'] is False and set(s['required'])==set(s['properties'])
    assert s['$defs']['Feature']['additionalProperties'] is False
    assert 'maxLength' not in s['properties']['script']

def test_openai_real_payload_mocked_response(monkeypatch):
    use_openai(monkeypatch);calls=[]
    def handler(r):
        calls.append(r);b=json.loads(r.content)
        assert str(r.url)=='https://api.openai.com/v1/responses'
        assert b['model']=='gpt-6-luna' and b['store'] is False and b['text']['format']['strict'] is True
        assert 'tools' not in b and b['input'][0]['role']=='developer'
        assert b['input'][1]['content'][1]['image_url'].startswith('data:image/jpeg;base64,')
        return response(r,plan())
    fake_http(monkeypatch,handler)
    p,u=director.analyze({'title':'Wallet','verified_features':[]},[app.INBOX/'wallet'/x for x in ['closed.png','inside.png','outside.png']],4)
    assert p['hero_index']==1 and u['input_tokens']==1000 and len(calls)==1

@pytest.mark.parametrize('failure',['refusal','incomplete','bad_schema','http429'])
def test_openai_fails_closed(monkeypatch,failure):
    use_openai(monkeypatch);calls=[]
    def handler(r):
        calls.append(r)
        if failure=='http429':return httpx.Response(429,request=r,json={'error':{'message':'SECRET'}})
        if failure=='bad_schema':return response(r,{'invalid':True})
        return httpx.Response(200,request=r,json={'status':'incomplete' if failure=='incomplete' else 'completed','output':[{'type':'message','content':[{'type':'refusal','refusal':'No'}]}]})
    fake_http(monkeypatch,handler)
    with pytest.raises(oa.OpenAIError) as err:oa.call('Review',{},[],director.Review)
    assert len(calls)==1 and 'SECRET' not in str(err.value)

def test_missing_selected_provider_key(monkeypatch):
    monkeypatch.setenv('AI_PROVIDER','openai');monkeypatch.setenv('ENABLE_LLM','true');monkeypatch.delenv('OPENAI_API_KEY',raising=False);monkeypatch.setenv('GEMINI_API_KEY','test')
    assert client.post('/batches',json=batch('local_ai',.1),headers=headers).status_code==400

def test_provider_snapshot_change_blocks_spend(monkeypatch):
    use_openai(monkeypatch);r=enqueue(batch('hybrid',1));jid=r['jobs'][0]['job_id'];runstep(jid,'collect')
    monkeypatch.setenv('AI_PROVIDER','gemini');m=Mock();monkeypatch.setattr(director,'analyze',m)
    j=runstep(jid,'analyze');assert j['status']=='needs_review' and j['reserved_estimate_usd']==0;m.assert_not_called()

def test_quote_matches_ledger_reservations():
    assert pricing.quote('hybrid',4,5)['reserved_estimate_total']==1.51
    assert pricing.quote('hybrid',8,5,fallback=True)['reserved_estimate_total']==2.61
    assert pricing.quote('local_ai',4,2)['reserved_estimate_total']==.08
    assert pricing.quote('offline',8,2)['reserved_estimate_total']==0

def test_supervisor_readonly():
    r=enqueue(batch());bid=r['batch_id'];info=supervisor.inspect_batch(bid,app.DB)
    assert info['statuses']=={'queued':1} and info['reserved_estimate_usd']==0
    assert any(b['batch_id']==bid for b in supervisor.list_batches(100,app.DB))
    c=supervisor.connection(app.DB)
    try:
        with pytest.raises(sqlite3.OperationalError):c.execute("UPDATE batches SET budget=999")
    finally:c.close()

def test_cli_rejects_unauthorized_ai():
    p=subprocess.run([sys.executable,str(ROOT/'submit.py'),str(ROOT/'examples'/'wallet.json'),'--mode','hybrid','--budget','1'],capture_output=True,text=True,timeout=10)
    assert p.returncode==1 and 'explicit' in p.stderr and 'Cannot reach' not in p.stderr

def test_openai_hybrid_actual_backend_mocked_providers(monkeypatch,tmp_path):
    use_openai(monkeypatch);calls=[];paid=[]
    def handler(r):
        calls.append(r)
        if r.url.path=='/v1/audio/transcriptions':
            assert b'audio.wav' in r.content and b'gpt-transcribe' in r.content
            return httpx.Response(200,json={'text':plan()['script']},request=r)
        b=json.loads(r.content)
        if b['text']['format']['name']=='Plan':return response(r,plan())
        text=json.loads(b['input'][1]['content'][0]['text'])
        if text.get('sampled_video_frames'):
            assert text['frame_count']>=4 and text['transcript']==plan()['script']
        return response(r,{'pass_check':True,'confidence':.95,'issues':[]})
    fake_http(monkeypatch,handler)
    monkeypatch.setattr(fal_api,'submit',lambda endpoint,body,key:paid.append((endpoint,body)) or {'request_id':endpoint})
    monkeypatch.setattr(fal_api,'result',lambda remote,key:{'images':[{'url':'image'}]} if remote['request_id']==fal_api.IMAGE_MODEL else {'video':{'url':'video'}})
    clip=tmp_path/'clip.mp4'
    subprocess.run(['ffmpeg','-loglevel','error','-y','-loop','1','-i',str(app.INBOX/'wallet'/'inside.png'),'-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-t','4','-vf','scale=360:640:force_original_aspect_ratio=decrease,pad=360:640:(ow-iw)/2:(oh-ih)/2','-r','24','-c:v','libx264','-threads','2','-pix_fmt','yuv420p','-c:a','aac',str(clip)],check=True,timeout=60)
    monkeypatch.setattr(fal_api,'download',lambda u,p:shutil.copyfile(clip if u=='video' else app.INBOX/'wallet'/'inside.png',p))
    r=enqueue(batch('hybrid',1));j=allsteps(r['batch_id'])['jobs'][0]
    assert j['status']=='completed',j
    assert j['reserved_estimate_usd']==.302 and j['qa']['review_method']=='sampled_frames_and_transcript'
    assert len(calls)==4 and len(paid)==2 and paid[1][1]['auto_fix'] is False
    assert (app.jobdir(j['job_id'])/'transcript.json').is_file()
    assert abs(renderer.probe(app.DATA/j['output'])['duration']-15)<.16

def test_transcript_mismatch_rejects_even_positive_vision(monkeypatch,tmp_path):
    use_openai(monkeypatch);ref=app.INBOX/'wallet'/'inside.png'
    monkeypatch.setattr(oa,'frames',lambda *a,**kw:[ref]*4)
    monkeypatch.setattr(oa,'call',lambda *a,**kw:({'pass_check':True,'confidence':.99,'issues':[]},{}))
    p=plan();p['_qc_transcript']='This is a completely different script.'
    review,_=director.review({'title':'Wallet'},p,[ref],generated=ref,video=tmp_path/'dummy.mp4')
    assert not review['pass_check'] and review['issues']
