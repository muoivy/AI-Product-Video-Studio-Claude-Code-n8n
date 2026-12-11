"""Batch worker for n8n. Each request executes at most one durable stage.
Single process by design. n8n owns scheduling; SQLite owns job state and estimates.
"""
from __future__ import annotations
import os,json,time,re,hashlib,sqlite3,threading,shutil,uuid,hmac,io
from contextlib import contextmanager
from pathlib import Path
from typing import Literal
from pydantic import BaseModel,Field,ConfigDict,model_validator
from fastapi import FastAPI,HTTPException,Header
from PIL import Image,ImageOps
import sources,director,fal_api
from studio import DATA,FILES,Project,Scene
import renderer

APP=FastAPI(title='AI Product Video Studio — n8n worker',version='1.1.0')
DB=DATA/'batch.sqlite3'; INBOX=DATA/'inbox'; INBOX.mkdir(exist_ok=True)
LOCK=threading.Lock()
from pricing import RATE, CATALOG_DATE
STAGES=['collect','analyze','image_submit','image_poll','image_qa','video_submit','video_poll','render','final_qa']
TERMINAL={'completed','completed_local','demo_complete','needs_review','failed','budget_blocked'}

def flag(k):return os.getenv(k,'false').lower()=='true'
def token_check(token):
    secret=os.getenv('STUDIO_TOKEN','')
    if len(secret)<16 or not token or not hmac.compare_digest(secret,token):raise HTTPException(401,'Missing or invalid X-Studio-Token.')
def micro(n):return round(n*1_000_000)
def dump(d):return json.dumps(d,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def digest(d):return hashlib.sha256(dump(d).encode()).hexdigest()
def save_json(p,v):
    tmp=p.with_suffix(p.suffix+'.tmp');tmp.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(p)
@contextmanager
def conn():
    c=sqlite3.connect(DB,timeout=30);c.row_factory=sqlite3.Row;c.execute('PRAGMA foreign_keys=ON');c.execute('PRAGMA busy_timeout=30000')
    try:yield c;c.commit()
    except Exception:c.rollback();raise
    finally:c.close()

def init():
    with conn() as c:
        c.executescript('''CREATE TABLE IF NOT EXISTS batches(id TEXT PRIMARY KEY, request_hash TEXT NOT NULL, config TEXT NOT NULL, budget INTEGER NOT NULL, created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,batch TEXT NOT NULL REFERENCES batches(id),position INTEGER NOT NULL,stage TEXT NOT NULL,status TEXT NOT NULL,doc TEXT NOT NULL,message TEXT NOT NULL,updated REAL NOT NULL,due REAL NOT NULL);
        CREATE INDEX IF NOT EXISTS jobs_due ON jobs(status,due,updated);
        CREATE TABLE IF NOT EXISTS ledger(id INTEGER PRIMARY KEY AUTOINCREMENT,job TEXT NOT NULL REFERENCES jobs(id),stage TEXT NOT NULL,amount INTEGER NOT NULL,created REAL NOT NULL,UNIQUE(job,stage));''')
        # An interrupted submission may have been billed. Never automatically repeat it.
        c.execute("UPDATE jobs SET status='needs_review',message='Worker restarted during a stage. Inspect stored assets/provider dashboard before any new paid batch.' WHERE status='running'")
init()

class Strict(BaseModel):model_config=ConfigDict(extra='forbid')
class Item(Strict):
    product_id:str|None=Field(default=None,max_length=120)
    url:str|None=Field(default=None,max_length=2048)
    title:str|None=Field(default=None,max_length=300)
    description:str=Field(default='',max_length=12000)
    images:list[str]=Field(default_factory=list,max_length=12)
    verified_features:list[str]=Field(default_factory=list,max_length=12)
    @model_validator(mode='after')
    def validate_item(self):
        if self.url:
            self.url=sources.checked_url(self.url)
            kind,ident=sources.identity(self.url)
            if kind=='url' or not ident:raise ValueError('Use a product URL from Amazon US, Walmart US or Etsy.')
        if not self.url and (not self.title or not self.images):raise ValueError('JSON product requires title and images, or a marketplace URL.')
        if self.title and not self.title.strip():raise ValueError('Empty title.')
        if self.images and any(not isinstance(x,str) or not 1<=len(x)<=2048 for x in self.images):raise ValueError('Invalid image reference.')
        if any(not x.strip() or len(x)>300 for x in self.verified_features):raise ValueError('Invalid verified feature.')
        return self
class Batch(Strict):
    batch_id:str=Field(pattern=r'^[A-Za-z0-9_-]{1,80}$')
    mode:Literal['offline','local_ai','hybrid']='offline'
    budget_usd:float=Field(default=0,ge=0,le=10000,allow_inf_nan=False)
    rights_confirmed:bool=False
    ai_seconds:Literal[4,6,8]=8
    fallback_local:bool=True
    items:list[Item|str]=Field(min_length=1,max_length=100)

class Step(Strict):job_id:str=Field(pattern=r'^[0-9a-f]{32}$')

def row_job(c,jid):
    r=c.execute('SELECT * FROM jobs WHERE id=?',(jid,)).fetchone()
    if not r:raise HTTPException(404,'Job not found')
    return r

def estimate(c,*,batch=None,job=None):
    query='SELECT COALESCE(SUM(l.amount),0) FROM ledger l JOIN jobs j ON l.job=j.id';args=()
    if batch:query+=' WHERE j.batch=?';args=(batch,)
    if job:query+=' WHERE j.id=?';args=(job,)
    return c.execute(query,args).fetchone()[0]

class BudgetError(ValueError):pass

def reserve(job,stage,amount):
    with conn() as c:
        c.execute('BEGIN IMMEDIATE');r=row_job(c,job)
        b=c.execute('SELECT budget FROM batches WHERE id=?',(r['batch'],)).fetchone()[0]
        if r['status']!='running':raise BudgetError('Job not running.')
        if c.execute('SELECT 1 FROM ledger WHERE job=? AND stage=?',(job,stage)).fetchone():raise BudgetError('Stage already reserved; no duplicate API request.')
        if estimate(c,batch=r['batch'])+amount>b:raise BudgetError('Batch estimate budget exhausted.')
        # Persistent installation-wide ceiling, never reset automatically.
        cap=micro(float(os.getenv('TOTAL_ESTIMATE_CAP_USD','10')))
        if estimate(c)+amount>cap:raise BudgetError('Installation estimate ceiling exhausted.')
        c.execute('INSERT INTO ledger(job,stage,amount,created) VALUES(?,?,?,?)',(job,stage,amount,time.time()))

def jobdir(jid):
    p=FILES/'products'/jid;p.mkdir(parents=True,exist_ok=True);return p

def public_job(c,r):
    d=json.loads(r['doc']);p=d.get('product',{})
    return {'job_id':r['id'],'position':r['position'],'stage':r['stage'],'status':r['status'],'message':r['message'],'title':p.get('title') or d['input'].get('title') or d['input'].get('url'),'reserved_estimate_usd':estimate(c,job=r['id'])/1e6,'production':d.get('production'),'fallback_reason':d.get('fallback_reason'),'output':f'assets/products/{r["id"]}/output/video.mp4' if d.get('output') and r['status'] in ('completed','completed_local','demo_complete') else None,'candidate_output':f'assets/products/{r["id"]}/output/video.mp4' if d.get('output') and r['status'] not in ('completed','completed_local','demo_complete') else None,'qa':d.get('final_qa'),'remote_request_ids':{k:d[k].get('request_id') for k in ('image_remote','video_remote') if isinstance(d.get(k),dict)}}

def public_batch(bid):
    with conn() as c:
        b=c.execute('SELECT * FROM batches WHERE id=?',(bid,)).fetchone()
        if not b:raise HTTPException(404,'Batch not found')
        jobs=[public_job(c,r) for r in c.execute('SELECT * FROM jobs WHERE batch=? ORDER BY position',(bid,))]
        return {'batch_id':bid,'mode':json.loads(b['config'])['mode'],'ai_snapshot':json.loads(b['config']).get('ai_snapshot'),'budget_usd':b['budget']/1e6,'reserved_estimate_usd':estimate(c,batch=bid)/1e6,'done':all(j['status'] in TERMINAL for j in jobs),'jobs':jobs}

@APP.get('/health')
def health():return {'ok':True,'llm_enabled':flag('ENABLE_LLM'),'gemini_configured':bool(os.getenv('GEMINI_API_KEY')),'paid_media_enabled':flag('ENABLE_PAID_MEDIA'),'fal_configured':bool(os.getenv('FAL_KEY')),'model':director.current_model(),'ai_provider':director.provider(),'openai_configured':bool(os.getenv('OPENAI_API_KEY')),'image_model':fal_api.IMAGE_MODEL,'video_model':fal_api.VIDEO_MODEL,'ffmpeg':bool(shutil.which('ffmpeg'))}

@APP.post('/batches')
def enqueue(batch:Batch,x_studio_token:str|None=Header(default=None)):
    token_check(x_studio_token)
    if not batch.rights_confirmed:raise HTTPException(400,'Confirm that product assets may be used in advertising and sent to configured AI providers.')
    if len(batch.items)>int(os.getenv('MAX_BATCH_PRODUCTS','10')):raise HTTPException(400,'Batch exceeds configured pilot limit.')
    try:items=[Item(url=x) if isinstance(x,str) else x for x in batch.items]
    except ValueError as e:raise HTTPException(422,'Invalid marketplace product URL.') from e
    normalized=[]; seen=set()
    for item in items:
        obj=item.model_dump();kind,ident=sources.identity(item.url) if item.url else ('','')
        key=('source',kind,ident) if ident else ('id',item.product_id) if item.product_id else ('doc',digest(obj))
        if key in seen:continue
        seen.add(key);normalized.append(obj)
    config=batch.model_dump(exclude={'items','batch_id'});hash_=digest({'config':config,'items':normalized});bid=batch.batch_id
    config['ai_snapshot']=director.snapshot() if batch.mode!='offline' else None
    config['catalog_date']=CATALOG_DATE
    with conn() as c:
        c.execute('BEGIN IMMEDIATE');old=c.execute('SELECT request_hash FROM batches WHERE id=?',(bid,)).fetchone()
        if old:
            if old[0]!=hash_:raise HTTPException(409,'batch_id already used with different input; use a new ID only for intentional reruns.')
        else:
            if batch.mode!='offline' and (not flag('ENABLE_LLM') or not director.configured()):raise HTTPException(400,'Enable and configure the selected AI provider first.')
            if batch.mode=='hybrid' and (not flag('ENABLE_PAID_MEDIA') or not os.getenv('FAL_KEY')):raise HTTPException(400,'Paid generation is disabled or FAL_KEY missing.')
            if batch.mode!='offline' and batch.budget_usd<.04:raise HTTPException(400,'Provide a nonzero estimate budget for AI stages.')
            now=time.time();c.execute('INSERT INTO batches VALUES(?,?,?,?,?)',(bid,hash_,dump(config),micro(batch.budget_usd),now))
            for i,obj in enumerate(normalized):
                jid=uuid.uuid4().hex;d={'input':obj,'config':config,'usage':{},'history':[]}
                c.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?)',(jid,bid,i,'collect','queued',dump(d),'Waiting',now,now))
    return public_batch(bid)

@APP.get('/batches/{bid}')
def get_batch(bid:str,x_studio_token:str|None=Header(default=None)):
    token_check(x_studio_token);return public_batch(bid)

@APP.get('/next')
def next_job():
    # Worker private Docker network only. Not published to host.
    with conn() as c:
        r=c.execute("SELECT id,stage FROM jobs WHERE status='queued' AND due<=? ORDER BY updated,position LIMIT 1",(time.time(),)).fetchone()
        return {'has_job':bool(r),'job_id':r['id'] if r else None,'stage':r['stage'] if r else None}


def original_paths(jid,d):return [jobdir(jid)/x for x in d['originals']]

def get_image(ref,from_url):
    if ref.startswith(('http://','https://')):
        # Honor source robots rules for externally fetched assets too.
        sources.check_robots(ref)
        _,raw,_,_=sources.fetch_public(ref,limit=15*1024*1024,accept='image/*',timeout=25)
        return raw
    if from_url:raise ValueError('Marketplace image must have a public URL.')
    p=(INBOX/ref).resolve()
    if not p.is_relative_to(INBOX.resolve()) or not p.is_file() or p.stat().st_size>15*1024*1024:raise ValueError('Image file missing, outside inbox or too large.')
    return p.read_bytes()

def normalize_image(raw,target):
    with Image.open(io.BytesIO(raw)) as im:
        if im.width*im.height>40_000_000 or min(im.size)<120:raise ValueError('Invalid image dimensions.')
        im.verify()
    with Image.open(io.BytesIO(raw)) as im:
        im=ImageOps.exif_transpose(im).convert('RGBA');im.thumbnail((2200,2200));bg=Image.new('RGBA',im.size,'white');bg.alpha_composite(im);bg.convert('RGB').save(target,'JPEG',quality=93)

def collect(jid,d):
    inp=d['input'];base=jobdir(jid); source=None
    # A complete structured record is authoritative. URL here is provenance only.
    if inp.get('title') and inp.get('images'):
        prod={'title':sources.clean(inp['title'],300),'description':sources.clean(inp['description'],12000),'verified_features':inp['verified_features'],'source_url':inp.get('url'),'product_id':inp.get('product_id'),'source_method':'user_json'};refs=inp['images'];from_url=False
    else:
        source=sources.discover('url',inp['url']);prod={'title':source['title'],'description':(source['description']+'\n'+'\n'.join(source['features']))[:12000],'verified_features':inp['verified_features'],'source_url':source['url'],'product_id':source['identifier'],'source_method':source['parser']};refs=source['images'];from_url=True
    if not prod['title']:raise ValueError('No reliable product title.')
    seen=set();names=[];errors=[];(base/'original').mkdir(exist_ok=True)
    for ref in refs[:12]:
        if len(names)>=3:break
        try:
            raw=get_image(ref,from_url);sha=hashlib.sha256(raw).hexdigest()
            if sha in seen:continue
            name=f'original/image_{len(names)+1:02}.jpg';normalize_image(raw,base/name)
            # Preserve byte-exact source alongside the normalized render copy.
            rawname=f'original/source_{len(names)+1:02}.bin';(base/rawname).write_bytes(raw)
            seen.add(sha);names.append(name)
        except Exception as e:errors.append(type(e).__name__+': '+str(e)[:200])
    if not names:raise ValueError('No usable product images. Source may be blocked; use authorized JSON with image files. '+('; '.join(errors[:2])))
    d.update(product=prod,originals=names,source=source,source_warnings=errors)
    save_json(base/'product.json',prod|{'originals':names,'warnings':errors,'source':source});return 'analyze','Collected product and source images.',0

def offline_plan(d):
    p=d['product'];n=len(d['originals'])
    return {'category':'Not AI analyzed','audience':'Not AI analyzed','concept':'Product Showcase','product_identity':p['title'],'features':[],'hook':'A closer look','script':'Take a closer look at the product.','image_prompt':'Not generated in offline mode.','motion_prompt':'Not generated in offline mode.','hero_index':1,'detail_index':min(n,2),'use_actor':False}

def ai_call(jid,d,stage,fn):
    if not flag('ENABLE_LLM'):raise ValueError('LLM disabled.')
    if d['config'].get('ai_snapshot')!=director.snapshot():raise ValueError('AI provider/model changed or missing snapshot. Stop; do not silently switch.')
    reserve(jid,stage,RATE.get(stage,RATE['analysis']));val,usage=fn();d['usage'][stage]=usage;return val

def analyze(jid,d):
    c=d['config'];p=d['product'];paths=original_paths(jid,d)
    if c['mode']=='offline':plan=offline_plan(d)
    else:plan=ai_call(jid,d,'analysis',lambda:director.analyze(p,paths,c['ai_seconds']))
    d['plan']=plan;save_json(jobdir(jid)/'script.json',plan)
    d['production']='local'
    if c['mode']=='hybrid' and plan['use_actor']:
        # Preflight complete planned path, including 3 Gemini reserves. Still reserve per call.
        with conn() as db:
            r=row_job(db,jid);b=db.execute('SELECT budget FROM batches WHERE id=?',(r['batch'],)).fetchone()[0];remaining=min(b-estimate(db,batch=r['batch']),micro(float(os.getenv('TOTAL_ESTIMATE_CAP_USD','10')))-estimate(db))
        need=RATE['image']+c['ai_seconds']*RATE['video_second']+RATE['image_qa']+RATE['final_qa']+(RATE['transcription'] if director.provider()=='openai' else 0)
        if remaining<need:
            if not c['fallback_local']:raise BudgetError('Insufficient budget for complete hybrid path.')
            d['fallback_reason']='Insufficient remaining estimate for hybrid path.';return 'render','Local fallback: insufficient budget.',0
        d['production']='hybrid';return 'image_submit','AI plan ready; actor-first selected.',0
    return 'render','Plan ready; rendering from source images.',0

def check_paid(d=None):
    if d is not None and d['config'].get('ai_snapshot')!=director.snapshot():raise ValueError('AI provider/model changed; stop before generation.')
    k=os.getenv('FAL_KEY','').strip()
    if not flag('ENABLE_PAID_MEDIA') or not k:raise ValueError('Paid media disabled or missing FAL_KEY.')
    return k

def image_submit(jid,d):
    k=check_paid(d);plan=d['plan']
    body={'prompt':plan['image_prompt']+' Use source images as strict product references. Preserve exact geometry, component layout, color, text, scale. Adult synthetic spokesperson, no customer testimonial. Do not invent product features. One portrait image.','image_urls':[fal_api.encode_image(p) for p in original_paths(jid,d)],'aspect_ratio':'9:16','num_images':1,'limit_generations':True,'output_format':'jpeg'}
    reserve(jid,'image',RATE['image']);d['image_remote']=fal_api.submit(fal_api.IMAGE_MODEL,body,k);d['image_started']=time.time();return 'image_poll','Actor image request submitted.',15

def image_poll(jid,d):
    if time.time()-d['image_started']>1800:raise ValueError('Image job timed out; inspect existing provider request, do not resubmit.')
    v=fal_api.result(d['image_remote'],check_paid())
    if v is None:return 'image_poll','Waiting for image result.',15
    if len(v.get('images',[]))!=1:raise ValueError('Unexpected image output count.')
    base=jobdir(jid);raw=base/'actor_download.tmp';fal_api.download(v['images'][0]['url'],raw)
    try:
        if raw.stat().st_size>15*1024*1024:raise ValueError('Generated image too large.')
        normalize_image(raw.read_bytes(),base/'actor.jpg')
    finally:raw.unlink(missing_ok=True)
    d['actor']='actor.jpg';return 'image_qa','Actor image downloaded.',0

def passed(r):return r['pass_check'] and r['confidence']>=.85 and not r['issues']
def fallback(d,reason):
    if not d['config']['fallback_local']:raise ValueError(reason)
    d['production']='local';d['fallback_reason']=reason;return 'render',reason,0

def image_qa(jid,d):
    r=ai_call(jid,d,'image_qa',lambda:director.review(d['product'],d['plan'],original_paths(jid,d),generated=jobdir(jid)/d['actor']))
    d['image_qa']=r;save_json(jobdir(jid)/'image_qa.json',r)
    if not passed(r):return fallback(d,'Actor image failed fidelity QC; source-photo video instead.')
    return 'video_submit','Actor image passed automated QC.',0

def video_submit(jid,d):
    k=check_paid(d);p=d['plan'];seconds=d['config']['ai_seconds'];path=jobdir(jid)/d['actor']
    body={'prompt':p['motion_prompt']+' Use the starting image exactly. Single continuous shot, stable product orientation, minimal natural motion. Preserve face and product geometry, no new objects or compartments. Speak exactly in natural American English: '+json.dumps(p['script'])+'. Begin speaking immediately, finish before clip ends. No music, no added captions.','image_url':fal_api.encode_image(path),'aspect_ratio':'9:16','duration':f'{seconds}s','resolution':'720p','generate_audio':True,'auto_fix':False}
    reserve(jid,'video',seconds*RATE['video_second']);d['video_remote']=fal_api.submit(fal_api.VIDEO_MODEL,body,k);d['video_started']=time.time();return 'video_poll','Video request submitted.',20

def video_poll(jid,d):
    if time.time()-d['video_started']>3600:raise ValueError('Video job timed out; inspect existing provider request, do not resubmit.')
    v=fal_api.result(d['video_remote'],check_paid())
    if v is None:return 'video_poll','Waiting for video result.',20
    base=jobdir(jid);path=base/'actor_clip.mp4';fal_api.download(v['video']['url'],path);m=renderer.probe(path)
    if not m['video_codec'] or not m['audio_codec'] or m['video_duration']<d['config']['ai_seconds']-.25:return fallback(d,'Generated clip has missing audio or invalid duration; source-photo video instead.')
    d['clip']='actor_clip.mp4';d['clip_meta']=m;return 'render','Video downloaded and probed.',0

def render(jid,d):
    base=jobdir(jid);p=d['plan'];prod=d['product'];images=original_paths(jid,d);assets={}
    for i,path in enumerate(images,1):assets[str(i)]={'path':path.relative_to(FILES).as_posix(),'kind':'image','meta':{}}
    display_title=prod['title'] if d['config']['mode']=='offline' else p['product_identity']
    hero=str(p['hero_index']);detail=str(p['detail_index']);features='\n'.join(f['text'] for f in p['features'])
    # Use source images for details. Native clip only in hybrid; no invented TTS or lip-sync.
    scenes=[]
    if d['production']=='hybrid':
        path=base/d['clip'];meta=d['clip_meta'];assets['clip']={'path':path.relative_to(FILES).as_posix(),'kind':'video','meta':meta}
        length=min(d['config']['ai_seconds'],int(meta['video_duration']*24+1e-6)/24)
        scenes.append(Scene(title='Presenter',source='clip',clip_id='clip',duration=length,audio='native',narration=p['script']))
    else:
        length=5;scenes.append(Scene(title='Hook',template='hook',images=[hero],headline=p['hook'],detail=display_title[:140],duration=length,motion='push'))
    scenes.append(Scene(title='Product details',template='features' if features else 'angles',images=[detail] if features else [str(i) for i in range(1,len(images)+1)],headline='Product details',detail=features,duration=round(12-length,6),motion='push'))
    # Sort source image ids deterministically; preserve original reference order.
    scenes[-1].images=sorted(scenes[-1].images,key=int)
    scenes.append(Scene(title='Closing',template='cta',images=[hero],headline=display_title[:120],detail='Explore the details',duration=3))
    project=Project(title=prod['title'],description=prod['description'],scenes=scenes,ratio='9:16',resolution='720p',fps=24,theme='clean')
    out=base/'output';out.mkdir(exist_ok=True)
    # Preserve rejected candidate separately when replacing with local fallback.
    if (out/'video.mp4').exists():
        rejected=base/'rejected';rejected.mkdir(exist_ok=True)
        for name in ('video.mp4','captions.srt'):
            if (out/name).exists():shutil.copyfile(out/name,rejected/name)
    meta=renderer.render(project,assets,'final',out,lambda *_:None)
    save_json(base/'timeline.json',project.model_dump());d['output']={'path':'output/video.mp4','metadata':meta};return 'final_qa','Rendered 15-second vertical MP4.',0

def final_qa(jid,d):
    path=jobdir(jid)/'output/video.mp4';m=renderer.probe(path)
    if abs(m['duration']-15)>.16 or (m['width'],m['height'])!=(720,1280) or m['video_codec']!='h264' or m['audio_codec']!='aac':raise ValueError('Technical QC failed.')
    if d['config']['mode']=='offline':
        d['final_qa']={'technical_pass':True,'ai_review':'not performed'};return 'demo_complete','Offline test rendered; no AI quality approval.',0
    stage='final_qa_local' if d.get('fallback_reason') else 'final_qa'
    plan=dict(d['plan'])
    if director.provider()=='openai' and d['production']=='hybrid':
        plan['_qc_transcript']=ai_call(jid,d,'transcription',lambda:director.openai_provider.transcribe(path))
        plan['_qc_actor_seconds']=d['config']['ai_seconds'];d['transcript']=plan['_qc_transcript']
        save_json(jobdir(jid)/'transcript.json',{'expected':plan['script'],'actual':d['transcript']})
    r=ai_call(jid,d,stage,lambda:director.review(d['product'],plan,original_paths(jid,d),generated=(jobdir(jid)/d['actor'] if d['production']=='hybrid' else None),video=path))
    d['final_qa']=r|{'technical_pass':True,'review_method':'sampled_frames_and_transcript' if director.provider()=='openai' and d['production']=='hybrid' else ('sampled_frames' if director.provider()=='openai' else 'gemini_media_review'),'human_review':False};save_json(jobdir(jid)/'final_qa.json',d['final_qa'])
    if not passed(r):
        if d['production']=='hybrid' and d['config']['fallback_local']:return fallback(d,'Final AI QC rejected hybrid; rebuilding from original photos.')
        return 'needs_review','Final AI QC did not pass; not approved for use.',0
    return ('completed' if d['production']=='hybrid' else 'completed_local'),'Automated QC passed; no human approval implied.',0

HANDLERS={s:globals()[s] for s in STAGES}
@APP.post('/step/{stage}')
def step(stage:str,body:Step):
    if stage not in HANDLERS:raise HTTPException(400,'Invalid stage.')
    if not LOCK.acquire(blocking=False):return {'busy':True,'message':'Single worker busy; next schedule tick will continue.'}
    jid=body.job_id
    try:
        with conn() as c:
            c.execute('BEGIN IMMEDIATE');r=row_job(c,jid)
            if r['status']!='queued' or r['stage']!=stage or r['due']>time.time():return {'ignored':True,'message':'Stale stage request.'}
            d=json.loads(r['doc']);c.execute("UPDATE jobs SET status='running',updated=? WHERE id=?",(time.time(),jid))
        try:
            new,msg,delay=HANDLERS[stage](jid,d);status=new if new in TERMINAL else 'queued'
        except BudgetError as e:new=stage;status='budget_blocked';msg=str(e);delay=0
        except Exception as e:
            new=stage;status='needs_review' if stage!='collect' else 'failed';msg=type(e).__name__+': '+str(e)[:550];delay=0
        d['history'].append({'stage':stage,'status':status,'message':msg,'at':time.time()})
        now=time.time()
        with conn() as c:
            c.execute('UPDATE jobs SET stage=?,status=?,doc=?,message=?,updated=?,due=? WHERE id=?',(new,status,dump(d),msg,now,now+delay,jid))
            pub=public_job(c,row_job(c,jid));spent=estimate(c,job=jid)/1e6
        # Do not confuse reserved estimates with provider invoices.
        save_json(jobdir(jid)/'manifest.json',{'job':pub,'reserved_estimate_usd':spent,'data':d,'billing_note':'Estimate ledger only. Provider billing may differ; no automatic paid retries.'})
        return pub
    finally:LOCK.release()
