from __future__ import annotations
import io,base64,re
from urllib.parse import urlsplit,urljoin
import httpx
from PIL import Image,ImageOps
class AIError(ValueError):
    def __init__(self,msg,uncertain=False):super().__init__(msg);self.uncertain=uncertain

def auth_url(url):
    if not isinstance(url,str):raise AIError('Thiếu URL trạng thái.')
    u=urlsplit(url)
    if u.scheme!='https' or u.hostname!='queue.fal.run' or u.username or u.password or u.port not in (None,443):raise AIError('URL trạng thái không hợp lệ.')
    return url

def req(method,url,k,body=None,paid=False):
    url=auth_url(url)
    try:
        with httpx.Client(timeout=httpx.Timeout(75,connect=15),follow_redirects=False,trust_env=True) as client:
            r=client.request(method,url,headers={'Authorization':'Key '+k,'Accept':'application/json'},json=body)
    except httpx.HTTPError:raise AIError('Mất kết nối fal.ai. Kiểm tra dashboard trước khi tạo lại.',paid) from None
    if not 200<=r.status_code<300:
        msg={401:'API key bị từ chối.',402:'Không đủ số dư.',403:'Chưa có quyền truy cập model.',422:'Thông số hoặc ảnh bị nhà cung cấp từ chối.',429:'Đã đạt giới hạn yêu cầu.'}.get(r.status_code,'Nhà cung cấp từ chối yêu cầu.')
        raise AIError(f'HTTP {r.status_code}: {msg}',paid and (r.status_code>=500 or r.status_code in (408,409) or 300<=r.status_code<400))
    try:
        v=r.json()
        if not isinstance(v,dict):raise ValueError()
        return v
    except ValueError:raise AIError('Phản hồi API không hợp lệ.',paid) from None

def encode_image(path):
    with Image.open(path) as src:
        im=ImageOps.exif_transpose(src).convert('RGBA');bg=Image.new('RGBA',im.size,'white');bg.alpha_composite(im);im=bg.convert('RGB');im.thumbnail((1600,1600))
        b=io.BytesIO();im.save(b,'JPEG',quality=86,optimize=True);return 'data:image/jpeg;base64,'+base64.b64encode(b.getvalue()).decode()


def safe_cdn(url):
    u=urlsplit(url);h=u.hostname or ''
    if u.scheme!='https' or u.username or u.password or u.port not in (None,443) or not any(h==x or h.endswith('.'+x) for x in ('fal.media','fal.ai','googleapis.com','amazonaws.com','cloudfront.net')):raise AIError('URL CDN không được phép.')
    return url

def download(url,path):
    # Never attach credentials to media download; no local or arbitrary URL.
    try:
        with httpx.Client(timeout=httpx.Timeout(120,connect=15),follow_redirects=False) as c:
            for _ in range(4):
                with c.stream('GET',safe_cdn(url)) as r:
                    if r.is_redirect:url=urljoin(url,r.headers.get('location',''));continue
                    if r.status_code!=200:raise AIError('Không tải được clip. Thử kiểm tra lại job đã có.')
                    total=0
                    with open(path,'wb') as f:
                        for chunk in r.iter_bytes():
                            total+=len(chunk)
                            if total>250*1024*1024:raise AIError('Clip vượt 250 MB.')
                            f.write(chunk)
                    if not total:raise AIError('Clip trống.')
                    return
            raise AIError('CDN chuyển hướng quá nhiều lần.')
    except httpx.HTTPError:raise AIError('Mất kết nối tải clip. Không cần tạo lại video.') from None


IMAGE_MODEL='fal-ai/nano-banana/edit'
VIDEO_MODEL='fal-ai/veo3.1/lite/image-to-video'
def submit(endpoint,body,key):
    if endpoint not in (IMAGE_MODEL,VIDEO_MODEL):raise AIError('Model not allowed')
    r=req('POST','https://queue.fal.run/'+endpoint,key,body,paid=True)
    try:
        rid=r['request_id']
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,180}',rid):raise ValueError()
        return {'request_id':rid,'status_url':auth_url(r['status_url']),'response_url':auth_url(r['response_url'])}
    except (KeyError,ValueError,TypeError):raise AIError('Missing request ID; do not resubmit.',True) from None

def result(remote,key):
    r=req('GET',remote['status_url'],key)
    if r.get('status') in ('IN_QUEUE','IN_PROGRESS'):return None
    if r.get('status')!='COMPLETED' or r.get('error'):raise AIError('Provider job not successful; no automatic resubmission.')
    v=req('GET',remote['response_url'],key)
    if v.get('error'):raise AIError('Provider job failed.')
    return v
