"""Conservative topic tags: no concatenation of a quoted club and a surname."""
import re

ALIASES = {
 'Спартак':r'спартак[а-яё]*', 'Факел':r'факел[а-яё]*', 'Ростов':r'ростов[а-яё]*',
 'Зенит':r'зенит[а-яё]*', 'ЦСКА':r'цска', 'Локомотив':r'локомотив[а-яё]*',
 'Галатасарай':r'галатасара[йяюем]+', 'Динамо':r'динамо', 'Краснодар':r'краснодар[а-яё]*',
 'TeamSpirit':r'team\s+spirit', 'TeamLiquid':r'team\s+liquid', 'NAVI':r'natus\s+vincere|\bnavi\b',
 'PARIVISION':r'parivision', 'FURIA':r'furia', 'G2':r'g2', 'VirtusPro':r'virtus[.\s]+pro',
}


def clubs(text):
    found=[name for name,pattern in ALIASES.items() if re.search(r'(?<!\w)(?:'+pattern+r')(?!\w)',text,re.I)]
    # Unknown clubs can still form a fixture, but quotes around a full statement cannot.
    for label in re.findall(r'«([^»]{2,30})»',text):
        if len(label.split())>3 or re.search(r'[,!?=:]|\b(?:СЭ|Матч ТВ|РИА|ТАСС)\b',label):continue
        if any(re.fullmatch(pattern,label,re.I) for pattern in ALIASES.values()):continue
        if re.search(r'\b(?:фк|хк|бк)\b',label,re.I):found.append(label)
    return list(dict.fromkeys(found))


def tags(title):
    from . import newsroom
    if newsroom._MORPH is None:
        import pymorphy3
        newsroom._MORPH=pymorphy3.MorphAnalyzer()
    morph=newsroom._MORPH
    result=clubs(title)
    for word in re.findall(r'\b[А-ЯЁ][а-яё]{2,}\b',title):
        if any(re.fullmatch(p,word,re.I) for p in ALIASES.values()):continue
        variants=[p for p in morph.parse(word) if 'Surn' in p.tag]
        if variants and variants[0].score>=.15:
            value=variants[0].normal_form.capitalize()
            if value not in result:result.append(value)
    return result[:5]
