"""Product research, safe public-page import and optional Gemini vision/text analysis.
No video requests, no automatic paid calls, no browser credentials or anti-bot bypass.
"""
from __future__ import annotations
import base64, hashlib, http.client, io, ipaddress, json, os, re, socket, ssl, threading, time
from urllib.parse import urlsplit, urlunsplit, urljoin
from urllib.robotparser import RobotFileParser
from pathlib import Path
from bs4 import BeautifulSoup
from PIL import Image, ImageOps
import httpx



MAX_HTML=5*1024*1024
MAX_IMAGE=15*1024*1024
MAX_CANDIDATES=12
UA='ProductVideoStudio/0.5 (user-directed product research)'
GEMINI_BASE='https://generativelanguage.googleapis.com/v1beta'
DEFAULT_MODEL='gemini-2.5-flash-lite'
MODEL_RE=re.compile(r'^gemini-[a-zA-Z0-9][a-zA-Z0-9.-]{0,89}$')
ASIN_RE=re.compile(r'^[A-Z0-9]{10}$')
WALMART_RE=re.compile(r'^\d{5,20}$')
class ResearchError(ValueError): pass

def clean(v, maxlen=3000):
    if not isinstance(v,str):return ''
    if '<' in v and '>' in v: v=BeautifulSoup(v,'html.parser').get_text(' ',strip=True)
    return re.sub(r'\s+',' ',v).strip()[:maxlen]

def checked_url(url):
    if not isinstance(url,str) or len(url)>2048 or any(ord(c)<33 or ord(c)==127 for c in url):raise ResearchError('URL không hợp lệ.')
    try:
        p=urlsplit(url); host=p.hostname; port=p.port
        if p.scheme not in ('https','http') or not host or p.username or p.password or port not in (None,443 if p.scheme=='https' else 80):raise ValueError()
        if '\\' in url or host.endswith('.') or '%' in host:raise ValueError()
        host=host.encode('idna').decode('ascii').lower()
        if '.' not in host and ':' not in host:raise ValueError()
        try: ip=ipaddress.ip_address(host)
        except ValueError: ip=None
        if ip is not None and (not ip.is_global or ip.is_multicast):raise ValueError()
        if host in ('localhost','localhost.localdomain') or host.endswith(('.local','.internal','.localhost','.home.arpa')):raise ValueError()
    except (ValueError,UnicodeError):raise ResearchError('Chỉ chấp nhận URL HTTP(S) công khai, không có thông tin đăng nhập hay cổng tùy chỉnh.') from None
    return urlunsplit((p.scheme,p.netloc,p.path or '/',p.query,''))

def resolve_public(host,port):
    try: records=socket.getaddrinfo(host,port,type=socket.SOCK_STREAM)
    except OSError:raise ResearchError('Không phân giải được tên miền nguồn.') from None
    ips=list(dict.fromkeys(r[4][0] for r in records))
    if not ips or any(not ipaddress.ip_address(ip).is_global or ipaddress.ip_address(ip).is_multicast for ip in ips):raise ResearchError('Chặn URL trỏ tới mạng riêng, localhost hoặc địa chỉ không công khai.')
    return ips

class PinnedHTTP(http.client.HTTPConnection):
    def __init__(self,host,port,ip,timeout):super().__init__(host,port,timeout=timeout);self.ip=ip
    def connect(self):self.sock=socket.create_connection((self.ip,self.port),self.timeout)
class PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self,host,port,ip,timeout):super().__init__(host,port,timeout=timeout,context=ssl.create_default_context());self.ip=ip
    def connect(self):
        raw=socket.create_connection((self.ip,self.port),self.timeout)
        try:self.sock=self._context.wrap_socket(raw,server_hostname=self.host)
        except Exception:raw.close();raise

def fetch_public(url, limit=MAX_HTML, accept='text/html', timeout=12, allow_status=False):
    """Pin resolved public IP, validate every redirect. TLS still verifies original hostname."""
    deadline=time.monotonic()+timeout
    for _ in range(4):
        url=checked_url(url);p=urlsplit(url);host=p.hostname;port=p.port or (443 if p.scheme=='https' else 80)
        ips=resolve_public(host,port)
        remain=deadline-time.monotonic()
        if remain<=0:raise ResearchError('Hết thời gian đọc nguồn.')
        cls=PinnedHTTPS if p.scheme=='https' else PinnedHTTP
        conn=cls(host,port,ips[0],remain)
        try:
            path=urlunsplit(('','',p.path or '/',p.query,''))
            conn.request('GET',path,headers={'User-Agent':UA,'Accept':accept,'Accept-Encoding':'identity','Connection':'close'})
            resp=conn.getresponse();status=resp.status
            if status in (301,302,303,307,308):
                loc=resp.getheader('Location')
                if not loc:raise ResearchError('Nguồn chuyển hướng không hợp lệ.')
                url=urljoin(url,loc);continue
            if status!=200:
                if allow_status:return url,b'',resp.getheader('Content-Type',''),status
                if status in (401,403,429,503):raise ResearchError(f'Nguồn từ chối hoặc giới hạn truy cập (HTTP {status}). Hãy cung cấp JSON sản phẩm từ nguồn được phép.')
                raise ResearchError(f'Không đọc được nguồn (HTTP {status}).')
            if resp.getheader('Content-Encoding','identity').lower() not in ('identity',''):raise ResearchError('Nguồn trả nội dung nén không được hỗ trợ.')
            n=resp.getheader('Content-Length')
            if n and n.isdigit() and int(n)>limit:raise ResearchError('Dữ liệu nguồn vượt dung lượng cho phép.')
            chunks=[];total=0
            while True:
                if time.monotonic()>deadline:raise ResearchError('Hết thời gian đọc nguồn.')
                if conn.sock:conn.sock.settimeout(max(.1,deadline-time.monotonic()))
                block=resp.read(min(65536,limit+1-total))
                if not block:break
                total+=len(block)
                if total>limit:raise ResearchError('Dữ liệu nguồn vượt dung lượng cho phép.')
                chunks.append(block)
            return url,b''.join(chunks),resp.getheader('Content-Type',''),200
        except (OSError,http.client.HTTPException,UnicodeError):raise ResearchError('Không thể kết nối nguồn công khai. Hãy cung cấp JSON sản phẩm từ nguồn được phép.') from None
        finally:conn.close()
    raise ResearchError('Nguồn chuyển hướng quá nhiều lần.')

def check_robots(url):
    p=urlsplit(url); robots=urlunsplit((p.scheme,p.netloc,'/robots.txt','',''))
    _,raw,_,status=fetch_public(robots,512*1024,'text/plain',timeout=8,allow_status=True)
    if status==200:
        parser=RobotFileParser();parser.parse(raw.decode('utf-8','replace').splitlines())
        if not parser.can_fetch(UA,url):raise ResearchError('robots.txt của nguồn không cho phép đọc tự động. Hãy cung cấp JSON sản phẩm từ nguồn được phép.')
    elif status not in (404,410):raise ResearchError('Không xác nhận được quyền đọc tự động của nguồn. Hãy nhập thủ công.')

def source_url(kind,value):
    if not isinstance(value,str):raise ResearchError('Nhập mã hoặc đường dẫn sản phẩm.')
    value=value.strip()
    if kind=='amazon':
        v=value.upper()
        if not ASIN_RE.fullmatch(v):raise ResearchError('ASIN Amazon gồm đúng 10 ký tự chữ/số; SKU nội bộ không phải ASIN.')
        return f'https://www.amazon.com/dp/{v}'
    if kind=='walmart':
        if not WALMART_RE.fullmatch(value):raise ResearchError('Nhập Walmart Item ID dạng số.')
        return f'https://www.walmart.com/ip/{value}'
    if kind=='url':return checked_url(value)
    raise ResearchError('Loại nguồn không hợp lệ.')

def identity(url):
    p=urlsplit(url);host=(p.hostname or '').lower()
    if host=='amazon.com' or host.endswith('.amazon.com'):
        m=re.search(r'/(?:dp|gp/product|gp/aw/d|exec/obidos/ASIN)/([a-zA-Z0-9]{10})(?:/|$)',p.path)
        return 'amazon',m.group(1).upper() if m else ''
    if host=='walmart.com' or host.endswith('.walmart.com'):
        m=re.search(r'/ip/(?:[^/]+/)?(\d{5,20})(?:/|$)',p.path)
        return 'walmart',m.group(1) if m else ''
    if host=='etsy.com' or host.endswith('.etsy.com'):
        m=re.search(r'/listing/(\d{5,20})(?:/|$)',p.path)
        return 'etsy',m.group(1) if m else ''
    return 'url',''

def check_identity(expected,observed,stage='URL trả về'):
    kind,ident=identity(expected)
    actual_kind,actual_id=identity(observed)
    if ident and (actual_kind,actual_id)!=(kind,ident):
        if not actual_id:
            raise ResearchError(f'{stage}: không tìm thấy mã sản phẩm (yêu cầu {ident}). Nguồn có thể chuyển tới trang đăng nhập, xác minh hoặc trang không phải sản phẩm. Hãy mở trang sản phẩm và nhập HTML đã lưu của đúng biến thể.')
        raise ResearchError(f'{stage}: mã yêu cầu {ident}, mã nhận được {actual_id} ({actual_kind}). Không nhập để tránh nhầm sản phẩm. Hãy kiểm tra biến thể trên trang nguồn.')


def amazon_active_asins(soup):
    # Only main product / purchase inputs, never recommendation data-asin or variation lists.
    return {v for n in soup.select('input#ASIN, #buybox input[name="ASIN"], #addToCart input[name="ASIN"], #add-to-cart-form input[name="ASIN"]')
            if ASIN_RE.fullmatch(v:=str(n.get('value','')).strip().upper())}


def walk_ld(v):
    if isinstance(v,list):
        for x in v:yield from walk_ld(x)
    elif isinstance(v,dict):
        t=v.get('@type',[]);t=[t] if isinstance(t,str) else t
        if isinstance(t,list) and any(isinstance(x,str) and x.split('/')[-1]=='Product' for x in t):yield v
        # Restrict traversal to structured main entities; do not merge recommendations.
        for k in ('@graph','mainEntity','mainEntityOfPage','hasVariant'):
            if isinstance(v.get(k),(dict,list)):yield from walk_ld(v[k])

def image_urls(v, base):
    items=v if isinstance(v,list) else [v]
    out=[]
    for x in items:
        if isinstance(x,dict):x=x.get('contentUrl') or x.get('url') or x.get('thumbnailUrl')
        if not isinstance(x,str):continue
        try:u=checked_url(urljoin(base,x))
        except ResearchError:continue
        if u not in out:out.append(u)
    return out[:MAX_CANDIDATES]

def parse_product(raw, requested, final=None, method='public_html'):
    if len(raw)>MAX_HTML:raise ResearchError('HTML lớn hơn 5 MB.')
    final=checked_url(final or requested)
    soup=BeautifulSoup(raw,'html.parser');kind,ident=identity(requested)
    def meta(k):
        n=soup.find('meta',attrs={'property':k}) or soup.find('meta',attrs={'name':k})
        return n.get('content','') if n else ''
    def txt(sel):
        n=soup.select_one(sel);return clean(n.get_text(' ',strip=True)) if n else ''
    page_title=txt('title')
    # Recognize challenge or error pages before extracting anything.
    if re.search(r'captcha|robot check|access denied|verify (?:you are|your identity)|are you a robot|sorry! something went wrong',page_title,re.I) or soup.select_one('#captchacharacters, form[action*="validateCaptcha"], #px-captcha'):
        raise ResearchError('Nguồn yêu cầu CAPTCHA/xác minh. Không vượt chặn; hãy nhập HTML đã lưu hoặc dữ liệu thủ công.')
    # A challenge page must be identified before reporting a redirect mismatch.
    check_identity(requested,final)
    canonical=soup.select_one('link[rel="canonical"]')
    canonical_url=urljoin(final,canonical.get('href','')) if canonical and canonical.get('href') else ''
    if canonical_url:canonical_url=checked_url(canonical_url)
    canonical_kind,canonical_id=identity(canonical_url)
    identity_confirmed=not ident
    warnings=[];amazon_dom_only=False
    active=amazon_active_asins(soup) if kind=='amazon' else set()
    if ident and active and active!={ident}:
        raise ResearchError(f'ASIN đang hiển thị: {", ".join(sorted(active))}; ASIN yêu cầu: {ident}. Không nhập để tránh nhầm biến thể.')
    # Amazon may use a parent ASIN or a non-product canonical URL. Only accept
    # the mismatch when the final URL is correct AND the selected main product
    # input independently confirms the exact ASIN AND the product title is present.
    # Exclude structured metadata/OG from this case to avoid importing parent data.
    amazon_selected=bool(kind=='amazon' and ident and active=={ident} and txt('#productTitle'))
    if canonical_url and ident:
        if (canonical_kind,canonical_id)==(kind,ident):identity_confirmed=True
        elif amazon_selected and canonical_kind=='amazon':
            identity_confirmed=True;amazon_dom_only=True
            warnings.append(f'Canonical Amazon ({canonical_id or "không có ASIN"}) khác mã yêu cầu {ident}. Đã đối chiếu ASIN chính của trang; chỉ đọc vùng sản phẩm đang hiển thị, bỏ metadata có thể thuộc sản phẩm cha.')
        else:check_identity(requested,canonical_url,'URL canonical')
    if ident and active=={ident}:identity_confirmed=True
    candidates=[]
    for tag in ([] if amazon_dom_only else soup.select('script[type="application/ld+json"]')[:50]):
        try:candidates.extend(walk_ld(json.loads(tag.string or tag.get_text())))
        except (ValueError,TypeError,RecursionError):continue
    # De-duplicate repeated identical products from JSON-LD graphs.
    unique={json.dumps(x,sort_keys=True,ensure_ascii=False):x for x in candidates};candidates=list(unique.values())
    def match(x):
        vals=[x.get('sku'),x.get('productID'),x.get('mpn'),x.get('url'),x.get('@id')]
        if kind=='amazon':vals.append(x.get('asin'))
        if ident and any(isinstance(v,(str,int)) and (str(v).upper()==ident or identity(urljoin(final,str(v)))==(kind,ident)) for v in vals if v is not None):return True
        if not ident:
            return any(isinstance(v,str) and urljoin(final,v).split('#')[0].rstrip('/')==final.rstrip('/') for v in (x.get('url'),x.get('@id')))
        return False
    exact=[x for x in candidates if match(x)]
    if len(exact)==1:prod=exact[0]
    elif len(candidates)==1:prod=candidates[0]
    elif candidates and amazon_selected:
        prod={};amazon_dom_only=True;warnings.append('Có nhiều metadata sản phẩm; dùng vùng sản phẩm chính có ASIN khớp.')
    elif candidates:raise ResearchError('Có nhiều sản phẩm/biến thể trong HTML. Không thể xác định duy nhất; hãy nhập dữ liệu của đúng biến thể.')
    else:prod={}
    if prod and ident:
        product_url=prod.get('url')
        url_id=identity(urljoin(final,product_url)) if isinstance(product_url,str) else ('','')
        explicit_asin=str(prod.get('asin','')).strip().upper() if kind=='amazon' else ''
        conflict=(bool(url_id[1]) and url_id!=(kind,ident)) or (bool(explicit_asin) and explicit_asin!=ident)
        if conflict and amazon_selected:
            prod={};amazon_dom_only=True
            warnings.append(f'Metadata Product không khớp ASIN {ident}; chỉ dùng vùng sản phẩm chính đã xác nhận, không trộn ảnh hoặc mô tả của biến thể khác.')
        elif conflict:
            if explicit_asin and explicit_asin!=ident:raise ResearchError(f'ASIN trong metadata: {explicit_asin}; ASIN yêu cầu: {ident}. Không nhập.')
            check_identity(requested,urljoin(final,product_url),'URL trong metadata Product')
        elif match(prod) or explicit_asin==ident:identity_confirmed=True
    title=clean(prod.get('name'),300);description=clean(prod.get('description'),10000)
    brand=prod.get('brand','');brand=clean(brand.get('name') if isinstance(brand,dict) else brand,150)
    category=clean(prod.get('category'),300)
    images=image_urls(prod.get('image'),final);bullets=[];parser='JSON-LD Product' if prod else ''
    if kind=='amazon':
        at=txt('#productTitle')
        if at:title=at[:300];parser=parser or 'Amazon HTML'
        for n in soup.select('#feature-bullets li .a-list-item')[:15]:
            s=clean(n.get_text(' ',strip=True),800)
            if s and s not in bullets:bullets.append(s)
        description=description or txt('#productDescription')
        landing=soup.select_one('#landingImage, #imgBlkFront')
        if landing:
            extra=image_urls(landing.get('data-old-hires') or landing.get('src'),final)
            try:extra+=image_urls(list(json.loads(landing.get('data-a-dynamic-image','{}')).keys()),final)
            except (ValueError,TypeError,AttributeError):pass
            images+=extra
        # Gallery only: never pull all page images or related products.
        for thumb in soup.select('#altImages li.item img')[:12]:
            if thumb.find_parent(class_=re.compile('video',re.I)):continue
            images+=image_urls(thumb.get('data-old-hires') or thumb.get('src'),final)
    if kind=='walmart' and not prod:
        nxt=soup.find('script',id='__NEXT_DATA__')
        try:
            dat=json.loads(nxt.string or nxt.get_text()) if nxt else {}
            root=dat.get('props',{}).get('pageProps',{}).get('initialData',{}).get('data',{})
            w=root.get('product',{})
            if isinstance(w,dict) and w:
                wid=w.get('usItemId') or w.get('id')
                if ident and wid and str(wid)!=ident:raise ResearchError('Walmart Item ID trong dữ liệu không khớp.')
                if not ident or str(wid)==ident:
                    if ident and str(wid)==ident:identity_confirmed=True
                    title=clean(w.get('name'),300);description=clean(w.get('shortDescription'),10000);brand=clean(w.get('brand'),150)
                    info=w.get('imageInfo') or {};images=image_urls(info.get('allImages') or info.get('thumbnailUrl'),final);parser='Walmart HTML / dữ liệu sản phẩm'
        except (ValueError,TypeError,AttributeError) as e:
            if isinstance(e,ResearchError):raise
    # Open Graph is a fallback; require a product signal, not generic site titles.
    if not amazon_dom_only and not title and (meta('og:type').lower().startswith('product') or soup.find('meta',attrs={'property':'product:price:amount'})):
        title=clean(meta('og:title'),300);description=description or clean(meta('og:description'),10000);parser='Open Graph Product'
    if title and not amazon_dom_only:
        if not description:description=clean(meta('og:description'),10000)
        if not images:images=image_urls(meta('og:image'),final)
    if not identity_confirmed:raise ResearchError('HTML đã lưu không có bằng chứng khớp ASIN/Item ID yêu cầu. Kiểm tra đúng trang và biến thể trước khi nhập.')
    if not title or not parser:raise ResearchError('Không tìm thấy dữ liệu sản phẩm rõ ràng. Trang có thể cần JavaScript/đăng nhập; hãy cung cấp JSON sản phẩm có mô tả và ảnh.')
    if prod:
        props=prod.get('additionalProperty',[])
        for x in props if isinstance(props,list) else []:
            if isinstance(x,dict):
                k=clean(x.get('name'),100);v=clean(str(x.get('value','')),500)
                if k and v:bullets.append(k+': '+v)
    images=list(dict.fromkeys(images))[:MAX_CANDIDATES]
    return {'url':final,'requested_url':requested,'source_type':kind,'identifier':ident,'category_suggestion':next((c for c,r in CATEGORY_PATTERNS if re.search(r,title,re.I)), 'other'),'method':method,'parser':parser,'title':title,'description':description,'features':list(dict.fromkeys(bullets))[:20],'brand':brand,'category_text':category,'images':images,'canonical_url':canonical_url,'active_asins':sorted(active),'warnings':warnings+['Thông tin và hình ảnh lấy từ nguồn, chưa xác minh độc lập. Kiểm tra đúng biến thể và quyền sử dụng trước khi quảng cáo.','Một số ảnh có thể là ảnh thu nhỏ hoặc kích thước trùng; hãy xem trước và chọn ảnh rõ nét.']}

def discover(kind,value):
    url=source_url(kind,value);check_robots(url)
    final,raw,ctype,_=fetch_public(url)
    if 'html' not in ctype.lower():raise ResearchError('URL không trả về trang HTML.')
    return parse_product(raw,url,final)

CATEGORY_PATTERNS=[('wallet',r'\b(wallet|money clip|cardholder|card holder|bifold)\b|\bví\b'),('pets',r'\b(pet|dog|cat|puppy|kitten)\b|thú cưng'),('beauty',r'\b(shampoo|skincare|makeup|lotion|serum|moisturizer|cosmetic)\b|mỹ phẩm'),('electronics',r'\b(charger|headphone|speaker|usb|bluetooth|camera|electronic)\b|điện tử'),('toys',r'\b(toy|puzzle|building blocks|doll|game)\b|đồ chơi'),('tools',r'\b(drill|wrench|screwdriver|pliers|tool kit|hardware)\b|dụng cụ sửa'),('home',r'\b(sofa|cabinet|furniture|couch|chair|shelf|desk|table)\b|nội thất'),('kitchen',r'\b(kitchen|cookware|utensil|knife|cutting board|pan|spatula)\b|nhà bếp'),('food',r'\b(snack|food|coffee|tea|cereal|sauce|cookie|beverage|chocolate)\b|thực phẩm'),('fashion',r'\b(shirt|dress|pants|shoes|clothing|necklace|bag|belt)\b|thời trang')]
