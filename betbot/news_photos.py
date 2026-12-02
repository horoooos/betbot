"""Licensed entity photographs. No generic-sport substitution for a named subject."""
import re,io
from urllib.parse import urlsplit
import requests
from PIL import Image,ImageOps
from . import photos

ALLOWED=re.compile(r'^(?:CC BY(?:-SA)?(?: \d(?:\.\d)?)?|CC0(?: \d(?:\.\d)?)?|Public domain|PD|cc-by(?:-sa)?|cc0|pdm)$',re.I)
def licensed(p):
 return bool(p.get('url') and p.get('source_url') and p.get('license_url') and p.get('author') and ALLOWED.fullmatch(p.get('license','').strip()))
def dhash(data):
 im=ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert('L').resize((9,8))
 px=list(im.getdata());n=0
 for y in range(8):
  for x in range(8):n=(n<<1)|int(px[y*9+x]>px[y*9+x+1])
 return f'{n:016x}'
def repeated(value,history):
 return any((int(value,16)^int(old,16)).bit_count()<=5 for old in history)
def download(url):
 # Reject local/private URL targets; public image metadata remains untrusted input.
 # Openverse/Commons URLs need not belong to prediction providers.
 import ipaddress,socket
 host=urlsplit(url).hostname
 if urlsplit(url).scheme!='https' or not host:return None
 try:
  if any(not ipaddress.ip_address(a[4][0]).is_global for a in socket.getaddrinfo(host,443)):return None
  r=requests.get(url,headers=photos.UA,timeout=18,stream=True,allow_redirects=False)
  if r.status_code!=200:return None
  chunks=[];size=0
  for part in r.iter_content(65536):
   size+=len(part)
   if size>12_000_000:return None
   chunks.append(part)
  raw=b''.join(chunks)
  with Image.open(io.BytesIO(raw)) as im:
   im.load()
   if im.width<400 or im.height<250 or im.width*im.height>35_000_000:return None
  return raw
 except (requests.RequestException,OSError,ValueError,Image.DecompressionBombError):return None

def openverse(query):
 try:
  r=requests.get('https://api.openverse.org/v1/images/',params={'q':query,'license_type':'commercial,modification','mature':'false','page_size':8},headers=photos.UA,timeout=12)
  if r.status_code!=200:return []
  filenames=[]
  for v in r.json().get('results',[]):
   # Openverse is a discovery index, not a licence guarantee: verify Commons metadata.
   landing=v.get('foreign_landing_url','')
   if urlsplit(landing).hostname!='commons.wikimedia.org' or '/wiki/File:' not in landing:continue
   from urllib.parse import unquote
   filename=unquote(landing.split('/wiki/File:',1)[1]).replace('_',' ')
   filenames.append(filename)
  return photos._commons_info(filenames)
 except (requests.RequestException,ValueError):return []

def acceptable_metadata(p):
 metadata=p.get('title','')+' '+p.get('description','')
 if re.search(r'\b(?:logo|crest|construction|demolition|render|ai.generated|uav|drone|unmanned|artillery|comic|cartoon|drawing|diagram|restaurant|cafe|cafeteria|shop|parking|turnstile|ticket)\b|строительств|логотип|беспилот|безпілот|артиллер|артилер|комикс|рисунок|ресторан|кафе|магазин|парков',metadata,re.I):return False
 if p.get('role')=='archive_club_illustration':
  # A portrait of an unrelated former player is not a club illustration.
  group=bool(re.search(r'\bteam\b|\bplayers\b|\broster\b|\bsquad\b|команд|состав|игроки',metadata,re.I))
  venue=bool(re.search(r'\bstadium\b|\barena\b|\bcourt\b|стадион|арена',metadata,re.I))
  if not group and not venue:return False
  if group and not venue:
   from datetime import datetime,timezone
   years=re.findall(r'(?:19|20)\d{2}',p.get('captured_at',''))
   if not years or int(years[0])<datetime.now(timezone.utc).year-2:return False
 return True



def find(title,text,sport,state):
 import time
 search_until=time.monotonic()+120
 candidates=[];entities=photos.names(title,text,singles=False)[:6]
 if not entities:entities=photos.names(title,'')[:2]
 for entity in entities:
  if time.monotonic()>search_until:break
  matches,en=photos._wikidata(entity,sport)
  # A same-name global search is not proof of identity. Only files linked to
  # a verified sport-specific Wikidata entity may represent a named subject.
  for p in matches:
   if not p.get('identity_id') or p.get('identity_sport') != sport:continue
   description=p.get('description','').lower()
   conflicts={'football':r'фигурн|figure skating|ice skating','hockey':r'футбол|soccer|basketball','basketball':r'figure skating|ice hockey','tennis':r'table tennis|настольн','esports':r'figure skating'}
   if re.search(conflicts.get(sport,r'(?!)'),description):continue
   if not licensed(p) or p['url'] in state.get('img_used',[]):continue
   if sum(len(p.get(k,'')) for k in ('author','source_url','license_url','license'))>300:continue
   if not en and not all(w.lower()[:5] in p.get('title','').lower() for w in entity.split() if len(w)>3):continue
   if not p.get('primary_portrait'):
    words=[w.casefold() for w in re.findall(r'[A-Za-zА-Яа-яЁё]{4,}',en or entity)]
    metadata=(p.get('title','')+' '+p.get('description','')).casefold()
    if not words or not all(w in metadata for w in words):continue
   role='archive_subject_portrait' if p.get('identity_kind')=='person' else 'archive_club_illustration'
   p={**p,'entity':entity,'query':en or entity,'role':role}
   candidates.append(p)
  if len(candidates)>=4:break
 def choose(pool):
  pool.sort(key=lambda p: int(next(iter(re.findall(r'(?:19|20)\d{2}',p.get('captured_at') or '')),0)),reverse=True)
  for p in pool[:6]:
   if time.monotonic()>search_until:break
   if not licensed(p) or p['url'] in state.get('img_used',[]):continue
   if not acceptable_metadata(p):continue
   raw=download(p['url'])
   if not raw:continue
   fingerprint=dhash(raw)
   if repeated(fingerprint,state.get('newsroom',{}).get('image_hashes',[])):continue
   from .photo_clip import verify
   clip=verify(raw,p['query'],sport,role=p.get('role',''))
   if not clip.get('passed'):continue
   return {**p,'hash':fingerprint,'clip':clip,'bytes':raw}
  return None
 chosen=choose(candidates)
 if chosen:return chosen
 from .news_entities import clubs
 from .news_stock import club_candidates
 venues=[entity for entity in entities if re.search(r'major|masters|\bopen\b|\batp\b|\bwta\b|stadium|arena|стадион|арен|турнир|чемпионат',entity,re.I)]
 contexts=list(dict.fromkeys(clubs(title+' '+text[:900])+venues))
 for club in contexts[:6]:
  if time.monotonic()>search_until:break
  chosen=choose(photos.venue_photos(club,sport))
  if chosen:return chosen
  chosen=choose(club_candidates(club,sport))
  if chosen:return chosen
 return None


def remember(state,p):
 photos.remember(state,p['url']);history=state.setdefault('newsroom',{}).setdefault('image_hashes',[])
 history.append(p['hash']);del history[:-300]
