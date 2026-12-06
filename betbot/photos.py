"""Фото по теме поста: герой новости (игрок, тренер, клуб) или сама тема — из открытых источников.

Порядок поиска:
1. Wikidata: находим человека/клуб по имени и проверяем, что это спорт (описание, профессия);
2. Wikimedia Commons: фото из его карточки и его альбома (категории) — каждый раз новое, без повторов;
3. поиск по всей Wikimedia Commons: по английскому имени, иначе — по теме (матч этого вида спорта);
4. ничего — вызывающий рисует фирменный фон.

Все фото — под свободными лицензиями; автора и лицензию возвращаем, чтобы подписать на картинке.
Использованные адреса храним в state["img_used"], чтобы одна картинка не повторялась в постах.
"""
from __future__ import annotations

import random
import re
from html import unescape

import requests

UA = {"User-Agent": "AIStavitBot/1.0 (https://horoooos.github.io/betbot/)"}
WD = "https://www.wikidata.org/w/api.php"
COMMONS = "https://commons.wikimedia.org/w/api.php"
SPORT_EN = {"football": "football", "hockey": "ice hockey", "basketball": "basketball", "tennis": "tennis",
            "esports": "esports"}
SPORTY = ("футбол", "хокке", "теннис", "баскетбол", "киберспорт", "клуб", "спортсмен", "игрок", "тренер", "вратар",
          "нападающ", "защитник", "полузащит", "сборн", "команд", "стадион", "арена", "лига",
          "football", "soccer", "hockey", "tennis", "basketball", "esports", "player", "team", "club", "coach",
          "dota", "counter-strike", "gamer", "stadium", "athlete", "sport")
NOT_NAMES = {"Глава", "Тренер", "Главный", "Бывший", "Защитник", "Форвард", "Нападающий", "Вратарь", "Президент",
             "Капитан", "Сборная", "Россия", "России", "Чемпионат", "Лига", "Матч", "Итоги", "Источник", "Стало",
             "Известно", "Обладатель", "Пресс", "Официально", "Инсайдер", "Журналист", "Агент", "Легенда"}
KEEP = 300   # сколько последних картинок помним, чтобы не повторяться


def names(title: str, text: str = "", singles: bool = True) -> list[str]:
    """Кто в новости: люди «Имя Фамилия», команды «в кавычках» и латиницей, одиночные фамилии (если singles)."""
    src = title + " . " + text[:500]
    include_singles = singles
    persons, teams, single_names = [], [], []
    for m in re.finditer(r"«([^»]{2,30})»(\s+[А-ЯЁ][а-яё]+)?", src):            # «Динамо» Махачкала
        teams.append((m.group(1) + (m.group(2) or "")).strip())
    for m in re.finditer(r"([А-ЯЁ][а-яё]+(?:-[А-ЯЁ][а-яё]+)?)\s+([А-ЯЁ][а-яё]{2,}(?:-[А-ЯЁ][а-яё]+)?)", src):
        if m.group(1) not in NOT_NAMES and m.group(2) not in NOT_NAMES:     # Андрей Канчельскис
            persons.append(m.group(0))
    for m in re.finditer(r"\b([A-Z][\w.&-]{2,}(?:\s+[A-Z][\w.&-]+)*)", src):  # Virtus.pro, Arteezy
        teams.append(m.group(1))
    for m in re.finditer(r"(?<![«\w-])([А-ЯЁ][а-яё]{3,})", src):             # Канчельскис, Мбаппе
        if m.group(1) not in NOT_NAMES:
            single_names.append(m.group(1))
    out: list[str] = []
    for n in persons + [t for t in teams if len(t) >= 3] + (single_names if include_singles else []):
        if n not in out and not any(n in o for o in out):
            out.append(n)
    return out[:6]


def _get(url: str, **params) -> dict:
    try:
        r = requests.get(url, params=params, headers=UA, timeout=15)
        return r.json() if r.ok else {}
    except Exception:
        return {}


def _strip(html: str) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", "", html or ""))).strip()


def _commons_files(entity: dict) -> list[str]:
    """Файлы Commons про человека/клуб: фото из карточки (P18) + до 30 фото из его категории (P373)."""
    claims = entity.get("claims", {})
    files = [c["mainsnak"]["datavalue"]["value"] for c in claims.get("P18", []) if c["mainsnak"].get("datavalue")]
    cat = next((c["mainsnak"]["datavalue"]["value"] for c in claims.get("P373", []) if c["mainsnak"].get("datavalue")), None)
    if cat:
        r = _get(COMMONS, action="query", format="json", list="categorymembers", cmtitle=f"Category:{cat}",
                 cmtype="file", cmlimit=40)
        files += [m["title"].split(":", 1)[1] for m in r.get("query", {}).get("categorymembers", [])]
    return [f for f in dict.fromkeys(files) if re.search(r"\.(jpe?g|png|webp)$", f, re.I)]


def _commons_info(files: list[str], min_w: int = 600, min_h: int = 400) -> list[dict]:
    """Адрес картинки 1280px, размеры, автор и лицензия для файлов Commons."""
    out = []
    for i in range(0, len(files), 20):
        r = _get(COMMONS, action="query", format="json", prop="imageinfo", iiprop="url|size|extmetadata|timestamp",
                 iiurlwidth=1280, titles="|".join("File:" + f for f in files[i:i + 20]))
        for p in r.get("query", {}).get("pages", {}).values():
            ii = (p.get("imageinfo") or [{}])[0]
            meta = ii.get("extmetadata", {})
            if ii.get("width", 0) < min_w or ii.get("height", 0) < min_h:
                continue
            out.append({"url": ii.get("thumburl") or ii.get("url"), "w": ii.get("width"), "h": ii.get("height"),
                        "title": p.get("title", ""),
                        "description": _strip(meta.get("ImageDescription", {}).get("value", "")),
                        "author": _strip(meta.get("Artist", {}).get("value", "")),
                        "source_url": ii.get("descriptionurl", ""),
                        "source_short_url": "https://commons.wikimedia.org/?curid="+str(p["pageid"]) if p.get("pageid") else ii.get("descriptionurl", ""),
                        "captured_at": _strip(meta.get("DateTimeOriginal", {}).get("value", "")),
                        "uploaded_at": ii.get("timestamp", ""),
                        "license_url": meta.get("LicenseUrl", {}).get("value", ""),
                        "license": _strip(meta.get("LicenseShortName", {}).get("value", "")),
                        "attribution_required": _strip(meta.get("AttributionRequired", {}).get("value", "")),
                        "commons_rights": {key: _strip(meta.get(key, {}).get("value", "")) for key in
                                           ("Copyrighted", "UsageTerms", "AttributionRequired", "Restrictions", "License")},
                        "source": "Wikimedia Commons"})
    return out


def sport_identity(description: str, sport: str) -> bool:
    terms = {"football": r"football|soccer|футбол", "hockey": r"ice hockey|хокке|hockey player",
             "basketball": r"basketball|баскетбол", "tennis": r"tennis|теннис",
             "esports": r"esports|e-sports|киберспорт|counter.strike|dota|gamer"}
    return bool(re.search(terms.get(sport, r"(?!)"), description, re.I))


def _wikidata_entity(q: str, sport: str) -> tuple[dict, str]:
    """Resolve a named entity to the requested sport before looking for a picture."""
    words = [w.lower()[:5] for w in re.findall(r"\w{3,}", q)]
    queries=[(q,"ru")]
    if re.fullmatch(r"[А-ЯЁ][а-яё-]+ [А-ЯЁ][а-яё-]+",q):
        first,last=q.split();queries.append((last+", "+first,"ru"))
    queries.append((q,"en"))
    seen=set()
    for query,language in queries:
        found=_get(WD,action="wbsearchentities",format="json",search=query,language=language,uselang="ru",limit=6)
        ids=[x["id"] for x in found.get("search",[]) if x["id"] not in seen]
        seen.update(ids)
        if not ids:continue
        ents=_get(WD,action="wbgetentities",format="json",ids="|".join(ids),props="claims|descriptions|labels|aliases",
                  languages="ru|en|mul",languagefallback=1).get("entities",{})
        for eid in ids:
            e=ents.get(eid) or {}
            desc=" ".join(d.get("value","") for d in e.get("descriptions",{}).values()).lower()
            aliases=list(dict.fromkeys([lb.get("value","") for lb in e.get("labels",{}).values()]+
                                      [a.get("value","") for values in e.get("aliases",{}).values() for a in values]))
            label=" ".join(aliases).lower()
            if not sport_identity(desc,sport) or not all(w in label for w in words):continue
            en=next((e.get("labels",{}).get(lang,{}).get("value") for lang in ("en","mul") if e.get("labels",{}).get(lang,{}).get("value")),"")
            return {**e,"identity_id":eid,"identity_description":desc,"identity_aliases":aliases},en
    return {}, ""


def _wikidata(q: str, sport: str) -> tuple[list[dict], str]:
    entity,en=_wikidata_entity(q,sport)
    if not entity:return [], ""
    files=_commons_files(entity)
    primary={c.get('mainsnak',{}).get('datavalue',{}).get('value','').replace('_',' ') for c in entity.get('claims',{}).get('P18',[])}
    is_person=any(c.get('mainsnak',{}).get('datavalue',{}).get('value',{}).get('id')=='Q5' for c in entity.get('claims',{}).get('P31',[]))
    return [{**p,"identity_id":entity["identity_id"],"identity_description":entity["identity_description"],"identity_sport":sport,
             "identity_aliases":entity.get("identity_aliases",[]),
             "identity_kind":"person" if is_person else "organisation", "primary_portrait":p.get('title','').removeprefix('File:').replace('_',' ') in primary}
            for p in _commons_info(files,250,250)] if files else [],en


def venue_photos(q: str, sport: str) -> list[dict]:
    """A club's linked home venue is an illustration, never a portrait of a player."""
    entity,en=_wikidata_entity(q,sport)
    if not entity and re.search(r'stadium|arena|court|стадион|арена',q,re.I):
        words=[w.casefold() for w in re.findall(r'[A-Za-zА-Яа-яЁё]{4,}',q)]
        result=[]
        for p in _commons_search(q):
            metadata=(p.get('title','')+' '+p.get('description','')).casefold()
            if len(words)>=3 and all(w in metadata for w in words) and sport_identity(metadata,sport):
                result.append({**p,'entity':q,'query':q,'role':'club_venue_illustration',
                               'identity_proof':'exact named venue in primary Commons metadata','identity_sport':sport})
        return result
    ids=[c.get('mainsnak',{}).get('datavalue',{}).get('value',{}).get('id') for c in entity.get('claims',{}).get('P115',[])]
    ids=[v for v in ids if v][:2]
    if not ids:return []
    venues=_get(WD,action='wbgetentities',format='json',ids='|'.join(ids),props='claims|labels',languages='en|ru').get('entities',{})
    result=[]
    for eid,e in venues.items():
        label=next((v.get('value','') for v in [e.get('labels',{}).get('en',{}),e.get('labels',{}).get('ru',{})] if v.get('value')),q)
        for p in _commons_info(_commons_files(e),400,250):
            result.append({**p,'identity_id':eid,'identity_sport':sport,'entity':q,'query':label,
                           'role':'club_venue_illustration','identity_description':'Verified home venue of '+en})
    return result


def _commons_search(q: str, offset: int = 0, must: tuple = ()) -> list[dict]:
    """Поиск фото по всей Wikimedia Commons (миллионы свободных фото); must — слова, одно из которых есть в названии файла."""
    r = _get(COMMONS, action="query", format="json", list="search", srnamespace=6, srlimit=30, sroffset=offset,
             srsearch=f"{q} filetype:bitmap")
    files = [x["title"].split(":", 1)[1] for x in r.get("query", {}).get("search", [])]
    files = [f for f in files if re.search(r"\.(jpe?g|png|webp)$", f, re.I)]
    if must:   # поиск по тексту описания бывает неточным — проверяем название самого файла
        files = [f for f in files if any(w in f.lower() for w in must)]
    return _commons_info(files) if files else []


TOPIC = {"football": ["football match", "soccer stadium", "football fans stadium", "football players match"],
         "hockey": ["ice hockey game", "KHL hockey", "NHL game", "ice hockey arena"],
         "basketball": ["basketball game", "NBA game", "basketball arena", "EuroLeague basketball"],
         "tennis": ["tennis match", "tennis court", "ATP tennis", "WTA tennis"],
         "esports": ["esports tournament", "esports arena", "gaming tournament", "The International Dota 2"]}


MUST = {"football": ("football", "soccer", "fc", "stadium", "match", "futbol", "fútbol", "calcio", "fußball"),
        "hockey": ("hockey", "khl", "nhl", "iihf"),
        "basketball": ("basketball", "nba", "euroleague", "basket"),
        "tennis": ("tennis", "atp", "wta", "open"),
        "esports": ("esports", "e-sports", "dota", "counter-strike", "cs2", "csgo", "major", "iem", "league of legends", "the international")}


def find(title: str, text: str = "", sport: str = "", used: list | None = None) -> dict | None:
    """Лучшее неповторяющееся фото по теме: {'url', 'author', 'license', 'source'} или None."""
    used = set(used or [])
    fresh = lambda xs: [x for x in xs if x.get("url") and x["url"] not in used]   # noqa: E731
    for q in names(title, text)[:4]:   # герой новости: Wikidata → его фото и альбом на Commons
        info, en = _wikidata(q, sport)
        pool = fresh(info)
        if not pool and en:            # своих фото нет или все уже были — ищем по английскому имени
            pool = fresh(_commons_search(en, must=(en.split()[-1].lower(),)))   # фамилия — в названии файла
        if pool:
            print(f"  фото: {q} — Wikimedia Commons ({len(pool)} шт.)")
            # главное фото из карточки (портрет) — если ещё не было; иначе любое новое из альбома
            return pool[0] if info and pool[0] is info[0] else random.choice(pool[:8])
    for _ in range(3):                 # тема: случайная выборка фото этого вида спорта — без повторов
        pool = fresh(_commons_search(random.choice(TOPIC.get(sport, TOPIC["football"])), random.randrange(0, 150, 30),
                                     must=MUST.get(sport, ())))
        if pool:
            print("  фото: по теме — Wikimedia Commons")
            return random.choice(pool)
    return None


def remember(state: dict, url: str | None) -> None:
    if url:
        used = state.setdefault("img_used", [])
        used.append(url)
        del used[:-KEEP]


def credit(ph: dict | None) -> str:
    """Подпись для картинки: «Фото: автор · лицензия»."""
    if not ph:
        return ""
    who = " · ".join(x for x in (ph.get("author"), ph.get("license")) if x)
    return f"Фото: {who}" if who else ""
