"""Additional keyless photographs: Openverse discovery, primary Flickr verification.

Only a verified club can be illustrated here. A same-name stock portrait is
never used as proof of the identity of the person mentioned in a news story.
"""
import json
import re
from urllib.parse import urlsplit, parse_qs, unquote
import requests
from bs4 import BeautifulSoup
from . import photos


def nodes(value):
    if isinstance(value,dict):
        yield value
        for item in value.get('@graph',[]):yield from nodes(item)
    elif isinstance(value,list):
        for item in value:yield from nodes(item)


def flickr_verify(record):
    page=record.get('foreign_landing_url','')
    parsed=urlsplit(page)
    if parsed.scheme!='https' or parsed.hostname not in ('www.flickr.com','flickr.com'):return None
    match=re.fullmatch(r'/photos/[^/]+/(\d+)/?',parsed.path)
    if not match:return None
    try:
        response=requests.get(page,headers=photos.UA,timeout=12,allow_redirects=False)
        if response.status_code!=200 or len(response.content)>2_000_000:return None
        soup=BeautifulSoup(response.content,'html.parser')
        for script in soup.select('script[type="application/ld+json"]'):
            try:items=list(nodes(json.loads(script.string or script.get_text())))
            except (TypeError,ValueError):continue
            for item in items:
                if item.get('@type')!='ImageObject':continue
                image=item.get('contentUrl','');image_host=urlsplit(image).hostname or ''
                if not image_host.endswith('.staticflickr.com') or not re.search(r'/'+match[1]+r'_',urlsplit(image).path):continue
                licence=item.get('license','')
                lic=re.fullmatch(r'https://creativecommons.org/(licenses/(by(?:-sa)?)/(\d\.\d)|publicdomain/(zero|mark)/(1\.0))/?',licence)
                if not lic:continue
                author=item.get('author',{})
                if not isinstance(author,dict) or not author.get('name'):continue
                name='CC '+lic[2].upper()+' '+lic[3] if lic[2] else 'CC0 1.0' if lic[5]=='zero' else 'Public domain'
                title=soup.select_one('meta[property="og:title"]');description=soup.select_one('meta[property="og:description"]')
                return {'url':image,'source_url':page,'author':author['name'],'license':name,'license_url':licence,
                        'title':title.get('content','') if title else record.get('title',''),
                        'description':description.get('content','') if description else '',
                        'source':'Flickr (verified primary licence)','discovered_by':'Openverse',
                        'captured_at':item.get('dateCreated',''),'uploaded_at':item.get('uploadDate','')}
    except (requests.RequestException,ValueError,TypeError):return None
    return None


def entity_candidates(club,sport):
    entity,label=photos._wikidata_entity(club,sport)
    if not entity or not label:return []
    meaningful=[w.casefold() for w in re.findall(r'[A-Za-zА-Яа-яЁё]{4,}',label)
                if w.casefold() not in ('football','club','basketball','hockey','association')]
    if not meaningful:return []
    try:
        response=requests.get('https://api.openverse.org/v1/images/',params={'q':label,'license':'cc0,pdm','mature':'false','page_size':12},headers=photos.UA,timeout=12)
        if response.status_code!=200:return []
        result=[];checked=0
        for record in response.json().get('results',[]):
            if record.get('mature'):continue
            landing=record.get('foreign_landing_url','');host=urlsplit(landing).hostname
            pool=[]
            if host=='commons.wikimedia.org':
                path=urlsplit(landing)
                if '/wiki/File:' in path.path:pool=photos._commons_info([unquote(path.path.split('/wiki/File:',1)[1])])
                elif parse_qs(path.query).get('curid'):
                    ids=parse_qs(path.query)['curid'][0]
                    if not ids.isdigit():continue
                    pages=photos._get(photos.COMMONS,action='query',format='json',pageids=ids).get('query',{}).get('pages',{})
                    pool=photos._commons_info([p['title'].removeprefix('File:') for p in pages.values() if p.get('title','').startswith('File:')])
            elif host in ('www.flickr.com','flickr.com') and checked<4:
                checked+=1;p=flickr_verify(record)
                if p:pool=[p]
            elif host in ('stocksnap.io','pxhere.com','www.rawpixel.com','rawpixel.com','www.publicdomainpictures.net','publicdomainpictures.net'):
                p=stock_verify(record)
                if p:pool=[p]
            for p in pool:
                from .news_policy import no_credit_photo
                if not no_credit_photo(p):continue
                metadata=(p.get('title','')+' '+p.get('description','')).casefold()
                if not all(word in metadata for word in meaningful):continue
                is_person=any(c.get('mainsnak',{}).get('datavalue',{}).get('value',{}).get('id')=='Q5' for c in entity.get('claims',{}).get('P31',[]))
                if is_person and not photos.sport_identity(metadata,sport):continue
                result.append({**p,'identity_kind':'person' if is_person else 'organisation','entity':club,'query':label,'identity_id':entity['identity_id'],
                               'identity_sport':sport,'role':'archive_club_illustration',
                               'identity_description':entity['identity_description']})
            if len(result)>=4:break
        return result
    except (requests.RequestException,ValueError,TypeError):return []


def club_candidates(club,sport):
    return entity_candidates(club,sport)


def stock_verify(record):
    """The licence must belong to this exact ImageObject, not to the site footer."""
    from .news_policy import no_credit_photo
    page=record.get('foreign_landing_url','');host=urlsplit(page).hostname
    if host not in ('stocksnap.io','pxhere.com','www.rawpixel.com','rawpixel.com','www.publicdomainpictures.net','publicdomainpictures.net') or urlsplit(page).scheme!='https':return None
    try:
        response=requests.get(page,headers=photos.UA,timeout=12,allow_redirects=False)
        if response.status_code!=200 or len(response.content)>2_000_000:return None
        soup=BeautifulSoup(response.content,'html.parser')
        for script in soup.select('script[type="application/ld+json"]'):
            try:items=list(nodes(json.loads(script.string or script.get_text())))
            except (TypeError,ValueError):continue
            for image in items:
                if image.get('@type')!='ImageObject':continue
                url=image.get('contentUrl','')
                if not url or urlsplit(url)._replace(query='',fragment='')!=urlsplit(record.get('url',''))._replace(query='',fragment=''):continue
                licence=image.get('license','')
                author=image.get('author',{})
                p={'url':url,'source_url':page,'license_url':licence,'license':'CC0 1.0' if '/zero/' in licence else 'Public domain',
                   'title':image.get('name',''),'description':image.get('description',''),
                   'author':author.get('name','Unknown') if isinstance(author,dict) else str(author),
                   'source':host,'captured_at':image.get('dateCreated',''),'attribution_required':False}
                if no_credit_photo(p):return p
    except (requests.RequestException,TypeError,ValueError):pass
    return None
