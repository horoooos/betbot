"""Publication rules requested by the owner: real photos, no visible credits."""
import re

PHOTO_ONLY_NEWS=True


def no_credit_photo(photo):
    if not isinstance(photo,dict) or photo.get('owned'):
        return False
    name=str(photo.get('license','')).strip().casefold()
    url=str(photo.get('license_url','')).strip()
    return (name in {'cc0','cc0 1.0','public domain','pd','pdm'}
            and bool(re.fullmatch(r'https?://creativecommons\.org/publicdomain/(?:zero|mark)/1\.0(?:/deed\.[a-z-]+)?/?',url))
            and str(photo.get('attribution_required','false')).casefold() not in {'true','yes','1'})


def from_history(state,source_id):
    for row in reversed(state.get('newsroom',{}).get('published',[])):
        if str(row.get('message_id'))==str(source_id):return row.get('photo') or {}
    return {}


def depth(text):
    paragraphs=[p.strip() for p in text.split('\n\n') if p.strip()]
    if len(text)<550 or len([p for p in paragraphs if len(p)>=65])<3:
        return {'passed':False,'reason':'body_too_thin','characters':len(text),'paragraphs':len(paragraphs)}
    from .newsroom import similarity
    if any(similarity(a,b)>.88 for i,a in enumerate(paragraphs) for b in paragraphs[i+1:]):
        return {'passed':False,'reason':'repeated_paragraphs','characters':len(text),'paragraphs':len(paragraphs)}
    return {'passed':True,'characters':len(text),'paragraphs':len(paragraphs)}
