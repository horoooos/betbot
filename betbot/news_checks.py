"""Deterministic checks for relationships that a bag of numbers cannot verify."""
import re
import unicodedata
from decimal import Decimal


def normalized(text):
    return unicodedata.normalize('NFKC', text).lower().replace('ё', 'е')


def money_relations(text):
    text = normalized(text)
    result = {}
    pattern = r'(?<!\w)(\d+(?:[.,]\d+)?)\s*(миллион\w*|млн|миллиард\w*|млрд|тысяч\w*|тыс)?\s*(евро|доллар\w*|рубл\w*)?'
    last_end = 0; scale = Decimal(1); currency = ''
    for m in re.finditer(pattern, text):
        before = text[max(last_end, m.start()-65):m.start()]
        after = text[m.end():m.end()+65]
        unit = m[2] or ''
        explicit_scale = Decimal(10**9 if re.match(r'миллиард|млрд',unit) else 10**6 if re.match(r'миллион|млн',unit) else 1000 if unit else 1)
        cur = 'EUR' if m[3] == 'евро' else 'USD' if (m[3] or '').startswith('доллар') else 'RUB' if m[3] else ''
        mode = 'extra' if re.search(r'еще|плюс|дополнительно|сверх', before) else 'included' if re.search(r'включая|в том числе|из них', before) else 'maximum' if re.search(r'(?:\bдо|не более|максимум)\s*$',before) else 'minimum' if re.search(r'(?:от|не менее|минимум)\s*$',before) else 'exact'
        inherited = bool(currency and mode in ('extra','included') and re.search(r'бонус|доплат', after))
        if not cur and not (unit and currency) and not inherited:
            last_end=m.end(); continue
        if cur:
            currency=cur
        if unit:
            scale=explicit_scale
        amount=Decimal(m[1].replace(',','.'))*(explicit_scale if unit else scale if inherited else Decimal(1))
        key=(str(amount.normalize()),cur or currency)
        result.setdefault(key,set()).add(mode)
        last_end=m.end()
    return result


def quantities_supported(draft, source):
    original = money_relations(source)
    return all(key in original and modes <= original[key] for key,modes in money_relations(draft).items())


def topic_limited(title, body, history, now):
    """At most two views of the same fixture in four hours; a new result is allowed."""
    import pandas as pd
    from .news_entities import clubs
    pair = set(clubs(title+' '+body[:900]))
    if len(pair) < 2:
        return False
    if re.search(r'трансфер|переш[её]л|подписал|контракт|уволен|назначен|травм|дисквалиф|отставк',title,re.I):
        return False
    related=[]
    for old in history[-30:]:
        try:
            at=pd.Timestamp(old['at'])
            if at.tzinfo is None: at=at.tz_localize('UTC')
            if not 0 <= (now-at).total_seconds() <= 4*3600:continue
        except (KeyError,ValueError,TypeError):continue
        old_teams=set(clubs(old['title']+' '+old.get('lead','')))
        if len(pair & old_teams)>=2:related.append(old)
    if len(related)<2:return False
    # A genuine score change is an update; different quoted speakers are not.
    scores=set(re.findall(r'\b\d{1,2}:\d{1,2}\b',title+' '+body[:900]))
    previous=set(re.findall(r'\b\d{1,2}:\d{1,2}\b',' '.join(p['title']+' '+p.get('lead','') for p in related)))
    result_headline=bool(re.search(r'побед|обыгра|разгром|завершил|сыграл|уступил|выш[елл]',title,re.I))
    return not (result_headline and scores-previous)
