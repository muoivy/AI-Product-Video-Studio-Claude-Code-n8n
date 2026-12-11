"""Independent, local-first project model. No web product acquisition."""
from __future__ import annotations
import json, uuid, os, sqlite3, hashlib, re, math, shutil
from pathlib import Path
from datetime import datetime, timezone
from contextlib import contextmanager
from pydantic import BaseModel, Field, ConfigDict, model_validator
from typing import Literal

VERSION='0.7.0'
ROOT=Path(__file__).resolve().parent
DATA=Path(os.environ.get('PVS_DATA_DIR', ROOT/'data')).resolve(); DATA.mkdir(parents=True,exist_ok=True)
FILES=DATA/'assets'; FILES.mkdir(exist_ok=True)
DB=DATA/'hybrid.sqlite3'
TEMPLATES={
 'hero':('01 · Sản phẩm chủ đạo','Ảnh lớn, tiêu đề và dòng mô tả.'),
 'hook':('02 · Hook mở đầu','Câu mở đầu nổi bật, ảnh xuất hiện nhanh.'),
 'features':('03 · Đặc điểm','Ảnh đầu tiên và danh sách đặc điểm đã duyệt.'),
 'detail':('04 · Cận cảnh','Ảnh lớn, chuyển động zoom nhẹ, chú thích.'),
 'angles':('05 · Nhiều góc nhìn','Luân phiên ảnh thật theo thời gian.'),
 'dimensions':('06 · Kích thước','Ảnh đầu tiên và thông số người dùng nhập; không tự đo.'),
 'comparison':('07 · So sánh','Hai ảnh thật đặt cạnh nhau, mô tả do người dùng nhập.'),
 'benefits':('08 · Lợi ích','Các thẻ nội dung do người dùng xác nhận.'),
 'lifestyle':('09 · Bộ sưu tập lifestyle','Bố cục lưới ảnh bối cảnh có sẵn.'),
 'variants':('10 · Biến thể','Lưới ảnh biến thể với nhãn do người dùng nhập.'),
 'package':('11 · Thành phần','Ảnh thành phần và danh sách nội dung trong hộp.'),
 'cta':('12 · Kết thúc / CTA','Ảnh sản phẩm, câu kết và nút CTA đồ họa.')}
THEMES={'sand':{'bg':'#f4f0e8','ink':'#1e302f','card':'#ffffff','muted':'#526561','accent':'#216b60','on':'#ffffff'},'ink':{'bg':'#16242d','ink':'#f7f4e9','card':'#2b414b','muted':'#cad8db','accent':'#dfb67c','on':'#16242d'},'clean':{'bg':'#eff4f8','ink':'#18324a','card':'#ffffff','muted':'#465f76','accent':'#215bb4','on':'#ffffff'}}

def uid(): return uuid.uuid4().hex

def now(): return datetime.now(timezone.utc).isoformat(timespec='seconds')
def dumps(v): return json.dumps(v,ensure_ascii=False,separators=(',',':'))
def digest(v): return hashlib.sha256(dumps(v).encode()).hexdigest()

class Model(BaseModel): model_config=ConfigDict(extra='forbid')
class Scene(Model):
    id:str=Field(default_factory=uid,pattern=r'^[a-zA-Z0-9_-]{1,80}$')
    title:str=Field(default='Cảnh mới',max_length=120)
    source:Literal['local','clip']='local'
    template:Literal['hero','hook','features','detail','angles','dimensions','comparison','benefits','lifestyle','variants','package','cta']='hero'
    images:list[str]=Field(default_factory=list,max_length=8)
    headline:str=Field(default='',max_length=160)
    detail:str=Field(default='',max_length=360)
    narration:str=Field(default='',max_length=700)
    duration:float=Field(default=5,ge=1,le=30,allow_inf_nan=False)
    motion:Literal['push','pan','still']='push'
    clip_id:str|None=None
    trim:float=Field(default=0,ge=0,le=600,allow_inf_nan=False)
    speed:float=Field(default=1,ge=.5,le=2,allow_inf_nan=False)
    audio:Literal['none','tts','file','native']='none'
    voice_id:str|None=None
    voice:Literal['en-us','en-gb','en-us+f3','en-us+m3','vi']='en-us'
    words_per_minute:int=Field(default=165,ge=100,le=240)
    volume:float=Field(default=1,ge=0,le=2,allow_inf_nan=False)
    ai_prompt:str=Field(default='',max_length=2500)
    @model_validator(mode='after')
    def validate_scene(self):
        if len(set(self.images))!=len(self.images): raise ValueError('Ảnh bị trùng trong cảnh.')
        if self.audio=='native' and self.source!='clip': raise ValueError('Âm thanh gốc chỉ dành cho cảnh video.')
        return self

class Project(Model):
    title:str=Field(default='',max_length=300)
    description:str=Field(default='',max_length=20000)
    features:str=Field(default='',max_length=3000)
    ratio:Literal['9:16','16:9','1:1']='9:16'
    resolution:Literal['720p','1080p']='720p'
    fps:Literal[24,30]=24
    theme:Literal['sand','ink','clean']='sand'
    scenes:list[Scene]=Field(default_factory=list,max_length=30)
    music_id:str|None=None
    music_volume:float=Field(default=.12,ge=0,le=1,allow_inf_nan=False)
    master_volume:float=Field(default=1,ge=0,le=1.5,allow_inf_nan=False)
    ducking:bool=True
    @model_validator(mode='after')
    def validate_project(self):
        if len({s.id for s in self.scenes})!=len(self.scenes): raise ValueError('Mã cảnh bị trùng.')
        if sum(s.duration for s in self.scenes)>180: raise ValueError('Tổng timeline tối đa 180 giây.')
        return self

@contextmanager
def conn():
    c=sqlite3.connect(DB,timeout=30); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON')
    try:
        yield c; c.commit()
    except Exception:
        c.rollback(); raise
    finally: c.close()

def initialize():
    with conn() as c:
        c.executescript('''CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, doc TEXT NOT NULL, updated TEXT NOT NULL, rev INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE IF NOT EXISTS assets(id TEXT PRIMARY KEY, pid TEXT NOT NULL REFERENCES projects(id), kind TEXT NOT NULL, name TEXT NOT NULL, path TEXT NOT NULL, meta TEXT NOT NULL, sha TEXT NOT NULL, created TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS assets_pid ON assets(pid);
        CREATE TABLE IF NOT EXISTS renders(id TEXT PRIMARY KEY, pid TEXT NOT NULL REFERENCES projects(id), snapshot TEXT NOT NULL, mode TEXT NOT NULL, state TEXT NOT NULL, progress INTEGER NOT NULL, message TEXT NOT NULL, result TEXT NOT NULL, created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS ai_jobs(id TEXT PRIMARY KEY, pid TEXT NOT NULL REFERENCES projects(id), quote TEXT NOT NULL, fingerprint TEXT NOT NULL, state TEXT NOT NULL, remote TEXT NOT NULL, message TEXT NOT NULL, asset_id TEXT, created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS migrated(source TEXT NOT NULL, legacy_id TEXT NOT NULL, pid TEXT NOT NULL, PRIMARY KEY(source,legacy_id));''')
        c.execute("UPDATE renders SET state='error',message='Render bị gián đoạn. Có thể tạo bản render mới.' WHERE state IN ('queued','running')")
        c.execute("UPDATE ai_jobs SET state='uncertain',message='Chưa biết yêu cầu đã được gửi chưa. Kiểm tra dashboard fal.ai; không tự gửi lại.' WHERE state='submitting'")

def create_project(doc=None):
    p=Project.model_validate(doc or {}); id=uid()
    with conn() as c:c.execute('INSERT INTO projects(id,doc,updated) VALUES(?,?,?)',(id,dumps(p.model_dump()),now()))
    return id

def get_project(c,pid):
    r=c.execute('SELECT * FROM projects WHERE id=?',(pid,)).fetchone()
    if not r: raise ValueError('Không tìm thấy dự án.')
    return r,Project.model_validate_json(r['doc'])

def get_assets(c,pid):
    return {r['id']:{'id':r['id'],'kind':r['kind'],'name':r['name'],'path':r['path'],'meta':json.loads(r['meta']),'sha':r['sha'],'created':r['created']} for r in c.execute('SELECT * FROM assets WHERE pid=? ORDER BY created,rowid',(pid,))}

def public_asset(a):return {k:v for k,v in a.items() if k not in ('path','sha')}|{'url':'/api/assets/'+a['id']}

def local_path(a):
    p=(FILES/a['path']).resolve()
    if not p.is_relative_to(FILES.resolve()) or not p.is_file():raise ValueError('File tài nguyên không tồn tại hoặc không hợp lệ.')
    return p

def validate_refs(p,assets):
    def require(id,kind):
        if id and (id not in assets or assets[id]['kind']!=kind):raise ValueError('Tài nguyên không thuộc dự án hoặc sai định dạng.')
    require(p.music_id,'audio')
    for s in p.scenes:
        for id in s.images:
            if not id:raise ValueError('Mã ảnh không hợp lệ.')
            require(id,'image')
        require(s.clip_id,'video'); require(s.voice_id,'audio')

def public_project(c,pid):
    r,p=get_project(c,pid); return {'id':pid,'rev':r['rev'],'updated':r['updated'],'doc':p.model_dump(),'assets':[public_asset(a) for a in get_assets(c,pid).values()]}

def save_project(pid,doc,rev):
    p=Project.model_validate(doc)
    with conn() as c:
        c.execute('BEGIN IMMEDIATE'); r,_=get_project(c,pid)
        if rev!=r['rev']: raise ValueError('Dự án đã thay đổi ở tab khác. Tải lại trước khi lưu.')
        validate_refs(p,get_assets(c,pid)); c.execute('UPDATE projects SET doc=?,rev=rev+1,updated=? WHERE id=?',(dumps(p.model_dump()),now(),pid));return public_project(c,pid)

def store_asset(pid,kind,name,src,meta,ext,dedup=True):
    """Immutable asset, caller owns temporary src. Never overwrite an old render input."""
    h=hashlib.sha256()
    with open(src,'rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    sha=h.hexdigest()
    with conn() as c:
        c.execute('BEGIN IMMEDIATE');get_project(c,pid)
        if dedup:
            for a in get_assets(c,pid).values():
                if a['sha']==sha and a['kind']==kind and a['meta'].get('voice_signature')==meta.get('voice_signature'):
                    try:local_path(a); return public_asset(a)
                    except ValueError:pass
        id=uid(); rel=Path('products')/pid/(id+ext); p=FILES/rel; p.parent.mkdir(parents=True,exist_ok=True)
        try:
            shutil.copyfile(src,p); c.execute('INSERT INTO assets VALUES(?,?,?,?,?,?,?,?)',(id,pid,kind,Path(name.replace('\\','/')).name[:180],rel.as_posix(),dumps(meta),sha,now()))
        except Exception:p.unlink(missing_ok=True);raise
        return public_asset(get_assets(c,pid)[id])

def voice_signature(s):return digest([s.narration.strip(),s.voice,s.words_per_minute])

def scene_frames(s,fps):return max(1,round(s.duration*fps))

def draft(p,assets,duration=15,style='local'):
    if not p.title.strip():raise ValueError('Nhập tên sản phẩm trước.')
    ids=[a['id'] for a in assets.values() if a['kind']=='image']
    if not ids:raise ValueError('Tải ít nhất một ảnh sản phẩm.')
    # Only approved features; do not infer claims or invent specs from a title.
    features=[x.strip(' -\t•') for x in p.features.splitlines() if x.strip(' -\t•')][:4]
    short=p.title.strip()[:120]; detail='\n'.join(x[:90] for x in features)[:360]
    timings={8:[3,3,2],15:[5,6,4],30:[5,7,7,6,5],45:[8,9,10,10,8]}[duration]
    patterns=['hook','features' if features else 'angles','cta'] if len(timings)==3 else ['hook','hero','features' if features else 'angles','detail','cta']
    out=[]
    for i,(t,d) in enumerate(zip(patterns,timings)):
        first=i==0; last=i==len(timings)-1
        imgs=ids[:min(4,len(ids))] if t in ('angles','features') else [ids[i%len(ids)]]
        s=Scene(title='Mở đầu' if first else 'Kết thúc' if last else 'Chi tiết '+str(i),template=t,duration=d,images=imgs,headline=short if first or t=='hero' else 'Explore the details' if not last else 'Take a closer look',detail=detail if t=='features' else 'Shop now' if last else '',narration='Take a closer look.' if first else 'Explore the details.' if not last else 'Find out more.',audio='none')
        if style=='hybrid' and first:
            s.source='clip';s.images=ids[:3];s.ai_prompt='Authentic UGC presenter showing the exact referenced product. Start with the product visible. Natural daylight, brisk gestures, realistic hands. Preserve the original design, color and proportions. No invented claims, logos or features.'
        out.append(s.model_dump())
    return out
