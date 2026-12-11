"""Original Pillow + FFmpeg renderer. A single frame function drives preview and export."""
from __future__ import annotations
import os, math, json, shutil, subprocess, tempfile, sys
from functools import lru_cache
from pathlib import Path
from PIL import Image, ImageOps, ImageFont, ImageDraw
from studio import Project, Scene, THEMES, local_path, voice_signature, scene_frames
Image.MAX_IMAGE_PIXELS=40_000_000

class RenderError(ValueError):pass

def run(args,timeout=300):
    try:
        p=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False)
    except FileNotFoundError:raise RenderError('Cần cài FFmpeg / FFprobe / eSpeak trước.') from None
    except subprocess.TimeoutExpired:raise RenderError('Xử lý quá thời gian cho phép.') from None
    if p.returncode:raise RenderError('Xử lý media thất bại: '+p.stderr.decode(errors='replace')[-900:])
    return p.stdout

def ff(args,timeout=300):return run(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-y','-filter_threads','2','-filter_complex_threads','2',*map(str,args)],timeout)

def probe(path):
    try: d=json.loads(run(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(path)],30))
    except (ValueError,KeyError) as e:raise RenderError('Không đọc được thông số media.') from e
    v=next((s for s in d['streams'] if s['codec_type']=='video' and not s.get('disposition',{}).get('attached_pic')),None); a=next((s for s in d['streams'] if s['codec_type']=='audio'),None)
    def dur(s):
        try:
            z=float((s or {}).get('duration') or d['format']['duration']);return z if math.isfinite(z) and z>0 else 0
        except (ValueError,KeyError,TypeError):return 0
    length=dur(d.get('format')); vl=dur(v) if v else 0; al=dur(a) if a else 0
    if not length: length=max(vl,al)
    return {'duration':round(length,4),'video_duration':round(vl,4),'audio_duration':round(al,4),'width':int(v.get('width',0)) if v else 0,'height':int(v.get('height',0)) if v else 0,'video_codec':v.get('codec_name') if v else None,'audio_codec':a.get('codec_name') if a else None,'fps':v.get('avg_frame_rate') if v else None}

def tts_program(): return shutil.which('espeak-ng') or shutil.which('espeak')

def synthesize(s:Scene,path:Path):
    exe=tts_program()
    if not exe:raise RenderError('Chưa cài eSpeak NG. Có thể tải lên file giọng đọc thay thế.')
    if not s.narration.strip():raise RenderError('Chưa nhập lời thoại.')
    # stdin is UTF-8, no shell; only allowlisted voice names and pace.
    try:p=subprocess.run([exe,'-v',s.voice,'-s',str(s.words_per_minute),'-w',str(path),'--stdin'],input=s.narration.encode('utf-8'),capture_output=True,timeout=45)
    except subprocess.TimeoutExpired:raise RenderError('Tạo giọng đọc quá thời gian.') from None
    if p.returncode or not path.is_file():raise RenderError('eSpeak không tạo được lời thoại. Kiểm tra giọng đã cài.')
    m=probe(path);m['voice_signature']=voice_signature(s);m['voice_engine']='espeak';return m

def dimensions(p,mode='final'):
    n=360 if mode=='preview' else (720 if p.resolution=='720p' else 1080)
    long=round(n*16/9/2)*2
    return (n,long) if p.ratio=='9:16' else (long,n) if p.ratio=='16:9' else (n,n)

@lru_cache(maxsize=80)
def font(size,bold=False):
    override=os.environ.get('PVS_FONT_BOLD' if bold else 'PVS_FONT')
    win=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'
    candidates=[override, str(win/('arialbd.ttf' if bold else 'arial.ttf')), 'DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf', '/usr/share/fonts/truetype/dejavu/'+('DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf'), '/usr/share/fonts/truetype/liberation2/'+('LiberationSans-Bold.ttf' if bold else 'LiberationSans-Regular.ttf')]
    for path in candidates:
        if path:
            try:return ImageFont.truetype(path,max(10,size))
            except OSError:pass
    return ImageFont.load_default(size=max(10,size))

def wrap(text,f,maxwidth):
    lines=[]
    for paragraph in text.splitlines() or ['']:
        line=''
        for word in paragraph.split():
            # Split long tokens to prevent overflow.
            while f.getlength(word)>maxwidth and len(word)>1:
                i=1
                while i<len(word) and f.getlength(word[:i+1])<=maxwidth:i+=1
                if line:lines.append(line);line=''
                lines.append(word[:i]);word=word[i:]
            cand=(line+' '+word).strip()
            if line and f.getlength(cand)>maxwidth:lines.append(line);line=word
            else:line=cand
        if line:lines.append(line)
    return lines

def text_block(draw,box,text,fill,initial,bold=False,maxlines=5,align='left'):
    if not text:return
    x,y,w,h=map(int,box)
    for size in range(max(12,int(initial)),11,-1):
        f=font(size,bold); lines=wrap(text,f,w); lh=int(size*1.24)
        if len(lines)<=maxlines and len(lines)*lh<=h:break
    else:f=font(12,bold);lines=wrap(text,f,w);lh=15
    count=max(1,min(maxlines,h//max(1,lh)))
    if len(lines)>count:
        lines=lines[:count];line=lines[-1]
        while line and f.getlength(line+'…')>w:line=line[:-1]
        lines[-1]=line.rstrip()+'…'
    for i,line in enumerate(lines):
        xx=x+(w-f.getlength(line))/2 if align=='center' else x
        draw.text((xx,y+i*lh),line,font=f,fill=fill,anchor='lt')

class Frames:
    def __init__(self,p,s,assets,w,h,index=0):
        self.p,self.s,self.w,self.h,self.index=p,s,w,h,index
        self.theme=THEMES[p.theme];self.unit=min(w,h); self.images=[]
        for id in s.images:
            with Image.open(local_path(assets[id])) as src:
                im=ImageOps.exif_transpose(src).convert('RGBA');im.thumbnail((max(w,h)*2,max(w,h)*2));self.images.append(im.copy())
        self.base=Image.new('RGB',(w,h),self.theme['bg']); self.draw_base()
    def draw_base(self):
        w,h,u=self.w,self.h,self.unit;t=self.theme; d=ImageDraw.Draw(self.base);pad=int(u*.055)
        d.rectangle((0,0,w,int(u*.012)),fill=t['accent'])
        # no fabricated shop name or logo
        text_block(d,(pad,int(u*.047),w-2*pad,int(u*.052)), 'PRODUCT SHOWCASE',t['muted'],u*.029,True,1)
        d.line((pad,h-int(u*.074),w-pad,h-int(u*.074)),fill=t['muted'],width=max(1,int(u*.001)))
        text_block(d,(pad,h-int(u*.06),w-2*pad,int(u*.042)),f'{self.index+1:02d} / PRODUCT DETAILS',t['muted'],u*.022,False,1)
    def photo(self,im,out,box,t,anim=True):
        x,y,w,h=map(int,box);d=ImageDraw.Draw(out);r=max(4,int(self.unit*.024));d.rounded_rectangle((x,y,x+w,y+h),radius=r,fill=self.theme['card'])
        margin=int(self.unit*.025);bw,bh=max(1,w-2*margin),max(1,h-2*margin)
        scale=min(bw/im.width,bh/im.height)
        # Motion stays inside safe area; no stretching / cut-off by default.
        if self.s.motion=='push' and anim:scale*=.91+.09*(.5-.5*math.cos(math.pi*t))
        elif self.s.motion=='pan' and anim:scale*=.91
        nw,nh=max(1,round(im.width*scale)),max(1,round(im.height*scale))
        resized=im.resize((nw,nh),Image.Resampling.BILINEAR)
        xx=x+(w-nw)//2;yy=y+(h-nh)//2
        if self.s.motion=='pan' and anim:xx+=int((bw-nw)*.44*(2*t-1))
        out.paste(resized,(xx,yy),resized)
    def frame(self,t):
        t=min(1,max(0,t));out=self.base.copy();d=ImageDraw.Draw(out);w,h,u=self.w,self.h,self.unit;th=self.theme;s=self.s;pad=int(u*.055);gap=int(u*.028)
        top=int(u*.115); bottom=h-int(u*.1); available=bottom-top; wide=w>h*1.2
        header=int(u*(.19 if wide else .21)); body_y=top+header; body_h=bottom-body_y
        headline=s.headline or self.p.title; detail=s.detail; tpl=s.template
        # Visual hierarchy varies by template, but uses the same renderer for preview/export.
        if tpl=='hook':header=int(u*.29 if not wide else u*.19);body_y=top+header;body_h=bottom-body_y
        if tpl=='detail':header=int(u*.15);body_y=top+header;body_h=bottom-body_y
        if tpl=='cta':header=int(u*.19);body_y=top+header;body_h=bottom-body_y
        title_size=u*(.083 if tpl=='hook' else .066 if tpl in ('hero','cta') else .055)
        offset=round((1-min(1,t*10))*u*.022)
        text_block(d,(pad,top+offset,w-2*pad,header-gap-offset),headline,th['ink'],title_size,True,3)
        imgs=self.images
        if not imgs:return out
        if tpl in ('features','benefits','dimensions','package'):
            if wide:
                photo=(pad,body_y,int((w-2*pad-gap)*.52),body_h)
                rx=photo[0]+photo[2]+gap; ry=body_y;rw=w-pad-rx;rh=body_h
            else:
                ph=int(body_h*.54);photo=(pad,body_y,w-2*pad,ph);rx=pad;ry=body_y+ph+gap;rw=w-2*pad;rh=bottom-ry
            self.photo(imgs[0],out,photo,t);d=ImageDraw.Draw(out)
            lines=[v.strip(' -•') for v in detail.splitlines() if v.strip(' -•')][:5]
            if not lines:lines=['']
            slot=max(1,(rh-gap*(len(lines)-1))//len(lines))
            for i,line in enumerate(lines):
                yy=ry+i*(slot+gap);reveal=min(1,max(0,t*6-i*.55));
                if reveal<=0 and i>0:continue
                yy+=round((1-reveal)*min(gap,slot*.12));d.rounded_rectangle((rx,yy,rx+rw,yy+slot),radius=max(4,int(u*.02)),fill=th['card'])
                if line:
                    bullet=int(u*.036);d.ellipse((rx+gap,yy+gap,rx+gap+bullet,yy+gap+bullet),fill=th['accent']);
                    text_block(d,(rx+gap*2+bullet,yy+gap,rw-gap*3-bullet,max(15,slot-gap*2)),line,th['ink'],u*.037,True,3)
        elif tpl in ('comparison','lifestyle','variants'):
            detail_h=int(u*.125) if detail else 0;bh=body_h-detail_h
            n=min(len(imgs),2 if tpl=='comparison' else 4)
            cols=2 if n>=2 else 1;rows=math.ceil(n/cols)
            cw=(w-2*pad-(cols-1)*gap)//cols;ch=(bh-(rows-1)*gap)//rows
            for i in range(n):self.photo(imgs[i],out,(pad+i%cols*(cw+gap),body_y+i//cols*(ch+gap),cw,ch),t,False)
            text_block(ImageDraw.Draw(out),(pad,body_y+bh+gap//2,w-2*pad,max(15,detail_h-gap//2)),detail,th['muted'],u*.032,False,3)
        elif tpl=='cta':
            btnh=int(u*.115); ph=body_h-btnh-gap;self.photo(imgs[0],out,(pad,body_y,w-2*pad,ph),t)
            y=body_y+ph+gap; d=ImageDraw.Draw(out); d.rounded_rectangle((pad,y,w-pad,y+btnh),radius=int(u*.025),fill=th['accent'])
            text_block(d,(pad+gap,y+int(btnh*.25),w-2*(pad+gap),int(btnh*.7)),detail or 'Explore more',th['on'],u*.048,True,1,'center')
        else:
            detail_h=int(u*.13) if detail else 0
            i=min(len(imgs)-1,int(t*len(imgs))) if tpl=='angles' else 0
            self.photo(imgs[i],out,(pad,body_y,w-2*pad,body_h-detail_h),t)
            d=ImageDraw.Draw(out)
            if tpl=='angles' and len(imgs)>1:
                for j in range(len(imgs)):
                    cx=w//2+int((j-(len(imgs)-1)/2)*u*.028);cy=body_y+body_h-detail_h-int(u*.025);r=max(2,int(u*.006));d.ellipse((cx-r,cy-r,cx+r,cy+r),fill=th['accent'] if i==j else th['muted'])
            if detail:text_block(d,(pad,body_y+body_h-detail_h+gap//2,w-2*pad,max(15,detail_h-gap//2)),detail,th['muted'],u*.037,False,3)
        return out

def validate_render(p,assets):
    if not p.title.strip():raise RenderError('Nhập tên sản phẩm.')
    if not p.scenes:raise RenderError('Timeline chưa có cảnh.')
    for i,s in enumerate(p.scenes):
        label=f'Cảnh {i+1}: '
        duration=scene_frames(s,p.fps)/p.fps
        if s.source=='local':
            if not s.images:raise RenderError(label+'Chọn ít nhất một ảnh.')
            for id in s.images:local_path(assets[id])
        else:
            if not s.clip_id:raise RenderError(label+'Chưa chọn clip. Nhập clip hoặc tạo bằng API.')
            a=assets[s.clip_id];local_path(a)
            if s.trim+duration*s.speed>a['meta'].get('video_duration',a['meta']['duration'])+.06:raise RenderError(label+'Clip ngắn hơn thời lượng sau khi cắt/tăng tốc. Giảm thời lượng hoặc tốc độ.')
            if s.audio=='native' and not a['meta'].get('audio_codec'):raise RenderError(label+'Clip không có âm thanh gốc.')
        if s.audio in ('tts','file'):
            if not s.voice_id:raise RenderError(label+'Chưa tạo hoặc chọn giọng đọc.')
            a=assets[s.voice_id];local_path(a)
            if s.audio=='tts' and a['meta'].get('voice_signature')!=voice_signature(s):raise RenderError(label+'Lời thoại / giọng / tốc độ đã thay đổi. Tạo lại giọng đọc.')
            if a['meta'].get('audio_duration',a['meta']['duration'])>duration+.035:raise RenderError(label+'Giọng đọc dài hơn cảnh. Bấm Khớp thời lượng hoặc sửa lời thoại.')
    if p.music_id:local_path(assets[p.music_id])
    return sum(scene_frames(s,p.fps) for s in p.scenes)/p.fps

def render_local(p,s,assets,w,h,index,dest,progress):
    frames=scene_frames(s,p.fps); painter=Frames(p,s,assets,w,h,index)
    args=['ffmpeg','-nostdin','-loglevel','error','-y','-f','rawvideo','-pixel_format','rgb24','-video_size',f'{w}x{h}','-framerate',str(p.fps),'-i','pipe:0','-an','-c:v','libx264','-preset','veryfast','-crf','19','-pix_fmt','yuv420p','-threads','2',str(dest)]
    # stderr to file avoids pipe deadlock, always terminate child on failure.
    with tempfile.TemporaryFile() as err:
        child=subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=err)
        try:
            for f in range(frames):
                child.stdin.write(painter.frame(f/max(1,frames-1)).tobytes())
                if f%max(1,p.fps//2)==0:progress(f/frames)
            child.stdin.close();code=child.wait(timeout=60)
            if code:raise RenderError('FFmpeg không mã hóa được phân cảnh.')
        except Exception as e:
            child.kill();child.wait();err.seek(0);msg=err.read().decode(errors='replace')[-600:]
            if isinstance(e,RenderError):raise
            raise RenderError('Render cảnh thất bại: '+(msg or str(e))) from e
    progress(1)

def scene_audio(p,s,assets,duration,dest):
    if s.audio=='none': args=['-f','lavfi','-i','anullsrc=r=48000:cl=stereo']; af='anull'
    elif s.audio=='native':args=['-ss',str(s.trim),'-i',local_path(assets[s.clip_id])];af=f'atempo={s.speed},volume={s.volume},apad'
    else:args=['-i',local_path(assets[s.voice_id])];af=f'volume={s.volume},apad'
    ff([*args,'-map','0:a:0','-af',af,'-t',f'{duration:.8f}','-ar','48000','-ac','2','-c:a','pcm_s16le',dest])

def timestamp(seconds):
    ms=round(seconds*1000);h,ms=divmod(ms,3600000);m,ms=divmod(ms,60000);s,ms=divmod(ms,1000);return f'{h:02}:{m:02}:{s:02},{ms:03}'

def render(p,assets,mode,outdir,update):
    """Render immutable snapshot, normalize each clip, concat, then mix voice/music."""
    total=validate_render(p,assets);w,h=dimensions(p,mode);outdir.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='segments-',dir=outdir) as tmp:
        work=Path(tmp); video_names=[];audio_names=[];captions=[];t=0; n=len(p.scenes)
        for i,s in enumerate(p.scenes):
            frames=scene_frames(s,p.fps);dur=frames/p.fps;vp=work/f'v{i:02}.mp4';ap=work/f'a{i:02}.wav'
            def progress(f):update(min(88,int((i+f)*85/n)),f'Đang dựng cảnh {i+1}/{n}')
            if s.source=='local':render_local(p,s,assets,w,h,i,vp,progress)
            else:
                # Fit/pad rather than crop the product. Normalize SAR and FPS, keep duration exact.
                filt=f'setpts=(PTS-STARTPTS)/{s.speed},fps={p.fps},scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,tpad=stop_mode=clone:stop_duration=0.1'
                ff(['-ss',s.trim,'-i',local_path(assets[s.clip_id]),'-map','0:v:0','-an','-vf',filt,'-frames:v',frames,'-c:v','libx264','-crf','19','-preset','veryfast','-pix_fmt','yuv420p','-threads','2',vp]);progress(1)
            scene_audio(p,s,assets,dur,ap);video_names.append(vp.name);audio_names.append(ap.name)
            if s.narration.strip() and s.audio in ('tts','file','native'):
                capdur=dur if s.audio=='native' else min(dur,assets[s.voice_id]['meta'].get('audio_duration',dur));captions.append((t,t+capdur,s.narration.strip()))
            t+=dur
        (work/'v.txt').write_text(''.join(f"file '{name}'\n" for name in video_names));(work/'a.txt').write_text(''.join(f"file '{name}'\n" for name in audio_names));update(90,'Ghép cảnh và trộn âm thanh')
        ff(['-f','concat','-safe','1','-i',work/'v.txt','-c','copy',work/'joined.mp4'])
        ff(['-f','concat','-safe','1','-i',work/'a.txt','-c:a','pcm_s16le',work/'voice.wav'])
        args=['-i',work/'joined.mp4','-i',work/'voice.wav'];gain=p.master_volume
        if p.music_id:
            args+=['-stream_loop','-1','-i',local_path(assets[p.music_id])]
            fade=max(0,total-.5)
            bg=f'[2:a]aresample=48000,aformat=channel_layouts=stereo,atrim=duration={total},asetpts=PTS-STARTPTS,volume={p.music_volume},afade=t=in:d=0.3,afade=t=out:st={fade}:d=0.5[music]'
            if p.ducking:
                graph=bg+';[1:a]asplit=2[voice][side];[music][side]sidechaincompress=threshold=0.025:ratio=8:attack=15:release=220[bg];[voice][bg]amix=inputs=2:duration=first:normalize=0'
            else:graph=bg+';[1:a][music]amix=inputs=2:duration=first:normalize=0'
            graph+=f',volume={gain},alimiter=limit=0.95:latency=1[out]';args+=['-filter_complex',graph,'-map','0:v:0','-map','[out]']
        else:args+=['-map','0:v:0','-map','1:a:0','-af',f'volume={gain},alimiter=limit=0.95:latency=1']
        output=outdir/'video.mp4';ff([*args,'-t',f'{total:.8f}','-c:v','copy','-c:a','aac','-b:a','160k','-movflags','+faststart',output]);m=probe(output)
        if abs(m['duration']-total)>.16 or (m['width'],m['height'])!=(w,h):raise RenderError('Thông số video xuất không đúng timeline.')
        (outdir/'captions.srt').write_text('\n\n'.join(f'{i+1}\n{timestamp(a)} --> {timestamp(b)}\n{text}' for i,(a,b,text) in enumerate(captions))+'\n' if captions else '',encoding='utf-8')
        update(98,'Kiểm tra MP4')
        return m
