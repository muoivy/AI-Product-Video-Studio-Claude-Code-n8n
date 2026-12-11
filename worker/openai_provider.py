"""OpenAI REST adapter. No tools, auto-retries, or remote URL image fetching."""
from __future__ import annotations
import json, os, re, base64, io, subprocess, tempfile
from pathlib import Path
import httpx
from PIL import Image, ImageOps
from pydantic import ValidationError

MODEL = 'gpt-6-luna'
TRANSCRIBE_MODEL = 'gpt-transcribe'
class OpenAIError(ValueError): pass

def key():
    k = os.getenv('OPENAI_API_KEY', '').strip()
    if not k: raise OpenAIError('OPENAI_API_KEY not configured.')
    return k

def schema_strict(model):
    """Remove constraints not needed by API; enforce complete Pydantic schema locally."""
    def clean(v):
        if isinstance(v,list): return [clean(x) for x in v]
        if not isinstance(v,dict): return v
        out={k:clean(x) for k,x in v.items() if k not in ('title','default','minLength','maxLength','minimum','maximum','minItems','maxItems','pattern')}
        if out.get('type')=='object':
            out['required']=list(out.get('properties',{}));out['additionalProperties']=False
        return out
    return clean(model.model_json_schema())

def image_content(path):
    with Image.open(path) as im:
        im=ImageOps.exif_transpose(im).convert('RGB');im.thumbnail((896,896))
        b=io.BytesIO();im.save(b,'JPEG',quality=87)
    return {'type':'input_image','image_url':'data:image/jpeg;base64,'+base64.b64encode(b.getvalue()).decode(),'detail':'high'}

def call(instruction,data,paths,schema):
    content=[{'type':'input_text','text':json.dumps(data,ensure_ascii=False)}]
    content.extend(image_content(p) for p in paths)
    body={'model':MODEL,'store':False,'reasoning':{'effort':'low'},'max_output_tokens':4096,
          'input':[{'role':'developer','content':instruction},{'role':'user','content':content}],
          'text':{'format':{'type':'json_schema','name':schema.__name__,'strict':True,'schema':schema_strict(schema)}}}
    try:
        with httpx.Client(timeout=httpx.Timeout(120,connect=15),follow_redirects=False,trust_env=False) as client:
            r=client.post('https://api.openai.com/v1/responses',headers={'Authorization':'Bearer '+key()},json=body)
        if not r.is_success: raise OpenAIError(f'OpenAI HTTP {r.status_code}; inspect model, key, quota. No automatic retry.')
        obj=r.json()
        if obj.get('status')!='completed':raise OpenAIError('Incomplete OpenAI response.')
        chunks=[]
        for item in obj.get('output',[]):
            if item.get('type')!='message':continue
            for c in item.get('content',[]):
                if c.get('type')=='refusal':raise OpenAIError('OpenAI refused the request.')
                if c.get('type')=='output_text':chunks.append(c['text'])
        if not chunks:raise OpenAIError('Missing structured output.')
        return schema.model_validate_json(''.join(chunks)).model_dump(),obj.get('usage',{})
    except OpenAIError:raise
    except (httpx.HTTPError,ValidationError,KeyError,ValueError,TypeError) as e:
        raise OpenAIError('OpenAI network or schema error; no automatic retry.') from None

def ffmpeg(args):
    subprocess.run(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-y',*args],check=True,timeout=90,capture_output=True)

def frames(video,folder,duration=15.0,actor_seconds=0):
    """Sample throughout clip, including near the AI segment's end."""
    if not 0<duration<=16: raise OpenAIError('Unexpected video duration for QC.')
    times=[.2,duration*.35,duration*.65,max(.2,duration-.15)]
    if actor_seconds>0:times += [actor_seconds*.4,actor_seconds*.8,max(.2,actor_seconds-.2)]
    paths=[]
    for i,t in enumerate(sorted(set(round(min(x,duration-.1),2) for x in times))):
        p=Path(folder)/f'frame_{i:02}.jpg'
        ffmpeg(['-ss',str(t),'-i',str(video),'-frames:v','1','-vf','scale=640:640:force_original_aspect_ratio=decrease',str(p)])
        if not p.exists(): raise OpenAIError('Cannot extract video QC frame.')
        paths.append(p)
    return paths

def transcribe(video):
    """Send actual audio to transcription endpoint, no prompt that could bias transcript."""
    with tempfile.TemporaryDirectory(prefix='pvs-audio-') as tmp:
        p=Path(tmp)/'audio.wav'
        ffmpeg(['-i',str(video),'-vn','-t','15.2','-ac','1','-ar','16000','-c:a','pcm_s16le',str(p)])
        try:
            with p.open('rb') as f, httpx.Client(timeout=httpx.Timeout(120,connect=15),follow_redirects=False,trust_env=False) as c:
                r=c.post('https://api.openai.com/v1/audio/transcriptions',headers={'Authorization':'Bearer '+key()},data={'model':TRANSCRIBE_MODEL,'language':'en','response_format':'json'},files={'file':('audio.wav',f,'audio/wav')})
            if not r.is_success:raise OpenAIError(f'Transcription HTTP {r.status_code}; no automatic retry.')
            text=r.json().get('text')
            if not isinstance(text,str):raise OpenAIError('Missing transcript.')
            return text[:2000],r.json().get('usage',{})
        except OpenAIError:raise
        except (httpx.HTTPError,ValueError,TypeError):raise OpenAIError('Transcription failed; no automatic retry.') from None

def normalize_words(text):return re.findall(r"[a-z0-9]+(?:'[a-z]+)?",text.lower().replace('\u2019',"'"))
