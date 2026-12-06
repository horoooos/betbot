"""Verified subject photos, then neutral sports equipment; never another athlete."""
import re,io
from urllib.parse import urlsplit
import requests
from PIL import Image,ImageOps
from . import photos
from .news_policy import no_credit_photo,publishable_photo

ALLOWED=re.compile(r'^(?:CC BY(?:-SA)?(?: \d(?:\.\d)?)?|CC0(?: \d(?:\.\d)?)?|Public domain|PD|cc-by(?:-sa)?|cc0|pdm)$',re.I)
def licensed(p):
 return bool(p.get('url') and p.get('source_url') and (p.get('license_url') or no_credit_photo(p)) and (p.get('author') or no_credit_photo(p)) and ALLOWED.fullmatch(p.get('license','').strip()))

def subject_matches(p,en,entity):
 if p.get('primary_portrait'):return True
 def words(value):return re.findall(r'[a-zа-яё0-9]+',value.casefold())
 # A description can mention the hero's spouse/teammate; require the person in the filename.
 metadata=p.get('title','') if p.get('identity_kind')=='person' else p.get('title','')+' '+p.get('description','')
 tokens=words(metadata)
 for alias in [en,entity]+p.get('identity_aliases',[]):
  name=words(alias)
  if not name:continue
  if len(name)<2 and (len(name[0])<4 or (p.get('identity_kind')=='person' and alias not in (en,entity))):continue
  if any(tokens[i:i+len(name)]==name for i in range(len(tokens)-len(name)+1)):return True
 return False

def subject_search(entity,sport,en,resolved=None):
 if resolved is None:resolved,label=photos._wikidata_entity(entity,sport)
 else:label=en
 if not resolved or not (label or en):return []
 name=label or en
 person=any(c.get('mainsnak',{}).get('datavalue',{}).get('value',{}).get('id')=='Q5' for c in resolved.get('claims',{}).get('P31',[]))
 # Search beyond the first category page, including US government portraits.
 rows=photos._commons_search('"'+name.replace('"','')+'" haswbstatement:P6216=Q19652')
 rows+=photos._commons_search('"'+name.replace('"','')+'"')
 return [{**p,'identity_id':resolved['identity_id'],'identity_sport':sport,
          'identity_kind':'person' if person else 'organisation',
          'identity_aliases':resolved.get('identity_aliases',[])}
         for p in {p['url']:p for p in rows}.values()]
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
 try:target=urlsplit(url);host=target.hostname
 except ValueError:return None
 if target.scheme!='https' or not host:return None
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
 sport=p.get('identity_sport','')
 conflicts={'football':r'ice hockey|basketball|\bnhl\b|\biihf\b|хокке|баскетбол',
            'basketball':r'ice hockey|\bnhl\b|\biihf\b|soccer|хокке|футбол',
            'hockey':r'\bbasketball\b|soccer|футбол|баскетбол',
            'tennis':r'table tennis|soccer|ice hockey|basketball|настольн',
            'esports':r'ice hockey|soccer|basketball'}
 if p.get('role') in {'club_venue_illustration','archive_club_illustration'} and re.search(conflicts.get(sport,r'(?!)'),metadata,re.I):return False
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



def find(title,text,sport,state,source_images=(),source_url=''):
 import time
 from .news_stock import entity_candidates
 from .news_entities import clubs
 search_until=time.monotonic()+120
 identity_until=search_until-40
 entities=photos.names(title,text,singles=False)[:6]
 if not entities:entities=photos.names(title,'')[:2]
 def choose(pool,until=None):
  until=until or identity_until
  pool.sort(key=lambda p: (bool(p.get('primary_portrait')),bool(re.search(r'cropped|portrait',p.get('title',''),re.I)),int(next(iter(re.findall(r'(?:19|20)\d{2}',p.get('captured_at') or '')),0))),reverse=True)
  pool=[p for p in pool if publishable_photo(p) and p['url'] not in state.get('img_used',[]) and acceptable_metadata(p)]
  for p in pool[:8]:
   if time.monotonic()>until:break
   raw=download(p['url'])
   if not raw:continue
   fingerprint=dhash(raw)
   if repeated(fingerprint,state.get('newsroom',{}).get('image_hashes',[])):continue
   from .photo_clip import verify
   clip=verify(raw,p['query'],sport,role=p.get('role',''))
   if clip.get('passed'):return {**p,'hash':fingerprint,'clip':clip,'bytes':raw}
  return None
 def verified(pool,en,entity):
  result=[]
  for p in pool:
   if not p.get('identity_id') or p.get('identity_sport')!=sport:continue
   if person_story and p.get('identity_kind')!='person':continue
   description=p.get('description','').lower()
   conflicts={'football':r'фигурн|figure skating|ice skating','hockey':r'футбол|soccer|basketball','basketball':r'figure skating|ice hockey','tennis':r'table tennis|настольн','esports':r'figure skating'}
   if re.search(conflicts.get(sport,r'(?!)'),description):continue
   if not subject_matches(p,en,entity):continue
   result.append({**p,'entity':entity,'query':en or entity,'role':'archive_subject_portrait' if p.get('identity_kind')=='person' else 'archive_club_illustration'})
  return result
 # Use the actual article's lead photo before looking in archive categories.
 if source_url and source_images:
  from urllib.parse import urljoin
  query=photos.SPORT_EN.get(sport,sport)
  if entities:
   _,en=photos._wikidata_entity(entities[0],sport)
   query=en or query
  pool=[{'url':urljoin(source_url,url),'source_url':source_url,'article_title':title,
         'title':'','description':'','source':'article lead image','role':'source_article_photo',
         'query':query,'identity_sport':sport,'license':'not established by source',
         'license_url':'','rights_status':'editorial_source_not_a_free_licence_claim'}
        for url in dict.fromkeys(source_images) if isinstance(url,str) and url.strip()]
  selected=choose(pool)
  if selected:return selected
 person_story=False
 for entity in entities:
  if time.monotonic()>identity_until:break
  matches,en=photos._wikidata(entity,sport)
  person_story=person_story or any(p.get('identity_kind')=='person' for p in matches)
  resolved=None
  if en and not matches:
   resolved,_=photos._wikidata_entity(entity,sport)
   person_story=person_story or any(c.get('mainsnak',{}).get('datavalue',{}).get('value',{}).get('id')=='Q5' for c in resolved.get('claims',{}).get('P31',[]))
  selected=choose(verified(matches,en,entity))
  if selected:return selected
  if en and time.monotonic()<identity_until:
   selected=choose(verified(subject_search(entity,sport,en,resolved=resolved),en,entity))
   if selected:return selected
   selected=choose(verified(entity_candidates(entity,sport),en,entity))
   if selected:return selected
 # Do not disguise a failed portrait search with a stadium/ball for a named hero.
 # The editor can try another story on the next rotation instead.
 if person_story:return None
 venues=[v for v in entities if re.search(r'major|masters|\bopen\b|\batp\b|\bwta\b|stadium|arena|стадион|арен|турнир|чемпионат',v,re.I)]
 for entity in list(dict.fromkeys(clubs(title)+venues))[:6]:
  if time.monotonic()>identity_until:break
  selected=choose(photos.venue_photos(entity,sport))
  if selected:return selected
  selected=choose(entity_candidates(entity,sport))
  if selected:return selected
 # Context illustration: neutral equipment, without another person's identity,
 # another club's badge or a claim to depict the reported event.
 for pool in equipment_pools(sport):
  if time.monotonic()>search_until:break
  selected=choose(pool,search_until)
  if selected:return selected

 return None


def remember(state,p):
 photos.remember(state,p['url']);history=state.setdefault('newsroom',{}).setdefault('image_hashes',[])
 history.append(p['hash']);del history[:-300]


def equipment_pools(sport):
 queries={
  'football':('soccer ball','football ball'),
  'hockey':('hockey puck','ice hockey stick'),
  'basketball':('basketball ball','basketball hoop'),
  'tennis':('tennis balls','tennis racket'),
  'esports':('gaming keyboard','gaming mouse'),
 }
 for query in queries.get(sport,()):
  rows=photos._commons_search('incategory:"CC-Zero" '+query)
  pool=[]
  for p in rows:
   metadata=p.get('title','')+' '+p.get('description','')
   if not no_credit_photo(p) or not acceptable_metadata(p):continue
   if not all(word in metadata.casefold() for word in query.split()):continue
   title=p.get('title','').casefold().replace('_',' ')
   if query.split()[-1].rstrip('s') not in title:continue
   if re.search(r'\band\b|table tennis|ping.pong|juggling|juggler|space center|astronaut|billiard|golf|baseball|softball|настольн|жонгл|космонавт',metadata,re.I):continue
   if re.search(r'portrait|\bplayers?\b|\bteam\b|\bpeople\b|\bperson\b|\bcrowd\b|\bboys?\b|\bgirls?\b|\bchild(?:ren)?\b|\bkids?\b|\bmen\b|\bman\b|\bwom[ae]n\b|screenshot|diagram|портрет|игрок|команд|болельщик|скриншот|мальчик|девочк|ребён|ребен|дети' ,metadata,re.I):continue
   pool.append({**p,'entity':query,'query':query,'role':'neutral_sport_equipment','identity_sport':sport})
  yield pool
